from __future__ import annotations

from contextlib import contextmanager
from datetime import date
from unittest.mock import patch

from modules.dashboard_data import get_user_dashboard_data


class _ConsumingCursor:
    """Minimal unbuffered-cursor fake that rejects execute with unread rows."""

    def __init__(self) -> None:
        self.query = ""
        self.pending = False
        self.executed_queries: list[str] = []

    def execute(self, query: str, params: tuple = ()) -> None:
        if self.pending:
            raise RuntimeError("Unread result found")
        self.query = query
        self.executed_queries.append(query)
        self.pending = True

    def fetchone(self) -> tuple[object, ...]:
        assert self.pending
        self.pending = False
        if len(self.executed_queries) == 1:
            return (12000.0, 25)
        if len(self.executed_queries) == 2:
            return (6200.0, 5)
        return (4800.0,)

    def fetchall(self) -> list[tuple[object, ...]]:
        assert self.pending
        self.pending = False
        if "week_index" in self.query:
            return [("2026-11", 0, 800.0), ("2026-12", 0, 1100.0)]
        if "payment_methods" in self.query:
            return [("Card", 6200.0, 5, True)]
        if "GROUP BY category" in self.query:
            return [("Food", 6200.0, 5)]
        return [("2026-12", 6200.0, 5)]

    def close(self) -> None:
        if self.pending:
            raise RuntimeError("Cursor closed with unread results")


class _Connection:
    def __init__(self) -> None:
        self.cursor_instance = _ConsumingCursor()

    def cursor(self) -> _ConsumingCursor:
        return self.cursor_instance

    def close(self) -> None:
        self.cursor_instance.close()


@contextmanager
def _connection_context(connection: _Connection):
    yield connection


def test_dashboard_data_consumes_all_results_for_non_overview_pages() -> None:
    connection = _Connection()
    with patch(
        "modules.dashboard_data.db_connection",
        side_effect=lambda *args, **kwargs: _connection_context(connection),
    ):
        result = get_user_dashboard_data(9)

    assert len(connection.cursor_instance.executed_queries) == 6
    assert not any("week_index" in query for query in connection.cursor_instance.executed_queries)
    assert result["month_expenses"] == 6200.0
    assert result["weekly_comparison"][0]["this_month"] == 0.0


def test_dashboard_data_consumes_weekly_result_for_overview() -> None:
    connection = _Connection()
    with patch(
        "modules.dashboard_data.db_connection",
        side_effect=lambda *args, **kwargs: _connection_context(connection),
    ):
        result = get_user_dashboard_data(9, date(2026, 12, 1))

    assert len(connection.cursor_instance.executed_queries) == 7
    assert result["weekly_comparison"][0]["this_month"] == 1100.0
    assert result["weekly_comparison"][0]["last_month"] == 800.0
