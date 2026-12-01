"""LangGraph-based Agent orchestration graph.

Defines the stateful workflow that routes user requests through
intent classification -> RAG retrieval -> specialized agents -> response generation.

Supports dynamic Skill nodes injected via the Skills framework.

Requires LangGraph >= 1.0.10.
"""

from __future__ import annotations

import re
from typing import TypedDict

from langgraph.graph import StateGraph, START, END
from loguru import logger

from app.agent.supervisor import classify_intent, aclassify_intent
from app.agent.sql_agent import execute_generated_sql, aexecute_generated_sql
from app.agent.validation_agent import execute_validation, aexecute_validation
from app.agent.export_agent import export_data, aexport_data
from app.agent.analysis_agent import adata_analysis_node
from app.agent.llm import call_llm, call_llm_async, get_embedding
from app.agent.query_parser import parse_query_intent, aparse_query_intent
from app.tools.rag_retriever import retrieve_context, RAGContext
from app.knowledge.doc_service import search_knowledge
from app.semantic.resolver import SemanticResolver
from app.agent.metric_query import ametric_query_node
from app.metadata import service as meta_svc
from app.db.mysql import get_db_session
from app.db.vector_store import COLLECTION_SKILL_INTENTS, search_vectors
from app.utils.timer import log_time
from app.tracing import get_tracer
from app.config import settings

_tracer = get_tracer(__name__)


def _log_node_enter(request_id: str, node_name: str, extra: str = "") -> None:
    suffix = f" | {extra}" if extra else ""
    logger.info(f"[{request_id}] [节点] 进入 {node_name}{suffix}")


GENERAL_CHAT_SYSTEM_PROMPT = (
    "你是 Data Agent，一个大数据分析平台的智能助手。"
    "你的核心能力是帮助用户查询和分析数据，但你也乐意回答通用问题。\n\n"
    "回答规则：\n"
    "1. 用简洁、专业的中文回答用户问题\n"
    "2. 如果用户问的是业务概念（如 DAU、留存率），给出清晰定义\n"
    "3. 在回答末尾，如果合适，可以自然地引导用户使用数据查询能力\n"
    "4. 不要编造数据，如果用户需要具体数据，引导他们提出数据查询请求"
)


class AgentState(TypedDict, total=False):
    """State carried through the agent graph.

    Uses ``total=False`` so that each node can return a partial dict
    containing only the keys it updates — LangGraph 1.0 merges the
    updates into the accumulated state automatically.
    """

    user_message: str
    session_id: str
    session_history: list[dict]

    # Data source selected by user (frontend)
    data_source: str

    # Supervisor output
    intent: str
    data_source_hint: str
    keywords: list[str]
    clarification_question: str

    # RAG context
    rag_context: RAGContext | None

    # Knowledge QA context
    knowledge_chunks: list[dict]
    knowledge_answer: str

    # Template match output
    template_match_result: dict | None

    # Last-turn template id for multi-turn reuse (injected from session history)
    last_template_id: int | None
    pending_template_id: int | None
    pending_params: dict | None

    # Semantic layer
    query_plan: object | None  # QueryPlan from SemanticResolver

    # SQL Agent output
    sql: str
    sql_explanation: str
    columns: list[str]
    data: list[dict]
    row_count: int
    query_success: bool
    query_error: str

    # Validation output
    validation_result: dict

    # Export output
    export_result: dict

    # Final response
    response_text: str
    response_type: str
    response_data: dict

    # Tracing
    request_id: str

    # User global config
    user_config: dict

    # Chat mode: "analysis" (data analysis) or "knowledge" (knowledge QA)
    chat_mode: str
    data_type: str
    source_message_id: int | None
    analysis_request: bool
    followup: bool
    dispatch_target: str


# ---- Built-in intent routing map ----

BUILTIN_INTENT_MAP = {
    "sql_query": "rag_retrieval",
    "data_validation": "validation",
    "data_export": "export",
    "general_chat": "general_chat",
    "clarification": "response",
}

# ---- Node functions ----


def _get_active_skills():
    """Lazily fetch active skill manifests from the registry."""
    try:
        from app.skills.registry import get_skill_registry
        return get_skill_registry().get_active_skills()
    except Exception:
        return []


def _parse_skill_command(user_message: str) -> tuple[str, str] | None:
    """Parse a slash command. ``/skill_name rest`` selects that skill."""
    text = (user_message or "").strip()
    if not text.startswith("/") or text.startswith("//"):
        return None
    token, _, rest = text[1:].partition(" ")
    name = token.strip()
    if not name or any(ch.isspace() for ch in name):
        return None
    return name, rest.strip()


