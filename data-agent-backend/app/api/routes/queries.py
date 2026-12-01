"""Administrative query management routes."""

from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.middleware.auth import get_current_user
from app.tools.query_guard import query_guard

router = APIRouter(prefix="/queries", tags=["Queries"])


class ActiveQueryResponse(BaseModel):
    query_id: str
    sql_preview: str
    started_at: float
    running_seconds: float
    memory_budget_bytes: int


class CancelQueryResponse(BaseModel):
    success: bool
    query_id: str
    message: str


def _ensure_admin(user: dict) -> None:
    roles = user.get("roles", [])
    if "admin" not in roles:
        raise HTTPException(status_code=403, detail="仅管理员可访问查询管理接口")


@router.get("/active", response_model=list[ActiveQueryResponse])
async def list_active_queries(user: dict = Depends(get_current_user)):
    """List active ClickHouse queries tracked by the runtime guard."""
    _ensure_admin(user)
    now = time.time()
    active_queries = query_guard.list_active_queries()
    return [
        ActiveQueryResponse(
            query_id=query.query_id,
            sql_preview=query.sql_preview,
            started_at=query.started_at,
            running_seconds=round(max(now - query.started_at, 0.0), 3),
            memory_budget_bytes=query.memory_budget_bytes,
        )
        for query in active_queries
    ]


@router.post("/{query_id}/cancel", response_model=CancelQueryResponse)
async def cancel_active_query(query_id: str, user: dict = Depends(get_current_user)):
    """Cancel a running ClickHouse query by query_id."""
    _ensure_admin(user)
    active_query_ids = {query.query_id for query in query_guard.list_active_queries()}
    if query_id not in active_query_ids:
        raise HTTPException(status_code=404, detail="未找到该活跃查询")

    query_guard.cancel_query(query_id)
    return CancelQueryResponse(
        success=True,
        query_id=query_id,
        message="已提交取消请求",
    )
