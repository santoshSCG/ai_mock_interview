import asyncio
import contextlib
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api.interviews import router as interviews_router
from app.api.live import router as live_router
from app.config import Settings, get_settings
from app.deps import build_live_runner, build_service
from app.models.interview import utcnow
from app.services.errors import (
    ConflictError,
    InvalidInputError,
    NotFoundError,
    ServiceError,
    UpstreamError,
)
from app.services.interviews import InterviewService
from app.services.live_interview import LiveInterviewRunner

logger = logging.getLogger(__name__)

_STATUS = {
    InvalidInputError: 400,
    NotFoundError: 404,
    ConflictError: 409,
    UpstreamError: 502,
}


async def _purge_loop(service: InterviewService, settings: Settings) -> None:
    """Enforce retention at startup and then on an interval while the server runs."""
    while True:
        cutoff = utcnow() - timedelta(days=settings.retention_days)
        try:
            purged = await run_in_threadpool(service.purge_older_than, cutoff)
            logger.info("Retention purge removed %d interviews", purged)
        except Exception:
            logger.exception("Retention purge failed")
        await asyncio.sleep(settings.purge_interval_minutes * 60)


def create_app(
    settings: Settings | None = None,
    service: InterviewService | None = None,
    live_runner: LiveInterviewRunner | None = None,
) -> FastAPI:
    settings = settings or get_settings()
    logging.basicConfig(level=settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.settings = settings
        app.state.service = service or build_service(settings)
        app.state.live_runner = live_runner or build_live_runner(settings, app.state.service)
        task = asyncio.create_task(_purge_loop(app.state.service, settings))
        try:
            yield
        finally:
            task.cancel()
            app.state.service.shutdown()
            with contextlib.suppress(asyncio.CancelledError):
                await task

    app = FastAPI(title="Mock Interview API", version="0.1.0", lifespan=lifespan)
    app.include_router(interviews_router)
    app.include_router(live_router)

    @app.exception_handler(ServiceError)
    async def service_error(_request: Request, exc: ServiceError) -> JSONResponse:
        code = _STATUS.get(type(exc), 500)
        if code >= 500:
            logger.warning("Upstream failure: %s", exc)
            detail = "The AI service is unavailable right now. Please try again."
        else:
            detail = str(exc)
        return JSONResponse(status_code=code, content={"detail": detail})

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