def _prescreen_skills(user_message: str, all_skills: list) -> list:
    """Vector pre-screening: return at most one high-confidence skill."""
    if not all_skills:
        return []
    try:
        query_vec = get_embedding(user_message)
        hits = search_vectors(COLLECTION_SKILL_INTENTS, query_vec, top_k=5)
    except Exception as e:
        logger.warning(f"Skill vector pre-screening failed: {e}")
        return all_skills[:3]

    if not hits:
        return []

    skill_by_name = {s.name: s for s in all_skills}
    relevant = []
    threshold = settings.SKILL_DISPATCH_THRESHOLD
    for hit in hits:
        if hit.get("score", 0) < threshold:
            break
        content = hit.get("content", "")
        for name, skill in skill_by_name.items():
            meta_id = abs(hash(name)) % (2**31)
            if hit.get("meta_id") == meta_id and skill not in relevant:
                relevant.append(skill)
                break
        if len(relevant) >= 1:
            break

    return relevant


async def aintent_node(state: AgentState) -> dict:
    """Async version of intent_node with vector pre-screening."""
    import asyncio
    rid = state.get("request_id", "")
    _log_node_enter(rid, "intent")
    active_skills = _get_active_skills()
    logger.info(f"[{rid}] [GRAPH] intent_node: {len(active_skills)} active skills loaded")

    relevant_skills = await asyncio.to_thread(
        _prescreen_skills, state["user_message"], active_skills
    )
    if relevant_skills:
        logger.info(f"[{rid}] [GRAPH] intent_node: pre-screened {len(relevant_skills)} relevant skills: {[s.name for s in relevant_skills]}")

    result = await aclassify_intent(
        state["user_message"],
        state.get("session_history", []),
        active_skills=relevant_skills or None,
    )
    intent = result.get("intent", "sql_query")
    logger.info(
        f"[{rid}] [GRAPH] <<< intent_node done | intent={intent}, "
        f"data_source_hint={result.get('data_source_hint')}, "
        f"keywords={result.get('keywords', [])}"
    )
    return {
        "intent": intent,
        "data_source_hint": result.get("data_source_hint", "auto"),
        "keywords": result.get("keywords", []),
        "clarification_question": result.get("clarification_question", ""),
    }


def _resolve_data_source_id(db, source_type: str) -> int | None:
    """Map a source_type string (e.g. 'clickhouse') to a data_source_id."""
    try:
        for ds in meta_svc.list_data_sources(db):
            if ds.source_type == source_type:
                return ds.id
    except Exception as e:
        logger.warning(f"Failed to resolve data_source_id for '{source_type}': {e}")
    return None


def rag_retrieval_node(state: AgentState) -> dict:
    """Retrieve RAG context: semantic table search, SQL examples, glossary."""
    rid = state.get("request_id", "")
    _log_node_enter(rid, "rag_retrieval")

    with get_db_session() as db:
        data_source_id = _resolve_data_source_id(db, state.get("data_source", "clickhouse"))
        logger.info(f"[{rid}] [GRAPH] rag_retrieval_node: resolved data_source_id={data_source_id} for '{state.get('data_source')}'")

        with log_time("rag_retrieval_node", rid):
            ctx = retrieve_context(
                question=state["user_message"],
                keywords=state.get("keywords", []),
                db=db,
                data_source_id=data_source_id,
            )
    logger.info(
        f"[{rid}] [GRAPH] <<< rag_retrieval_node done | "
        f"{len(ctx.matched_table_ids)} tables, "
        f"{len(ctx.matched_sql_ids)} SQL examples, "
        f"{len(ctx.matched_glossary_ids)} glossary entries"
    )
    return {"rag_context": ctx}


async def arag_retrieval_node(state: AgentState) -> dict:
    """Async version of rag_retrieval_node."""
    import asyncio
    rid = state.get("request_id", "")
    _log_node_enter(rid, "rag_retrieval")

    def _do_retrieval():
        with get_db_session() as db:
            data_source_id = _resolve_data_source_id(db, state.get("data_source", "clickhouse"))
            logger.info(f"[{rid}] [GRAPH] rag_retrieval_node: resolved data_source_id={data_source_id} for '{state.get('data_source')}'")
            return retrieve_context(
                question=state["user_message"],
                keywords=state.get("keywords", []),
                db=db,
                data_source_id=data_source_id,
            )

    ctx = await asyncio.to_thread(_do_retrieval)
    logger.info(
        f"[{rid}] [GRAPH] <<< rag_retrieval_node done | "
        f"{len(ctx.matched_table_ids)} tables, "
        f"{len(ctx.matched_sql_ids)} SQL examples, "
        f"{len(ctx.matched_glossary_ids)} glossary entries"
    )
    return {"rag_context": ctx}

