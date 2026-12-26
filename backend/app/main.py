from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import AsyncGenerator

import sentry_sdk
import structlog
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import ORJSONResponse

from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.core.cache import close_redis

configure_logging()
logger = get_logger(__name__)


# ── Sentry ────────────────────────────────────────────────────────────────────
if settings.SENTRY_DSN:
    sentry_sdk.init(
        dsn=settings.SENTRY_DSN,
        environment=settings.APP_ENV,
        traces_sample_rate=0.1,
        send_default_pii=False,
    )


async def _stale_conversation_sweeper() -> None:
    import asyncio

    from app.db.repositories.conversation_repo import ConversationRepository
    from app.db.session import AsyncSessionLocal
    from app.core.metrics import conversations_active

    while True:
        await asyncio.sleep(300)
        try:
            async with AsyncSessionLocal() as db:
                repo = ConversationRepository(db)
                closed = await repo.close_stale(
                    stale_after_seconds=settings.REDIS_SESSION_TTL_SECONDS
                )
                active = await repo.count_active()
                await db.commit()
                conversations_active.set(active)
                if closed:
                    logger.warning("stale_conversations_closed", count=closed)
        except Exception as exc:
            logger.error("stale_conversation_sweep_failed", error=str(exc))


async def _notification_worker() -> None:
    import asyncio

    from app.integrations.crm.client import crm_is_configured
    from app.integrations.sms.client import sms_is_configured
    from app.services.notification_outbox import process_pending_notifications

    disabled_providers = [
        name
        for name, configured in (
            ("crm", crm_is_configured()),
            ("sms", sms_is_configured()),
        )
        if not configured
    ]
    if disabled_providers:
        logger.info(
            "notification_providers_disabled",
            providers=disabled_providers,
            pending_events="held",
        )

    while True:
        await asyncio.sleep(15)
        try:
            sent, failed = await process_pending_notifications(limit=20)
            if sent or failed:
                logger.info(
                    "notification_outbox_cycle",
                    sent=sent,
                    failed=failed,
                )
        except Exception as exc:
            logger.error("notification_worker_failed", error=str(exc))


# ── Lifespan ──────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    logger.info("app_starting", env=settings.APP_ENV)
    from sqlalchemy import text

    from app.db.session import engine
    from app.services.embedding_service import get_embedding_service
    from app.services.llm_service import get_llm_service
    from app.services.stt_service import get_stt_service
    from app.services.tts_service import get_tts_service
    from app.telephony.service import start_telephony, stop_telephony
    from app.services.orchestrator import drain_background

    # Schema is owned by Alembic. Fail fast if the DB is unreachable or unmigrated.
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
        installed = {
            row[0]
            for row in await conn.execute(
                text("SELECT extname FROM pg_extension WHERE extname IN ('vector','pg_trgm')")
            )
        }
        docs_without_chunks = (
            await conn.execute(
                text(
                    "SELECT count(*) FROM knowledge_docs AS doc "
                    "WHERE NOT EXISTS (SELECT 1 FROM knowledge_chunks AS chunk "
                    "WHERE chunk.doc_id = doc.id)"
                )
            )
        ).scalar_one()
    missing = {"vector", "pg_trgm"} - installed
    if missing:
        raise RuntimeError(
            f"Extensions PostgreSQL manquantes: {sorted(missing)}. "
            "Lancez `alembic upgrade head` sur une base pgvector/pgvector:pg16."
        )
    if docs_without_chunks:
        raise RuntimeError(
            "La base de connaissances contient des documents sans chunks indexés. "
            "Lancez `python -m scripts.reindex_knowledge_docs` avant le démarrage."
        )
    logger.info("database_connected")

    embedder = get_embedding_service()
    if settings.EMBEDDING_PRELOAD:
        await embedder.load()

    stt_service = get_stt_service()
    if settings.STT_PRELOAD:
        await stt_service.load()

    app.state.telephony = None
    import asyncio

    sweeper_task: asyncio.Task[None] | None = None
    notification_task: asyncio.Task[None] | None = None
    try:
        app.state.telephony = await start_telephony()
        sweeper_task = asyncio.create_task(_stale_conversation_sweeper())
        notification_task = asyncio.create_task(_notification_worker())
        yield
    finally:
        try:
            if sweeper_task is not None:
                sweeper_task.cancel()
                await asyncio.gather(sweeper_task, return_exceptions=True)
            if notification_task is not None:
                notification_task.cancel()
                await asyncio.gather(notification_task, return_exceptions=True)
            await drain_background(timeout=10.0)
            await stop_telephony(getattr(app.state, "telephony", None))
        finally:
            embedder.close()
            stt_service.close()
            await get_llm_service().close()
            await get_tts_service().close()
            await close_redis()
            await engine.dispose()
            logger.info("app_shutdown")


