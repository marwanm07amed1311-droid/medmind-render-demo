"""API baseline: CORS, request IDs, and safe error responses.

Middleware order, outermost first:

    RequestIdMiddleware -> CORSMiddleware -> UnexpectedErrorMiddleware -> routes

Starlette runs an ``Exception`` handler outside all middleware, so a response
sent from there has no CORS or request ID header, and the exception is re-raised
to the server, which logs its message. UnexpectedErrorMiddleware therefore
answers inside CORS. The ``Exception`` handler only covers a failure in the
middleware itself.

A request validation failure answers ``{"code": ..., "message": ..., "fields": [...]}``.
The same model builds that response and its OpenAPI schema, so they cannot differ.
An unexpected exception answers ``{"code": "INTERNAL_ERROR", "message": ...}``.
Business-rule errors raised as HTTPException keep ``{"detail": {"code": ..., "message": ...}}``.

The request ID is in the X-Request-ID header, not the body, so the same failure
always has the same body. Nothing here logs or returns a request body, a submitted
value, or an exception message: those can hold patient data, credentials or SQL.
"""

from __future__ import annotations

import logging
import os
import re
import time
import traceback
from contextvars import ContextVar
from typing import Literal
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.datastructures import MutableHeaders
from starlette.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings

logger = logging.getLogger("uvicorn.error")

REQUEST_ID_HEADER = "X-Request-ID"
# Letters, digits and . _ - only, so an accepted ID cannot inject log lines or headers.
VALID_REQUEST_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
VALID_NAME_PART = re.compile(r"[A-Za-z0-9_-]{1,64}")
VALID_ERROR_CODE = re.compile(r"[a-z][a-z0-9_]{0,63}")
MAX_REPORTED_FIELDS = 50

# Fixed text. Pydantic's own messages can quote the submitted value.
FIELD_MESSAGES = {
    "missing": "This field is required.",
    "extra_forbidden": "This field is not allowed.",
    "string_too_short": "This value is too short.",
    "string_too_long": "This value is too long.",
    "string_pattern_mismatch": "This value has the wrong format.",
    "json_invalid": "The request body is not valid JSON.",
}
DEFAULT_FIELD_MESSAGE = "This value is not valid."
VALIDATION_MESSAGE = "The request is not valid. See fields for details."


class ValidationFieldError(BaseModel):
    """One failed field. Holds no submitted value."""

    model_config = ConfigDict(extra="forbid")

    field: str = Field(description="Where the failure is, such as body.national_id. Unusual names appear as [invalid-name].")
    code: str = Field(description="A stable failure type, such as missing.")
    message: str = Field(description="Fixed text describing the failure.")


class ValidationErrorResponse(BaseModel):
    """The response to a request that fails validation."""

    model_config = ConfigDict(extra="forbid")

    code: Literal["VALIDATION_ERROR"]
    message: str
    fields: list[ValidationFieldError] = Field(max_length=MAX_REPORTED_FIELDS)


VALIDATION_EXAMPLE = {
    "code": "VALIDATION_ERROR",
    "message": VALIDATION_MESSAGE,
    "fields": [{"field": "body.national_id", "code": "missing", "message": FIELD_MESSAGES["missing"]}],
}
VALIDATION_DESCRIPTION = (
    "The request failed validation. A route's own business rules can also answer 422, "
    'in the form {"detail": {"code": ..., "message": ...}}.'
)
DEFAULT_VALIDATION_SCHEMAS = ("HTTPValidationError", "ValidationError")

_current_request_id: ContextVar[str | None] = ContextVar("medmind_request_id", default=None)


def current_request_id() -> str | None:
    """The ID of the request being handled, for logging. None outside a request."""
    return _current_request_id.get()


def resolve_request_id(raw: bytes | None) -> str:
    """The client's ID if it is well formed, otherwise a newly generated one."""
    if raw is not None:
        value = raw.decode("latin-1")
        if VALID_REQUEST_ID.fullmatch(value):
            return value
    return uuid4().hex


def _scope_request_id(scope: Scope) -> str | None:
    return scope.get("state", {}).get("request_id")


def _route_label(scope: Scope) -> str:
    # The template, never the concrete path, which can hold a patient ID or reference.
    return getattr(scope.get("route"), "path", "unmatched")


def _internal_error() -> JSONResponse:
    return JSONResponse(
        status_code=500,
        content={
            "code": "INTERNAL_ERROR",
            "message": "An unexpected error occurred.",
        },
    )


def _log_unexpected(scope: Scope, error: Exception) -> None:
    # The type and innermost frames are enough to debug. The message can hold sensitive values.
    frames = traceback.extract_tb(error.__traceback__)[-3:]
    logger.error(
        "unexpected_exception request_id=%s method=%s route=%s error_type=%s origin=%s",
        _scope_request_id(scope),
        scope.get("method"),
        _route_label(scope),
        type(error).__name__,
        " < ".join(f"{os.path.basename(frame.filename)}:{frame.lineno}:{frame.name}" for frame in reversed(frames)),
    )


