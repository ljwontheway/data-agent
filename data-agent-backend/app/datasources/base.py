"""Connector protocol and connection records."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class ConnectionConfig:
    source_type: str
    name: str = ""
    connection_url: str = ""
    host: str = ""
    port: int = 0
    database: str = ""
    username: str = ""
    password: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class ColumnInfo:
    name: str
    data_type: str
    comment: str = ""


@dataclass
class TableInfo:
    schema_name: str
    table_name: str
    comment: str = ""
    columns: list[ColumnInfo] = field(default_factory=list)


class DataSourceConnector(Protocol):
    source_type: str
    display_name: str

    def test_connection(self, config: ConnectionConfig) -> None: ...

    def introspect(self, config: ConnectionConfig) -> list[TableInfo]: ...

    def execute_readonly(self, config: ConnectionConfig, sql: str, max_rows: int) -> dict[str, Any]: ...
