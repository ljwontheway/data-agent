"""Skill executor: parameter extraction, validation, and unified execution."""

from __future__ import annotations

import json
from typing import Any

from loguru import logger

from app.agent.llm import call_llm, call_llm_async, get_fast_model, parse_json_response
from app.skills.base import BaseSkill, SkillContext, SkillResult
from app.skills.manifest import SkillManifest, SkillParameter
from app.skills.registry import get_skill_registry
from app.utils.timer import log_time


def _build_param_extraction_prompt(manifest: SkillManifest) -> str:
    """Build a system prompt that instructs the LLM to extract structured
    parameters from a user message based on the skill's parameter spec."""
    param_desc_parts = []
    for p in manifest.parameters:
        line = f'- "{p.name}" ({p.type})'
        if p.required:
            line += " [必填]"
        else:
            line += " [可选]"
        line += f": {p.description}"
        if p.options:
            line += f"  可选值: {', '.join(str(o) for o in p.options)}"
        if p.default is not None:
            line += f"  默认值: {p.default}"
        param_desc_parts.append(line)

    params_block = "\n".join(param_desc_parts)
    param_keys = ", ".join(f'"{p.name}"' for p in manifest.parameters)

    return f"""你是一个参数提取助手。用户想使用「{manifest.display_name}」功能。
请从用户消息中提取以下参数。如果用户没有提及某个可选参数，设为 null。
如果用户没有提及某个必填参数且无法合理推断，设为 null（调用方会追问）。

## 参数定义
{params_block}

请以纯 JSON 格式返回（不要 markdown 包裹）：
{{
    {param_keys}
}}
"""


def _validate_params(
    params: dict[str, Any], spec: list[SkillParameter]
) -> list[str]:
    """Return a list of missing required parameter names."""
    missing = []
    for p in spec:
        val = params.get(p.name)
        if p.required and (val is None or val == ""):
            if p.default is not None:
                params[p.name] = p.default
            else:
                missing.append(p.description or p.name)
    return missing


def extract_parameters(
    manifest: SkillManifest, user_message: str, history: list[dict] | None = None
) -> dict[str, Any]:
    """Use LLM to extract skill parameters from the user message."""
    if not manifest.parameters:
        return {}

    system_prompt = _build_param_extraction_prompt(manifest)
    try:
        with log_time(f"skill_param_extract.{manifest.name}"):
            response = call_llm(
                prompt=user_message,
                system_prompt=system_prompt,
                history=history,
                temperature=0.1,
                model=get_fast_model(),
            )
        return parse_json_response(response)
    except Exception as e:
        logger.warning(f"Parameter extraction failed for skill '{manifest.name}': {e}")
        return {}


def execute_skill(skill_name: str, state: dict) -> dict:
    """Unified entry point called by the LangGraph skill node.

    1. Look up the skill in the registry
    2. Extract parameters via LLM
    3. Validate required params (auto-clarify if missing)
    4. Instantiate handler and call execute()
    5. Convert SkillResult back to AgentState partial dict
    """
    rid = state.get("request_id", "")
    logger.info(f"[{rid}] [SKILL] execute_skill start | skill={skill_name}")
    registry = get_skill_registry()
    manifest = registry.get_skill_manifest(skill_name)

    if manifest is None:
        logger.error(f"[{rid}] Skill '{skill_name}' not found in registry")
        return {
            "response_text": f"技能 '{skill_name}' 未注册，请联系管理员。",
            "response_type": "error",
        }

    handler_cls = registry.get_handler_class(skill_name)
    if handler_cls is None:
        logger.error(f"[{rid}] No handler class for skill '{skill_name}'")
        return {
            "response_text": f"技能 '{skill_name}' 缺少执行逻辑，请联系管理员。",
            "response_type": "error",
        }

    # --- Parameter extraction ---
    with log_time(f"skill_extract_params.{skill_name}", rid):
        params = extract_parameters(
            manifest,
            state.get("user_message", ""),
            state.get("session_history"),
        )

    missing = _validate_params(params, manifest.parameters)
    if missing:
        missing_str = "、".join(missing)
        logger.info(f"[{rid}] [SKILL] missing required params for '{skill_name}': {missing_str}")
        return {
            "response_text": f"使用「{manifest.display_name}」需要您提供以下信息：{missing_str}。请补充后再试。",
            "response_type": "text",
        }

    # --- Build context & execute ---
    ctx = SkillContext(
        user_message=state.get("user_message", ""),
        parameters=params,
        data_source=state.get("data_source", "clickhouse"),
        history=state.get("session_history", []),
        request_id=rid,
    )

    try:
        handler = handler_cls(manifest)
        logger.info(f"[{rid}] [SKILL] executing handler for '{skill_name}' | params={list(params.keys())}")
        with log_time(f"skill_execute.{skill_name}", rid):
            result = handler.execute(ctx)
    except Exception as e:
        logger.error(f"[{rid}] [SKILL] '{skill_name}' execution failed: {e}", exc_info=True)
        return {
            "response_text": f"技能 '{manifest.display_name}' 执行失败: {e}",
            "response_type": "error",
        }

    logger.info(f"[{rid}] [SKILL] execute_skill done | skill={skill_name}")
    return result.to_agent_state()