# 执行Agent代理template_match_node节点(同步)
async def aquery_parse_node(state: AgentState) -> dict:
    """Async version of query_parse_node."""
    rid = state.get("request_id", "")
    _log_node_enter(rid, "query_parse")
    with get_db_session() as db:
        intent = await aparse_query_intent(
            db, state["user_message"], state.get("session_history"),
        )
    logger.info(
        f"[{rid}] [GRAPH] <<< query_parse_node done | metrics={intent.metrics}, "
        f"dimensions={intent.dimensions}, "
        f"filters={len(intent.filters)}"
    )
    return {"query_plan": intent}


async def asemantic_resolve_node(state: AgentState) -> dict:
    """Async version of semantic_resolve_node."""
    import asyncio
    rid = state.get("request_id", "")
    _log_node_enter(rid, "semantic_resolve")
    query_intent = state.get("query_plan")

    if query_intent is None:
        logger.warning(f"[{rid}] [GRAPH] <<< semantic_resolve_node done | no query_intent, skipping")
        return {"query_plan": None}

    from app.models.query_intent import QueryIntent
    if not isinstance(query_intent, QueryIntent):
        logger.warning(f"[{rid}] [GRAPH] <<< semantic_resolve_node done | query_plan is not QueryIntent, skipping")
        return {"query_plan": None}

    def _do_resolve():
        with get_db_session() as db:
            resolver = SemanticResolver(db)
            return resolver.resolve(query_intent)

    plan = await asyncio.to_thread(_do_resolve)
    logger.info(
        f"[{rid}] [GRAPH] <<< semantic_resolve_node done | "
        f"{len(plan.resolved_metrics)} metrics, "
        f"{len(plan.resolved_dimensions)} dimensions, "
        f"{len(plan.joins)} joins, "
        f"primary_table={plan.primary_table}"
    )
    return {"query_plan": plan}


async def asql_query_node(state: AgentState) -> dict:
    """Async version of sql_query_node."""
    rid = state.get("request_id", "")
    data_source = state.get("data_source") or settings.DEFAULT_DATA_SOURCE
    _log_node_enter(rid, "sql_query", f"data_source={data_source}")
    query_plan = state.get("query_plan")

    from app.models.query_intent import QueryPlan
    if query_plan is not None and not isinstance(query_plan, QueryPlan):
        query_plan = None

    with get_db_session() as db:
        result = await aexecute_generated_sql(
            db=db,
            question=state["user_message"],
            data_source=data_source,
            keywords=state.get("keywords", []),
            history=state.get("session_history", []),
            rag_context=state.get("rag_context"),
            query_plan=query_plan,
            user_config=state.get("user_config"),
        )
    logger.info(
        f"[{rid}] [GRAPH] <<< sql_query_node done | "
        f"success={result['success']}, rows={result.get('row_count', 0)}"
    )
    return {
        "query_success": result["success"],
        "sql": result.get("sql", ""),
        "sql_explanation": result.get("explanation", ""),
        "columns": result.get("columns", []),
        "data": result.get("data", []),
        "row_count": result.get("row_count", 0),
        "query_error": result.get("error", ""),
    }


async def avalidation_node(state: AgentState) -> dict:
    """Async version of validation_node."""
    rid = state.get("request_id", "")
    _log_node_enter(rid, "validation")
    with get_db_session() as db:
        result = await aexecute_validation(
            db=db,
            question=state["user_message"],
            keywords=state.get("keywords", []),
        )
    logger.info(f"[{rid}] [GRAPH] <<< validation_node done | success={result.get('success')}, steps={len(result.get('steps', []))}")
    return {"validation_result": result}


async def aexport_node(state: AgentState) -> dict:
    """Async version of export_node."""
    rid = state.get("request_id", "")
    _log_node_enter(rid, "export", f"data_source={state.get('data_source', 'clickhouse')}")
    with get_db_session() as db:
        result = await aexport_data(
            db=db,
            question=state["user_message"],
            data_source=state.get("data_source", "clickhouse"),
            keywords=state.get("keywords", []),
        )
    logger.info(f"[{rid}] [GRAPH] <<< export_node done | success={result.get('success')}, rows={result.get('row_count', 0)}")
    return {"export_result": result}


async def ageneral_chat_node(state: AgentState) -> dict:
    """Async version of general_chat_node."""
    rid = state.get("request_id", "")
    _log_node_enter(rid, "general_chat")
    try:
        answer = await call_llm_async(
            prompt=state["user_message"],
            system_prompt=GENERAL_CHAT_SYSTEM_PROMPT,
            history=state.get("session_history", []),
            temperature=0.7,
        )
        logger.info(f"[{rid}] [GRAPH] <<< general_chat_node done | answer_len={len(answer)}")
        return {"response_text": answer, "response_type": "text"}
    except Exception as e:
        logger.error(f"Async general chat LLM call failed: {e}")
        return {
            "response_text": "抱歉，我暂时无法回答这个问题。如果你有数据查询需求，请直接告诉我要查询的指标和时间范围。",
            "response_type": "text",
        }


