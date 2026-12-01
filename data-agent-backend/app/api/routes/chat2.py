"""Chat API routes: conversation management and agent invocation."""

import json
import time
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.db.mysql import get_db, get_db_session, _safe_close
from app.api.middleware.auth import get_current_user
from app.metadata.service import (
    create_session, get_session, list_sessions,
    add_message, get_session_messages,
)
from app.utils.timer import log_time, generate_request_id
from app.tracing import get_tracer
from app.metrics import chat_requests_total, chat_duration_seconds
from app.config import settings
from app.services.user_config import get_user_config
from app.services.query_cache import save_query_result



_tracer = get_tracer(__name__)

router = APIRouter(prefix="/chat2", tags=["Chat2"])
MAX_STORED_RESULT_ROWS = 100
MAX_STORED_EXTRA_CHARS = 60000


class ChatRequest(BaseModel):
    message: str
    session_id: Optional[str] = None
    data_source: Optional[str] = None
    chat_mode: Optional[str] = "analysis"  # "analysis" 数据分析 | "knowledge" 知识检索
    data_type: Optional[str] = None  # analysis_request / new_query_request
    data: Optional[list[str]] = None
    source_message_id: Optional[int] = None


class ChatResponse(BaseModel):
    session_id: str
    message_id: int = 0
    response_text: str
    response_type: str
    data: Optional[dict] = None


class SessionListItem(BaseModel):
    session_id: str
    title: str
    created_at: str
    updated_at: str


