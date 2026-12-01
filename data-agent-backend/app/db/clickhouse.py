from __future__ import annotations

from contextlib import contextmanager
import re
from typing import Any

import httpx
from clickhouse_driver import Client
from loguru import logger

from app.config import settings

_client: Client | None = None


def use_http_protocol() -> bool:
    """Use ClickHouse HTTP interface when configured with HTTP port."""
    return int(settings.CLICKHOUSE_PORT) == 8123


def _ensure_http_json_sql(sql: str) -> str:
    """Append FORMAT JSON for HTTP API if not already specified."""
    if re.search(r"\bFORMAT\b", sql, flags=re.IGNORECASE):
        return sql
    return f"{sql} FORMAT JSON"


def build_clickhouse_settings(
    extra_settings: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build per-query settings pushed down to ClickHouse."""
    query_settings = {
        "max_execution_time": settings.SQL_TIMEOUT_SECONDS,
        "max_memory_usage": settings.SQL_MAX_MEMORY_BYTES,
        "max_bytes_before_external_sort": settings.SQL_EXTERNAL_SORT_BYTES,
        "max_bytes_before_external_group_by": settings.SQL_EXTERNAL_GROUP_BY_BYTES,
        "max_result_rows": settings.SQL_MAX_ROWS,
        "max_result_bytes": settings.SQL_MAX_RESULT_BYTES,
        "result_overflow_mode": "break",
        "max_rows_to_read": settings.SQL_MAX_ROWS_TO_READ,
        "max_bytes_to_read": settings.SQL_MAX_BYTES_TO_READ,
        "read_overflow_mode": "throw",
        "join_algorithm": "auto",
        "max_rows_in_join": settings.SQL_MAX_ROWS_IN_JOIN,
        "allow_experimental_window_functions": 1,
    }
    if extra_settings:
        query_settings.update(extra_settings)
    return query_settings


def _build_http_query_params(
    query_settings: dict[str, Any] | None = None,
    query_id: str | None = None,
) -> dict[str, str]:
    params = {
        "database": settings.CLICKHOUSE_DATABASE,
    }
    if query_id:
        params["query_id"] = query_id
    for key, value in build_clickhouse_settings(query_settings).items():
        params[key] = str(value)
    return params


def _execute_clickhouse_http_statement(
    sql: str,
    params: dict[str, Any] | None = None,
    query_settings: dict[str, Any] | None = None,
    query_id: str | None = None,
    format_json: bool = True,
) -> httpx.Response:
    """Execute a ClickHouse statement over HTTP and return the raw response."""
    if params:
        logger.warning("ClickHouse HTTP mode ignores params; pass values inline in SQL.")

    statement_sql = _ensure_http_json_sql(sql) if format_json else sql
    url = f"http://{settings.CLICKHOUSE_HOST}:{settings.CLICKHOUSE_PORT}/"
    timeout = max(float(settings.SQL_TIMEOUT_SECONDS), 1.0)

    with httpx.Client(timeout=timeout) as client:
        resp = client.post(
            url,
            params=_build_http_query_params(query_settings=query_settings, query_id=query_id),
            content=statement_sql.encode("utf-8"),
            auth=(settings.CLICKHOUSE_USER, settings.CLICKHOUSE_PASSWORD),
        )

    if resp.status_code != 200:
        detail = (resp.text or "").strip()[:500]
        raise RuntimeError(f"ClickHouse HTTP error {resp.status_code}: {detail}")
    return resp


def _execute_clickhouse_http_query(
    sql: str,
    params: dict[str, Any] | None = None,
    query_settings: dict[str, Any] | None = None,
    query_id: str | None = None,
) -> tuple[list[tuple], list[str]]:
    """Execute query via ClickHouse HTTP endpoint and normalize result shape."""
    resp = _execute_clickhouse_http_statement(
        sql,
        params=params,
        query_settings=query_settings,
        query_id=query_id,
        format_json=True,
    )
    payload = resp.json()
    meta = payload.get("meta", [])
    data = payload.get("data", [])
    columns = [c.get("name", "") for c in meta]
    rows = [tuple(item.get(col) for col in columns) for item in data]
    return rows, columns


def get_clickhouse_client() -> Client:
    global _client
    if _client is None:
        _client = Client(
            host=settings.CLICKHOUSE_HOST,
            port=settings.CLICKHOUSE_PORT,
            user=settings.CLICKHOUSE_USER,
            password=settings.CLICKHOUSE_PASSWORD,
            database=settings.CLICKHOUSE_DATABASE,
            settings=build_clickhouse_settings(),
        )
    return _client


def execute_clickhouse_query(
    sql: str,
    params: dict[str, Any] | None = None,
    query_settings: dict[str, Any] | None = None,
    query_id: str | None = None,
) -> tuple[list[tuple], list[str]]:
    """Execute a ClickHouse query, returning (rows, column_names)."""
    logger.info("Executing ClickHouse SQL query_id={}: {}", query_id or "-", sql)
    if use_http_protocol():
        return _execute_clickhouse_http_query(
            sql,
            params=params,
            query_settings=query_settings,
            query_id=query_id,
        )

    client = get_clickhouse_client()
    rows, col_types = client.execute(
        sql,
        params or {},
        with_column_types=True,
        query_id=query_id,
        settings=build_clickhouse_settings(query_settings),
    )
    columns = [c[0] for c in col_types]
    return rows, columns


def execute_clickhouse_command(
    sql: str,
    params: dict[str, Any] | None = None,
    query_settings: dict[str, Any] | None = None,
    query_id: str | None = None,
) -> None:
    """Execute a non-SELECT ClickHouse command such as KILL QUERY."""
    logger.warning("Executing ClickHouse command query_id={}: {}", query_id or "-", sql)
    if use_http_protocol():
        _execute_clickhouse_http_statement(
            sql,
            params=params,
            query_settings=query_settings,
            query_id=query_id,
            format_json=False,
        )
        return

    client = get_clickhouse_client()
    client.execute(
        sql,
        params or {},
        query_id=query_id,
        settings=build_clickhouse_settings(query_settings),
    )


def kill_clickhouse_query(query_id: str) -> None:
    """Cancel a running ClickHouse query by query_id."""
    if not query_id:
        return
    kill_sql = f"KILL QUERY WHERE query_id = '{query_id}' SYNC"
    execute_clickhouse_command(kill_sql)


@contextmanager
def clickhouse_session():
    if use_http_protocol():
        raise RuntimeError("clickhouse_session() is unavailable in HTTP mode (port 8123).")
    client = get_clickhouse_client()
    try:
        yield client
    except Exception as e:
        logger.error(f"ClickHouse error: {e}")
        raise
