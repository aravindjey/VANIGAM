"""FastAPI application factory (Task 1.9 base).

Boots the API, wires structured logging, standardized errors, request-id and
rate-limit middleware, and mounts the API v1 routers. Domain routers (auth,
profiles, startups, ideation) attach here as later tasks land.
"""

import asyncio
import contextlib
import importlib
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.middleware import RateLimitMiddleware, RequestContextMiddleware
from app.routers import (
    auth,
    b2b,
    banking,
    cohort,
    ecosystem,
    funding,
    health,
    ideation,
    journey,
    news,
    schemes,
    verification,
    voice,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_level)
    log = get_logger("startup")
    log.info("app.start", app=settings.app_name, env=settings.app_env)
    # DB / Redis / S3 connection pools initialize in Task 5 (db.session).
    # The question solver takes about 11 s to import the first time; load it now, in
    # a thread, so the first founder after a restart does not wait for it.
    warm = asyncio.create_task(asyncio.to_thread(_preload, "ortools.sat.python.cp_model"))
    yield
    warm.cancel()
    log.info("app.stop")


def _preload(module: str) -> None:
    with contextlib.suppress(ImportError):
        importlib.import_module(module)


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Vanigam — Tamil Nadu StartupOS",
        version="0.1.0",
        description="Multi-agent AI platform for Tamil Nadu startup founders.",
        lifespan=lifespan,
    )

    # Middleware (outermost first): request-id, then rate limit.
    app.add_middleware(
        RateLimitMiddleware,
        per_user_per_min=settings.rate_limit_per_user_per_min,
        global_per_min=settings.rate_limit_global_per_min,
    )
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)

    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(ideation.router)
    app.include_router(schemes.router)
    app.include_router(verification.router)
    app.include_router(b2b.router)
    app.include_router(funding.router)
    app.include_router(news.router)
    app.include_router(banking.router)
    app.include_router(ecosystem.router)
    app.include_router(voice.router)
    app.include_router(journey.router)
    app.include_router(cohort.router)
    # Later: profiles/startups persistence ...

    if settings.static_dir:
        _mount_spa(app, Path(settings.static_dir))

    return app


def _mount_spa(app: FastAPI, static_root: Path) -> None:
    """Serve built frontend static files and SPA fallback when STATIC_DIR is set."""
    root = static_root.resolve()
    index_file = root / "index.html"
    if not index_file.is_file():
        return

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa(full_path: str) -> FileResponse:
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        if full_path:
            candidate = (root / full_path).resolve()
            if candidate.is_relative_to(root) and candidate.is_file():
                return FileResponse(candidate)
        return FileResponse(index_file)


app = create_app()
