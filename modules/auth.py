"""User authentication module with bcrypt password hashing and MySQL storage.

Provides secure registration, credential verification, parameterized SQL
queries, transaction safety, and reusable Streamlit authentication helpers.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional

import bcrypt
from mysql.connector import Error as MySQLError
import streamlit as st

from modules.database import DatabaseConnectionError, db_connection

_EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
MIN_PASSWORD_LENGTH = 8
MAX_BCRYPT_BYTES = 72
BCRYPT_ROUNDS = 12


class AuthError(RuntimeError):
    """Base error for user authentication operations."""


class AuthValidationError(AuthError):
    """Raised when registration or login input fails validation."""


class DuplicateEmailError(AuthError):
    """Raised when attempting to register an email that already exists."""


class InvalidCredentialsError(AuthError):
    """Raised when email or password verification fails."""


def _normalize_name(name: str) -> str:
    """Validate and clean user display name."""
    cleaned = str(name or "").strip()
    if not cleaned:
        raise AuthValidationError("Name is required.")
    if len(cleaned) > 100:
        raise AuthValidationError("Name must be 100 characters or fewer.")
    return cleaned


def _normalize_email(email: str) -> str:
    """Validate and normalize email address to lowercase."""
    cleaned = str(email or "").strip().lower()
    if not cleaned or len(cleaned) > 255 or not _EMAIL_REGEX.match(cleaned):
        raise AuthValidationError("Please enter a valid email address.")
    return cleaned


def _validate_password_policy(password: str) -> str:
    """Validate password strength and bcrypt byte-length constraints."""
    if not isinstance(password, str) or not password:
        raise AuthValidationError("Password is required.")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AuthValidationError(
            f"Password must be at least {MIN_PASSWORD_LENGTH} characters long."
        )
    if len(password.encode("utf-8")) > MAX_BCRYPT_BYTES:
        raise AuthValidationError(
            f"Password must not exceed {MAX_BCRYPT_BYTES} UTF-8 bytes."
        )
    return password


def hash_password(plain_password: str) -> str:
    """Hash a plain-text password using bcrypt with a fresh per-user salt."""
    valid_pw = _validate_password_policy(plain_password)
    salt = bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
    hashed = bcrypt.hashpw(valid_pw.encode("utf-8"), salt)
    return hashed.decode("utf-8")


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plain-text password against a stored bcrypt hash."""
    if not plain_password or not password_hash:
        return False
    plain_bytes = plain_password.encode("utf-8")
    if len(plain_bytes) > MAX_BCRYPT_BYTES:
        return False
    try:
        return bcrypt.checkpw(plain_bytes, password_hash.encode("utf-8"))
    except ValueError:
        return False


def register_user(name: str, email: str, password: str) -> Dict[str, Any]:
    """Register a new user in MySQL with a bcrypt-hashed password.

    Never stores or returns plain-text passwords or password hashes.
    Raises DuplicateEmailError if the email is already registered.
    """
    clean_name = _normalize_name(name)
    clean_email = _normalize_email(email)
    pw_hash = hash_password(password)

    try:
        with db_connection(autocommit=False) as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    "SELECT user_id FROM users WHERE email = %s LIMIT 1",
                    (clean_email,),
                )
                if cursor.fetchone() is not None:
                    raise DuplicateEmailError(
                        f"An account with email '{clean_email}' is already registered."
                    )

                cursor.execute(
                    """
                    INSERT INTO users (name, email, password_hash)
                    VALUES (%s, %s, %s)
                    """,
                    (clean_name, clean_email, pw_hash),
                )
                user_id = int(cursor.lastrowid)
                conn.commit()

                cursor.execute(
                    """
                    SELECT user_id, name, email, created_at
                    FROM users
                    WHERE user_id = %s
                    """,
                    (user_id,),
                )
                row = cursor.fetchone()
            except MySQLError as exc:
                conn.rollback()
                if getattr(exc, "errno", None) == 1062:
                    raise DuplicateEmailError(
                        f"An account with email '{clean_email}' is already registered."
                    ) from exc
                raise AuthError(f"User registration failed: {exc.msg}") from exc
            except Exception:
                conn.rollback()
                raise
            finally:
                cursor.close()
    except (AuthError, DatabaseConnectionError):
        raise

    return {
        "user_id": int(row[0]),
        "name": str(row[1]),
        "email": str(row[2]),
        "created_at": str(row[3]),
    }


