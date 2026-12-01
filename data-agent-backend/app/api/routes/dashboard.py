"""Dashboard panel API routes."""

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.mysql import get_db
from app.api.middleware.auth import get_current_user
from app.agent.chart_agent import build_chart_from_rows
from app.config import settings
from app.datasources.registry import execute_readonly
from app.metadata import service as meta_svc
from app.metadata.models import DataSource
from app.tools.clickhouse_tool import run_clickhouse_query
from app.tools.dli_tool import run_dli_query

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


class PanelCreate(BaseModel):
    title: str
    chart_config: str = "{}"
    sql: str = ""
    data_source_id: int | None = None
    data_source_type: str = "clickhouse"
    layout: str = "{}"
    refresh_interval: int = 0


class PanelUpdate(BaseModel):
    title: Optional[str] = None
    chart_config: Optional[str] = None
    sql: Optional[str] = None
    layout: Optional[str] = None
    refresh_interval: Optional[int] = None


@router.post("/panels")
async def create_panel(
    body: PanelCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    p = meta_svc.create_panel(db, user_id=user.get("user_id", ""), **body.model_dump())
    return {"id": p.id, "title": p.title}


@router.get("/panels")
async def list_panels(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    panels = meta_svc.list_panels(db, user_id=user.get("user_id", ""))
    return [
        {
            "id": p.id,
            "title": p.title,
            "chart_config": json.loads(p.chart_config) if p.chart_config else {},
            "sql": p.sql,
            "data_source_id": p.data_source_id,
            "data_source_type": p.data_source_type,
            "layout": json.loads(p.layout) if p.layout else {},
            "refresh_interval": p.refresh_interval,
            "updated_at": p.updated_at.isoformat(),
        }
        for p in panels
    ]


@router.put("/panels/{panel_id}")
async def update_panel(
    panel_id: int,
    body: PanelUpdate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    updates = {k: v for k, v in body.model_dump().items() if v is not None}
    p = meta_svc.update_panel(db, panel_id, **updates)
    if not p:
        raise HTTPException(status_code=404, detail="面板不存在")
    return {"id": p.id, "title": p.title}


@router.delete("/panels/{panel_id}")
async def delete_panel(
    panel_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    ok = meta_svc.delete_panel(db, panel_id)
    if not ok:
        raise HTTPException(status_code=404, detail="面板不存在")
    return {"deleted": True}


@router.post("/panels/{panel_id}/refresh")
async def refresh_panel_data(
    panel_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Re-execute panel SQL and return fresh data."""
    panels = meta_svc.list_panels(db, user_id=user.get("user_id", ""))
    panel = next((p for p in panels if p.id == panel_id), None)
    if not panel:
        raise HTTPException(status_code=404, detail="面板不存在")

    if not panel.sql:
        raise HTTPException(status_code=400, detail="面板没有关联SQL")

    if panel.data_source_id:
        source = db.get(DataSource, panel.data_source_id)
        if source is None:
            raise HTTPException(status_code=400, detail="面板关联的数据源不存在")
        result = execute_readonly(source, panel.sql, max_rows=settings.SQL_MAX_ROWS)
    elif panel.data_source_type == "dli":
        result = run_dli_query(panel.sql)
    else:
        result = run_clickhouse_query(panel.sql)
    if result.get("success"):
        chart = build_chart_from_rows(result.get("columns", []), result.get("data", []), panel.title)
        if chart:
            result["chart"] = chart
    return result