KNOWLEDGE_QA_SYSTEM_PROMPT = (
    "你是 Data Agent，一个大数据分析平台的智能助手。\n"
    "下面是从知识库中检索到的相关文档片段，请基于这些内容回答用户的问题。\n\n"
    "回答规则：\n"
    "1. 优先使用知识库中的内容来回答，保持准确性\n"
    "2. 用简洁、专业的中文回答\n"
    "3. 如果知识库内容不足以完整回答，可以结合你的通用知识补充，但要明确标注哪些是知识库内容、哪些是补充说明\n"
    "4. 如果知识库中完全没有相关内容，坦诚告知用户该问题暂无文档覆盖\n"
)

KNOWLEDGE_QA_FALLBACK_PROMPT = (
    "你是 Data Agent，一个大数据分析平台的智能助手。\n"
    "知识库没有检索到与这个问题相关的文档。请直接根据通用知识回答。\n"
    "用简洁、专业的中文回答，不要声称答案来自知识库。\n"
)

ACTION_KEYWORDS = {"查询", "查一下", "统计", "导出", "下载", "对比", "校验", "提取", "看一下", "帮我查", "帮我导"}
KNOWLEDGE_PRECHECK_SCORE_THRESHOLD = 0.55


def _enrich_hits_with_source(hits: list[dict], db) -> list[dict]:
    """Look up DB chunk records to attach document title/filename to hits."""
    if not hits or not db:
        return []
    chunk_ids = [h["meta_id"] for h in hits if h.get("meta_id")]
    db_chunks = meta_svc.get_chunks_by_ids(db, chunk_ids)
    chunk_map = {c.id: c for c in db_chunks}
    result: list[dict] = []
    for h in hits:
        cid = h.get("meta_id")
        db_chunk = chunk_map.get(cid)
        result.append({
            "chunk_id": cid,
            "content": h.get("content", ""),
            "score": h.get("score", 0),
            "document_title": db_chunk.document.title if db_chunk and db_chunk.document else "",
            "filename": db_chunk.document.filename if db_chunk and db_chunk.document else "",
        })
    return result


# knowledge_precheck_node 已废弃：双模式架构下由用户选择 chat_mode，
# 知识检索模式直接进入 knowledge_qa_node，无需预检查。


async def aknowledge_qa_node(state: AgentState) -> dict:
    """Async version: vector search + LLM answer generation."""
    import asyncio
    rid = state.get("request_id", "")
    question = state["user_message"]
    _log_node_enter(rid, "knowledge_qa")

    # 向量检索
    hits = await asyncio.to_thread(
        search_knowledge, question, 3, KNOWLEDGE_PRECHECK_SCORE_THRESHOLD
    )

    if not hits:
        logger.info(f"[{rid}] Knowledge QA: no hits above threshold, answering with the model")
        try:
            answer = await call_llm_async(
                prompt=question,
                system_prompt=KNOWLEDGE_QA_FALLBACK_PROMPT,
                history=state.get("session_history", []),
                temperature=0.3,
            )
            return {
                "response_text": answer,
                "response_type": "knowledge_qa",
                "intent": "knowledge_qa",
                "knowledge_chunks": [],
                "knowledge_answer": answer,
            }
        except Exception as e:
            logger.error(f"Async knowledge QA fallback LLM call failed: {e}")
            return {
                "response_text": "抱歉，知识库问答出现异常，请稍后再试。",
                "response_type": "error",
            }

    with get_db_session() as db:
        chunks = _enrich_hits_with_source(hits, db)

    for i, c in enumerate(chunks[:3], 1):
        source = c.get("document_title") or c.get("filename", "未知文档")
        content_preview = c.get("content", "")[:100].replace("\n", " ")
        logger.info(f"[{rid}] Knowledge hit {i}: source={source}, score={c.get('score', 0):.3f}, content={content_preview}...")

    # 组装上下文并调用 LLM 生成回答
    context_parts = []
    for i, c in enumerate(chunks, 1):
        source = c.get("document_title") or c.get("filename", "未知文档")
        context_parts.append(f"[片段{i} - 来源: {source}]\n{c['content']}")
    context_text = "\n\n".join(context_parts)

    prompt = (
        f"## 知识库参考内容\n\n{context_text}\n\n"
        f"## 用户问题\n\n{question}"
    )

    try:
        answer = await call_llm_async(
            prompt=prompt,
            system_prompt=KNOWLEDGE_QA_SYSTEM_PROMPT,
            history=state.get("session_history", []),
            temperature=0.3,
        )
        sources = list({c.get("document_title") or c.get("filename", "") for c in chunks})
        source_note = "（参考来源: " + "、".join(s for s in sources if s) + "）" if sources else ""
        return {
            "response_text": answer + "\n\n" + source_note if source_note else answer,
            "response_type": "knowledge_qa",
            "intent": "knowledge_qa",
            "knowledge_chunks": chunks,
            "knowledge_answer": answer,
        }
    except Exception as e:
        logger.error(f"Async knowledge QA LLM call failed: {e}")
        return {
            "response_text": "抱歉，知识库问答出现异常，请稍后再试。",
            "response_type": "error",
        }


