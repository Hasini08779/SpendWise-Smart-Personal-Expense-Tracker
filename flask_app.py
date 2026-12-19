"""Flask authentication frontend backed by the existing MySQL auth module."""

from __future__ import annotations

import hmac
import csv
from io import StringIO
import os
import secrets
from datetime import date, datetime, timedelta
from functools import wraps
from pathlib import Path
from typing import Any, Callable, TypeVar

from flask import Flask, Response, abort, flash, redirect, render_template, request, session, url_for

from modules.auth import AuthError, login_user, register_user
from modules.budget import (
    BudgetError,
    BudgetValidationError,
    add_or_update_budget,
    delete_budget,
    get_budget_alerts,
    get_budget_tracking,
    get_monthly_budget_overview,
)
from modules.dashboard_data import get_user_dashboard_data
from modules.database import DatabaseConnectionError, db_connection
from modules.expense_manager import (
    ExpenseManagerError,
    ExpenseValidationError,
    add_expense,
    delete_expense,
    get_expenses,
    update_expense,
)

F = TypeVar("F", bound=Callable[..., Any])


def _load_or_create_secret_key(instance_path: str) -> str:
    """Use configured secret or a persistent, private random local key."""
    configured_key = os.environ.get("FLASK_SECRET_KEY", "").strip()
    if configured_key:
        return configured_key

    secret_path = Path(instance_path) / "flask-secret-key"
    secret_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        descriptor = os.open(secret_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    except FileExistsError:
        key = secret_path.read_text(encoding="utf-8").strip()
        if not key:
            raise RuntimeError(f"Flask secret key file is empty: {secret_path}")
        return key
    except OSError as exc:
        raise RuntimeError(
            "Set FLASK_SECRET_KEY or allow the app to create its private instance key."
        ) from exc

    key = secrets.token_hex(32)
    with os.fdopen(descriptor, "w", encoding="utf-8") as key_file:
        key_file.write(key)
    return key


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Create the web app; Flask session signing key must come from environment."""
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config.from_mapping(
        SECRET_KEY=_load_or_create_secret_key(app.instance_path),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=os.environ.get("FLASK_COOKIE_SECURE", "0") == "1",
        PERMANENT_SESSION_LIFETIME=60 * 60 * 8,
        MAX_CONTENT_LENGTH=16 * 1024,
    )
    if test_config:
        app.config.update(test_config)
    if not app.config.get("SECRET_KEY"):
        raise RuntimeError("SECRET_KEY must be configured for Flask sessions.")

    def csrf_token() -> str:
        token = session.get("_csrf_token")
        if not token:
            token = secrets.token_urlsafe(32)
            session["_csrf_token"] = token
        return token

    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.template_filter("currency")
    def format_currency(value: Any) -> str:
        try:
            return f"₹{float(value or 0):,.2f}"
        except (TypeError, ValueError):
            return "₹0.00"

    def require_csrf() -> None:
        submitted = request.form.get("csrf_token", "")
        expected = session.get("_csrf_token", "")
        if not expected or not hmac.compare_digest(submitted, expected):
            abort(400, description="Your form expired. Reload the page and try again.")

    def login_required(view: F) -> F:
        @wraps(view)
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            user = session.get("user")
            if not isinstance(user, dict) or not isinstance(user.get("user_id"), int) or user["user_id"] < 1:
                return redirect(url_for("login"))
            return view(*args, **kwargs)

        return wrapped  # type: ignore[return-value]

    @app.after_request
    def set_security_headers(response: Any) -> Any:
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; script-src 'self'; "
            "img-src 'self' data:; font-src 'self'; form-action 'self'; "
            "frame-ancestors 'none'; base-uri 'self'"
        )
        return response

    def auth_page(mode: str, error: str | None = None, status: int = 200) -> Any:
        return render_template("auth.html", mode=mode, error=error), status

    def authenticated_user_id() -> int:
        """Return identity from the signed session, never from request data."""
        user = session.get("user")
        if not isinstance(user, dict) or isinstance(user.get("user_id"), bool):
            abort(401)
        try:
            user_id = int(user["user_id"])
        except (KeyError, TypeError, ValueError):
            abort(401)
        if user_id < 1:
            abort(401)
        return user_id

    def expense_options() -> tuple[list[str], list[str]]:
        with db_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute("SELECT category_name FROM categories ORDER BY category_name")
                categories = [str(row[0]) for row in cursor.fetchall()]
                cursor.execute("SELECT method_name FROM payment_methods ORDER BY method_name")
                methods = [str(row[0]) for row in cursor.fetchall()]
            finally:
                cursor.close()
        return categories, methods

    def _financial_health_score(data: dict[str, Any]) -> tuple[int | None, str]:
        """Score recorded monthly spending against the previous month's expenses."""
        if int(data.get("month_transactions", 0) or 0) <= 0:
            return None, "Record expenses to calculate your score."

        previous_expenses = float(data.get("previous_month_expenses", 0) or 0)
        if previous_expenses <= 0:
            return None, "Not enough previous-month expense data to compare."

        current_expenses = float(data.get("month_expenses", 0) or 0)
        change_pct = ((current_expenses - previous_expenses) / previous_expenses) * 100
        score = max(0, min(100, round(100 - change_pct)))
        if change_pct < 0:
            explanation = f"Spending is {abs(change_pct):.1f}% lower than last month."
        elif change_pct > 0:
            explanation = f"Spending is {change_pct:.1f}% higher than last month."
        else:
            explanation = "Spending is unchanged from last month."
        return score, explanation

    @app.get("/")
    def index() -> Any:
        if session.get("user"):
            return redirect(url_for("dashboard"))
        return redirect(url_for("login"))

    @app.route("/login", methods=["GET", "POST"])
    def login() -> Any:
        if session.get("user"):
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            require_csrf()
            try:
                user = login_user(request.form.get("email", ""), request.form.get("password", ""))
            except AuthError:
                return auth_page("login", "Email or password is incorrect.", 401)
            except DatabaseConnectionError:
                return auth_page("login", "Authentication is temporarily unavailable. Please try again.", 503)
            session.clear()
            session["user"] = {
                "user_id": user["user_id"],
                "name": user["name"],
                "email": user["email"],
            }
            session.permanent = True
            return redirect(url_for("dashboard"))
        return auth_page("login")

    @app.route("/signup", methods=["GET", "POST"])
    def signup() -> Any:
        if session.get("user"):
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            require_csrf()
            name = request.form.get("name", "")
            email = request.form.get("email", "")
            password = request.form.get("password", "")
            confirm = request.form.get("confirm_password", "")
            if password != confirm:
                return auth_page("signup", "Passwords do not match.", 400)
            try:
                user = register_user(name, email, password)
            except AuthError as exc:
                return auth_page("signup", str(exc), 400)
            except DatabaseConnectionError:
                return auth_page("signup", "Account creation is temporarily unavailable. Please try again.", 503)
            session.clear()
            session["user"] = {
                "user_id": user["user_id"],
                "name": user["name"],
                "email": user["email"],
            }
            session.permanent = True
            return redirect(url_for("dashboard"))
        return auth_page("signup")

    @app.get("/welcome")
    @login_required
    def welcome() -> Any:
        return redirect(url_for("dashboard"))

    @app.get("/dashboard")
    @login_required
    def dashboard() -> Any:
        user_id = authenticated_user_id()
        requested_view = request.args.get("view")
        view = requested_view or "overview"
        allowed_views = {"overview", "expenses", "budgets", "reports", "settings"}
        if view not in allowed_views:
            abort(404)

        today = date.today()
        selected_month = today.month
        selected_year = today.year
        if view in {"budgets", "overview"}:
            try:
                selected_month = int(request.args.get("month", today.month))
                selected_year = int(request.args.get("year", today.year))
                if not 1 <= selected_month <= 12:
                    raise ValueError
                if not 2000 <= selected_year <= 2100:
                    raise ValueError
            except (TypeError, ValueError):
                selected_month = today.month
                selected_year = today.year
        selected_period = date(selected_year, selected_month, 1)
        try:
            data = get_user_dashboard_data(
                user_id,
                selected_period if view == "overview" else None,
            )
            categories, payment_methods = expense_options()
            budget_overview = get_monthly_budget_overview(user_id, selected_month, selected_year)
            budget_tracking = get_budget_tracking(user_id, selected_month, selected_year)
            budget_alerts = get_budget_alerts(user_id, selected_month, selected_year)
            # New users must set at least one monthly budget before opening Expenses.
            has_monthly_budget = bool(budget_overview.get("has_budgets"))
            if requested_view is None and not has_monthly_budget:
                view = "budgets"
            if view == "expenses" and not has_monthly_budget:
                flash("Set up a monthly budget before adding expenses.", "error")
                return redirect(url_for("dashboard", view="budgets"))

            selected_category = request.args.get("category", "").strip()
            search = request.args.get("q", "").strip()
            expense_start = selected_period if view == "overview" else None
            expense_end = (
                (selected_period.replace(day=28) + timedelta(days=4)).replace(day=1)
                - timedelta(days=1)
                if view == "overview"
                else None
            )
            expense_rows = get_expenses(
                user_id,
                start_date=expense_start,
                end_date=expense_end,
                categories=[selected_category] if selected_category else None,
                search_query=search or None,
                limit=3 if view == "overview" else 200 if view == "expenses" else 8,
            )
        except (DatabaseConnectionError, RuntimeError, ExpenseManagerError, BudgetError) as exc:
            return render_template(
                "dashboard.html",
                view=view,
                user=session["user"],
                error=str(exc),
                today=today,
                now_hour=datetime.now().hour,
                data=None,
                categories=[],
                payment_methods=[],
                budget_overview={"has_budgets": False, "total_budgeted": 0},
                budget_tracking=[],
                budget_alerts=[],
                expense_rows=[],
                total_month_category=0,
                max_month_expense=0,
                category_max=0,
                payment_max=0,
                current_spend_change=None,
                top_category=None,
                selected_period=selected_period,
                selected_month=selected_month,
                selected_year=selected_year,
                overview_categories=[],
                max_weekly_expense=0,
                financial_health_score=None,
                financial_health_explanation="Not enough expense data to calculate a score.",
                donut_palette=["#B98196", "#E7B7C4", "#D8BF91", "#A98292", "#C89C83"],
            )

        total_month_category = sum(item["total"] for item in data["categories"])
        max_month_expense = max((item["total"] for item in data["monthly"]), default=0)
        weekly_comparison = data.get("weekly_comparison", [])
        max_weekly_expense = max(
            (
                max(float(week.get("this_month", 0)), float(week.get("last_month", 0)))
                for week in weekly_comparison
            ),
            default=0,
        )
        overview_categories = list(data["categories"])
        if len(overview_categories) > 5:
            other_categories = overview_categories[4:]
            overview_categories = overview_categories[:4] + [
                {
                    "name": "Other categories",
                    "total": sum(float(item["total"]) for item in other_categories),
                    "count": sum(int(item["count"]) for item in other_categories),
                }
            ]
        category_max = max((item["total"] for item in data["categories"]), default=0)
        payment_max = max((item["total"] for item in data["payments"]), default=0)
        previous = data["previous_month_expenses"]
        current_spend_change = (
            ((data["month_expenses"] - previous) / previous * 100)
            if previous > 0 else None
        )
        top_category = data["categories"][0] if data["categories"] else None
        financial_health_score, financial_health_explanation = _financial_health_score(data)
        return render_template(
            "dashboard.html",
            view=view,
            user=session["user"],
            error=None,
            today=today,
            now_hour=datetime.now().hour,
            data=data,
            categories=categories,
            payment_methods=payment_methods,
            budget_overview=budget_overview,
            budget_tracking=budget_tracking.to_dict(orient="records"),
            budget_alerts=budget_alerts,
            expense_rows=expense_rows.to_dict(orient="records"),
            total_month_category=total_month_category,
            max_month_expense=max_month_expense,
            category_max=category_max,
            payment_max=payment_max,
            current_spend_change=current_spend_change,
            top_category=top_category,
            selected_period=selected_period,
            selected_month=selected_month,
            selected_year=selected_year,
            overview_categories=overview_categories,
            max_weekly_expense=max_weekly_expense,
            financial_health_score=financial_health_score,
            financial_health_explanation=financial_health_explanation,
            donut_palette=["#B98196", "#E7B7C4", "#D8BF91", "#A98292", "#C89C83"],
        )

    @app.post("/expenses/add")
    @login_required
    def dashboard_add_expense() -> Any:
        require_csrf()
        user_id = authenticated_user_id()
        return_view = request.form.get("return_view", "overview")
        if return_view not in {"overview", "expenses"}:
            return_view = "overview"
        try:
            today = date.today()
            budget_overview = get_monthly_budget_overview(user_id, today.month, today.year)
            if not budget_overview.get("has_budgets"):
                flash("Set up a monthly budget before adding expenses.", "error")
                return redirect(url_for("dashboard", view="budgets"))
            add_expense(
                user_id=user_id,
                expense_date=request.form.get("date", ""),
                category=request.form.get("category", ""),
                description=request.form.get("description", ""),
                payment_method=request.form.get("payment_method", ""),
                amount=request.form.get("amount", ""),
                merchant=request.form.get("merchant", ""),
            )
        except (ExpenseManagerError, ExpenseValidationError, DatabaseConnectionError) as exc:
            flash(str(exc), "error")
            return redirect(url_for("dashboard", view=return_view))
        flash("Expense added successfully.", "success")
        return redirect(url_for("dashboard", view=return_view))

    @app.post("/expenses/<transaction_id>/update")
    @login_required
    def dashboard_update_expense(transaction_id: str) -> Any:
        require_csrf()
        try:
            update_expense(
                user_id=authenticated_user_id(),
                transaction_id=transaction_id,
                expense_date=request.form.get("date", ""),
                category=request.form.get("category", ""),
                description=request.form.get("description", ""),
                payment_method=request.form.get("payment_method", ""),
                amount=request.form.get("amount", ""),
                merchant=request.form.get("merchant", ""),
            )
        except (ExpenseManagerError, ExpenseValidationError, DatabaseConnectionError) as exc:
            flash(str(exc), "error")
        else:
            flash("Expense updated successfully.", "success")
        return redirect(url_for("dashboard", view="expenses"))

    @app.post("/expenses/<transaction_id>/delete")
    @login_required
    def dashboard_delete_expense(transaction_id: str) -> Any:
        require_csrf()
        try:
            delete_expense(authenticated_user_id(), transaction_id)
        except (ExpenseManagerError, ExpenseValidationError, DatabaseConnectionError) as exc:
            flash(str(exc), "error")
        else:
            flash("Expense deleted successfully.", "success")
        return redirect(url_for("dashboard", view="expenses"))

    @app.post("/budgets/save")
    @login_required
    def dashboard_save_budget() -> Any:
        require_csrf()
        user_id = authenticated_user_id()
        try:
            month = int(request.form.get("month", date.today().month))
            year = int(request.form.get("year", date.today().year))
            add_or_update_budget(
                user_id=user_id,
                category=request.form.get("category", ""),
                month=month,
                year=year,
                amount=request.form.get("amount", ""),
            )
        except (ValueError, BudgetValidationError, BudgetError, DatabaseConnectionError) as exc:
            flash(str(exc), "error")
            try:
                return_month = int(request.form.get("month", date.today().month))
                return_year = int(request.form.get("year", date.today().year))
            except (TypeError, ValueError):
                return_month, return_year = date.today().month, date.today().year
            return redirect(url_for("dashboard", view="budgets", month=return_month, year=return_year))
        flash("Monthly budget saved.", "success")
        return redirect(url_for("dashboard", view="budgets", month=month, year=year))

    @app.post("/budgets/<int:budget_id>/delete")
    @login_required
    def dashboard_delete_budget(budget_id: int) -> Any:
        require_csrf()
        try:
            delete_budget(authenticated_user_id(), budget_id)
        except (BudgetError, DatabaseConnectionError) as exc:
            flash(str(exc), "error")
        else:
            flash("Budget removed.", "success")
        try:
            return_month = int(request.form.get("month", date.today().month))
            return_year = int(request.form.get("year", date.today().year))
        except (TypeError, ValueError):
            return_month, return_year = date.today().month, date.today().year
        return redirect(url_for("dashboard", view="budgets", month=return_month, year=return_year))

    @app.get("/reports/expenses.csv")
    @login_required
    def dashboard_export_expenses() -> Any:
        user_id = authenticated_user_id()
        rows = get_expenses(user_id).to_dict(orient="records")
        output = StringIO()
        writer = csv.writer(output)
        writer.writerow(["Date", "Category", "Description", "Payment Method", "Amount", "Merchant", "Transaction ID"])
        for row in rows:
            writer.writerow([
                row["date"], row["category"], row["description"], row["payment_method"],
                row["amount"], row["merchant"], row["transaction_id"],
            ])
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=finsight-expenses.csv"},
        )

    @app.post("/logout")
    @login_required
    def logout() -> Any:
        require_csrf()
        session.clear()
        return redirect(url_for("login"))

    return app


app = create_app()


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", "5000")), debug=False)