# ── App ───────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="ARS Tunisie — Agent IA API",
    description="Multichannel conversational AI agent for ARS Tunisie / CNAM",
    version="1.0.0",
    docs_url="/docs" if settings.is_development else None,
    redoc_url="/redoc" if settings.is_development else None,
    default_response_class=ORJSONResponse,
    lifespan=lifespan,
)

# ── Security middleware ───────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Authorization",
        "Content-Type",
        "X-Request-ID",
        "X-Upload-Token",
        "X-Feedback-Token",
    ],
    expose_headers=["X-Request-ID"],
    max_age=600,
)
app.add_middleware(GZipMiddleware, minimum_size=1000)


# ── Security headers ──────────────────────────────────────────────────────────
@app.middleware("http")
async def add_security_headers(request: Request, call_next: object) -> Response:
    response: Response = await call_next(request)  # type: ignore[operator]
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if settings.is_production:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


# ── Request ID & latency logging ──────────────────────────────────────────────
@app.middleware("http")
async def request_context(request: Request, call_next: object) -> Response:
    import uuid
    request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(request_id=request_id)
    start = time.monotonic()
    response: Response = await call_next(request)  # type: ignore[operator]
    duration_ms = int((time.monotonic() - start) * 1000)
    logger.info(
        "http_request",
        method=request.method,
        path=request.url.path,
        status=response.status_code,
        duration_ms=duration_ms,
    )
    response.headers["X-Request-ID"] = request_id
    return response


# ── Global exception handlers ─────────────────────────────────────────────────
from app.core.exceptions import AppError


@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError) -> ORJSONResponse:
    if exc.status_code >= 500:
        logger.error("app_error", code=exc.code, error=exc.message, path=request.url.path)
    return ORJSONResponse(
        status_code=exc.status_code,
        content={
            "code": exc.code,
            "message": exc.message,
            "requestId": structlog.contextvars.get_contextvars().get("request_id"),
        },
    )


@app.exception_handler(HTTPException)
async def http_exception_handler_normalized(
    request: Request, exc: HTTPException
) -> ORJSONResponse:
    detail = exc.detail if isinstance(exc.detail, dict) else {}
    code = str(detail.get("code") or "HTTP_ERROR")
    message = str(detail.get("message") or exc.detail)
    if exc.status_code == 401:
        code = "AUTHENTICATION_ERROR"
    elif exc.status_code == 403:
        code = "AUTHORIZATION_ERROR"
    elif exc.status_code == 404:
        code = "NOT_FOUND"
    elif exc.status_code == 422:
        code = "VALIDATION_ERROR"
    return ORJSONResponse(
        status_code=exc.status_code,
        content={
            "code": code,
            "message": message,
            "requestId": structlog.contextvars.get_contextvars().get("request_id"),
        },
        headers=exc.headers,
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> ORJSONResponse:
    logger.error("unhandled_exception", error=str(exc), path=request.url.path, exc_info=True)
    return ORJSONResponse(
        status_code=500,
        content={
            "code": "INTERNAL_ERROR",
            "message": "Une erreur interne est survenue",
            "requestId": structlog.contextvars.get_contextvars().get("request_id"),
        },
    )


# ── Routers ───────────────────────────────────────────────────────────────────
from app.routers.health import router as health_router
from app.routers.chat import router as chat_router
from app.routers.admin_auth import router as admin_auth_router
from app.routers.admin_conversations import router as admin_conv_router
from app.routers.admin_tickets import router as admin_tickets_router
from app.routers.admin_stats import router as admin_stats_router
from app.routers.admin_users import router as admin_users_router
from app.routers.admin_knowledge import router as admin_knowledge_router
from app.routers.admin_audit import router as admin_audit_router
from app.routers.admin_settings import router as admin_settings_router
from app.routers import admin_attachments, attachments
from app.routers.chat_feedback import router as chat_feedback_router
from app.routers.metrics_endpoint import router as metrics_router
from app.routers.stt import router as stt_router
from app.routers.tts import router as tts_router
from app.telephony.meta import router as telephony_meta_router
from app.routers.voice import router as voice_router

app.include_router(health_router)
app.include_router(metrics_router)
app.include_router(stt_router, prefix="/api")
app.include_router(tts_router, prefix="/api")
app.include_router(voice_router)
app.include_router(telephony_meta_router)
app.include_router(chat_router)
app.include_router(admin_auth_router, prefix="/api")
app.include_router(admin_conv_router, prefix="/api")
app.include_router(admin_tickets_router, prefix="/api")
app.include_router(admin_stats_router, prefix="/api")
app.include_router(admin_users_router, prefix="/api")
app.include_router(admin_knowledge_router, prefix="/api")
app.include_router(admin_audit_router, prefix="/api")
app.include_router(admin_settings_router, prefix="/api")
app.include_router(attachments.router, prefix="/api")
app.include_router(chat_feedback_router, prefix="/api")
app.include_router(admin_attachments.router, prefix="/api")

logger.info("app_ready", routes=len(app.routes))