"""Data Validation Agent: cross-source data comparison and quality checks."""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session
from loguru import logger

from app.agent.llm import call_llm, call_llm_async, parse_json_response
from app.agent.prompts.validation import VALIDATION_SYSTEM_PROMPT
from app.tools.metadata_tool import get_schema_context
from app.tools.clickhouse_tool import run_clickhouse_query
from app.tools.dli_tool import run_dli_query
from app.utils.timer import log_time


def plan_validation(
    db: Session,
    question: str,
    keywords: list[str] | None = None,
) -> dict[str, Any]:
    """Use LLM to create a validation plan with SQL steps."""
    logger.info(f"[VALIDATION] planning validation | keywords={keywords}")
    with log_time("validation.get_schema"):
        schema_info = get_schema_context(db, keywords or question.split()[:5])

    system_prompt = VALIDATION_SYSTEM_PROMPT.format(schema_info=schema_info)

    try:
        with log_time("validation.plan_call_llm"):
            response = call_llm(prompt=question, system_prompt=system_prompt, temperature=0.1)
        plan = parse_json_response(response)
        logger.info(f"[VALIDATION] plan generated: type={plan.get('validation_type')}, steps={len(plan.get('steps', []))}")
        return {"success": True, "plan": plan}
    except Exception as e:
        logger.error(f"[VALIDATION] plan failed: {e}")
        return {"success": False, "error": str(e)}


def execute_validation(
    db: Session,
    question: str,
    keywords: list[str] | None = None,
) -> dict[str, Any]:
    """Plan and execute data validation, returning comparison results."""
    with log_time("validation.plan"):
        plan_result = plan_validation(db, question, keywords)
    if not plan_result["success"]:
        return plan_result

    plan = plan_result["plan"]
    steps = plan.get("steps", [])
    step_results = []

    for i, step in enumerate(steps):
        sql = step.get("sql", "")
        source = step.get("data_source", "clickhouse")
        desc = step.get("description", "")
        logger.info(f"[VALIDATION] executing step {i}: {desc[:60]} | source={source}")

        with log_time(f"validation.step_{i}_execute({source})"):
            if source == "dli":
                result = run_dli_query(sql)
            else:
                result = run_clickhouse_query(sql)

        step_results.append({
            "description": desc,
            "sql": sql,
            "data_source": source,
            "result": result,
        })

    with log_time("validation.summary_call_llm"):
        summary = call_llm(
            prompt=(
                f"用户问题: {question}\n\n"
                f"校验结果:\n{json.dumps(step_results, ensure_ascii=False, default=str)}\n\n"
                f"请总结校验结论。"
            ),
            temperature=0.3,
        )

    logger.info(f"[VALIDATION] validation complete | type={plan.get('validation_type')}, steps_executed={len(step_results)}")
    return {
        "success": True,
        "validation_type": plan.get("validation_type", ""),
        "steps": step_results,
        "summary": summary,
    }


# ---------------------------------------------------------------------------
# Async versions
# ---------------------------------------------------------------------------

async def aplan_validation(
    db: Session,
    question: str,
    keywords: list[str] | None = None,
) -> dict[str, Any]:
    """Async version of plan_validation."""
    logger.info(f"[VALIDATION] async planning validation | keywords={keywords}")
    schema_info = get_schema_context(db, keywords or question.split()[:5])
    system_prompt = VALIDATION_SYSTEM_PROMPT.format(schema_info=schema_info)

    try:
        response = await call_llm_async(
            prompt=question,
            system_prompt=system_prompt,
            temperature=0.1,
        )
        plan = parse_json_response(response)
        logger.info(f"[VALIDATION] async plan generated: type={plan.get('validation_type')}, steps={len(plan.get('steps', []))}")
        return {"success": True, "plan": plan}
    except Exception as e:
        logger.error(f"[VALIDATION] async plan failed: {e}")
        return {"success": False, "error": str(e)}


async def aexecute_validation(
    db: Session,
    question: str,
    keywords: list[str] | None = None,
) -> dict[str, Any]:
    """Async version of execute_validation."""
    plan_result = await aplan_validation(db, question, keywords)
    if not plan_result["success"]:
        return plan_result

    plan = plan_result["plan"]
    steps = plan.get("steps", [])
    step_results = []

    for i, step in enumerate(steps):
        sql = step.get("sql", "")
        source = step.get("data_source", "clickhouse")
        desc = step.get("description", "")
        logger.info(f"[VALIDATION] async executing step {i}: {desc[:60]} | source={source}")

        if source == "dli":
            result = run_dli_query(sql)
        else:
            result = run_clickhouse_query(sql)

        step_results.append({
            "description": desc,
            "sql": sql,
            "data_source": source,
            "result": result,
        })

    summary = await call_llm_async(
        prompt=(
            f"用户问题: {question}\n\n"
            f"校验结果:\n{json.dumps(step_results, ensure_ascii=False, default=str)}\n\n"
            f"请总结校验结论。"
        ),
        temperature=0.3,
    )

    logger.info(f"[VALIDATION] async validation complete | type={plan.get('validation_type')}, steps_executed={len(step_results)}")
    return {
        "success": True,
        "validation_type": plan.get("validation_type", ""),
        "steps": step_results,
        "summary": summary,
    }
