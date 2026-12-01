"""QueryParser: LLM-based extraction of structured QueryIntent from user message.

Used by the query_parse graph node to convert free-text into a QueryIntent
that the SemanticResolver can map to a QueryPlan.
"""

from __future__ import annotations

from sqlalchemy.orm import Session
from loguru import logger

from app.agent.llm import call_llm, call_llm_async, parse_json_response
from app.agent.prompts.query_parser import QUERY_PARSER_SYSTEM_PROMPT
from app.metadata import service as meta_svc
from app.models.query_intent import QueryIntent, FilterCondition, TimeRange


def _build_metric_list(db: Session) -> str:
    metrics = meta_svc.list_metrics(db)
    if not metrics:
        return "暂无已定义指标。"
    lines = []
    for m in metrics:
        line = f"- {m.name}"
        if m.name_cn:
            line += f" ({m.name_cn})"
        if m.description:
            line += f": {m.description[:100]}"
        lines.append(line)
    return "\n".join(lines)


def _build_dimension_list(db: Session) -> str:
    dims = meta_svc.list_dimensions(db)
    if not dims:
        return "暂无已定义维度。"
    lines = []
    for d in dims:
        line = f"- {d.name}"
        if d.name_cn:
            line += f" ({d.name_cn})"
        if d.description:
            line += f": {d.description[:80]}"
        lines.append(line)
    return "\n".join(lines)


def parse_query_intent(
    db: Session,
    user_message: str,
    history: list[dict] | None = None,
) -> QueryIntent:
    """Synchronous: call LLM to extract QueryIntent from user message."""
    metric_list = _build_metric_list(db)
    dimension_list = _build_dimension_list(db)

    system_prompt = QUERY_PARSER_SYSTEM_PROMPT.format(
        metric_list=metric_list,
        dimension_list=dimension_list,
    )

    try:
        response = call_llm(
            prompt=user_message,
            system_prompt=system_prompt,
            history=history,
            temperature=0.0,
        )
        data = parse_json_response(response)
        intent = _dict_to_query_intent(data, user_message)
        logger.info(
            f"[QUERY_PARSER] parsed intent: metrics={intent.metrics}, "
            f"dimensions={intent.dimensions}, time={intent.time_range.start}~{intent.time_range.end}, "
            f"filters={len(intent.filters)}, order_by={intent.order_by}, limit={intent.limit}"
        )
        return intent
    except Exception as e:
        logger.error(f"[QUERY_PARSER] parse failed: {e}")
        return QueryIntent(raw_question=user_message)


async def aparse_query_intent(
    db: Session,
    user_message: str,
    history: list[dict] | None = None,
) -> QueryIntent:
    """Async version of parse_query_intent."""
    metric_list = _build_metric_list(db)
    dimension_list = _build_dimension_list(db)

    system_prompt = QUERY_PARSER_SYSTEM_PROMPT.format(
        metric_list=metric_list,
        dimension_list=dimension_list,
    )

    try:
        response = await call_llm_async(
            prompt=user_message,
            system_prompt=system_prompt,
            history=history,
            temperature=0.0,
        )
        data = parse_json_response(response)
        intent = _dict_to_query_intent(data, user_message)
        logger.info(
            f"[QUERY_PARSER] async parsed intent: metrics={intent.metrics}, "
            f"dimensions={intent.dimensions}, time={intent.time_range.start}~{intent.time_range.end}, "
            f"filters={len(intent.filters)}, order_by={intent.order_by}, limit={intent.limit}"
        )
        return intent
    except Exception as e:
        logger.error(f"[QUERY_PARSER] async parse failed: {e}")
        return QueryIntent(raw_question=user_message)


def _dict_to_query_intent(data: dict, raw_question: str) -> QueryIntent:
    """Convert raw LLM JSON dict into a validated QueryIntent."""
    filters = []
    for f in data.get("filters", []):
        if isinstance(f, dict):
            filters.append(FilterCondition(
                dimension=f.get("dimension", ""),
                operator=f.get("operator", "="),
                value=str(f.get("value", "")),
            ))

    tr = data.get("time_range", {})
    time_range = TimeRange(
        start=tr.get("start", "") if isinstance(tr, dict) else "",
        end=tr.get("end", "") if isinstance(tr, dict) else "",
        granularity=tr.get("granularity", "") if isinstance(tr, dict) else "",
    )

    return QueryIntent(
        metrics=data.get("metrics", []),
        dimensions=data.get("dimensions", []),
        filters=filters,
        time_range=time_range,
        order_by=data.get("order_by", ""),
        limit=data.get("limit", 0),
        raw_question=raw_question,
    )
