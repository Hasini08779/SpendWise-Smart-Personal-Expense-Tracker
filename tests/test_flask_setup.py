from __future__ import annotations

from contextlib import contextmanager
from pathlib import Path
from stat import S_IMODE
from unittest.mock import patch

import pandas as pd

import flask_app


def _empty_expenses() -> pd.DataFrame:
    return pd.DataFrame(
        columns=[
            "transaction_id",
            "user_id",
            "date",
            "category",
            "description",
            "payment_method",
            "amount",
            "merchant",
            "created_at",
            "updated_at",
        ]
    )


class _Cursor:
    def execute(self, query: str, params: tuple = ()) -> None:
        self.rows = [("Food",)] if "category_name" in query else [("UPI",)]

    def fetchall(self) -> list[tuple[str]]:
        return self.rows

    def close(self) -> None:
        return None


class _Connection:
    def cursor(self) -> _Cursor:
        return _Cursor()

    def close(self) -> None:
        return None


@contextmanager
def _fake_db_connection(*args: object, **kwargs: object):
    yield _Connection()


def test_local_session_secret_is_generated_and_persisted(tmp_path: Path) -> None:
    key_path = tmp_path / "instance" / "flask-secret-key"

    first_key = flask_app._load_or_create_secret_key(str(key_path.parent))
    second_key = flask_app._load_or_create_secret_key(str(key_path.parent))

    assert len(first_key) == 64
    assert first_key == second_key
    assert key_path.read_text(encoding="utf-8") == first_key
    assert S_IMODE(key_path.stat().st_mode) == 0o600


def test_successful_login_redirects_to_rendered_dashboard() -> None:
    app = flask_app.create_app({"TESTING": True, "SECRET_KEY": "test-secret-for-route"})
    client = app.test_client()
    user = {"user_id": 9, "name": "Route Test", "email": "route@example.com"}
    dashboard_data = {
        "total_expenses": 0.0,
        "total_transactions": 0,
        "month_expenses": 0.0,
        "month_transactions": 0,
        "previous_month_expenses": 0.0,
        "monthly": [],
        "categories": [],
        "payments": [],
    }

    with patch("flask_app.login_user", return_value=user), patch(
        "flask_app.db_connection", side_effect=_fake_db_connection
    ), patch("flask_app.get_user_dashboard_data", return_value=dashboard_data), patch(
        "flask_app.get_monthly_budget_overview", return_value={"has_budgets": False}
    ), patch("flask_app.get_budget_tracking", return_value=pd.DataFrame()), patch(
        "flask_app.get_budget_alerts", return_value=[]
    ), patch("flask_app.get_expenses", return_value=_empty_expenses()):
        login_page = client.get("/login")
        assert login_page.status_code == 200
        with client.session_transaction() as session:
            csrf = session["_csrf_token"]

        login_response = client.post(
            "/login",
            data={"csrf_token": csrf, "email": user["email"], "password": "valid"},
        )
        assert login_response.status_code == 302
        assert login_response.headers["Location"].endswith("/dashboard")

        dashboard_response = client.get(login_response.headers["Location"])
        assert dashboard_response.status_code == 200
        assert b"Overview" in dashboard_response.data
        assert b"Route Test" in dashboard_response.data


def test_dashboard_requires_authenticated_session() -> None:
    app = flask_app.create_app({"TESTING": True, "SECRET_KEY": "test-secret-for-route"})
    response = app.test_client().get("/dashboard")
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/login")


def test_primary_dashboard_pages_render_without_database_loading_errors() -> None:
    app = flask_app.create_app({"TESTING": True, "SECRET_KEY": "test-secret-for-pages"})
    client = app.test_client()
    with client.session_transaction() as session:
        session["user"] = {"user_id": 9, "name": "Route Test", "email": "route@example.com"}

    dashboard_data = {
        "total_expenses": 0.0,
        "total_transactions": 0,
        "month_expenses": 0.0,
        "month_transactions": 0,
        "previous_month_expenses": 0.0,
        "previous_month_label": "Previous month",
        "weekly_comparison": [],
        "monthly": [],
        "categories": [],
        "payments": [],
    }
    budget_overview = {
        "has_budgets": True,
        "categories_budgeted": 0,
        "total_budgeted": 0.0,
        "total_actual_spent": 0.0,
        "total_remaining": 0.0,
        "overall_utilization_pct": 0.0,
    }

    with patch("flask_app.db_connection", side_effect=_fake_db_connection), patch(
        "flask_app.get_user_dashboard_data", return_value=dashboard_data
    ), patch("flask_app.get_monthly_budget_overview", return_value=budget_overview), patch(
        "flask_app.get_budget_tracking", return_value=pd.DataFrame()
    ), patch("flask_app.get_budget_alerts", return_value=[]), patch(
        "flask_app.get_expenses", return_value=_empty_expenses()
    ):
        page_markers = {
            "overview": b'class="overview-page"',
            "expenses": b'class="panel filter-panel"',
            "budgets": b'class="budget-layout"',
            "settings": b"settings-panel",
        }
        other_page_markers = {
            "overview": (b'class="panel filter-panel"', b'class="budget-layout"', b'class="settings-panel"'),
            "expenses": (b'class="overview-page"', b'class="budget-layout"', b'class="settings-panel"'),
            "budgets": (b'class="overview-page"', b'class="panel filter-panel"', b'class="settings-panel"'),
            "settings": (b'class="overview-page"', b'class="panel filter-panel"', b'class="budget-layout"', b"<h1>Reports</h1>"),
        }
        sidebar_labels = ("Overview", "Expenses", "Budgets", "Settings", "Logout")
        for view in ("overview", "expenses", "budgets", "settings"):
            response = client.get(f"/dashboard?view={view}")
            assert response.status_code == 200, view
            assert b"Unable to load dashboard data" not in response.data, view
            assert page_markers[view] in response.data, view
            assert all(marker not in response.data for marker in other_page_markers[view]), view
            assert b'class="overview-savings-art"' in response.data, view
            if view == "budgets":
                html = response.get_data(as_text=True)
                overall_position = html.index("overall-budget-progress")
                assert html.index('id="budget-setup"') < overall_position
                assert html.index('class="budget-positive"') < overall_position
            page = response.get_data(as_text=True)
            nav_start = page.index('<nav class="side-nav"')
            nav_end = page.index("</nav>", nav_start)
            sidebar_nav = page[nav_start:nav_end]
            positions = [sidebar_nav.index(label) for label in sidebar_labels]
            assert positions == sorted(positions), view
            assert "Reports" not in sidebar_nav, view
            assert f'href="/dashboard?view={view}" class="side-link active"' in sidebar_nav, view