_ERROR_PATTERNS: list[tuple[str, str]] = [
    ("Incompatible types", "查询中条件函数（if/multiIf/CASE）的分支返回了不同数据类型，系统已尝试自动修复但未成功，请简化查询条件后重试。"),
    ("Unknown identifier", "查询引用了不存在的列名，可能是表结构变更导致。请确认查询涉及的字段名称是否正确。"),
    ("Memory limit", "查询涉及的数据量过大，超出内存限制。请尝试添加更多筛选条件（如时间范围）来缩小查询范围。"),
    ("Too many simultaneous queries", "当前数据库查询繁忙，请稍后重试。"),
    ("doesn't exist", "查询引用的表不存在，可能是表名有误或表已被移除。请确认相关数据表是否可用。"),
    ("Timeout exceeded", "查询执行超时，请尝试缩小查询的时间范围或添加筛选条件。"),
]


def _translate_db_error(raw_error: str) -> str:
    """Translate raw ClickHouse/DB error messages to user-friendly Chinese text."""
    if not raw_error:
        return "未知错误"
    for pattern, friendly in _ERROR_PATTERNS:
        if pattern in raw_error:
            return friendly
    if "DB::Exception" in raw_error:
        return "数据库执行出错，请尝试换一种方式描述您的查询需求。"
    return raw_error


def response_node(state: AgentState) -> dict:
    """Build final response based on intent results.

    For sql_query: uses the explanation from SQL generation directly
    (no extra LLM call). Chart rendering is delegated to the frontend.

    Skill results already set response_text/response_type before arriving
    here, so they pass through unchanged.
    """
    rid = state.get("request_id", "")
    intent = state.get("intent", "")
    _log_node_enter(rid, "response", f"intent={intent}")
    with log_time("response_node", rid):

        # Skills, general_chat, knowledge_qa, and template_fallback already populated response fields
        if intent in ("general_chat", "knowledge_qa", "data_analysis") or intent.startswith("skill_"):
            return {}

        # template_fallback_node (or other nodes) may have already set response_text;
        # if so, pass through without overwriting.
        if state.get("response_text"):
            logger.info(f"[{rid}] [GRAPH] response_node: response_text already set, passing through")
            return {}

        if intent == "clarification":
            return {
                "response_text": state.get("clarification_question") or "请您进一步描述需要查询的数据内容。",
                "response_type": "text",
            }

        if intent == "data_validation":
            vr = state.get("validation_result", {})
            return {
                "response_text": vr.get("summary", "校验完成。"),
                "response_type": "validation",
                "response_data": {
                    "validation_type": vr.get("validation_type", ""),
                    "steps": vr.get("steps", []),
                },
            }

        if intent == "data_export":
            er = state.get("export_result", {})
            if er.get("success"):
                return {
                    "response_text": f"数据已准备就绪，共 {er.get('row_count', 0)} 条记录。",
                    "response_type": "export",
                    "response_data": {
                        "filename": er.get("filename", ""),
                        "row_count": er.get("row_count", 0),
                        "sql": er.get("sql", ""),
                    },
                }
            return {
                "response_text": f"导出失败: {_translate_db_error(er.get('error', '未知错误'))}",
                "response_type": "error",
            }

        if not state.get("query_success"):
            raw_error = state.get("query_error", "")
            return {
                "response_text": f"查询失败: {_translate_db_error(raw_error)}",
                "response_type": "error",
            }

        row_count = state.get("row_count", 0)
        explanation = state.get("sql_explanation", "")
        response_text = f"{explanation}（共 {row_count} 条数据）" if explanation else f"查询完成，共 {row_count} 条数据。"

        tmpl_result = state.get("template_match_result") or {}
        response_data: dict = {
            "sql": state.get("sql", ""),
            "explanation": explanation,
            "columns": state.get("columns", []),
            "data": state.get("data", []),
            "row_count": row_count,
        }
        if tmpl_result.get("template_id"):
            response_data["template_id"] = tmpl_result["template_id"]

        return {
            "response_text": response_text,
            "response_type": "query_result",
            "response_data": response_data,
        }


# ---- Routing ----

