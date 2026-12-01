"""FastAPI application entry point."""

import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from loguru import logger

from app.config import settings
from app.db.mysql import engine, Base, SessionLocal, _safe_close
from app.api.routes import chat2, metadata, dashboard, export, auth, knowledge, skills, queries, semantic
from app.api.websocket import websocket_chat
from app.logging_config import setup_logging


def _run_vector_sync():
    """Run full vector sync in a background thread."""
    try:
        from app.metadata.vector_sync import full_sync
        db = SessionLocal()
        try:
            full_sync(db)
        finally:
            _safe_close(db)
    except Exception as e:
        logger.error(f"Vector sync on startup failed (non-fatal): {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    logger.info(f"Starting {settings.APP_NAME} v{settings.APP_VERSION}")
    from sqlalchemy import inspect

    existing_tables = set(inspect(engine).get_table_names())
    if existing_tables:
        from app.db.schema_upgrade import ensure_semantic_schema
        ensure_semantic_schema()
        logger.info("Existing metadata database detected; ensured additive schema columns")
    else:
        Base.metadata.create_all(bind=engine)
        logger.info("Empty metadata database initialized")

    # Initialise Skills registry and sync with DB
    try:
        from app.skills.registry import get_skill_registry
        registry = get_skill_registry()
        db = SessionLocal()
        try:
            registry.sync_with_db(db)
        finally:
            _safe_close(db)
        logger.info(f"Skills registry synced ({len(registry.get_all_skills())} skill(s))")
    except Exception as e:
        logger.warning(f"Skills registry init failed (non-fatal): {e}")

    # sync_thread = threading.Thread(target=_run_vector_sync, daemon=True)
    # sync_thread.start()
    # logger.info("Vector sync started in background thread")

    yield
    logger.info("Shutting down")


app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

from app.api.middleware.request_logging import RequestLoggingMiddleware  # noqa: E402

app.add_middleware(RequestLoggingMiddleware)

# --- OpenTelemetry Trace ---
from app.tracing import init_tracing  # noqa: E402

init_tracing(app, db_engine=engine)

# --- Prometheus metrics ---
from prometheus_fastapi_instrumentator import Instrumentator  # noqa: E402

Instrumentator(
    should_group_status_codes=True,
    should_ignore_untemplated=True,
    excluded_handlers=["/health", "/ready", "/metrics"],
).instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)


# --- Global exception handlers ---


@app.exception_handler(Exception)
async def _global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.opt(exception=True).error(
        "Unhandled exception on {method} {path}",
        method=request.method,
        path=request.url.path,
    )
    return JSONResponse(status_code=500, content={"detail": "Internal Server Error"})


@app.exception_handler(RequestValidationError)
async def _validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    logger.warning("Validation error on {path}: {errors}", path=request.url.path, errors=exc.errors())
    return JSONResponse(status_code=422, content={"detail": exc.errors()})


# --- Routes ---

app.include_router(auth.router, prefix=settings.API_PREFIX)
app.include_router(chat2.router, prefix=settings.API_PREFIX)
app.include_router(metadata.router, prefix=settings.API_PREFIX)
app.include_router(dashboard.router, prefix=settings.API_PREFIX)
app.include_router(queries.router, prefix=settings.API_PREFIX)
app.include_router(export.router, prefix=settings.API_PREFIX)
app.include_router(knowledge.router, prefix=settings.API_PREFIX)
app.include_router(skills.router, prefix=settings.API_PREFIX)
app.include_router(semantic.router, prefix=settings.API_PREFIX)

app.add_api_websocket_route("/ws/chat/{session_id}", websocket_chat)


@app.get("/health")
async def health():
    return {"status": "ok", "version": settings.APP_VERSION}


@app.get("/ready")
async def readiness():
    """Deep health check that verifies external dependencies."""
    checks: dict = {}
    healthy = True

    try:
        from sqlalchemy import text
        db = SessionLocal()
        try:
            db.execute(text("SELECT 1"))
            checks["mysql"] = "ok"
        finally:
            _safe_close(db)
    except Exception as e:
        checks["mysql"] = str(e)
        healthy = False

    try:
        from app.db.redis import get_redis_client
        r = get_redis_client()
        r.ping()
        checks["redis"] = "ok"
    except Exception as e:
        checks["redis"] = str(e)
        healthy = False

    status_code = 200 if healthy else 503
    return JSONResponse(
        status_code=status_code,
        content={"status": "ready" if healthy else "not_ready", "checks": checks},
    )


# Frontend build output. Present after `npm run build` copies dist here, or in the Docker image.
_STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
_STATIC_ROOT = _STATIC_DIR.resolve()


def _static_file(full_path: str) -> Path | None:
    if not full_path or not _STATIC_ROOT.is_dir():
        return None
    candidate = (_STATIC_ROOT / full_path).resolve()
    if candidate.is_file() and (candidate == _STATIC_ROOT or _STATIC_ROOT in candidate.parents):
        return candidate
    return None


@app.get("/{full_path:path}", include_in_schema=False)
async def frontend(full_path: str):
    """Serve the built frontend. Unknown paths fall back to index.html for the Vue router."""
    if full_path == "api" or full_path.startswith("api/") or full_path.startswith("ws/"):
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
    asset = _static_file(full_path)
    if asset is not None:
        return FileResponse(asset)
    index = _STATIC_ROOT / "index.html"
    if index.is_file():
        return FileResponse(index)
    return JSONResponse(status_code=404, content={"detail": "Frontend build not found"})
