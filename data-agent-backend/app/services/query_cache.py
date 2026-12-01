"""Cache query results in Redis for follow-up analysis/export."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from loguru import logger

from app.config import settings
from app.db.redis import get_redis_client

QUERY_CACHE_KEY = "query_cache:{message_id}"


def _build_key(message_id: int) -> str:
    return QUERY_CACHE_KEY.format(message_id=message_id)


def save_query_result(message_id: int, payload: dict[str, Any]) -> bool:
    """Cache full query payload by assistant message id."""
    try:
        data = dict(payload)
        data["cached_at"] = datetime.now().isoformat()
        key = _build_key(message_id)
        r = get_redis_client()
        r.set(key, json.dumps(data, ensure_ascii=False, default=str), ex=settings.QUERY_CACHE_TTL_SECONDS)
        return True
    except Exception as e:
        logger.warning(f"Failed to cache query result for message_id={message_id}: {e}")
        return False


def load_query_result(message_id: int) -> dict[str, Any] | None:
    """Load cached query payload by assistant message id."""
    try:
        key = _build_key(message_id)
        r = get_redis_client()
        raw = r.get(key)
        if not raw:
            return None
        return json.loads(raw)
    except Exception as e:
        logger.warning(f"Failed to load query result for message_id={message_id}: {e}")
        return None
