"""MySQL database connection management for the Expense Analytics platform.

Reads connection configuration from environment variables with sensible local
defaults and provides reusable connection helpers without mutating schema or data.
"""

from __future__ import annotations

from contextlib import contextmanager
import os
from typing import Any, Dict, Iterator, Optional

import mysql.connector
from mysql.connector import Error as MySQLError
from mysql.connector.abstracts import MySQLConnectionAbstract
from mysql.connector.pooling import PooledMySQLConnection

DEFAULT_DB_HOST = "127.0.0.1"
DEFAULT_DB_PORT = 3306
DEFAULT_DB_USER = "root"
DEFAULT_DB_NAME = "expense_analytics"
DEFAULT_CONNECT_TIMEOUT = 10

ConnectionType = MySQLConnectionAbstract | PooledMySQLConnection


class DatabaseConnectionError(RuntimeError):
    """Raised when MySQL configuration is invalid or connection fails."""


def get_db_config(database_override: Optional[str] = None) -> Dict[str, Any]:
    """Build MySQL connection configuration from environment variables.

    Environment variables:
        DB_HOST: MySQL server hostname or IP (default: 127.0.0.1)
        DB_PORT: MySQL server port (default: 3306)
        DB_USER: MySQL username (default: root)
        DB_PASSWORD: MySQL password (default: empty string if unset)
        DB_NAME: Target database name (default: expense_analytics)
    """
    host = os.getenv("DB_HOST", DEFAULT_DB_HOST).strip() or DEFAULT_DB_HOST
    raw_port = os.getenv("DB_PORT", str(DEFAULT_DB_PORT)).strip()
    user = os.getenv("DB_USER", DEFAULT_DB_USER).strip() or DEFAULT_DB_USER
    password = os.getenv("DB_PASSWORD", "")
    db_name = (
        database_override.strip()
        if database_override is not None
        else os.getenv("DB_NAME", DEFAULT_DB_NAME).strip() or DEFAULT_DB_NAME
    )

    try:
        port = int(raw_port)
    except ValueError as exc:
        raise DatabaseConnectionError(
            f"Invalid DB_PORT value '{raw_port}': expected an integer between 1 and 65535."
        ) from exc

    if not (1 <= port <= 65535):
        raise DatabaseConnectionError(
            f"Invalid DB_PORT value {port}: port must be between 1 and 65535."
        )

    return {
        "host": host,
        "port": port,
        "user": user,
        "password": password,
        "database": db_name,
        "charset": "utf8mb4",
        "collation": "utf8mb4_unicode_ci",
        "connection_timeout": DEFAULT_CONNECT_TIMEOUT,
    }


def _format_mysql_error(exc: MySQLError, config: Dict[str, Any]) -> str:
    """Return a clear, secret-free diagnostic message for a MySQL error."""
    errno = getattr(exc, "errno", None)
    host = config.get("host")
    port = config.get("port")
    user = config.get("user")
    database = config.get("database")

    if errno == 1045:
        return (
            f"Authentication failed for MySQL user '{user}' at {host}:{port}. "
            "Verify DB_USER and DB_PASSWORD environment variables."
        )
    if errno == 1049:
        return (
            f"Database '{database}' does not exist on MySQL server {host}:{port}. "
            "Verify DB_NAME or initialize the database first."
        )
    if errno in (2002, 2003, 2005):
        return (
            f"Unable to reach MySQL server at {host}:{port}. "
            "Ensure the MySQL service is running and DB_HOST/DB_PORT are correct."
        )

    return f"MySQL connection error (errno={errno}) for {user}@{host}:{port}/{database}: {exc.msg}"


def get_db_connection(
    database: Optional[str] = None,
    autocommit: bool = False,
) -> ConnectionType:
    """Create and return an active MySQL connection.

    Raises:
        DatabaseConnectionError: If configuration is invalid or connection fails.
    """
    config = get_db_config(database_override=database)
    config["autocommit"] = autocommit

    try:
        connection = mysql.connector.connect(**config)
        if not connection.is_connected():
            raise DatabaseConnectionError(
                f"Failed to establish an active connection to MySQL at {config['host']}:{config['port']}."
            )
        return connection
    except MySQLError as exc:
        raise DatabaseConnectionError(_format_mysql_error(exc, config)) from exc


@contextmanager
def db_connection(
    database: Optional[str] = None,
    autocommit: bool = False,
) -> Iterator[ConnectionType]:
    """Context manager that yields a MySQL connection and closes it safely."""
    conn = get_db_connection(database=database, autocommit=autocommit)
    try:
        yield conn
    finally:
        if conn.is_connected():
            conn.close()


def check_db_connection() -> Dict[str, Any]:
    """Run a non-mutating connectivity check against the configured MySQL database."""
    with db_connection() as conn:
        cursor = conn.cursor()
        try:
            cursor.execute("SELECT DATABASE(), VERSION(), 1")
            row = cursor.fetchone()
        finally:
            cursor.close()

    return {
        "connected": True,
        "database": row[0] if row else None,
        "mysql_version": row[1] if row else None,
    }
