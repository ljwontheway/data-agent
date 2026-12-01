"""Data Export Agent: extract data and export to files."""

from __future__ import annotations

import io
import json
from typing import Any

import pandas as pd
from loguru import logger

from app.agent.sql_agent import execute_generated_sql, aexecute_generated_sql
from sqlalchemy.orm import Session
from app.utils.timer import log_time


def export_data(
    db: Session,
    question: str,
    export_format: str = "csv",
    data_source: str = "auto",
    keywords: list[str] | None = None,
) -> dict[str, Any]:
    """Query data and return it as an exportable file buffer."""
    logger.info(f"[EXPORT] export_data start | format={export_format}, data_source={data_source}")
    with log_time("export.execute_sql"):
        result = execute_generated_sql(db, question, data_source, keywords)

    if not result["success"]:
        logger.warning(f"[EXPORT] query failed: {result.get('error', '')}")
        return {"success": False, "error": result.get("error", "查询失败")}

    data = result.get("data", [])
    columns = result.get("columns", [])

    if not data:
        logger.warning("[EXPORT] query result is empty, nothing to export")
        return {"success": False, "error": "查询结果为空，无数据可导出"}

    logger.info(f"[EXPORT] building {export_format} file | rows={len(data)}, columns={len(columns)}")

    with log_time("export.build_file"):
        df = pd.DataFrame(data, columns=columns if columns else None)

        buffer = io.BytesIO()

        if export_format == "xlsx":
            df.to_excel(buffer, index=False, engine="openpyxl")
            content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            ext = "xlsx"
        elif export_format == "json":
            json_bytes = df.to_json(orient="records", force_ascii=False).encode("utf-8")
            buffer.write(json_bytes)
            content_type = "application/json"
            ext = "json"
        else:
            csv_bytes = df.to_csv(index=False).encode("utf-8-sig")
            buffer.write(csv_bytes)
            content_type = "text/csv"
            ext = "csv"

        buffer.seek(0)

    logger.info(f"[EXPORT] export_data done | format={ext}, rows={len(data)}, filename=data_export.{ext}")
    return {
        "success": True,
        "buffer": buffer,
        "content_type": content_type,
        "filename": f"data_export.{ext}",
        "row_count": len(data),
        "sql": result.get("sql", ""),
    }


async def aexport_data(
    db: Session,
    question: str,
    export_format: str = "csv",
    data_source: str = "auto",
    keywords: list[str] | None = None,
) -> dict[str, Any]:
    """Async version of export_data."""
    logger.info(f"[EXPORT] async export_data start | format={export_format}, data_source={data_source}")
    result = await aexecute_generated_sql(db, question, data_source, keywords)

    if not result["success"]:
        logger.warning(f"[EXPORT] async query failed: {result.get('error', '')}")
        return {"success": False, "error": result.get("error", "查询失败")}

    data = result.get("data", [])
    columns = result.get("columns", [])

    if not data:
        logger.warning("[EXPORT] async query result is empty, nothing to export")
        return {"success": False, "error": "查询结果为空，无数据可导出"}

    logger.info(f"[EXPORT] async building {export_format} file | rows={len(data)}, columns={len(columns)}")
    df = pd.DataFrame(data, columns=columns if columns else None)
    buffer = io.BytesIO()

    if export_format == "xlsx":
        df.to_excel(buffer, index=False, engine="openpyxl")
        content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        ext = "xlsx"
    elif export_format == "json":
        json_bytes = df.to_json(orient="records", force_ascii=False).encode("utf-8")
        buffer.write(json_bytes)
        content_type = "application/json"
        ext = "json"
    else:
        csv_bytes = df.to_csv(index=False).encode("utf-8-sig")
        buffer.write(csv_bytes)
        content_type = "text/csv"
        ext = "csv"

    buffer.seek(0)

    logger.info(f"[EXPORT] async export_data done | format={ext}, rows={len(data)}, filename=data_export.{ext}")
    return {
        "success": True,
        "buffer": buffer,
        "content_type": content_type,
        "filename": f"data_export.{ext}",
        "row_count": len(data),
        "sql": result.get("sql", ""),
    }
