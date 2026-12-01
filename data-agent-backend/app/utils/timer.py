"""Execution timing utilities for pipeline performance logging."""

from __future__ import annotations

import time
import uuid
from contextlib import contextmanager

from loguru import logger


@contextmanager
def log_time(stage: str, request_id: str = ""):
    """记录代码块运行时间的上下文管理器。

    Usage::

        with log_time("intent_classification", request_id="abc123"):
            result = classify_intent(...)

    记录如下内容::

        [TIMING] [abc123] intent_classification completed in 1.234s
    """
    prefix = f"[{request_id}] " if request_id else ""
    logger.info(f"[TIMING] {prefix}{stage} started")
    start = time.perf_counter()
    try:
        yield
    finally:
        elapsed = time.perf_counter() - start
        logger.info(f"[TIMING] {prefix}{stage} completed in {elapsed:.3f}s")


def generate_request_id() -> str:
    """Generate a short unique request ID for tracing a single request."""
    return uuid.uuid4().hex[:8]
