"""ClickHouse query execution tool for the Agent."""

from __future__ import annotations

from typing import Any

import httpx
from loguru import logger

from app.config import settings
from app.db.clickhouse import (
    build_clickhouse_settings,
    execute_clickhouse_query,
    get_clickhouse_client,
    use_http_protocol,
)
from app.tools.query_guard import QueryGuardError, query_guard
from app.tools.sql_validator import validate_sql, ValidationResult


def _dry_run_explain(sql: str) -> str | None:
    """Run EXPLAIN PLAN to catch semantic errors (type mismatches, missing columns, etc.)
    before the real execution.  Returns None on success, or an error string."""
    explain_sql = f"EXPLAIN PLAN {sql}"
    explain_settings = build_clickhouse_settings(
        {"max_execution_time": min(settings.SQL_TIMEOUT_SECONDS, 10)}
    )
    try:
        if use_http_protocol():
            url = f"http://{settings.CLICKHOUSE_HOST}:{settings.CLICKHOUSE_PORT}/"
            with httpx.Client(timeout=10) as client:
                resp = client.post(
                    url,
                    params={
                        "database": settings.CLICKHOUSE_DATABASE,
                        **{key: str(value) for key, value in explain_settings.items()},
                    },
                    content=explain_sql.encode("utf-8"),
                    auth=(settings.CLICKHOUSE_USER, settings.CLICKHOUSE_PASSWORD),
                )
            if resp.status_code != 200:
                detail = (resp.text or "").strip()[:500]
                # HTTP 501 (Not Implemented) for experimental features should not block execution
                if resp.status_code == 501:
                    logger.warning(f"EXPLAIN dry-run skipped (experimental feature): {detail}")
                    return None
                logger.warning(f"EXPLAIN dry-run failed (HTTP {resp.status_code}): {detail}")
                return detail
            return None
        else:
            client = get_clickhouse_client()
            client.execute(explain_sql, settings=explain_settings)
            return None
    except Exception as e:
        logger.warning(f"EXPLAIN dry-run caught error: {e}")
        return str(e)


def run_clickhouse_query(sql: str, max_rows: int | None = None) -> dict[str, Any]:
    """Validate and execute a ClickHouse query. Returns structured result."""
    validation: ValidationResult = validate_sql(sql, max_rows=max_rows, dialect="clickhouse")

    if not validation.is_safe:
        return {
            "success": False,
            "error": validation.error,
            "sql": sql,
            "warnings": validation.warnings,
        }

    # 输出完整 SQL 便于调试
    # logger.info(f"ClickHouse 执行查询 SQL:\n{validation.sql}")
    dry_run_error = _dry_run_explain(validation.sql)
    if dry_run_error:
        logger.warning(f"EXPLAIN dry-run rejected SQL, skipping real execution: {dry_run_error}")
        return {
            "success": False,
            "error": dry_run_error,
            "sql": validation.sql,
            "warnings": validation.warnings,
        }

    try:
        with query_guard.acquire(validation.sql) as ticket:
            try:
                rows, columns = execute_clickhouse_query(
                    validation.sql,
                    query_settings=ticket.query_settings,
                    query_id=ticket.query_id,
                )
            except Exception:
                query_guard.cancel_query(ticket.query_id)
                raise
        data = [dict(zip(columns, row)) for row in rows]
        return {
            "success": True,
            "sql": validation.sql,
            "columns": columns,
            "data": data,
            "row_count": len(data),
            "warnings": validation.warnings,
            "query_id": ticket.query_id,
        }
    except QueryGuardError as e:
        logger.warning(f"ClickHouse query rejected by guard: {e}")
        return {
            "success": False,
            "error": str(e),
            "sql": validation.sql,
            "warnings": validation.warnings,
        }
    except Exception as e:
        logger.error(f"ClickHouse query failed: {e}")
        return {
            "success": False,
            "error": str(e),
            "sql": validation.sql,
            "warnings": validation.warnings,
        }