# ---------------------------------------------------------------------------
# Async versions
# ---------------------------------------------------------------------------

async def aextract_parameters(
    manifest: SkillManifest, user_message: str, history: list[dict] | None = None
) -> dict[str, Any]:
    """Async version of extract_parameters: use LLM to extract skill parameters."""
    if not manifest.parameters:
        return {}

    system_prompt = _build_param_extraction_prompt(manifest)
    try:
        response = await call_llm_async(
            prompt=user_message,
            system_prompt=system_prompt,
            history=history,
            temperature=0.1,
            model=get_fast_model(),
        )
        return parse_json_response(response)
    except Exception as e:
        logger.warning(f"Async parameter extraction failed for skill '{manifest.name}': {e}")
        return {}


async def aexecute_skill(skill_name: str, state: dict) -> dict:
    """Async version of execute_skill.

    1. Look up the skill in the registry
    2. Extract parameters via LLM (async)
    3. Validate required params
    4. Instantiate handler and call async_execute()
    5. Convert SkillResult back to AgentState partial dict
    """
    rid = state.get("request_id", "")
    logger.info(f"[{rid}] [SKILL] async execute_skill start | skill={skill_name}")
    registry = get_skill_registry()
    manifest = registry.get_skill_manifest(skill_name)

    if manifest is None:
        logger.error(f"[{rid}] Skill '{skill_name}' not found in registry")
        return {
            "response_text": f"技能 '{skill_name}' 未注册，请联系管理员。",
            "response_type": "error",
        }

    handler_cls = registry.get_handler_class(skill_name)
    if handler_cls is None:
        logger.error(f"[{rid}] No handler class for skill '{skill_name}'")
        return {
            "response_text": f"技能 '{skill_name}' 缺少执行逻辑，请联系管理员。",
            "response_type": "error",
        }

    # --- Async parameter extraction ---
    params = await aextract_parameters(
        manifest,
        state.get("user_message", ""),
        state.get("session_history"),
    )

    missing = _validate_params(params, manifest.parameters)
    if missing:
        missing_str = "、".join(missing)
        logger.info(f"[{rid}] [SKILL] async missing required params for '{skill_name}': {missing_str}")
        return {
            "response_text": f"使用「{manifest.display_name}」需要您提供以下信息：{missing_str}。请补充后再试。",
            "response_type": "text",
        }

    # --- Build context & execute (async) ---
    ctx = SkillContext(
        user_message=state.get("user_message", ""),
        parameters=params,
        data_source=state.get("data_source", "clickhouse"),
        history=state.get("session_history", []),
        request_id=rid,
    )

    try:
        handler = handler_cls(manifest)
        logger.info(f"[{rid}] [SKILL] async executing handler for '{skill_name}' | params={list(params.keys())}")
        result = await handler.async_execute(ctx)
    except Exception as e:
        logger.error(f"[{rid}] [SKILL] '{skill_name}' async execution failed: {e}", exc_info=True)
        return {
            "response_text": f"技能 '{manifest.display_name}' 执行失败: {e}",
            "response_type": "error",
        }

    logger.info(f"[{rid}] [SKILL] async execute_skill done | skill={skill_name}")
    return result.to_agent_state()
