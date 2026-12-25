"""Builds the web application: routes, errors, request IDs and headers."""

from __future__ import annotations

import logging
import re
import time
from collections.abc import Awaitable, Callable
from http import HTTPStatus
from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from kshetra.api.routes import admin, auth, centre, fields, me
from kshetra.api.security import SECURITY_HEADERS, check_origin
from kshetra.config import Settings
from kshetra.domain.errors import KshetraError
from kshetra.logs import request_id
from kshetra.ports import Deps

MAX_BODY = 100_000
VALID_ID = re.compile(r"[\w-]{8,64}")
log = logging.getLogger("kshetra.api")


def problem(status: int, code: str, title: str, **more: Any) -> JSONResponse:
    """One shape for every error, RFC 9457."""
    body = {"status": status, "code": code, "title": title, "request_id": request_id.get()}
    headers = {"Retry-After": "3"} if status == HTTPStatus.SERVICE_UNAVAILABLE else None
    return JSONResponse(
        body | more, status_code=status, headers=headers, media_type="application/problem+json"
    )


def create_app(settings: Settings, deps: Deps) -> FastAPI:
    app = FastAPI(
        title=settings.project_name,
        openapi_url="/api/v1/openapi.json" if settings.is_local else None,
        docs_url="/api/v1/docs" if settings.is_local else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.deps = deps
    for router in (auth.router, me.router, fields.router, centre.router, admin.router):
        app.include_router(router, prefix="/api/v1")
    if settings.is_local:
        app.include_router(auth.local_router, prefix="/api/v1")

    @app.get("/health", include_in_schema=False)
    def health() -> dict[str, str]:
        """Does not ask the database, so a health check never wakes it."""
        return {"status": "ok"}

    _add_errors(app)
    _add_middleware(app, settings)
    return app


def _add_errors(app: FastAPI) -> None:
    @app.exception_handler(KshetraError)
    async def expected(_request: Request, error: KshetraError) -> JSONResponse:
        return problem(error.status, error.code, error.title, detail=str(error) or None)

    @app.exception_handler(RequestValidationError)
    async def bad_input(_request: Request, error: RequestValidationError) -> JSONResponse:
        # The values themselves are left out, since they can be private.
        where = [".".join(str(x) for x in e["loc"][1:]) for e in error.errors()]
        return problem(422, "input_invalid", "Some values are not valid", fields=where)

    @app.exception_handler(HTTPException)
    async def http(_request: Request, error: HTTPException) -> JSONResponse:
        code = "not_found" if error.status_code in (404, 405) else "error"
        return problem(error.status_code, code, HTTPStatus(error.status_code).phrase)


def _add_middleware(app: FastAPI, settings: Settings) -> None:
    from_cloudfront = check_origin(settings)

    @app.middleware("http")
    async def around(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        given = request.headers.get("x-request-id", "")
        token = request_id.set(given if VALID_ID.fullmatch(given) else uuid4().hex)
        started = time.perf_counter()
        try:
            size = request.headers.get("content-length", "0")
            if not from_cloudfront(request):
                response: Response = problem(403, "not_found", "Not found")
            elif not size.isdigit() or int(size) > MAX_BODY:
                response = problem(413, "input_invalid", "The request is too large")
            else:
                try:
                    response = await call_next(request)
                except Exception:
                    log.exception("request_crashed")
                    response = problem(500, "error", "Something went wrong")
            for name, value in SECURITY_HEADERS.items():
                response.headers.setdefault(name, value)
            response.headers["X-Request-ID"] = request_id.get() or ""
            route = request.scope.get("route")
            log.info(
                "request",
                extra={
                    "method": request.method,
                    "route": getattr(route, "path", "unknown"),  # never the full address
                    "status": response.status_code,
                    "ms": round((time.perf_counter() - started) * 1000),
                },
            )
            return response
        finally:
            request_id.reset(token)