@router.post("/send", response_model=ChatResponse)
async def send_message(
    req: ChatRequest,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Send a message and get agent response."""
    from app.agent.graph import async_run_agent

    request_id = generate_request_id()
    logger.info(f"[TIMING] [{request_id}] ========== 新建请求: {req.message[:80]} ==========")
    start_ts = time.perf_counter()

    with _tracer.start_as_current_span("chat.send_message") as span:
        span.set_attribute("chat.request_id", request_id)
        data_source = req.data_source or settings.DEFAULT_DATA_SOURCE
        span.set_attribute("chat.data_source", data_source)
        span.set_attribute("chat.message_length", len(req.message))

        try:
            # 查找会话历史记录
            with log_time("session_and_history", request_id):
                if req.session_id:
                    session = get_session(db, req.session_id)
                    if not session:
                        raise HTTPException(status_code=404, detail="会话不存在")
                else:
                    sid = str(uuid.uuid4())[:16]
                    session = create_session(db, session_id=sid, user_id=user.get("user_id", ""))

                span.set_attribute("chat.session_id", session.session_id)

                # 查询当前轮提交前的历史消息，避免将本轮用户消息混入session_history（注意：倒序，从最新到旧）
                history_msgs = get_session_messages(db, session.id, limit=40)

                # Cache values before closing the session
                session_pk = session.id
                session_sid = session.session_id
                history_count = len(history_msgs)

                add_message(db, session.id, role="user", content=req.message)

                history_snapshots: list[dict] = []
                for msg in history_msgs:
                    parsed_extra_data = None
                    if msg.extra_data:
                        try:
                            parsed_extra_data = (
                                json.loads(msg.extra_data)
                                if isinstance(msg.extra_data, str)
                                else msg.extra_data
                            )
                        except Exception:
                            parsed_extra_data = None
                    history_snapshots.append(
                        {
                            "id": msg.id,
                            "role": msg.role,
                            "content": msg.content,
                            "message_type": msg.message_type,
                            "extra_data": parsed_extra_data,
                        }
                    )
                # 将倒序重新流转，变成从旧到最新的对话结构
                history = [
                    {
                        "id": msg.get("id"),
                        "role": msg["role"],
                        "content": msg["content"],
                        "message_type": msg.get("message_type"),
                        "extra_data": msg.get("extra_data"),
                    }
                    for msg in reversed(history_snapshots)
                ]

            _safe_close(db)

            user_id = user.get("user_id", "")
            logger.info(f"== [{request_id}] 鉴权用户ID: '{user_id}'")
            user_config = get_user_config(user_id)

            with log_time("agent_pipeline", request_id):
                final_state = await async_run_agent(
                    user_message=req.message,
                    session_id=session_sid,
                    session_history=history,
                    request_id=request_id,
                    data_source=data_source,
                    user_config=user_config,
                    chat_mode=req.chat_mode or "analysis",
                    data_type=req.data_type or "",
                    source_message_id=req.source_message_id,
                    analysis_request=(req.data_type == "analysis_request"),
                )
            message_id = 0
            # 保存本轮会话结果
            with log_time("save_response", request_id):
                response_text = _state_get(final_state, "response_text", "")
                response_type = _state_get(final_state, "response_type", "text")
                raw_extra = _state_get(final_state, "response_data", {})
                extra = raw_extra if isinstance(raw_extra, dict) else {}
                serializable_extra = _make_serializable(extra)
                stored_extra = _compact_extra_data(serializable_extra)
                assistant_message_id: int | None = None

                with get_db_session() as save_db:
                    saved_assistant_msg = add_message(
                        save_db, session_pk,
                        role="assistant",
                        content=response_text,
                        message_type=response_type,
                        extra_data=stored_extra,
                    )
                    # Ensure PK is available before using it in payload/cache.
                    save_db.flush()
                    assistant_message_id = saved_assistant_msg.id
                    saved_assistant_msg.extra_data = json.dumps(
                        {**stored_extra, "message_id": assistant_message_id},
                        ensure_ascii=False,
                    )
                    save_db.commit()

                    if history_count == 0:
                        save_session = get_session(save_db, session_sid)
                        if save_session:
                            save_session.title = req.message[:50]
                            save_db.commit()

                if isinstance(serializable_extra, dict) and assistant_message_id is not None:
                    serializable_extra["message_id"] = assistant_message_id

                if (
                    response_type == "query_result"
                    and isinstance(serializable_extra, dict)
                    and assistant_message_id is not None
                ):
                    save_query_result(
                        assistant_message_id,
                        {
                            "sql": serializable_extra.get("sql", ""),
                            "columns": serializable_extra.get("columns", []),
                            "data": serializable_extra.get("data", []),
                            "row_count": serializable_extra.get("row_count", 0),
                            "template_id": serializable_extra.get("template_id"),
                            "data_source": req.data_source or settings.DEFAULT_DATA_SOURCE,
                            "sql_explanation": serializable_extra.get("explanation", ""),
                        },
                    )

            chat_requests_total.labels(status="success").inc()
            span.set_attribute("chat.response_type", response_type)

        except Exception:
            chat_requests_total.labels(status="error").inc()
            raise
        finally:
            chat_duration_seconds.observe(time.perf_counter() - start_ts)

    logger.info(f"[TIMING] [{request_id}] ========== Request finished ==========")

    return ChatResponse(
        session_id=session_sid,
        message_id=message_id,
        response_text=response_text,
        response_type=response_type,
        data=serializable_extra,
    )


@router.get("/sessions", response_model=list[SessionListItem])
async def get_sessions(
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """List user's chat sessions."""
    sessions = list_sessions(db, user_id=user.get("user_id", ""))
    return [
        SessionListItem(
            session_id=s.session_id,
            title=s.title,
            created_at=s.created_at.isoformat(),
            updated_at=s.updated_at.isoformat(),
        )
        for s in sessions
    ]


@router.get("/sessions/{session_id}/messages")
async def get_messages(
    session_id: str,
    db: Session = Depends(get_db),
    user: dict = Depends(get_current_user),
):
    """Get all messages in a session."""
    session = get_session(db, session_id)
    if not session:
        raise HTTPException(status_code=404, detail="会话不存在")

    messages = get_session_messages(db, session.id, limit=100)
    return [
        {
            "id": m.id,
            "role": m.role,
            "content": m.content,
            "message_type": m.message_type,
            "extra_data": json.loads(m.extra_data) if m.extra_data else {},
            "created_at": m.created_at.isoformat(),
        }
        for m in messages
    ]


def _make_serializable(obj):
    """Ensure dict is JSON-serializable by converting non-standard types."""
    if isinstance(obj, dict):
        return {k: _make_serializable(v) for k, v in obj.items() if not callable(v) and k != "buffer"}
    if isinstance(obj, list):
        return [_make_serializable(i) for i in obj]
    if isinstance(obj, (str, int, float, bool, type(None))):
        return obj
    return str(obj)


def _state_get(final_state, key: str, default=None):
    """Read graph state from either dict-style or attribute-style objects."""
    if isinstance(final_state, dict):
        return final_state.get(key, default)
    return getattr(final_state, key, default)


def _compact_extra_data(extra: dict) -> dict:
    """Reduce payload size before writing message metadata to DB."""
    if not isinstance(extra, dict):
        return {}

    compacted = dict(extra)
    if compacted.get("analysis") or compacted.get("recommendations") or compacted.get("insights"):
        return compacted
    data = compacted.get("data")
    if isinstance(data, list) and len(data) > MAX_STORED_RESULT_ROWS:
        compacted["data"] = data[:MAX_STORED_RESULT_ROWS]
        compacted["data_truncated"] = True
        compacted["stored_rows"] = MAX_STORED_RESULT_ROWS
        compacted["total_rows"] = compacted.get("row_count", len(data))

    # Safety net: if payload is still too large, drop heavy keys progressively.
    payload = json.dumps(compacted, ensure_ascii=False, default=str)
    if len(payload) <= MAX_STORED_EXTRA_CHARS:
        return compacted

    compacted.pop("chart", None)
    compacted["chart_truncated"] = True
    payload = json.dumps(compacted, ensure_ascii=False, default=str)
    if len(payload) <= MAX_STORED_EXTRA_CHARS:
        return compacted

    compacted.pop("data", None)
    compacted["data_truncated"] = True
    compacted["stored_rows"] = 0
    return compacted

