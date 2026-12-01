"""Data analysis agent node based on cached query results."""

from __future__ import annotations

import json
from typing import Any

import pandas as pd
from loguru import logger

from app.agent.llm import call_llm_async, parse_json_response
from app.agent.prompts.analysis import ANALYSIS_FOLLOWUP_SYSTEM_PROMPT, ANALYSIS_SYSTEM_PROMPT
from app.services.query_cache import load_query_result


def _build_profile(df: pd.DataFrame) -> dict[str, Any]:
    profile: dict[str, Any] = {
        "row_count": int(len(df)),
        "column_count": int(len(df.columns)),
        "columns": [{"name": c, "dtype": str(df[c].dtype)} for c in df.columns],
        "numeric_stats": {},
    }
    num_df = df.select_dtypes(include=["number"])
    for col in num_df.columns:
        s = num_df[col]
        profile["numeric_stats"][col] = {
            "min": None if s.empty else float(s.min()),
            "max": None if s.empty else float(s.max()),
            "mean": None if s.empty else float(s.mean()),
            "median": None if s.empty else float(s.median()),
            "std": None if s.empty else float(s.std() if len(s) > 1 else 0.0),
            "null_rate": float(s.isna().mean()) if len(s) else 0.0,
        }
    return profile


def _build_samples(df: pd.DataFrame, sample_size: int = 90) -> list[dict]:
    if df.empty:
        return []
    head_n = min(30, len(df))
    tail_n = min(30, max(0, len(df) - head_n))
    mid_n = max(0, sample_size - head_n - tail_n)
    parts = [df.head(head_n)]
    if tail_n:
        parts.append(df.tail(tail_n))
    if mid_n > 0 and len(df) > head_n + tail_n:
        remaining = df.iloc[head_n : len(df) - tail_n]
        if not remaining.empty:
            parts.append(remaining.sample(min(mid_n, len(remaining)), random_state=42))
    sampled = pd.concat(parts).drop_duplicates().head(sample_size)
    return sampled.to_dict(orient="records")


def _serialize_for_prompt(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, default=str)


def _render_analysis_markdown(parsed: dict[str, Any]) -> str:
    summary = parsed.get("summary", "")
    insights = parsed.get("insights", []) or []
    recommendations = parsed.get("recommendations", []) or []
    risks = parsed.get("risks", []) or []

    lines = []
    if summary:
        lines.append(f"结论：{summary}")
    if insights:
        lines.append("\n关键洞察：")
        lines.extend([f"- {x}" for x in insights if x])
    if recommendations:
        lines.append("\n运营建议：")
        lines.extend([f"- {x}" for x in recommendations if x])
    if risks:
        lines.append("\n风险提示：")
        lines.extend([f"- {x}" for x in risks if x])
    return "\n".join(lines).strip() or "分析完成。"


def _extract_latest_analysis_from_history(session_history: list[dict] | None) -> dict[str, Any] | None:
    if not session_history:
        return None
    for msg in reversed(session_history):
        if msg.get("role") != "assistant" or msg.get("message_type") != "analysis":
            continue
        extra = msg.get("extra_data")
        if not isinstance(extra, dict):
            continue
        return {
            "summary": extra.get("summary", ""),
            "insights": extra.get("insights", []),
            "recommendations": extra.get("recommendations", []),
            "risks": extra.get("risks", []),
        }
    return None


async def adata_analysis_node(state: dict) -> dict:
    """Analyze cached query result with statistical compression + LLM reasoning."""
    rid = state.get("request_id", "")
    source_message_id = state.get("source_message_id")
    if not source_message_id:
        return {
            "response_text": "请先执行一次数据查询，再发起分析请求。",
            "response_type": "text",
            "intent": "data_analysis",
        }

    cached = load_query_result(int(source_message_id))
    if not cached:
        return {
            "response_text": "未找到对应查询结果，可能已过期，请重新查询后再分析。",
            "response_type": "text",
            "intent": "data_analysis",
        }

    data = cached.get("data") or []
    if not isinstance(data, list) or not data:
        return {
            "response_text": "该查询结果为空，暂时无法进行数据分析。",
            "response_type": "text",
            "intent": "data_analysis",
        }

    logger.info(f"[{rid}] [ANALYSIS] start source_message_id={source_message_id}, rows={len(data)}")
    df = pd.DataFrame(data)
    profile = _build_profile(df)
    samples = _build_samples(df)
    is_followup = bool(state.get("followup"))
    latest_analysis = _extract_latest_analysis_from_history(state.get("session_history"))
    if latest_analysis:
        is_followup = True

    prompt_payload = {
        "question": state.get("user_message", ""),
        "followup": is_followup,
        "followup_user_question": state.get("user_message", ""),
        "sql": cached.get("sql", ""),
        "sql_explanation": cached.get("sql_explanation", ""),
        "row_count": cached.get("row_count", len(data)),
        "table_profile": profile,
        "samples": samples,
    }
    if latest_analysis:
        prompt_payload["previous_analysis"] = latest_analysis
    prompt = (
        "以下是待分析的数据上下文(JSON)：\n"
        f"{_serialize_for_prompt(prompt_payload)}\n\n"
        "请输出符合 schema 的 JSON 结果。"
    )

    try:
        response = await call_llm_async(
            prompt=prompt,
            system_prompt=ANALYSIS_FOLLOWUP_SYSTEM_PROMPT if is_followup else ANALYSIS_SYSTEM_PROMPT,
            history=state.get("session_history", []),
            temperature=0.2,
            max_tokens=2000,
        )
        parsed = parse_json_response(response)
    except Exception as e:
        logger.error(f"[{rid}] [ANALYSIS] llm failed: {e}")
        return {
            "response_text": f"分析失败：{e}",
            "response_type": "error",
            "intent": "data_analysis",
        }

    return {
        "response_text": _render_analysis_markdown(parsed),
        "response_type": "analysis",
        "response_data": {
            **parsed,
            "source_message_id": int(source_message_id),
            "sql": cached.get("sql", ""),
            "row_count": cached.get("row_count", len(data)),
            "followup": is_followup,
        },
        "intent": "data_analysis",
    }