# route_after_precheck 已废弃：双模式架构下不再使用 precheck 路由。
# def route_after_precheck(state: AgentState) -> str:
#     """Route based on knowledge precheck result."""
#     ...


def template_fallback_node(state: AgentState) -> dict:
    """Return a friendly message when template match fails and LLM SQL generation is disabled."""
    rid = state.get("request_id", "")
    _log_node_enter(rid, "template_fallback")
    return {
        "response_text": "暂不支持该查询，请换一种方式描述您的需求，或联系管理员添加对应的查询模板。",
        "response_type": "error",
        "query_success": False,
    }


def route_after_template_match(state: AgentState) -> str:
    """Route after template match: if successful go to response, else continue to query_parse."""
    """ 旧逻辑，先注释
    if state.get("template_match_result") is not None and state.get("query_success"):
        logger.info(f"[{rid}] [GRAPH] route_after_template_match -> response (template matched & executed)")
        return "response"
    if not settings.LLM_SQL_GENERATION_ENABLED:
        logger.info(f"[{rid}] [GRAPH] route_after_template_match -> template_fallback (LLM SQL generation disabled)")
        return "template_fallback"
    logger.info(f"[{rid}] [GRAPH] route_after_template_match -> query_parse (no template match, LLM SQL enabled)")
    return "query_parse"
    """
    # 无论命中/未命中/执行失败，都去 response
    return "response"



def _create_async_skill_node(skill_name: str):
    """Return an async graph node function that delegates to the async SkillExecutor."""
    async def _anode(state: AgentState) -> dict:
        from app.skills.executor import aexecute_skill
        rid = state.get("request_id", "")
        result = await aexecute_skill(skill_name, state)
        return result
    _anode.__name__ = f"skill_{skill_name}_anode"
    return _anode


def _extract_latest_query_message_id(session_history: list[dict] | None) -> int | None:
    if not session_history:
        return None
    for msg in reversed(session_history):
        if msg.get("role") != "assistant":
            continue
        message_type = msg.get("message_type")
        extra = msg.get("extra_data")
        if not isinstance(extra, dict):
            continue
        if message_type == "analysis":
            source_id = extra.get("source_message_id")
            if isinstance(source_id, int):
                return source_id
            if isinstance(source_id, str) and source_id.isdigit():
                return int(source_id)
            return None
        if message_type == "query_result":
            mid = extra.get("message_id")
            if isinstance(mid, int):
                return mid
            if isinstance(mid, str) and mid.isdigit():
                return int(mid)
            return None
    return None


def _last_assistant_message_type(session_history: list[dict] | None) -> str | None:
    if not session_history:
        return None
    for msg in reversed(session_history):
        if msg.get("role") == "assistant":
            message_type = msg.get("message_type")
            return message_type if isinstance(message_type, str) else None
    return None


def _is_analysis_text(user_message: str) -> bool:
    text = (user_message or "").strip()
    if not text:
        return False
    keywords = ("分析", "解读", "运营建议", "建议", "为什么", "原因", "怎么看", "总结", "诊断")
    return any(k in text for k in keywords)


_QUERY_VERBS = ("查询", "查一下", "查下", "查个", "查", "统计", "拉一下", "导出", "看一下", "对比")
_DATE_PATTERNS = (
    r"\d{4}-\d{1,2}-\d{1,2}",
    r"近\d+\s*[天周月日]",
    r"上周",
    r"上个月",
    r"昨天",
    r"今天",
    r"本周",
    r"本月",
)
_FOLLOWUP_KEYWORDS = (
    "为什么",
    "原因",
    "继续",
    "细节",
    "展开",
    "深入",
    "怎么看",
    "再分析",
    "进一步",
    "具体",
    "举例",
    "解释",
    "看出",
    "还有",
    "那",
    "呢",
)
_OBVIOUS_CHITCHAT_KEYWORDS = (
    "你好",
    "您好",
    "早上好",
    "下午好",
    "晚上好",
    "嗨",
    "hi",
    "hello",
    "在吗",
    "在不在",
    "谢谢",
    "感谢",
    "辛苦",
    "拜拜",
    "再见",
    "你是谁",
    "你能做什么",
    "你会什么",
    "怎么用",
    "帮助",
    "help",
    "讲个笑话",
    "厉害",
    "牛",
)


def _is_strong_query_signal(user_message: str) -> bool:
    text = (user_message or "").strip()
    if not text:
        return False
    has_verb = any(v in text for v in _QUERY_VERBS)
    has_date = any(re.search(p, text) for p in _DATE_PATTERNS)
    return has_verb and has_date


