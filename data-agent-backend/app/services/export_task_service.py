"""Async export task service backed by Redis + OSS."""

from __future__ import annotations

import asyncio
import io
import json
from datetime import datetime
from uuid import uuid4

import pandas as pd
from loguru import logger

from app.config import settings
from app.db.redis import get_redis_client
from app.services.query_cache import load_query_result
from app.services.storage_client import get_storage_client
from app.tools.clickhouse_tool import run_clickhouse_query

EXPORT_TASK_KEY = "export_task:{task_id}"


def _task_key(task_id: str) -> str:
    return EXPORT_TASK_KEY.format(task_id=task_id)


def _task_ttl_seconds() -> int:
    return max(1, settings.EXPORT_TASK_TTL_HOURS) * 3600


def _save_task(task_id: str, payload: dict) -> None:
    get_redis_client().set(
        _task_key(task_id),
        json.dumps(payload, ensure_ascii=False, default=str),
        ex=_task_ttl_seconds(),
    )


def _load_task(task_id: str) -> dict | None:
    raw = get_redis_client().get(_task_key(task_id))
    if not raw:
        return None
    return json.loads(raw)


def submit_export_task(message_id: int, user_id: str, sql: str, data_source: str = "clickhouse") -> str:
    """Create task and schedule background export worker."""
    task_id = uuid4().hex
    payload = {
        "task_id": task_id,
        "status": "pending",
        "message_id": int(message_id),
        "user_id": user_id,
        "sql": sql,
        "data_source": data_source,
        "row_count": 0,
        "error": "",
        "object_key": "",
        "created_at": datetime.now().isoformat(),
        "updated_at": datetime.now().isoformat(),
    }
    _save_task(task_id, payload)
    asyncio.create_task(_run_export(task_id))
    return task_id


async def _run_export(task_id: str) -> None:
    info = _load_task(task_id)
    if not info:
        return

    def _set_status(status: str, **kwargs) -> None:
        latest = _load_task(task_id) or info
        latest["status"] = status
        latest["updated_at"] = datetime.now().isoformat()
        latest.update(kwargs)
        _save_task(task_id, latest)

    try:
        _set_status("running")
        cached = load_query_result(int(info["message_id"]))
        rows = []
        columns = []

        if cached and isinstance(cached.get("data"), list) and cached.get("data"):
            rows = cached["data"]
            columns = cached.get("columns", [])
            logger.info(f"[EXPORT_TASK] task={task_id} use cached rows={len(rows)}")
        else:
            sql = info.get("sql", "")
            result = await asyncio.to_thread(run_clickhouse_query, sql)
            if not result.get("success"):
                raise RuntimeError(result.get("error", "导出任务执行 SQL 失败"))
            rows = result.get("data", [])
            columns = result.get("columns", [])

        if not rows:
            raise RuntimeError("查询结果为空，无数据可导出")

        df = pd.DataFrame(rows, columns=columns if columns else None)
        xlsx_buffer = io.BytesIO()
        df.to_excel(xlsx_buffer, index=False, engine="openpyxl")
        xlsx_bytes = xlsx_buffer.getvalue()

        date_prefix = datetime.now().strftime("%Y%m%d")
        object_key = f"{date_prefix}/{info['user_id']}/{task_id}.xlsx"
        storage = get_storage_client()
        object_key = storage.upload(
            object_key,
            xlsx_bytes,
            content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        _set_status("success", row_count=len(rows), object_key=object_key, error="")
    except Exception as e:
        # Avoid f-string logging here; exception text may contain braces and break Loguru's format interpolation.
        logger.exception("[EXPORT_TASK] task={} failed: {}", task_id, str(e))
        _set_status("failed", error=str(e))


def get_task_status(task_id: str) -> dict | None:
    return _load_task(task_id)


def get_download_url(task_id: str) -> str | None:
    info = _load_task(task_id)
    if not info or info.get("status") != "success" or not info.get("object_key"):
        return None
    storage = get_storage_client()
    return storage.presign_get(info["object_key"], settings.OSS_PRESIGN_EXPIRES_SECONDS)
