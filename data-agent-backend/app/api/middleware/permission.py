"""Permission checking middleware for SQL query rewriting."""

from __future__ import annotations

from fastapi import Request
from loguru import logger

from app.auth.permission import PermissionContext, get_permission_context
from app.tools.sql_validator import inject_row_filter, mask_sensitive_columns


def apply_permission_to_sql(
    sql: str,
    user_info: dict,
    table_names: list[str] | None = None,
) -> str:
    """Rewrite SQL to enforce row/column-level permissions."""
    perm = get_permission_context(user_info)

    if table_names:
        for table in table_names:
            if not perm.can_access_table(table):
                raise PermissionError(f"无权访问表: {table}")

            row_filter = perm.get_row_filter(table)
            if row_filter:
                sql = inject_row_filter(sql, row_filter)

    sensitive = perm.get_sensitive_columns()
    if sensitive:
        sql = mask_sensitive_columns(sql, sensitive)

    return sql
