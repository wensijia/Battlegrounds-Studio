from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.router import api_router
from app.container import build_container
from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import configure_logging, get_logger
from app.core.tooling import tooling_report

logger = get_logger(__name__)


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def _error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: dict[str, object] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {"code": code, "message": message, "details": details},
            "request_id": _request_id(request),
        },
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        # Alembic's fileConfig() replaces the root handlers during
        # build_container(), so logging must be configured afterwards or the
        # application log would be silently discarded.
        container = build_container(app_settings)
        configure_logging(app_settings)
        _app.state.container = container
        loop = asyncio.get_running_loop()
        previous_handler = loop.get_exception_handler()

        def _quiet_reset(loop_: asyncio.AbstractEventLoop, context: dict[str, object]) -> None:
            # Windows Proactor emits benign ConnectionResetError noise when a
            # browser or the dev runner drops a WebSocket during shutdown.
            if isinstance(context.get("exception"), ConnectionResetError):
                return
            if previous_handler is not None:
                previous_handler(loop_, context)
            else:
                loop_.default_exception_handler(context)

        loop.set_exception_handler(_quiet_reset)
        container.events.bind_loop(loop)
        logger.info(
            "local_api_ready",
            host=app_settings.host,
            port=app_settings.port,
            data_root=str(app_settings.data_root),
        )
        tools = tooling_report()
        missing = sorted(name for name, path in tools.items() if path is None)
        if missing:
            logger.warning("tooling_missing", missing=missing, **tools)
        else:
            logger.info("tooling_ready", **tools)
        started = False
        await container.videos.start()
        try:
            if app_settings.agent.enabled:
                await container.agent.start()
                started = True
            yield
        finally:
            await container.videos.stop()
            if started:
                await container.agent.stop()
            container.close()
            logger.info("local_api_stopped")

    app = FastAPI(
        title="Battlegrounds Studio Local API",
        version=app_settings.version,
        description=(
            "Local-first API for recordings, game sessions and profile data. "
            "No game process is injected or inspected."
        ),
        lifespan=lifespan,
    )
    app.state.settings = app_settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context(request: Request, call_next):  # type: ignore[no-untyped-def]
        request_id = request.headers.get("X-Request-ID") or f"req_{uuid.uuid4().hex[:12]}"
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _error_response(
            request,
            exc.status_code,
            exc.code,
            str(exc),
            jsonable_encoder(exc.details) if exc.details else None,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _error_response(
            request,
            422,
            "VALIDATION_ERROR",
            "The request payload is invalid",
            {"errors": jsonable_encoder(exc.errors())},
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(
            exc.status_code, "HTTP_ERROR"
        )
        detail = exc.detail if isinstance(exc.detail, str) else "Request failed"
        return _error_response(request, exc.status_code, code, detail)

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("unhandled_api_error", path=request.url.path)
        return _error_response(
            request, 500, "INTERNAL_ERROR", "An unexpected error occurred"
        )

    app.include_router(api_router)

    dist = app_settings.frontend_dist
    if app_settings.serve_frontend and (dist / "index.html").is_file():
        assets = dist / "assets"
        if assets.is_dir():
            app.mount("/assets", StaticFiles(directory=assets), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str) -> Response:
            if full_path.startswith("api/"):
                return JSONResponse(
                    status_code=404,
                    content={
                        "error": {
                            "code": "NOT_FOUND",
                            "message": "Unknown API endpoint",
                            "details": None,
                        }
                    },
                )
            candidate = (dist / full_path).resolve()
            if candidate.is_file() and candidate.is_relative_to(dist.resolve()):
                return FileResponse(candidate)
            return FileResponse(dist / "index.html")

    else:

        @app.get("/", include_in_schema=False)
        def api_root() -> dict[str, str]:
            return {
                "name": "Battlegrounds Studio Local API",
                "version": app_settings.version,
                "api": "/api/v1",
                "health": "/api/v1/health",
                "docs": "/docs",
                "ui": "Build the desktop app (pnpm --dir apps/desktop build) to serve the UI here.",
            }

    return app


app = create_app()
