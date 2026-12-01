"""ClickHouse query connector using the HTTP interface."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

import httpx

from app.datasources.base import ColumnInfo, ConnectionConfig, TableInfo


class ClickHouseConnector:
    source_type = "clickhouse"
    display_name = "ClickHouse"

    def test_connection(self, config: ConnectionConfig) -> None:
        self._request(config, "SELECT 1")

    def introspect(self, config: ConnectionConfig) -> list[TableInfo]:
        database = config.database or _database_from_url(config.connection_url) or "default"
        sql = (
            "SELECT database, table, name, type, comment "
            "FROM system.columns "
            f"WHERE database = '{_escape(database)}' "
            "ORDER BY table, position "
            "FORMAT JSON"
        )
        payload = self._request(config, sql)
        grouped: dict[tuple[str, str], TableInfo] = {}
        for row in payload.get("data", []):
            key = (row.get("database", database), row.get("table", ""))
            table = grouped.get(key)
            if table is None:
                table = TableInfo(schema_name=key[0], table_name=key[1])
                grouped[key] = table
            table.columns.append(
                ColumnInfo(name=row.get("name", ""), data_type=row.get("type", ""), comment=row.get("comment") or "")
            )
        return list(grouped.values())

    def execute_readonly(self, config: ConnectionConfig, sql: str, max_rows: int) -> dict[str, Any]:
        statement = sql.strip().rstrip(";")
        if "limit" not in statement.lower():
            statement = f"{statement} LIMIT {int(max_rows)}"
        if "format " not in statement.lower():
            statement = f"{statement} FORMAT JSON"
        payload = self._request(config, statement)
        data = payload.get("data", [])
        columns = [col.get("name", "") for col in payload.get("meta", [])]
        if not columns and data:
            columns = list(data[0].keys())
        return {"success": True, "columns": columns, "data": data, "row_count": len(data), "sql": statement}

    def _request(self, config: ConnectionConfig, sql: str) -> dict[str, Any]:
        host, port, database = _endpoint(config)
        auth = None
        if config.username:
            auth = (config.username, config.password or "")
        response = httpx.post(
            f"http://{host}:{port}/",
            params={"database": database},
            content=sql.encode("utf-8"),
            auth=auth,
            timeout=60.0,
        )
        if response.status_code >= 400:
            raise RuntimeError(response.text[:500])
        if not response.text.strip():
            return {"data": [], "meta": []}
        return response.json()


def _endpoint(config: ConnectionConfig) -> tuple[str, int, str]:
    raw = (config.connection_url or "").strip()
    if raw:
        parsed = urlparse(raw.replace("jdbc:", "", 1) if raw.startswith("jdbc:") else raw)
        return parsed.hostname or "localhost", parsed.port or 8123, parsed.path.lstrip("/") or config.database or "default"
    return config.host or "localhost", config.port or 8123, config.database or "default"


def _database_from_url(url: str) -> str:
    if not url:
        return ""
    parsed = urlparse(url.replace("jdbc:", "", 1) if url.startswith("jdbc:") else url)
    return parsed.path.lstrip("/")


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("'", "\\'")
