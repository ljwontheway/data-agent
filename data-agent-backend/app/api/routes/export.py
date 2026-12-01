"""Data export API routes."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse, StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.mysql import get_db
from app.api.middleware.auth import get_current_user
from app.agent.export_agent import export_data
from app.metadata.models import ChatMessage, ChatSession
from app.utils.http import content_disposition_attachment
from app.services.export_task_service import (
    get_download_url,
    get_task_status,
    submit_export_task as submit_export_background_task,
)

router = APIRouter(prefix="/export", tags=["Export"])


class ExportRequest(BaseModel):
    question: str
    export_format: str = "csv"  # csv / xlsx / json
    data_source: str = "auto"


class ExportTaskRequest(BaseModel):
    message_id: int
    format: str = "xlsx"


def _get_message_for_user(db: Session, message_id: int, user_id: str) -> ChatMessage | None:
    return (
        db.query(ChatMessage)
        .join(ChatSession, ChatSession.id == ChatMessage.session_id)
        .filter(ChatMessage.id == message_id, ChatSession.user_id == user_id)
        .first()
    )


@router.post("/messages")
async def submit_export_task(
    req: ExportTaskRequest,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    if req.format != "xlsx":
        raise HTTPException(status_code=400, detail="当前仅支持 xlsx 导出")

    user_id = user.get("user_id", "")
    msg = _get_message_for_user(db, req.message_id, user_id)
    if not msg:
        raise HTTPException(status_code=404, detail="消息不存在或无权限导出")

    extra = json.loads(msg.extra_data) if msg.extra_data else {}
    sql = extra.get("sql")
    if not sql:
        raise HTTPException(status_code=400, detail="该消息没有可导出的 SQL")

    task_id = submit_export_background_task(
        message_id=req.message_id,
        user_id=user_id,
        sql=sql,
        data_source=extra.get("data_source", "clickhouse"),
    )
    return {"task_id": task_id, "status": "pending"}


@router.get("/tasks/{task_id}")
async def get_export_task(task_id: str, user: dict = Depends(get_current_user)):
    info = get_task_status(task_id)
    if not info:
        raise HTTPException(status_code=404, detail="导出任务不存在")
    if info.get("user_id") != user.get("user_id", ""):
        raise HTTPException(status_code=403, detail="无权访问该导出任务")
    return {
        "task_id": info.get("task_id"),
        "status": info.get("status"),
        "row_count": info.get("row_count", 0),
        "error": info.get("error", ""),
    }


@router.get("/tasks/{task_id}/download")
async def download_export_file(task_id: str, user: dict = Depends(get_current_user)):
    info = get_task_status(task_id)
    if not info:
        raise HTTPException(status_code=404, detail="导出任务不存在")
    if info.get("user_id") != user.get("user_id", ""):
        raise HTTPException(status_code=403, detail="无权下载该导出任务")
    if info.get("status") != "success":
        raise HTTPException(status_code=400, detail="导出任务尚未完成")

    url = get_download_url(task_id)
    if not url:
        raise HTTPException(status_code=404, detail="导出文件不存在或已过期")
    return RedirectResponse(url=url, status_code=302)


@router.post("/query")
async def export_query_data(
    req: ExportRequest,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Deprecated: export by question (kept for backward compatibility)."""
    result = export_data(
        db=db,
        question=req.question,
        export_format=req.export_format,
        data_source=req.data_source,
    )

    if not result.get("success"):
        raise HTTPException(status_code=400, detail=result.get("error", "导出失败"))

    return StreamingResponse(
        result["buffer"],
        media_type=result["content_type"],
        headers={"Content-Disposition": content_disposition_attachment(result["filename"])},
    )
