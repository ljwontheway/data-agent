"""Unified SQL execution by data source type."""

from __future__ import annotations

from typing import Any

from app.config import settings
from app.tools.clickhouse_tool import run_clickhouse_query
from app.tools.dli_tool import run_dli_query


def execute_by_data_source(
    sql: str,
    data_source_type: str | None = None,
    *,
    for_export: bool = False,
) -> dict[str, Any]:
    """Execute SQL against ClickHouse or DLI based on data_source_type."""
    ds = (data_source_type or settings.DEFAULT_DATA_SOURCE or "clickhouse").lower()
    if ds == "dli":
        return run_dli_query(sql, for_export=for_export)
    return run_clickhouse_query(sql)
