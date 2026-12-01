from contextlib import contextmanager

from loguru import logger
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, DeclarativeBase

from app.config import settings

engine = create_engine(
    settings.MYSQL_URL,
    pool_size=10,
    max_overflow=20,
    pool_recycle=300,
    pool_pre_ping=True,
    echo=settings.DEBUG,
    connect_args={
        "connect_timeout": 10,
        "read_timeout": 300,
        "write_timeout": 300,
    },
)

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def _safe_close(db) -> None:
    """Close a session, suppressing errors from dead connections."""
    try:
        db.close()
    except Exception:
        logger.debug("Suppressed error while closing DB session (connection likely lost)")


@contextmanager
def get_db_session():
    """Context manager: acquire a fresh session from pool, auto-close on exit.

    SQLAlchemy with autocommit=False always holds an implicit transaction.
    Calling db.close() causes SQLAlchemy to automatically issue ROLLBACK to
    return the connection to the pool in a clean state — this is expected
    behavior even for read-only operations and is NOT an error.
    """
    db = SessionLocal()
    _session_exc: BaseException | None = None
    try:
        yield db
    except BaseException as exc:
        _session_exc = exc
        raise
    finally:
        if _session_exc is not None:
            logger.warning(
                f"DB session closing due to exception ({type(_session_exc).__name__}: {_session_exc}), "
                "SQLAlchemy will issue ROLLBACK on close"
            )
        else:
            logger.debug(
                "DB session closing normally; SQLAlchemy will auto-ROLLBACK the implicit "
                "read transaction to return connection to pool (expected behavior)"
            )
        _safe_close(db)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        _safe_close(db)
