"""FastAPI application factory and entrypoint."""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request

from app.api.router import build_api_router
from app.core.config import Settings, get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging, request_id_ctx
from app.core.security import configure_security_middleware
from app.db.session import SessionLocal, dispose_db_engine
from app.services.image_backup import process_pending_backup_jobs, refresh_cloudinary_status

logger = logging.getLogger(__name__)


async def _backup_worker_loop(stop_event: asyncio.Event) -> None:
    """Durable PostgreSQL backup queue & Cloudinary health loop."""
    while not stop_event.is_set():
        try:
            with SessionLocal() as db:
                process_pending_backup_jobs(db, limit=10)
                refresh_cloudinary_status(db, force=False)
        except Exception as exc:
            logger.warning("Image backup worker iteration error: %s", exc)
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=60.0)
        except asyncio.TimeoutError:
            continue


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and graceful shutdown."""
    settings: Settings = app.state.settings
    logger.info("Starting %s in %s mode", settings.APP_NAME, settings.APP_ENV)

    stop_event = asyncio.Event()
    worker_task: asyncio.Task[None] | None = None
    if settings.APP_ENV != "test" and settings.IMAGE_BACKUP_WORKER_ENABLED:
        worker_task = asyncio.create_task(_backup_worker_loop(stop_event))

    try:
        yield
    finally:
        stop_event.set()
        if worker_task is not None:
            worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass
        logger.info("Shutting down %s", settings.APP_NAME)
        dispose_db_engine()


def create_app(settings_override: Settings | None = None) -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = settings_override or get_settings()
    configure_logging(settings.LOG_LEVEL)

    app = FastAPI(
        title=settings.APP_NAME,
        version=settings.APP_VERSION,
        debug=settings.DEBUG,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = settings

    @app.middleware("http")
    async def request_id_middleware(request: Request, call_next):
        req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        token = request_id_ctx.set(req_id)
        try:
            response = await call_next(request)
        finally:
            request_id_ctx.reset(token)
        response.headers["X-Request-ID"] = req_id
        return response

    configure_security_middleware(app, settings)
    register_exception_handlers(app)
    app.include_router(build_api_router(settings))

    return app


app = create_app()