def login_user(email: str, password: str) -> Dict[str, Any]:
    """Authenticate a user by email and password against MySQL.

    Returns a safe user dictionary (without password_hash) on success,
    or raises InvalidCredentialsError on invalid credentials.
    """
    clean_email = _normalize_email(email)
    if not isinstance(password, str) or not password:
        raise InvalidCredentialsError("Invalid email or password.")

    try:
        with db_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    """
                    SELECT user_id, name, email, password_hash, created_at
                    FROM users
                    WHERE email = %s
                    LIMIT 1
                    """,
                    (clean_email,),
                )
                row = cursor.fetchone()
            finally:
                cursor.close()
    except DatabaseConnectionError:
        raise
    except MySQLError as exc:
        raise AuthError(f"Authentication query failed: {exc.msg}") from exc

    if row is None or not verify_password(password, str(row[3])):
        raise InvalidCredentialsError("Invalid email or password.")

    return {
        "user_id": int(row[0]),
        "name": str(row[1]),
        "email": str(row[2]),
        "created_at": str(row[4]),
    }


def get_user_by_id(user_id: int) -> Optional[Dict[str, Any]]:
    """Fetch public profile metadata for a registered user by user_id."""
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id < 1:
        raise AuthValidationError("user_id must be a positive integer.")

    try:
        with db_connection() as conn:
            cursor = conn.cursor()
            try:
                cursor.execute(
                    """
                    SELECT user_id, name, email, created_at
                    FROM users
                    WHERE user_id = %s
                    LIMIT 1
                    """,
                    (user_id,),
                )
                row = cursor.fetchone()
            finally:
                cursor.close()
    except DatabaseConnectionError:
        raise
    except MySQLError as exc:
        raise AuthError(f"Failed to fetch user profile: {exc.msg}") from exc

    if row is None:
        return None

    return {
        "user_id": int(row[0]),
        "name": str(row[1]),
        "email": str(row[2]),
        "created_at": str(row[3]),
    }


# ---------------------------------------------------------------------------
# Streamlit Session & UI Helpers
# ---------------------------------------------------------------------------

def init_auth_session() -> None:
    """Ensure authentication session keys exist in `st.session_state`."""
    if "authenticated" not in st.session_state:
        st.session_state["authenticated"] = False
    if "current_user" not in st.session_state:
        st.session_state["current_user"] = None


def logout_user() -> None:
    """Clear the active user session."""
    st.session_state["authenticated"] = False
    st.session_state["current_user"] = None


def render_auth_gate() -> bool:
    """Render Login / Register tabs in Streamlit and return True when authenticated."""
    init_auth_session()
    if st.session_state.get("authenticated") and st.session_state.get("current_user"):
        return True

    st.subheader("Account Access")
    st.caption("Sign in or create an account to access your expense analytics workspace.")

    login_tab, register_tab = st.tabs(["Login", "Register"])

    with login_tab:
        with st.form("auth_login_form", clear_on_submit=False):
            login_email = st.text_input("Email Address", placeholder="you@example.com")
            login_password = st.text_input("Password", type="password")
            login_submitted = st.form_submit_button("Sign In", width="stretch")

        if login_submitted:
            try:
                user = login_user(login_email, login_password)
                st.session_state["authenticated"] = True
                st.session_state["current_user"] = user
                st.success(f"Welcome back, {user['name']}!")
                st.rerun()
            except (AuthError, DatabaseConnectionError) as exc:
                st.error(str(exc))

    with register_tab:
        with st.form("auth_register_form", clear_on_submit=False):
            reg_name = st.text_input("Full Name", placeholder="Aarav Sharma")
            reg_email = st.text_input("Email Address", placeholder="aarav@example.com")
            reg_password = st.text_input(
                "Password",
                type="password",
                help=f"Minimum {MIN_PASSWORD_LENGTH} characters.",
            )
            reg_confirm = st.text_input("Confirm Password", type="password")
            reg_submitted = st.form_submit_button("Create Account", width="stretch")

        if reg_submitted:
            if reg_password != reg_confirm:
                st.error("Passwords do not match.")
            else:
                try:
                    user = register_user(reg_name, reg_email, reg_password)
                    st.session_state["authenticated"] = True
                    st.session_state["current_user"] = user
                    st.success(f"Account created for {user['name']}!")
                    st.rerun()
                except (AuthError, DatabaseConnectionError) as exc:
                    st.error(str(exc))

    return False
