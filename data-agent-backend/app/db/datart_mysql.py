"""Datart user database connection (separate from metadata MySQL)."""

from contextlib import contextmanager

from loguru import logger
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

from app.config import settings

datart_engine = create_engine(
    settings.DATART_MYSQL_URL,
    pool_size=5,
    max_overflow=10,
    pool_recycle=300,
    pool_pre_ping=True,
    echo=settings.DEBUG,
    connect_args={
        "connect_timeout": 10,
        "read_timeout": 60,
        "write_timeout": 60,
    },
)

DatartSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=datart_engine)


class DatartBase(DeclarativeBase):
    pass


def _safe_close(db) -> None:
    """Close a session, suppressing errors from dead connections."""
    try:
        db.close()
    except Exception:
        logger.debug("Suppressed error while closing Datart DB session (connection likely lost)")


@contextmanager
def get_datart_db_session():
    """Context manager: acquire a fresh session from Datart DB pool, auto-close on exit."""
    db = DatartSessionLocal()
    _session_exc: BaseException | None = None
    try:
        yield db
    except BaseException as exc:
        _session_exc = exc
        raise
    finally:
        if _session_exc is not None:
            logger.warning(
                f"Datart DB session closing due to exception ({type(_session_exc).__name__}: {_session_exc}), "
                "SQLAlchemy will issue ROLLBACK on close"
            )
        else:
            logger.debug(
                "Datart DB session closing normally; SQLAlchemy will auto-ROLLBACK the implicit "
                "read transaction to return connection to pool (expected behavior)"
            )
        _safe_close(db)
