"""Knowledge document management API routes.

Provides endpoints for uploading, listing, viewing, and deleting
knowledge-base documents used for RAG Q&A.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form
from pydantic import BaseModel
from sqlalchemy.orm import Session
from loguru import logger

from app.db.mysql import get_db
from app.api.middleware.auth import get_current_user
from app.metadata import service as meta_svc
from app.knowledge.doc_service import ingest_document, delete_document_vectors

router = APIRouter(prefix="/knowledge", tags=["Knowledge"])


class DocumentOut(BaseModel):
    id: int
    filename: str
    file_type: str
    title: str
    category: str
    chunk_count: int
    char_count: int
    is_active: bool
    created_at: str

    model_config = {"from_attributes": True}


@router.post("/documents/upload")
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(""),
    category: str = Form(""),
    chunk_size: int = Form(512),
    chunk_overlap: int = Form(64),
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Upload a .md or .txt file to the knowledge base.

    The file is parsed, chunked, and vectorised automatically.
    """
    filename = file.filename or "untitled.txt"
    lower = filename.lower()
    if not (lower.endswith(".md") or lower.endswith(".markdown") or lower.endswith(".txt")):
        raise HTTPException(status_code=400, detail="仅支持 .md 和 .txt 格式的文档")

    content_bytes = await file.read()
    if not content_bytes:
        raise HTTPException(status_code=400, detail="文件内容为空")

    for encoding in ("utf-8", "utf-8-sig", "gbk", "gb2312"):
        try:
            content = content_bytes.decode(encoding)
            break
        except (UnicodeDecodeError, LookupError):
            continue
    else:
        raise HTTPException(status_code=400, detail="文件编码无法识别，请使用 UTF-8 编码")

    try:
        doc = ingest_document(
            db=db,
            filename=filename,
            content=content,
            title=title,
            category=category,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Document ingest failed: {e}")
        raise HTTPException(status_code=500, detail=f"文档处理失败: {e}")

    return {
        "id": doc.id,
        "filename": doc.filename,
        "title": doc.title,
        "chunk_count": doc.chunk_count,
        "char_count": doc.char_count,
    }


@router.get("/documents")
async def list_documents(
    category: Optional[str] = None,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """List all active knowledge documents."""
    docs = meta_svc.list_knowledge_documents(db, category=category or "")
    return [
        {
            "id": d.id,
            "filename": d.filename,
            "file_type": d.file_type,
            "title": d.title,
            "category": d.category,
            "chunk_count": d.chunk_count,
            "char_count": d.char_count,
            "created_at": d.created_at.isoformat() if d.created_at else "",
        }
        for d in docs
    ]


@router.get("/documents/{doc_id}")
async def get_document_detail(
    doc_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Get document detail with all chunks."""
    doc = meta_svc.get_knowledge_document(db, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail="文档不存在")
    return {
        "id": doc.id,
        "filename": doc.filename,
        "file_type": doc.file_type,
        "title": doc.title,
        "category": doc.category,
        "chunk_count": doc.chunk_count,
        "char_count": doc.char_count,
        "created_at": doc.created_at.isoformat() if doc.created_at else "",
        "chunks": [
            {
                "id": c.id,
                "chunk_index": c.chunk_index,
                "content": c.content,
                "char_count": c.char_count,
            }
            for c in sorted(doc.chunks, key=lambda x: x.chunk_index)
        ],
    }


@router.delete("/documents/{doc_id}")
async def delete_document(
    doc_id: int,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Delete a knowledge document and its vectors."""
    delete_document_vectors(doc_id, db)
    if not meta_svc.delete_knowledge_document(db, doc_id):
        raise HTTPException(status_code=404, detail="文档不存在")
    return {"status": "ok"}


@router.post("/sync-vectors")
async def sync_document_vectors(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Rebuild all knowledge document vectors."""
    try:
        from app.metadata.vector_sync import sync_all_documents
        sync_all_documents(db)
        return {"status": "ok", "message": "文档向量同步完成"}
    except Exception as e:
        logger.error(f"Document vector sync failed: {e}")
        raise HTTPException(status_code=500, detail=f"同步失败: {e}")
