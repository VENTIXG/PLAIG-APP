"""FastAPI application factory. Run: ``uvicorn ag_api.main:app``."""

from __future__ import annotations

import logging
import time
import uuid

from ag_core import __version__
from ag_core.config import get_settings
from ag_core.errors import AppError
from ag_core.logging import configure_logging
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .routers import (
    admin,
    ai_writing,
    auth,
    documents,
    jobs,
    me,
    reporting,
    repositories,
    similarity,
    system,
    teaching,
)

log = logging.getLogger("academicguard.api")
API_PREFIX = "/api/v1"


def _error(status: int, code: str, message: str, request: Request, details: dict | None = None) -> JSONResponse:
    headers = None
    if status == 429 and details and isinstance(details.get("retry_after_seconds"), int):
        headers = {"Retry-After": str(max(1, details["retry_after_seconds"]))}
    return JSONResponse(status_code=status, headers=headers, content={"error": {
        "code": code, "message": message, "details": details or {},
        "request_id": getattr(request.state, "request_id", None)}})


def create_app() -> FastAPI:
    configure_logging()
    settings = get_settings()
    settings.validate_startup()  # refuse to start without a server secret or with unsafe settings
    docs = settings.api_docs_effective
    app = FastAPI(
        title="AcademicGuard AI API",
        version=__version__,
        description=(
            "Self-hosted academic-integrity platform for Greek and English: authentication, institutions, "
            "classrooms, pseudonymous students, assignments, document ingestion (PDF, DOCX, TXT, RTF, pasted "
            "text), similarity analysis, document integrity inspection, AI-writing analysis from validated "
            "models only (otherwise explicit statuses such as model_unavailable, never a score), reports, "
            "private teacher reviews and exports. See docs/API.md."),
        # Swagger UI loads its scripts from a CDN: off in production unless AG_API_DOCS_ENABLED=true.
        openapi_url=f"{API_PREFIX}/openapi.json" if docs else None,
        docs_url=f"{API_PREFIX}/docs" if docs else None,
        redoc_url=None,
    )

    if settings.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",")],
                           allow_credentials=True, allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE"],
                           allow_headers=["Content-Type", "X-CSRF-Token"])

    @app.middleware("http")
    async def request_context(request: Request, call_next):
        rid = request.headers.get("x-request-id", "")
        request.state.request_id = rid if (rid and len(rid) <= 64 and rid.replace("-", "").isalnum()) \
            else uuid.uuid4().hex
        start = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Cross-Origin-Resource-Policy", "same-origin")
        if request.url.path.startswith(API_PREFIX) and not request.url.path.startswith(f"{API_PREFIX}/docs"):
            response.headers.setdefault("Cache-Control", "no-store")
            response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        # log method, path template and status only — never bodies or query strings
        route = request.scope.get("route")
        log.info("request", extra={"request_id": request.state.request_id,
                                   "path": f"{request.method} {getattr(route, 'path', request.url.path)}",
                                   "status": response.status_code,
                                   "duration_ms": round((time.perf_counter() - start) * 1000, 1)})
        return response

    @app.exception_handler(AppError)
    async def app_error(request: Request, exc: AppError):
        return _error(exc.status_code, exc.code, exc.message, request, exc.details)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        problems = [{"loc": [str(x) for x in e.get("loc", [])], "msg": e.get("msg"), "type": e.get("type")}
                    for e in exc.errors()]
        return _error(422, "VALIDATION_ERROR", "Request validation failed", request, {"problems": problems})

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(exc.status_code, "HTTP_ERROR")
        return _error(exc.status_code, code, str(exc.detail), request)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error (%s)", type(exc).__name__,
                      extra={"request_id": getattr(request.state, "request_id", None)})
        return _error(500, "INTERNAL_ERROR", "An internal error occurred", request)

    for r in (auth.router, me.router, admin.router, teaching.router, documents.router, jobs.router, system.router,
              repositories.router, similarity.router, ai_writing.router, reporting.router):
        app.include_router(r, prefix=API_PREFIX)

    @app.get("/health", include_in_schema=False)
    def liveness():
        return {"status": "ok"}

    @app.get("/ready", include_in_schema=False)
    def ready():
        """Readiness for load balancers/orchestrators: database reachable and at the expected schema
        revision, broker reachable, storage writable. Component states only."""
        from ag_core.db import SessionLocal
        from ag_core.services.operations import readiness

        db = SessionLocal()
        try:
            r = readiness(db)
        finally:
            db.close()
        return JSONResponse(status_code=200 if r["ready"] else 503, content=r)

    return app


app = create_app()
