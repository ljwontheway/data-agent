"""Redis 单例客户端；通过 REDIS_PASSWORD 与启用 requirepass 的实例对接。"""

from __future__ import annotations

import redis
from loguru import logger

from app.config import settings

_client: redis.Redis | None = None


def get_redis_client() -> redis.Redis:
    """返回同步 Redis 客户端；若配置了 REDIS_PASSWORD 则在连接时完成认证。"""
    global _client
    if _client is None:
        kwargs: dict = {
            "host": settings.REDIS_HOST,
            "port": settings.REDIS_PORT,
            "db": settings.REDIS_DB,
            "decode_responses": True,
        }
        if settings.REDIS_PASSWORD:
            kwargs["password"] = settings.REDIS_PASSWORD
        _client = redis.Redis(**kwargs)
        logger.info(
            f"Redis client initialised: {settings.REDIS_HOST}:{settings.REDIS_PORT}/db{settings.REDIS_DB}"
        )
    return _client
