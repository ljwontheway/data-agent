"""Runtime guard rails for ClickHouse query execution."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from threading import BoundedSemaphore, Lock
import time
import uuid

from loguru import logger

from app.config import settings


@dataclass
class QueryExecutionTicket:
    query_id: str
    query_settings: dict[str, int | str]
    acquired_at: float
    memory_budget_bytes: int


@dataclass
class ActiveQueryInfo:
    query_id: str
    sql_preview: str
    started_at: float
    memory_budget_bytes: int


class QueryGuardError(RuntimeError):
    """Base exception for query guard failures."""


class QueryQueueFullError(QueryGuardError):
    """Raised when too many queries are already waiting."""


class QueryQueueTimeoutError(QueryGuardError):
    """Raised when a query waits too long for an execution slot."""


class QueryCircuitOpenError(QueryGuardError):
    """Raised when the estimated cluster pressure is already too high."""


def build_clickhouse_query_settings() -> dict[str, int | str]:
    """Per-query server-side safeguards injected into ClickHouse settings."""
    return {
        "max_execution_time": settings.SQL_TIMEOUT_SECONDS,
        "max_memory_usage": settings.SQL_MAX_MEMORY_BYTES,
        "max_bytes_before_external_sort": settings.SQL_EXTERNAL_SORT_BYTES,
        "max_bytes_before_external_group_by": settings.SQL_EXTERNAL_GROUP_BY_BYTES,
        "max_result_rows": settings.SQL_MAX_ROWS,
        "max_result_bytes": settings.SQL_MAX_RESULT_BYTES,
        "result_overflow_mode": "break",
        "max_rows_to_read": settings.SQL_MAX_ROWS_TO_READ,
        "max_bytes_to_read": settings.SQL_MAX_BYTES_TO_READ,
        "read_overflow_mode": "throw",
        "join_algorithm": "auto",
        "max_rows_in_join": settings.SQL_MAX_ROWS_IN_JOIN,
    }


class QueryGuard:
    """Shared process-wide gatekeeper for ClickHouse queries."""

    def __init__(self) -> None:
        self._semaphore = BoundedSemaphore(settings.SQL_MAX_CONCURRENT)
        self._lock = Lock()
        self._active_queries: dict[str, ActiveQueryInfo] = {}
        self._waiting_queries = 0

    def _current_estimated_memory(self) -> int:
        return sum(info.memory_budget_bytes for info in self._active_queries.values())

    def list_active_queries(self) -> list[ActiveQueryInfo]:
        with self._lock:
            return list(self._active_queries.values())

    @contextmanager
    def acquire(self, sql: str):
        """Reserve execution capacity and register an active ClickHouse query."""
        sql_preview = " ".join(sql.strip().split())[:300]

        with self._lock:
            if self._waiting_queries >= settings.SQL_MAX_QUEUE_WAITERS:
                raise QueryQueueFullError("查询等待队列已满，请稍后重试。")
            self._waiting_queries += 1

        acquired = False
        try:
            acquired = self._semaphore.acquire(timeout=settings.SQL_QUEUE_TIMEOUT)
        finally:
            with self._lock:
                self._waiting_queries -= 1

        if not acquired:
            raise QueryQueueTimeoutError("系统繁忙，查询等待执行超时，请稍后重试。")

        ticket = QueryExecutionTicket(
            query_id=uuid.uuid4().hex,
            query_settings=build_clickhouse_query_settings(),
            acquired_at=time.time(),
            memory_budget_bytes=settings.SQL_MAX_MEMORY_BYTES,
        )

        with self._lock:
            estimated_after_admit = self._current_estimated_memory() + ticket.memory_budget_bytes
            if estimated_after_admit > settings.SQL_CIRCUIT_BREAKER_MAX_ESTIMATED_MEMORY_BYTES:
                self._semaphore.release()
                raise QueryCircuitOpenError("当前查询压力过高，已触发保护，请稍后重试。")

            self._active_queries[ticket.query_id] = ActiveQueryInfo(
                query_id=ticket.query_id,
                sql_preview=sql_preview,
                started_at=ticket.acquired_at,
                memory_budget_bytes=ticket.memory_budget_bytes,
            )
            active_count = len(self._active_queries)
            estimated_memory = self._current_estimated_memory()

        logger.info(
            "Query guard admitted query_id={} active={} estimated_memory={}",
            ticket.query_id,
            active_count,
            estimated_memory,
        )

        try:
            yield ticket
        finally:
            with self._lock:
                removed = self._active_queries.pop(ticket.query_id, None)
            if removed is not None:
                logger.info("Query guard released query_id={}", ticket.query_id)
            self._semaphore.release()

    def cancel_query(self, query_id: str) -> None:
        """Best-effort cancellation for an in-flight ClickHouse query."""
        if not query_id:
            return

        from app.db.clickhouse import kill_clickhouse_query

        try:
            kill_clickhouse_query(query_id)
            logger.warning("Cancelled ClickHouse query_id={}", query_id)
        except Exception as e:
            logger.warning("Failed to cancel query_id={}: {}", query_id, e)


query_guard = QueryGuard()