def _should_treat_as_analysis_followup(user_message: str, data_type: str) -> bool:
    if data_type == "new_query_request":
        return False
    if _is_strong_query_signal(user_message):
        return False
    text = (user_message or "").strip()
    if not text:
        return False
    if any(k in text for k in _FOLLOWUP_KEYWORDS):
        return True
    return len(text) <= 20 and not any(v in text for v in _QUERY_VERBS)


def _is_obvious_chitchat(user_message: str) -> bool:
    text = (user_message or "").strip().lower()
    if not text:
        return False
    if len(text) > 15:
        return False
    if any(k in text for k in ("分析", "解读", "建议", "为什么", "原因", "展开", "继续")):
        return False
    return any(k.lower() in text for k in _OBVIOUS_CHITCHAT_KEYWORDS)


async def adispatch_node(state: AgentState) -> dict:
    """Deterministic dispatcher for analysis mode."""
    rid = state.get("request_id", "")
    user_message = state.get("user_message", "")
    data_type = state.get("data_type") or ""
    source_message_id = state.get("source_message_id")
    _log_node_enter(rid, "dispatch")

    if data_type == "analysis_request" or state.get("analysis_request") or source_message_id:
        logger.info(f"[{rid}] [GRAPH] dispatch -> data_analysis (explicit request)")
        return {
            "dispatch_target": "data_analysis",
            "intent": "data_analysis",
        }

    if data_type == "new_query_request":
        logger.info(f"[{rid}] [GRAPH] dispatch -> template_match (explicit new query request)")
        return {"dispatch_target": "metric_query", "intent": "sql_query"}

    if _is_obvious_chitchat(user_message):
        logger.info(f"[{rid}] [GRAPH] dispatch -> general_chat (obvious chitchat)")
        return {"dispatch_target": "general_chat", "intent": "general_chat"}

    if state.get("chat_mode", "analysis") != "knowledge":
        command = _parse_skill_command(user_message)
        if command:
            skill_name, skill_input = command
            active_skills = {skill.name: skill for skill in _get_active_skills()}
            if skill_name in active_skills:
                node_name = f"skill_{skill_name}"
                logger.info(f"[{rid}] [GRAPH] dispatch -> {node_name} (slash command)")
                return {
                    "dispatch_target": node_name,
                    "intent": node_name,
                    "user_message": skill_input,
                }
            available = "、".join(f"/{name}" for name in active_skills) or "当前没有已启用的技能"
            logger.info(f"[{rid}] [GRAPH] dispatch -> response (unknown skill {skill_name})")
            return {
                "dispatch_target": "response",
                "intent": "skill_unknown",
                "response_text": f"没有名为 {skill_name} 的技能。可用技能：{available}",
                "response_type": "text",
            }

    if _last_assistant_message_type(state.get("session_history")) == "analysis":
        if _should_treat_as_analysis_followup(user_message, data_type):
            resolved_mid = _extract_latest_query_message_id(state.get("session_history"))
            if resolved_mid:
                logger.info(f"[{rid}] [GRAPH] dispatch -> data_analysis (followup), source_message_id={resolved_mid}")
                return {
                    "dispatch_target": "data_analysis",
                    "source_message_id": resolved_mid,
                    "followup": True,
                    "intent": "data_analysis",
                }

    if _is_analysis_text(user_message):
        resolved_mid = _extract_latest_query_message_id(state.get("session_history"))
        if resolved_mid:
            logger.info(f"[{rid}] [GRAPH] dispatch -> data_analysis (auto), source_message_id={resolved_mid}")
            return {
                "dispatch_target": "data_analysis",
                "source_message_id": resolved_mid,
                "intent": "data_analysis",
            }

    logger.info(f"[{rid}] [GRAPH] dispatch -> metric_query (fallback)")
    return {"dispatch_target": "metric_query", "intent": "sql_query"}


# ---------------------------------------------------------------------------
# Async graph (异步执行图编排流程)
# ---------------------------------------------------------------------------

_compiled_async_graph = None

