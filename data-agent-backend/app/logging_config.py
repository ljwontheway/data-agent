"""Unified logging configuration using Loguru.

Replaces the default Loguru handler with explicit, env-driven outputs:
- stderr can be human-readable or JSON
- file logging can be enabled independently and its path is configurable

Also intercepts the standard-library ``logging`` module so that uvicorn,
SQLAlchemy, alembic, etc. all flow through the same Loguru pipeline.
"""

from __future__ import annotations

import logging
import sys

from loguru import logger

from app.config import settings


class _InterceptHandler(logging.Handler):
    """Bridge stdlib logging records into Loguru."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            level = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        frame, depth = logging.currentframe(), 2
        while frame and frame.f_code.co_filename == logging.__file__:
            frame = frame.f_back  # type: ignore[assignment]
            depth += 1

        logger.opt(depth=depth, exception=record.exc_info).bind(
            stdlib_logger=record.name
        ).log(level, record.getMessage())


_LOG_FORMAT = (
    "<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | "
    "<level>{level: <8}</level> | "
    "<cyan>{name}</cyan>:<cyan>{function}</cyan>:<cyan>{line}</cyan> | "
    "{extra} | "
    "<level>{message}</level>"
)


def _is_sql_record(record: dict) -> bool:
    stdlib_name = record.get("extra", {}).get("stdlib_logger", "")
    if stdlib_name:
        return str(stdlib_name).startswith("sqlalchemy.engine")
    return str(record.get("name", "")).startswith("sqlalchemy.engine")


def _is_non_sql_record(record: dict) -> bool:
    return not _is_sql_record(record)


def _default_log_level() -> str:
    return settings.LOG_LEVEL or ("DEBUG" if settings.DEBUG else "INFO")


def _stderr_serialize() -> bool:
    if settings.LOG_STDERR_JSON is not None:
        return settings.LOG_STDERR_JSON
    return not settings.DEBUG


def _log_to_file() -> bool:
    if settings.LOG_TO_FILE is not None:
        return settings.LOG_TO_FILE
    return not settings.DEBUG


def _sql_log_to_file() -> bool:
    if settings.SQL_LOG_TO_FILE is not None:
        return settings.SQL_LOG_TO_FILE
    return not settings.DEBUG


def setup_logging() -> None:
    """Initialise Loguru with environment-driven handlers."""

    logger.remove()
    log_level = _default_log_level()
    stderr_serialize = _stderr_serialize()

    if settings.LOG_TO_STDERR:
        if stderr_serialize:
            logger.add(
                sys.stderr,
                level=log_level,
                serialize=True,
                filter=_is_non_sql_record,
            )
        else:
            logger.add(
                sys.stderr,
                level=log_level,
                format=_LOG_FORMAT,
                colorize=True,
                backtrace=settings.DEBUG,
                diagnose=settings.DEBUG,
                filter=_is_non_sql_record,
            )

    if _log_to_file():
        logger.add(
            settings.LOG_FILE_PATH,
            level=settings.LOG_FILE_LEVEL or log_level,
            serialize=True,
            rotation=settings.LOG_FILE_ROTATION,
            retention=settings.LOG_FILE_RETENTION,
            compression=settings.LOG_FILE_COMPRESSION,
            enqueue=True,
            filter=_is_non_sql_record,
        )

    if _sql_log_to_file():
        logger.add(
            settings.SQL_LOG_FILE_PATH,
            level=settings.SQL_LOG_LEVEL or log_level,
            serialize=True,
            rotation=settings.SQL_LOG_FILE_ROTATION,
            retention=settings.SQL_LOG_FILE_RETENTION,
            compression=settings.SQL_LOG_FILE_COMPRESSION,
            enqueue=True,
            filter=_is_sql_record,
        )

    _intercept_stdlib_loggers()


def _intercept_stdlib_loggers() -> None:
    """Redirect well-known stdlib loggers into Loguru."""
    intercept = _InterceptHandler()
    for name in (
        "uvicorn",
        "uvicorn.access",
        "uvicorn.error",
        "sqlalchemy.engine",
        "alembic",
    ):
        stdlib_logger = logging.getLogger(name)
        stdlib_logger.handlers = [intercept]
        stdlib_logger.propagate = False
        if name == "uvicorn.access":
            stdlib_logger.setLevel(logging.WARNING)