class RequestIdMiddleware:
    """Accepts or generates X-Request-ID, echoes it, and logs one line per request."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        raw = next((value for name, value in scope["headers"] if name == b"x-request-id"), None)
        request_id = resolve_request_id(raw)
        scope.setdefault("state", {})["request_id"] = request_id
        token = _current_request_id.set(request_id)
        status: int | None = None
        started = time.perf_counter()

        async def send_with_id(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        try:
            await self.app(scope, receive, send_with_id)
        finally:
            logger.info(
                "http_request request_id=%s method=%s route=%s status=%s elapsed_ms=%.2f",
                request_id,
                scope.get("method"),
                _route_label(scope),
                status,
                (time.perf_counter() - started) * 1000,
            )
            _current_request_id.reset(token)


class UnexpectedErrorMiddleware:
    """Turns an unhandled exception into the safe 500, inside CORS and the request ID."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        response_started = False

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception as error:
            _log_unexpected(scope, error)
            if response_started:
                # Too late to answer: the server has to close the connection.
                raise
            await _internal_error()(scope, receive, send)


async def unexpected_exception_handler(request: Request, error: Exception) -> JSONResponse:
    """Backstop for a failure in the middleware itself, which runs outside all of it."""
    _log_unexpected(request.scope, error)
    request_id = _scope_request_id(request.scope)
    response = _internal_error()
    if request_id:
        response.headers[REQUEST_ID_HEADER] = request_id
    return response


def _field_name(location: tuple) -> str:
    # A location part can be a key the client sent, so only safe names are kept.
    parts = []
    for part in location:
        text = str(part)
        parts.append(text if VALID_NAME_PART.fullmatch(text) else "[invalid-name]")
    return ".".join(parts)


def _field_error(error: dict) -> dict[str, str]:
    code = str(error.get("type", ""))
    return {
        "field": _field_name(tuple(error.get("loc", ()))),
        "code": code if VALID_ERROR_CODE.fullmatch(code) else "invalid",
        "message": FIELD_MESSAGES.get(code, DEFAULT_FIELD_MESSAGE),
    }


async def request_validation_handler(request: Request, error: RequestValidationError) -> JSONResponse:
    """A stable 422. Never uses the error's input, context or message, which can hold submitted values."""
    errors = error.errors()
    fields = [_field_error(item) for item in errors[:MAX_REPORTED_FIELDS]]
    logger.info(
        "request_validation_failed request_id=%s route=%s errors=%s",
        _scope_request_id(request.scope),
        _route_label(request.scope),
        len(errors),
    )
    body = ValidationErrorResponse(code="VALIDATION_ERROR", message=VALIDATION_MESSAGE, fields=fields)
    return JSONResponse(status_code=422, content=body.model_dump())


def _replace_validation_schema(schema: dict) -> None:
    """Documents the real 422 on every operation that FastAPI gave its default one."""
    model = ValidationErrorResponse.model_json_schema(ref_template="#/components/schemas/{model}")
    components = schema.setdefault("components", {}).setdefault("schemas", {})
    components.update(model.pop("$defs", {}))
    components["ValidationErrorResponse"] = model
    default_reference = "#/components/schemas/HTTPValidationError"

    for path_item in schema.get("paths", {}).values():
        for operation in path_item.values():
            responses = operation.get("responses", {}) if isinstance(operation, dict) else {}
            content = responses.get("422", {}).get("content", {}).get("application/json", {})
            if content.get("schema", {}).get("$ref") == default_reference:
                responses["422"] = {
                    "description": VALIDATION_DESCRIPTION,
                    "content": {
                        "application/json": {
                            "schema": {"$ref": "#/components/schemas/ValidationErrorResponse"},
                            "example": VALIDATION_EXAMPLE,
                        }
                    },
                }

    for name in DEFAULT_VALIDATION_SCHEMAS:
        components.pop(name, None)


def _document_validation_errors(app: FastAPI) -> None:
    generate = app.openapi

    def openapi() -> dict:
        generated_before = app.openapi_schema is not None
        schema = generate()  # FastAPI caches this on the app, so it is changed only once.
        if not generated_before:
            _replace_validation_schema(schema)
        return schema

    app.openapi = openapi


def install_api_baseline(app: FastAPI, settings: Settings) -> None:
    """Adds the handlers and middleware. A bad CORS setting raises CorsConfigError here, so startup stops."""
    origins = settings.cors_origin_list
    methods = settings.cors_method_list
    headers = settings.cors_header_list

    app.add_exception_handler(RequestValidationError, request_validation_handler)
    app.add_exception_handler(Exception, unexpected_exception_handler)
    _document_validation_errors(app)

    # add_middleware puts each new one outermost.
    app.add_middleware(UnexpectedErrorMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_methods=methods,
        allow_headers=headers,
        allow_credentials=settings.cors_allow_credentials,
        expose_headers=[REQUEST_ID_HEADER],
    )
    app.add_middleware(RequestIdMiddleware)
