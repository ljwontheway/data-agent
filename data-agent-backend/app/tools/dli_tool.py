"""Huawei Cloud DLI query execution tool for the Agent."""

from __future__ import annotations

from typing import Any

from loguru import logger

from app.db.dli import get_dli_client
from app.tools.sql_validator import validate_sql, ValidationResult


def run_dli_query(
    sql: str,
    max_rows: int | None = None,
    *,
    for_export: bool = False,
) -> dict[str, Any]:
    """Validate and execute a DLI SparkSQL query. Returns structured result."""
    validation: ValidationResult = validate_sql(sql, max_rows=max_rows, dialect="spark")

    if not validation.is_safe:
        return {
            "success": False,
            "error": validation.error,
            "sql": sql,
            "warnings": validation.warnings,
        }

    try:
        client = get_dli_client()
        query_result = client.execute_sql(validation.sql, for_export=for_export)
        data = [dict(zip(query_result.columns, row)) for row in query_result.rows]
        return {
            "success": True,
            "sql": validation.sql,
            "columns": query_result.columns,
            "data": data,
            "row_count": len(data),
            "total_row_count": query_result.result_count,
            "truncated": query_result.truncated,
            "warnings": validation.warnings,
        }
    except Exception as e:
        logger.error(f"DLI query failed: {e}")
        return {
            "success": False,
            "error": str(e),
            "sql": validation.sql,
            "warnings": validation.warnings,
        }