# 对agent进行编排，graph执行agent的重要调用入口
def build_async_agent_graph() -> StateGraph:
    """Construct the async LangGraph workflow using async node functions.

    All nodes are async, allowing LangGraph's ainvoke() to drive them as
    coroutines without blocking the event loop.  Topology mirrors sync graph.
    """
    graph = StateGraph(AgentState)

    # Built-in async nodes
    graph.add_node("intent", aintent_node)
    graph.add_node("dispatch", adispatch_node)
    graph.add_node("metric_query", ametric_query_node)
    graph.add_node("data_analysis", adata_analysis_node)
    graph.add_node("query_parse", aquery_parse_node)
    graph.add_node("semantic_resolve", asemantic_resolve_node)
    graph.add_node("sql_query", asql_query_node)
    graph.add_node("validation", avalidation_node)
    graph.add_node("export", aexport_node)
    graph.add_node("knowledge_qa", aknowledge_qa_node)
    graph.add_node("general_chat", ageneral_chat_node)
    graph.add_node("response", response_node)
    graph.add_node("template_fallback", template_fallback_node)

    # Dynamically add async skill nodes
    skill_node_names: list[str] = []
    try:
        from app.skills.registry import get_skill_registry
        for skill in get_skill_registry().get_active_skills():
            node_name = f"skill_{skill.name}"
            graph.add_node(node_name, _create_async_skill_node(skill.name))
            skill_node_names.append(node_name)
            logger.info(f"Added async skill node: {node_name}")
    except Exception as e:
        logger.warning(f"Failed to load async skill nodes: {e}")

    # 双模式路由：知识检索直达 knowledge_qa；分析模式进入 dispatch 再分发。
    def _route_by_chat_mode(state: AgentState) -> str:
        mode = state.get("chat_mode", "analysis")
        if mode == "knowledge":
            return "knowledge_qa"
        return "dispatch"

    def _route_by_dispatch(state: AgentState) -> str:
        return state.get("dispatch_target", "metric_query")

    graph.add_conditional_edges(START, _route_by_chat_mode, {
        "knowledge_qa": "knowledge_qa",
        "dispatch": "dispatch",
    })

    # knowledge 模式：knowledge_qa -> response
    graph.add_edge("knowledge_qa", "response")

    dispatch_routes = {
        "metric_query": "metric_query",
        "data_analysis": "data_analysis",
        "general_chat": "general_chat",
        "response": "response",
    }
    for node_name in skill_node_names:
        dispatch_routes[node_name] = node_name
    graph.add_conditional_edges("dispatch", _route_by_dispatch, dispatch_routes)

    # analysis 模式：dispatch后的节点 -> response
    graph.add_edge("metric_query", "response")
    graph.add_edge("data_analysis", "response")
    graph.add_edge("general_chat", "response")
    for node_name in skill_node_names:
        graph.add_edge(node_name, "response")

    graph.add_edge("response", END)

    return graph

# 初始化，并获取已排编agent链路
def get_async_agent_graph():
    global _compiled_async_graph
    if _compiled_async_graph is None:
        graph = build_async_agent_graph()
        _compiled_async_graph = graph.compile()
    return _compiled_async_graph


def rebuild_async_agent_graph():
    """Force an async graph rebuild (e.g. after skill enable/disable)."""
    global _compiled_async_graph
    _compiled_async_graph = None
    return get_async_agent_graph()


async def async_run_agent(
    user_message: str,
    session_id: str = "",
    session_history: list[dict] | None = None,
    request_id: str = "",
    data_source: str = "clickhouse",
    user_config: dict | None = None,
    chat_mode: str = "analysis",
    data_type: str = "",
    source_message_id: int | None = None,
    analysis_request: bool = False,
) -> dict:
    """异步运行完整的代理管道。

    使用ainvoke（），以便所有LLM调用yield control返回事件循环，允许单个工作器处理多个并发请求。
    """
    normalized_data_source = data_source or settings.DEFAULT_DATA_SOURCE

    logger.info(f"[{request_id}] [会话] 开始处理 | data_source={normalized_data_source}")
    graph = get_async_agent_graph()

    # Datart 用户库不属于当前版本。查不到用户时按本地用户继续，知识检索和问数都不再被拦住。
    if not user_config or not user_config.get("user"):
        logger.info(f"[{request_id}] 未找到外部用户信息，按本地用户继续")
        user_config = {
            "user": {"id": "local", "username": "local", "name": "开发者", "active": True},
            "is_super_admin": False,
            "division_scope": "all",
            "game_scope": "all",
            "channel_group_scope": "all",
            "divisions": [],
            "games": [],
            "channel_groups": [],
        }
    
    initial_state: AgentState = {
        "user_message": user_message,
        "session_id": session_id,
        "session_history": session_history or [],
        "request_id": request_id,
        "data_source": normalized_data_source,
        "user_config": user_config or {},
        "chat_mode": chat_mode,
        "data_type": data_type,
        "source_message_id": source_message_id,
        "analysis_request": analysis_request,
    }

    with _tracer.start_as_current_span("agent.execute") as span:
        span.set_attribute("agent.request_id", request_id)
        span.set_attribute("agent.data_source", normalized_data_source)
        span.set_attribute("agent.message_length", len(user_message))
        result = await graph.ainvoke(initial_state)
        span.set_attribute("agent.intent", result.get("intent", ""))
        span.set_attribute("agent.response_type", result.get("response_type", ""))

    logger.info(
        f"[{request_id}] [会话] 处理完成"
        f" | intent={result.get('intent')} | response_type={result.get('response_type')}"
        f" | query_success={result.get('query_success', 'N/A')}"
    )
    return result
