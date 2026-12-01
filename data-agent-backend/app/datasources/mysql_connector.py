"""MySQL query connector. This is a business database, not the metadata store."""

from __future__ import annotations

from typing import Any
from urllib.parse import urlparse

from sqlalchemy import create_engine, text

from app.datasources.base import ColumnInfo, ConnectionConfig, TableInfo


class MySQLConnector:
    source_type = "mysql"
    display_name = "MySQL"

    def _engine(self, config: ConnectionConfig):
        url = _sqlalchemy_url(config)
        return create_engine(url, pool_pre_ping=True, pool_size=1, max_overflow=0)

    def test_connection(self, config: ConnectionConfig) -> None:
        engine = self._engine(config)
        try:
            with engine.connect() as conn:
                conn.execute(text("SELECT 1"))
        finally:
            engine.dispose()

    def introspect(self, config: ConnectionConfig) -> list[TableInfo]:
        engine = self._engine(config)
        database = config.database or _database_from_url(config.connection_url)
        sql = text(
            """
            SELECT table_schema, table_name, IFNULL(table_comment, '') AS table_comment,
                   column_name, column_type, IFNULL(column_comment, '') AS column_comment,
                   ordinal_position
            FROM information_schema.columns
            WHERE table_schema = :schema
            ORDER BY table_name, ordinal_position
            """
        )
        try:
            with engine.connect() as conn:
                rows = conn.execute(sql, {"schema": database}).mappings().all()
        finally:
            engine.dispose()
        return _group_tables(rows)

    def execute_readonly(self, config: ConnectionConfig, sql: str, max_rows: int) -> dict[str, Any]:
        statement = sql.strip().rstrip(";")
        if "limit" not in statement.lower():
            statement = f"{statement} LIMIT {int(max_rows)}"
        engine = self._engine(config)
        try:
            with engine.connect() as conn:
                result = conn.execute(text(statement))
                columns = list(result.keys())
                data = [dict(row) for row in result.mappings().all()]
        finally:
            engine.dispose()
        return {"success": True, "columns": columns, "data": data, "row_count": len(data), "sql": statement}


def _sqlalchemy_url(config: ConnectionConfig) -> str:
    raw = (config.connection_url or "").strip()
    if raw.startswith("mysql"):
        if raw.startswith("jdbc:"):
            raw = raw[len("jdbc:") :]
        return raw
    host = config.host or "localhost"
    port = config.port or 3306
    database = config.database or ""
    user = config.username or ""
    password = config.password or ""
    return f"mysql+pymysql://{user}:{password}@{host}:{port}/{database}"


def _database_from_url(url: str) -> str:
    parsed = urlparse(url.replace("jdbc:", "", 1) if url.startswith("jdbc:") else url)
    return parsed.path.lstrip("/")


def _group_tables(rows: list) -> list[TableInfo]:
    grouped: dict[tuple[str, str], TableInfo] = {}
    for row in rows:
        key = (row["table_schema"], row["table_name"])
        table = grouped.get(key)
        if table is None:
            table = TableInfo(
                schema_name=row["table_schema"],
                table_name=row["table_name"],
                comment=row["table_comment"] or "",
            )
            grouped[key] = table
        table.columns.append(
            ColumnInfo(
                name=row["column_name"],
                data_type=row["column_type"],
                comment=row["column_comment"] or "",
            )
        )
    return list(grouped.values())
