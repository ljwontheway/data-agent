"""Metric-first query node. Falls back to the existing NL2SQL pipeline."""

from __future__ import annotations

import json
from datetime import date

from loguru import logger

from app.agent.llm import call_llm, get_embedding, parse_json_response
from app.agent.sql_agent import aexecute_generated_sql
from app.config import settings
from app.datasources.registry import execute_readonly
from app.db.mysql import get_db_session
from app.db.vector_store import COLLECTION_METRICS, search_vectors
from app.metadata.models import DataSource, DimensionDefinition, MetricDefinition, SemanticModel, TableMeta
from app.agent.chart_agent import build_chart_from_rows
from app.semantic.compiler import MetricCompileError, QueryParameters, compile_metric_sql
from app.semantic.time_params import bind_time_dimension
from app.tools.rag_retriever import retrieve_context

MATCH_THRESHOLD = 0.72


async def ametric_query_node(state: dict) -> dict:
    question = state.get("user_message", "")
    with get_db_session() as db:
        metric, score = _match_metric(db, question)
        if metric is None:
            return await _nl2sql(db, state, model=None, reason="未匹配指标")
        params = _extract_parameters(question, metric, db)
        try:
            source = _source_for_metric(db, metric)
            if source is None or not source.last_test_ok:
                return _error("指标所属数据源尚未通过连通性测试")
            sql = compile_metric_sql(db, metric, params, source.source_type)
        except MetricCompileError as exc:
            return {
                "query_success": False,
                "sql": "",
                "sql_explanation": str(exc),
                "columns": [],
                "data": [],
                "row_count": 0,
                "query_error": str(exc),
                "response_text": str(exc),
                "response_type": "error",
                "response_data": {"metric_name": metric.name_cn or metric.name},
            }
        result = execute_readonly(source, sql, max_rows=params.limit or settings.SQL_MAX_ROWS)
        label = metric.name_cn or metric.name
        if not result.get("success"):
            return {
                "query_success": False,
                "sql": sql,
                "sql_explanation": f"按指标「{label}」编译",
                "columns": [],
                "data": [],
                "row_count": 0,
                "query_error": result.get("error", ""),
                "response_text": f"指标「{label}」执行失败：{result.get('error', '')}",
                "response_type": "error",
                "response_data": {"metric_name": label, "sql": sql, "score": score},
            }
        count = result.get("row_count", 0)
        columns = result.get("columns", [])
        rows = result.get("data", [])
        return {
            "query_success": True,
            "sql": result.get("sql", sql),
            "sql_explanation": f"按指标「{label}」编译执行",
            "columns": columns,
            "data": rows,
            "row_count": count,
            "query_error": "",
            "response_text": f"已按指标「{label}」查询，共 {count} 条数据。",
            "response_type": "query_result",
            "response_data": {
                "sql": result.get("sql", sql),
                "columns": columns,
                "data": rows,
                "row_count": count,
                "metric_name": label,
                "source": "metric",
                "data_source_id": source.id,
                "data_source_type": source.source_type,
                "chart": build_chart_from_rows(columns, rows, label),
            },
        }


def _match_metric(db, question: str) -> tuple[MetricDefinition | None, float]:
    metrics = db.query(MetricDefinition).filter(MetricDefinition.is_active.is_(True)).all()
    if not metrics:
        return None, 0.0
    keyword = _keyword_match(question, metrics)
    if keyword is not None:
        return keyword, 1.0
    try:
        vector = get_embedding(question)
        hits = search_vectors(COLLECTION_METRICS, vector, top_k=3)
    except Exception as exc:
        logger.warning(f"metric vector search failed: {exc}")
        return None, 0.0
    if not hits or hits[0].get("score", 0) < MATCH_THRESHOLD:
        return None, hits[0].get("score", 0) if hits else 0.0
    metric = db.get(MetricDefinition, hits[0].get("meta_id"))
    if metric is None or not metric.is_active:
        return None, 0.0
    return metric, float(hits[0].get("score", 0))


def _keyword_match(question: str, metrics: list[MetricDefinition]) -> MetricDefinition | None:
    best = None
    best_len = 0
    for metric in metrics:
        names = [metric.name, metric.name_cn, *(_json_list(metric.aliases))]
        for name in names:
            if name and name in question and len(name) > best_len:
                best = metric
                best_len = len(name)
    return best


