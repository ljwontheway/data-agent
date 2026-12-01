"""Unified RAG retrieval service.

Provides semantic search across three vector collections
(tables, SQL examples, glossary) with MySQL look-back for full
metadata, keyword fallback, and relevance-based deduplication.

The vector backend is selected via ``settings.VECTOR_STORE_TYPE``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.orm import Session
from loguru import logger

from app.agent.llm import get_embedding
from app.db.vector_store import (
    COLLECTION_TABLES,
    COLLECTION_SQL_EXAMPLES,
    COLLECTION_GLOSSARY,
    search_vectors,
)
from app.metadata import service as meta_svc
from app.metadata.models import TableMeta, SQLExample, BusinessGlossary
from app.metadata.service import parse_related_table_ids


@dataclass
class RAGContext:
    """Aggregated context returned by the RAG retriever."""

    schema_info: str = ""
    few_shot_examples: str = ""
    glossary_context: str = ""
    matched_table_ids: list[int] = field(default_factory=list)
    matched_sql_ids: list[int] = field(default_factory=list)
    matched_glossary_ids: list[int] = field(default_factory=list)


def _search_collection_safe(
    collection_name: str,
    query_vector: list[float],
    top_k: int,
    data_source_id: int | None = None,
) -> list[dict]:
    """Search vector store with graceful degradation on failure."""
    try:
        return search_vectors(
            collection_name, query_vector, top_k=top_k, data_source_id=data_source_id,
        )
    except Exception as e:
        logger.warning(f"Vector search failed for {collection_name}: {e}")
        return []


def _keyword_fallback_tables(
    db: Session,
    keywords: list[str],
    data_source_id: int | None = None,
) -> list[TableMeta]:
    """Keyword-based table search as fallback when vector store is unavailable."""
    tables: list[TableMeta] = []
    seen: set[int] = set()
    for kw in keywords:
        for t in meta_svc.search_tables_by_keyword(db, kw, data_source_id=data_source_id):
            if t.id not in seen:
                tables.append(t)
                seen.add(t.id)
    return tables


def _keyword_fallback_examples(db: Session, limit: int = 5) -> list[SQLExample]:
    """Direct listing fallback for SQL examples."""
    return meta_svc.list_sql_examples(db, verified_only=True)[:limit]


def _build_schema_text(tables: list[TableMeta]) -> str:
    table_map = {t.id: t for t in tables}
    parts: list[str] = []
    for t in tables:
        related_ids = parse_related_table_ids(t)
        related_names = []
        for rid in related_ids:
            rt = table_map.get(rid)
            if rt:
                related_names.append(
                    f"{rt.schema_name}.{rt.table_name} ({rt.table_name_cn})"
                )
        parts.append(meta_svc.build_table_ddl_text(t, related_names=related_names or None))
    return "\n\n".join(parts)


def _build_few_shot_text(examples: list[SQLExample]) -> str:
    if not examples:
        return "暂无相似 SQL 示例。"
    parts = []
    for ex in examples:
        parts.append(f"问题: {ex.question}\nSQL: {ex.sql}")
    return "\n\n".join(parts)


def _build_glossary_text(entries: list[BusinessGlossary]) -> str:
    if not entries:
        return ""
    parts = []
    for g in entries:
        parts.append(f"- {g.term} → {g.mapped_field}（{g.description}）")
    return "\n".join(parts)


def _ensure_keywords(question: str, keywords: list[str]) -> list[str]:
    """当 keywords 为空时，从问题中提取常见业务关键词作为 fallback。"""
    if keywords:
        return keywords
    # 常见业务词，用于在中文问题中匹配
    candidates = [
        "注册", "付费", "支付", "充值", "用户", "渠道", "游戏", "账号",
        "留存", "活跃", "DAU", "MAU", "收入", "订单", "转化",
    ]
    found = [c for c in candidates if c in question]
    # 同义词扩展：付费↔支付，便于匹配表名/描述
    if "付费" in found and "支付" not in found:
        found.append("支付")
    if "支付" in found and "付费" not in found:
        found.append("付费")
    return found[:10]  # 最多取 10 个


def retrieve_context(
    question: str,
    keywords: list[str],
    db: Session,
    table_top_k: int = 15,
    sql_top_k: int = 3,
    glossary_top_k: int = 5,
    data_source_id: int | None = None,
) -> RAGContext:
    """Main RAG entry point: embed question, search 3 collections, look up MySQL, assemble context.

    When *data_source_id* is provided, table vector search is filtered to
    only return tables belonging to that data source.
    """
    ctx = RAGContext()
    keywords = _ensure_keywords(question, keywords)

    try:
        query_vector = get_embedding(question)
    except Exception as e:
        logger.error(f"Embedding failed, falling back to keyword search: {e}")
        return _fallback_context(db, keywords, data_source_id=data_source_id)

    table_hits = _search_collection_safe(
        COLLECTION_TABLES, query_vector, table_top_k, data_source_id=data_source_id,
    )
    sql_hits = _search_collection_safe(COLLECTION_SQL_EXAMPLES, query_vector, sql_top_k)
    glossary_hits = _search_collection_safe(COLLECTION_GLOSSARY, query_vector, glossary_top_k)

    # 详细日志：打印向量搜索的相似度分数
    if table_hits:
        top_table_scores = [f"{h.get('meta_id')}:{h.get('score', 0):.3f}" for h in table_hits[:5]]
        logger.info(f"[RAG] Table vector search top scores: {top_table_scores}")
    if sql_hits:
        top_sql_scores = [f"{h.get('meta_id')}:{h.get('score', 0):.3f}" for h in sql_hits[:3]]
        logger.info(f"[RAG] SQL vector search top scores: {top_sql_scores}")
    if glossary_hits:
        top_glossary_scores = [f"{h.get('meta_id')}:{h.get('score', 0):.3f}" for h in glossary_hits[:5]]
        logger.info(f"[RAG] Glossary vector search top scores: {top_glossary_scores}")

    table_ids = _dedupe_ids(table_hits)
    table_ids = [tid for tid in table_ids if tid is not None and tid > 0]
    sql_ids = _dedupe_ids(sql_hits)
    glossary_ids = _dedupe_ids(glossary_hits)

    tables = _fetch_tables_by_ids(db, table_ids)
    if not tables and keywords:
        logger.info("No semantic table hits, falling back to keyword search")
        tables = _keyword_fallback_tables(db, keywords, data_source_id=data_source_id)
    if not tables:
        tables = meta_svc.list_tables(db, data_source_id=data_source_id)[:20]
        logger.warning("No tables matched at all, using first 20 as fallback")

    # Auto-expand: pull in related dimension tables
    current_ids = [t.id for t in tables]
    related_tables = meta_svc.get_related_tables(db, current_ids)
    if related_tables:
        logger.info(f"Auto-expanded {len(related_tables)} related dimension tables")
        tables.extend(related_tables)

    sql_examples = _fetch_sql_examples_by_ids(db, sql_ids)
    if not sql_examples:
        sql_examples = _keyword_fallback_examples(db)

    glossary_entries = _fetch_glossary_by_ids(db, glossary_ids)

    ctx.schema_info = _build_schema_text(tables)
    ctx.few_shot_examples = _build_few_shot_text(sql_examples)
    ctx.glossary_context = _build_glossary_text(glossary_entries)
    ctx.matched_table_ids = [t.id for t in tables]
    ctx.matched_sql_ids = [e.id for e in sql_examples]
    ctx.matched_glossary_ids = [g.id for g in glossary_entries]

    # 详细日志：打印匹配到的表、SQL示例、业务词典
    logger.info(
        f"RAG retrieved {len(tables)} tables, {len(sql_examples)} SQL examples, "
        f"{len(glossary_entries)} glossary entries"
    )
    if tables:
        table_names = [f"{t.schema_name}.{t.table_name}({t.table_name_cn})" for t in tables[:10]]
        logger.info(f"[RAG] Matched tables: {table_names}" + (f" ... and {len(tables) - 10} more" if len(tables) > 10 else ""))
    if sql_examples:
        sql_questions = [f"[id={e.id}] {e.question[:50]}..." if len(e.question) > 50 else f"[id={e.id}] {e.question}" for e in sql_examples]
        logger.info(f"[RAG] Matched SQL examples: {sql_questions}")
    if glossary_entries:
        glossary_terms = [f"{g.term} -> {g.mapped_field}" for g in glossary_entries]
        logger.info(f"[RAG] Matched glossary: {glossary_terms}")
    return ctx


def _fallback_context(
    db: Session,
    keywords: list[str],
    data_source_id: int | None = None,
) -> RAGContext:
    """Pure keyword-based fallback when embedding/vector store is entirely unavailable."""
    tables = _keyword_fallback_tables(db, keywords, data_source_id=data_source_id)
    if not tables:
        tables = meta_svc.list_tables(db, data_source_id=data_source_id)[:20]

    current_ids = [t.id for t in tables]
    related_tables = meta_svc.get_related_tables(db, current_ids)
    if related_tables:
        tables.extend(related_tables)

    sql_examples = _keyword_fallback_examples(db)
    glossary_entries = meta_svc.list_glossary(db)

    return RAGContext(
        schema_info=_build_schema_text(tables),
        few_shot_examples=_build_few_shot_text(sql_examples),
        glossary_context=_build_glossary_text(glossary_entries),
        matched_table_ids=[t.id for t in tables],
        matched_sql_ids=[e.id for e in sql_examples],
        matched_glossary_ids=[g.id for g in glossary_entries],
    )


def _dedupe_ids(hits: list[dict]) -> list[int]:
    """Extract unique meta_ids preserving relevance order."""
    seen: set[int] = set()
    ids: list[int] = []
    for h in hits:
        mid = h.get("meta_id")
        if mid is not None and mid not in seen:
            ids.append(mid)
            seen.add(mid)
    return ids


def _fetch_tables_by_ids(db: Session, ids: list[int]) -> list[TableMeta]:
    if not ids:
        return []
    from sqlalchemy.orm import joinedload
    tables = (
        db.query(TableMeta)
        .options(joinedload(TableMeta.columns))
        .filter(TableMeta.id.in_(ids), TableMeta.is_active == True)
        .all()
    )
    id_order = {tid: i for i, tid in enumerate(ids)}
    tables.sort(key=lambda t: id_order.get(t.id, 999))
    return tables


def _fetch_sql_examples_by_ids(db: Session, ids: list[int]) -> list[SQLExample]:
    if not ids:
        return []
    examples = (
        db.query(SQLExample)
        .filter(SQLExample.id.in_(ids))
        .all()
    )
    id_order = {eid: i for i, eid in enumerate(ids)}
    examples.sort(key=lambda e: id_order.get(e.id, 999))
    return examples


def _fetch_glossary_by_ids(db: Session, ids: list[int]) -> list[BusinessGlossary]:
    if not ids:
        return []
    entries = (
        db.query(BusinessGlossary)
        .filter(BusinessGlossary.id.in_(ids))
        .all()
    )
    id_order = {gid: i for i, gid in enumerate(ids)}
    entries.sort(key=lambda g: id_order.get(g.id, 999))
    return entries
