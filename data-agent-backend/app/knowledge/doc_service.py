"""Knowledge document lifecycle: upload → chunk → vectorise → search.

Orchestrates chunking, MySQL persistence, and vector-store sync
for uploaded knowledge-base documents.
"""

from __future__ import annotations

from sqlalchemy.orm import Session
from loguru import logger

from app.agent.llm import get_embedding
from app.db.vector_store import (
    COLLECTION_DOCUMENTS,
    upsert_vector,
    search_vectors,
    delete_by_meta_id,
)
from app.knowledge.chunker import chunk_markdown, chunk_plain_text, TextChunk
from app.metadata import service as meta_svc
from app.metadata.models import KnowledgeDocument, DocumentChunk


def ingest_document(
    db: Session,
    filename: str,
    content: str,
    title: str = "",
    category: str = "",
    chunk_size: int = 512,
    chunk_overlap: int = 64,
) -> KnowledgeDocument:
    """Parse, chunk, persist, and vectorise an uploaded document.

    Returns the created KnowledgeDocument with chunks populated.
    """
    file_type = _detect_file_type(filename)
    if file_type == "md":
        text_chunks = chunk_markdown(content, chunk_size, chunk_overlap)
    else:
        text_chunks = chunk_plain_text(content, chunk_size, chunk_overlap)

    if not text_chunks:
        raise ValueError("文档内容为空或无法切分为有效片段")

    doc = meta_svc.create_knowledge_document(
        db,
        filename=filename,
        file_type=file_type,
        title=title or _extract_title(content, filename),
        category=category,
        chunk_count=len(text_chunks),
        char_count=sum(c.char_count for c in text_chunks),
    )

    chunk_dicts = [
        {"chunk_index": tc.index, "content": tc.content, "char_count": tc.char_count}
        for tc in text_chunks
    ]
    db_chunks = meta_svc.create_document_chunks(db, doc.id, chunk_dicts)

    vectorised = 0
    for chunk in db_chunks:
        try:
            _vectorise_chunk(chunk, doc)
            vectorised += 1
        except Exception as e:
            logger.warning(f"Vectorise chunk {chunk.id} failed: {e}")

    logger.info(
        f"Ingested document '{filename}': {len(db_chunks)} chunks, "
        f"{vectorised} vectorised"
    )
    return doc


def delete_document_vectors(doc_id: int, db: Session):
    """Remove all vector entries for a document's chunks."""
    doc = meta_svc.get_knowledge_document(db, doc_id)
    if not doc:
        return
    for chunk in doc.chunks:
        try:
            delete_by_meta_id(COLLECTION_DOCUMENTS, chunk.id)
        except Exception as e:
            logger.warning(f"Delete vector for chunk {chunk.id} failed: {e}")


def search_knowledge(
    question: str,
    top_k: int = 5,
    score_threshold: float = 0.35,
) -> list[dict]:
    """Semantic search over the knowledge document vector collection.

    Returns list of {chunk_id, content, score}.
    """
    try:
        query_vector = get_embedding(question)
    except Exception as e:
        logger.error(f"Embedding failed for knowledge search: {e}")
        return []

    hits = search_vectors(COLLECTION_DOCUMENTS, query_vector, top_k=top_k)
    return [
        h for h in hits
        if h.get("score", 0) >= score_threshold
    ]


def rebuild_document_vectors(db: Session):
    """Re-vectorise all active document chunks (used in full sync)."""
    docs = db.query(KnowledgeDocument).filter(KnowledgeDocument.is_active == True).all()
    total = 0
    for doc in docs:
        chunks = (
            db.query(DocumentChunk)
            .filter(DocumentChunk.document_id == doc.id)
            .all()
        )
        for chunk in chunks:
            try:
                _vectorise_chunk(chunk, doc)
                total += 1
            except Exception as e:
                logger.warning(f"Rebuild vector for chunk {chunk.id} failed: {e}")
    logger.info(f"Rebuilt {total} document chunk vectors")


def _vectorise_chunk(chunk: DocumentChunk, doc: KnowledgeDocument):
    """Embed a single chunk and upsert into the vector store."""
    prefix = f"[{doc.title or doc.filename}]"
    if doc.category:
        prefix += f" [{doc.category}]"
    text_for_embedding = f"{prefix}\n{chunk.content}"

    embedding = get_embedding(text_for_embedding)
    upsert_vector(
        COLLECTION_DOCUMENTS,
        meta_id=chunk.id,
        content=text_for_embedding[:8192],
        embedding=embedding,
    )


def _detect_file_type(filename: str) -> str:
    lower = filename.lower()
    if lower.endswith(".md") or lower.endswith(".markdown"):
        return "md"
    return "txt"


def _extract_title(content: str, filename: str) -> str:
    """Try to extract title from Markdown first heading, else use filename."""
    for line in content.split("\n"):
        stripped = line.strip()
        if stripped.startswith("# ") and not stripped.startswith("##"):
            return stripped.lstrip("# ").strip()
    stem = filename.rsplit(".", 1)[0] if "." in filename else filename
    return stem
