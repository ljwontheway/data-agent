"""Supervisor Agent: intent recognition and task routing."""

from __future__ import annotations

from typing import TYPE_CHECKING

from loguru import logger

from app.agent.llm import call_llm, call_llm_async, parse_json_response
from app.agent.prompts.supervisor import build_supervisor_prompt, SUPERVISOR_SYSTEM_PROMPT
from app.utils.timer import log_time

if TYPE_CHECKING:
    from app.skills.manifest import SkillManifest


def classify_intent(
    user_message: str,
    history: list[dict] | None = None,
    active_skills: list["SkillManifest"] | None = None,
) -> dict:
    """Classify user intent and return routing decision.

    When *active_skills* is provided the supervisor prompt is dynamically
    augmented with skill intent descriptions so the LLM can route to them.
    """
    if active_skills:
        system_prompt = build_supervisor_prompt(active_skills)
    else:
        system_prompt = SUPERVISOR_SYSTEM_PROMPT

    try:
        with log_time("classify_intent.call_llm"):
            response = call_llm(
                prompt=user_message,
                system_prompt=system_prompt,
                history=history,
                temperature=0.1,
            )
        result = parse_json_response(response)
        logger.info(
            f"[SUPERVISOR] Intent classified: intent={result.get('intent')}, "
            f"data_source_hint={result.get('data_source_hint')}, "
            f"keywords={result.get('keywords', [])}, "
            f"reasoning={result.get('reasoning', '')[:100]}"
        )
        return result
    except Exception as e:
        logger.error(f"[SUPERVISOR] Intent classification failed: {e}")
        return {
            "intent": "general_chat",
            "reasoning": f"意图识别异常，回退到通用对话: {e}",
            "data_source_hint": "auto",
            "keywords": [],
        }


async def aclassify_intent(
    user_message: str,
    history: list[dict] | None = None,
    active_skills: list["SkillManifest"] | None = None,
) -> dict:
    """Async version of classify_intent."""
    if active_skills:
        system_prompt = build_supervisor_prompt(active_skills)
    else:
        system_prompt = SUPERVISOR_SYSTEM_PROMPT

    try:
        response = await call_llm_async(
            prompt=user_message,
            system_prompt=system_prompt,
            history=history,
            temperature=0.1,
        )
        result = parse_json_response(response)
        logger.info(
            f"[SUPERVISOR] Intent classified: intent={result.get('intent')}, "
            f"data_source_hint={result.get('data_source_hint')}, "
            f"keywords={result.get('keywords', [])}, "
            f"reasoning={result.get('reasoning', '')[:100]}"
        )
        return result
    except Exception as e:
        logger.error(f"[SUPERVISOR] Intent classification failed: {e}")
        return {
            "intent": "general_chat",
            "reasoning": f"意图识别异常，回退到通用对话: {e}",
            "data_source_hint": "auto",
            "keywords": [],
        }
