"""Shared FastAPI plumbing: app factory, request logging, health check, error handling."""

from __future__ import annotations

import time
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse

from lsk_ops import __version__
from lsk_ops.config import get_settings
from lsk_ops.logging_setup import get_logger, log_event


class DomainError(Exception):
    """Raised for business-rule failures that should return HTTP 422 with a clear message."""


def create_app(title: str, description: str, lifespan=None) -> FastAPI:
    app = FastAPI(title=title, description=description, version=__version__, lifespan=lifespan)
    logger = get_logger(title)

    @app.middleware("http")
    async def request_log(request: Request, call_next):
        request_id = request.headers.get("x-request-id", uuid.uuid4().hex[:12])
        start = time.perf_counter()
        response = await call_next(request)
        latency_ms = round((time.perf_counter() - start) * 1000, 1)
        response.headers["x-request-id"] = request_id
        log_event(
            logger,
            "request",
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            latency_ms=latency_ms,
        )
        return response

    @app.exception_handler(DomainError)
    async def domain_error(_: Request, exc: DomainError):
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse("/docs")

    @app.get("/health", tags=["ops"])
    def health() -> dict:
        return {"status": "ok", "service": title, "env": get_settings().env, "version": __version__}

    return app
