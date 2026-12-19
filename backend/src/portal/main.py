"""HTTP application entry point."""

import logging
import os
import time
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from portal.auth.recovery import router as recovery_router
from portal.auth.routes import router as auth_router
from portal.auth.service import AdminAuth
from portal.customers.routes import router as customers_router
from portal.errors import PortalError
from portal.logging_config import configure_logging, log_event
from portal.workflows.documents import router as documents_router
from portal.workflows.scanner import ClamAVScanner
from portal.workflows.tasks import router as tasks_router

STATE_CHANGING = {"POST", "PUT", "PATCH", "DELETE"}


def error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status, content={"error": {"code": code, "message": message}}
    )


def create_app(
    db_factory: sessionmaker | None = None,
    allowed_origin: str | None = None,
    secure_cookie: bool | None = None,
) -> FastAPI:
    configure_logging()
    # Interactive docs are off by default; the contract is committed as openapi.json.
    docs = os.environ.get("PORTAL_ENABLE_API_DOCS", "false").lower() == "true"
    app = FastAPI(
        title="Customer Portal API",
        version="0.1.0",
        docs_url="/docs" if docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if docs else None,
    )
    database_url = os.environ.get("DATABASE_URL")
    if db_factory is None and database_url:
        engine = create_engine(database_url, pool_pre_ping=True, hide_parameters=True)
        db_factory = sessionmaker(bind=engine)
    app.state.db_factory = db_factory
    app.state.admin_auth = AdminAuth(db_factory) if db_factory else None
    app.state.allowed_origin = allowed_origin or os.environ.get("PORTAL_ORIGIN")
    if secure_cookie is None:
        secure_cookie = (
            os.environ.get("PORTAL_COOKIE_SECURE", "true").lower() != "false"
        )
    app.state.secure_cookie = secure_cookie
    scanner_socket = os.environ.get("CLAMAV_SOCKET")
    app.state.document_scanner = (
        ClamAVScanner(scanner_socket) if scanner_socket else None
    )
    app.include_router(auth_router)
    app.include_router(recovery_router)
    app.include_router(customers_router)
    app.include_router(tasks_router)
    app.include_router(documents_router)

    @app.exception_handler(PortalError)
    async def portal_error_handler(request: Request, exc: PortalError) -> JSONResponse:
        return error_response(exc.status, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return error_response(422, "VALIDATION_ERROR", "Invalid request.")

    @app.exception_handler(Exception)
    async def unexpected_error_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        # The traceback goes to server logs only; the caller learns nothing internal.
        logging.getLogger("portal").error(
            '{"event": "unhandled_error", "requestId": "%s", "errorType": "%s"}',
            getattr(request.state, "request_id", "unknown"),
            type(exc).__name__,
            exc_info=exc,
        )
        return error_response(500, "INTERNAL_ERROR", "Something went wrong.")

    @app.middleware("http")
    async def guard(request: Request, call_next):
        request.state.request_id = uuid4().hex
        started = time.perf_counter()
        rejected: JSONResponse | None = None
        if request.method in STATE_CHANGING and request.url.path.startswith("/api/"):
            # Cross-site request forgery defence for every state-changing endpoint:
            # the browser sends the page's own origin, which an attacker cannot forge.
            allowed = request.app.state.allowed_origin
            if not allowed:
                rejected = error_response(
                    503, "SERVICE_UNAVAILABLE", "The portal is not configured."
                )
            elif request.headers.get("origin") != allowed:
                rejected = error_response(
                    403, "INVALID_ORIGIN", "Request origin is not allowed."
                )
        response = rejected or await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        if request.url.scheme == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000"
        log_event(
            "http_request",
            requestId=request.state.request_id,
            method=request.method,
            path=request.url.path,
            status=response.status_code,
            durationMs=round((time.perf_counter() - started) * 1000),
        )
        return response

    @app.get("/api/v1/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app


app = create_app()
