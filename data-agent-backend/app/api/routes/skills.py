"""Skills management API routes."""

from __future__ import annotations

import json
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session
from loguru import logger

from app.db.mysql import get_db
from app.api.middleware.auth import get_current_user
from app.metadata.models import SkillDefinition
from app.skills.registry import get_skill_registry
from app.agent.graph import rebuild_async_agent_graph

router = APIRouter(prefix="/skills", tags=["Skills"])


# ---- Schemas ----

class SkillToggleRequest(BaseModel):
    enabled: bool


class SkillConfigUpdate(BaseModel):
    config: dict


# ---- Routes ----

@router.get("")
async def list_skills(
    keyword: Optional[str] = None,
    user: dict = Depends(get_current_user),
):
    """List all registered skills with their enabled/disabled status."""
    registry = get_skill_registry()
    skills = registry.get_all_skills()
    normalized_keyword = (keyword or "").strip().lower()
    if not normalized_keyword:
        return skills

    def _contains(field: str | None) -> bool:
        return normalized_keyword in (field or "").lower()

    return [
        skill for skill in skills
        if (
            _contains(skill.get("name"))
            or _contains(skill.get("display_name"))
            or _contains(skill.get("description"))
        )
    ]


@router.get("/{skill_name}")
async def get_skill_detail(
    skill_name: str,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Get detailed information about a specific skill."""
    registry = get_skill_registry()
    manifest = registry.get_skill_manifest(skill_name)
    if manifest is None:
        raise HTTPException(status_code=404, detail=f"Skill '{skill_name}' 未注册")

    db_row = db.query(SkillDefinition).filter(SkillDefinition.name == skill_name).first()
    config = {}
    if db_row and db_row.config_json:
        try:
            config = json.loads(db_row.config_json)
        except (json.JSONDecodeError, TypeError):
            pass

    return {
        **manifest.to_dict(),
        "enabled": registry.is_enabled(skill_name),
        "config": config,
    }


@router.put("/{skill_name}/toggle")
async def toggle_skill(
    skill_name: str,
    body: SkillToggleRequest,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Enable or disable a skill.  Triggers a graph rebuild."""
    registry = get_skill_registry()
    if not registry.set_enabled(skill_name, body.enabled):
        raise HTTPException(status_code=404, detail=f"Skill '{skill_name}' 未注册")

    db_row = db.query(SkillDefinition).filter(SkillDefinition.name == skill_name).first()
    if db_row:
        db_row.is_enabled = body.enabled
        db.commit()

    rebuild_async_agent_graph()
    status_text = "启用" if body.enabled else "禁用"
    logger.info(f"Skill '{skill_name}' {status_text} by user, async graph rebuilt")
    return {"skill": skill_name, "enabled": body.enabled}


@router.put("/{skill_name}/config")
async def update_skill_config(
    skill_name: str,
    body: SkillConfigUpdate,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Update runtime configuration for a skill."""
    registry = get_skill_registry()
    if registry.get_skill_manifest(skill_name) is None:
        raise HTTPException(status_code=404, detail=f"Skill '{skill_name}' 未注册")

    db_row = db.query(SkillDefinition).filter(SkillDefinition.name == skill_name).first()
    if db_row is None:
        raise HTTPException(status_code=404, detail=f"Skill '{skill_name}' 的数据库记录不存在")

    db_row.config_json = json.dumps(body.config, ensure_ascii=False)
    db.commit()
    return {"skill": skill_name, "config": body.config}


@router.post("/reload")
async def reload_skills(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Re-scan skills from disk and sync with database."""
    registry = get_skill_registry()
    count = registry.reload()
    registry.sync_with_db(db)
    rebuild_async_agent_graph()
    logger.info(f"Skills reloaded: {count} skill(s) found, async graph rebuilt")
    return {"status": "ok", "skill_count": count}