def _extract_parameters(question: str, metric: MetricDefinition, db) -> QueryParameters:
    dims = {item.name: item for item in db.query(DimensionDefinition).all()}
    allowed = _json_list(metric.available_dimensions)
    catalog = _dimension_catalog(db, metric, dims, allowed)
    time_name = (metric.time_dimension or "").strip()
    time_hint = ""
    if time_name:
        time_hint = (
            f"时间维度固定为 {time_name}。今天是 {date.today().isoformat()}。"
            "问题里的日期、今天、昨天只能作为这个时间维度的过滤条件，维度名必须写成它，不能写成 date。"
            "用户只问某一天时，不要把时间维度放进 group_by；只有按天、按月或看趋势时才放入 group_by。\n"
        )
    prompt = (
        "从用户问题提取查询参数，只输出 JSON。"
        f"可用维度: {', '.join(catalog) or '无'}。\n"
        f"{time_hint}"
        '{"group_by":["维度英文名"],"filters":[{"dimension":"","operator":"=","value":""}],"limit":200}'
    )
    try:
        raw = call_llm(prompt=question, system_prompt=prompt, temperature=0.0)
        parsed = parse_json_response(raw)
    except Exception as exc:
        logger.warning(f"parameter extraction failed: {exc}")
        parsed = {}
    params = QueryParameters(
        group_by=list(parsed.get("group_by") or []),
        filters=list(parsed.get("filters") or []),
        limit=int(parsed.get("limit") or 200),
    )
    return bind_time_dimension(question, time_name, params)


def _dimension_catalog(db, metric: MetricDefinition, dims: dict, allowed: list) -> list[str]:
    labels = _column_labels(db, metric)
    names = list(allowed)
    time_name = (metric.time_dimension or "").strip()
    if time_name and time_name not in names:
        names.append(time_name)
    if not names:
        names = list(dims.keys())
    catalog = []
    for name in names:
        dim = dims.get(name)
        label = dim.name_cn if dim is not None and dim.name_cn else labels.get(name, "")
        catalog.append(f"{name}（{label}）" if label else name)
    return catalog


def _column_labels(db, metric: MetricDefinition) -> dict[str, str]:
    if not metric.model_id:
        return {}
    model = db.get(SemanticModel, metric.model_id)
    if model is None or not model.primary_table:
        return {}
    schema_name, _, table_name = model.primary_table.rpartition(".")
    query = db.query(TableMeta).filter(
        TableMeta.data_source_id == model.data_source_id,
        TableMeta.table_name == table_name,
    )
    if schema_name:
        query = query.filter(TableMeta.schema_name == schema_name)
    table = query.first()
    if table is None:
        return {}
    return {
        column.column_name: column.column_name_cn
        for column in table.columns
        if column.column_name_cn
    }


def _source_for_metric(db, metric: MetricDefinition) -> DataSource | None:
    if metric.model_id:
        model = db.get(SemanticModel, metric.model_id)
        if model:
            return db.get(DataSource, model.data_source_id)
    if metric.data_source_id:
        return db.get(DataSource, metric.data_source_id)
    return None


async def _nl2sql(db, state: dict, model: SemanticModel | None, reason: str) -> dict:
    question = state.get("user_message", "")
    source = None
    if model is not None:
        source = db.get(DataSource, model.data_source_id)
    rag_context = None
    try:
        rag_context = retrieve_context(
            question,
            state.get("keywords") or [],
            db,
            data_source_id=source.id if source else None,
        )
    except Exception as exc:
        logger.warning(f"NL2SQL retrieval failed: {exc}")
    if source is None and rag_context and getattr(rag_context, "matched_table_ids", None):
        from app.metadata.models import TableMeta
        table = db.get(TableMeta, rag_context.matched_table_ids[0])
        if table:
            source = db.get(DataSource, table.data_source_id)
    data_source = source.source_type if source else "mysql"
    result = await aexecute_generated_sql(
        db=db,
        question=question,
        data_source=data_source,
        keywords=state.get("keywords") or [],
        history=state.get("session_history") or [],
        rag_context=rag_context,
        user_config=state.get("user_config"),
    )
    if source is not None and result.get("sql") and not result.get("success"):
        executed = execute_readonly(source, result.get("sql", ""), max_rows=settings.SQL_MAX_ROWS)
        if executed.get("success"):
            result = {**result, **executed, "success": True}
    count = result.get("row_count", 0)
    text = result.get("explanation") or reason
    if result.get("success"):
        text = f"{text}（未使用语义模型，由 NL2SQL 生成，共 {count} 条）"
    return {
        "query_success": bool(result.get("success")),
        "sql": result.get("sql", ""),
        "sql_explanation": text,
        "columns": result.get("columns", []),
        "data": result.get("data", []),
        "row_count": count,
        "query_error": result.get("error", ""),
        "response_text": text if result.get("success") else result.get("error") or "查询失败",
        "response_type": "query_result" if result.get("success") else "error",
        "response_data": {
            "sql": result.get("sql", ""),
            "columns": result.get("columns", []),
            "data": result.get("data", []),
            "row_count": count,
            "source": "nl2sql",
            "data_source_id": source.id if source is not None else None,
            "data_source_type": source.source_type if source is not None else data_source,
            "chart": build_chart_from_rows(result.get("columns", []), result.get("data", []), "查询结果") if result.get("success") else None,
        },
    }


def _error(message: str) -> dict:
    return {
        "query_success": False,
        "response_text": message,
        "response_type": "error",
        "sql": "",
        "columns": [],
        "data": [],
        "row_count": 0,
        "query_error": message,
    }


def _json_list(raw: str | None) -> list:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return [part.strip() for part in str(raw).split(",") if part.strip()]
    return parsed if isinstance(parsed, list) else []
