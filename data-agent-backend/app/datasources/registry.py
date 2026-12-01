"""Connector registry and helpers used by query execution."""

from __future__ import annotations

import json
from typing import Any

from app.datasources.base import ConnectionConfig
from app.datasources.clickhouse_connector import ClickHouseConnector
from app.datasources.mysql_connector import MySQLConnector

_CONNECTORS = {
    "mysql": MySQLConnector(),
    "clickhouse": ClickHouseConnector(),
}


def list_connector_types() -> list[dict[str, str]]:
    return [
        {"type": item.source_type, "display_name": item.display_name}
        for item in _CONNECTORS.values()
    ]


def get_connector(source_type: str):
    key = (source_type or "").lower()
    connector = _CONNECTORS.get(key)
    if connector is None:
        raise ValueError(f"不支持的数据源类型: {source_type}")
    return connector


def config_from_model(source) -> ConnectionConfig:
    extra: dict[str, Any] = {}
    raw = getattr(source, "extra_config", "") or "{}"
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            extra = parsed
    except json.JSONDecodeError:
        extra = {}
    return ConnectionConfig(
        source_type=source.source_type,
        name=source.name,
        connection_url=getattr(source, "connection_url", "") or "",
        host=source.host or "",
        port=source.port or 0,
        database=source.database or "",
        username=source.username or "",
        password=source.password or "",
        extra=extra,
    )


def test_connection(source) -> None:
    get_connector(source.source_type).test_connection(config_from_model(source))


def introspect(source):
    return get_connector(source.source_type).introspect(config_from_model(source))


def execute_readonly(source, sql: str, max_rows: int = 200) -> dict[str, Any]:
    try:
        return get_connector(source.source_type).execute_readonly(config_from_model(source), sql, max_rows)
    except Exception as exc:
        return {"success": False, "error": str(exc), "sql": sql, "columns": [], "data": [], "row_count": 0}
