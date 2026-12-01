"""Metadata retrieval tool: fetch relevant table schemas for prompt injection.

Supports two modes:
  1. Semantic search via vector store (primary) — see rag_retriever.py
  2. Keyword LIKE search (fallback)

This module is kept for backward compatibility; the main RAG
flow now goes through rag_retriever.retrieve_context().
"""

from typing import Optional

from sqlalchemy.orm import Session
from loguru import logger

from app.metadata import service as meta_svc
from app.metadata.models import TableMeta, MetricDefinition, SQLExample
from app.agent.llm import get_embedding
from app.db.vector_store import (
    COLLECTION_TABLES,
    COLLECTION_SQL_EXAMPLES,
    COLLECTION_GLOSSARY,
    search_vectors,
)


def _semantic_table_ids(question: str, top_k: int = 5) -> list[int]:
    """Retrieve table IDs via Milvus semantic search."""
    try:
        vec = get_embedding(question)
        hits = search_vectors(COLLECTION_TABLES, vec, top_k=top_k)
        return [h["meta_id"] for h in hits if h.get("meta_id") and h["meta_id"] > 0]
    except Exception as e:
        logger.warning(f"Semantic table search failed: {e}")
        return []


def _semantic_sql_ids(question: str, top_k: int = 5) -> list[int]:
    """Retrieve SQL example IDs via Milvus semantic search."""
    try:
        vec = get_embedding(question)
        hits = search_vectors(COLLECTION_SQL_EXAMPLES, vec, top_k=top_k)
        return [h["meta_id"] for h in hits if h.get("meta_id")]
    except Exception as e:
        logger.warning(f"Semantic SQL example search failed: {e}")
        return []


def get_schema_context(
    db: Session,
    keywords: list[str],
    data_source_id: Optional[int] = None,
    question: str = "",
) -> str:
    """Search metadata and build schema context for LLM prompts.

    Primary: semantic search via Milvus.
    Fallback: keyword LIKE search via MySQL.
    """
    tables: list[TableMeta] = []
    seen_ids: set[int] = set()

    if question:
        semantic_ids = _semantic_table_ids(question)
        if semantic_ids:
            from sqlalchemy.orm import joinedload
            sem_tables = (
                db.query(TableMeta)
                .options(joinedload(TableMeta.columns))
                .filter(TableMeta.id.in_(semantic_ids), TableMeta.is_active == True)
                .all()
            )
            id_order = {tid: i for i, tid in enumerate(semantic_ids)}
            sem_tables.sort(key=lambda t: id_order.get(t.id, 999))
            for t in sem_tables:
                if t.id not in seen_ids:
                    tables.append(t)
                    seen_ids.add(t.id)

    for kw in keywords:
        found = meta_svc.search_tables_by_keyword(db, kw)
        for t in found:
            if t.id not in seen_ids:
                tables.append(t)
                seen_ids.add(t.id)

    if data_source_id:
        ds_tables = meta_svc.list_tables(db, data_source_id=data_source_id)
        for t in ds_tables:
            if t.id not in seen_ids:
                tables.append(t)
                seen_ids.add(t.id)

    if not tables:
        tables = meta_svc.list_tables(db)[:20]
        logger.warning("No tables matched, using first 20 tables as fallback")

    # Auto-expand related dimension tables
    current_ids = [t.id for t in tables]
    related_tables = meta_svc.get_related_tables(db, current_ids)
    if related_tables:
        tables.extend(related_tables)

    table_map = {t.id: t for t in tables}
    ddl_parts = []
    for t in tables:
        from app.metadata.service import parse_related_table_ids
        related_ids = parse_related_table_ids(t)
        related_names = []
        for rid in related_ids:
            rt = table_map.get(rid)
            if rt:
                related_names.append(f"{rt.schema_name}.{rt.table_name} ({rt.table_name_cn})")
        ddl_parts.append(meta_svc.build_table_ddl_text(t, related_names=related_names or None))
    return "\n\n".join(ddl_parts)


def get_metric_context(db: Session, keywords: list[str]) -> str:
    """Search metric definitions and build context."""
    metrics: list[MetricDefinition] = []
    seen_ids: set[int] = set()

    for kw in keywords:
        found = meta_svc.search_metrics(db, kw)
        for m in found:
            if m.id not in seen_ids:
                metrics.append(m)
                seen_ids.add(m.id)

    if not metrics:
        return "暂无相关指标定义。"

    parts = []
    for m in metrics:
        parts.append(
            f"- 指标: {m.name} ({m.name_cn})\n"
            f"  描述: {m.description}\n"
            f"  计算表达式: {m.sql_expression}"
        )
    return "\n".join(parts)


def get_few_shot_examples(
    db: Session,
    question: str = "",
    limit: int = 5,
) -> str:
    """Get curated NL-to-SQL examples for few-shot prompting.

    Primary: semantic search for examples most similar to the question.
    Fallback: first N verified examples.
    """
    if question:
        semantic_ids = _semantic_sql_ids(question, top_k=limit)
        if semantic_ids:
            examples = (
                db.query(SQLExample)
                .filter(SQLExample.id.in_(semantic_ids))
                .all()
            )
            id_order = {eid: i for i, eid in enumerate(semantic_ids)}
            examples.sort(key=lambda e: id_order.get(e.id, 999))
            if examples:
                return "\n\n".join(
                    f"问题: {ex.question}\nSQL: {ex.sql}" for ex in examples
                )

    examples = meta_svc.list_sql_examples(db, verified_only=True)
    if not examples:
        return "暂无SQL示例。"

    parts = []
    for ex in examples[:limit]:
        parts.append(f"问题: {ex.question}\nSQL: {ex.sql}")
    return "\n\n".join(parts)
