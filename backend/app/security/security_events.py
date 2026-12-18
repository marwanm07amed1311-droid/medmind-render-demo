"""Structured security events: requests refused by an authentication or authorization check.

Separate from the staff audit log, which records what staff did and lives in the database.
This writes nothing to the database. It is a child of the application's ``uvicorn.error``
logger, so its lines reach the same handlers, and a deployment can route them elsewhere by
attaching a handler to ``uvicorn.error.security``.

A logging call succeeding does not mean an event was retained. Retention depends on where
the deployment sends the process's log output.

An event holds only the fields built here. Nothing from the request is copied into one except
its method, its route template and the ID the request ID middleware has already validated.
Tokens, headers, bodies, exception messages, patient data and the submitted tenant value are
never passed to this module.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from starlette.requests import Request

SECURITY_LOGGER_NAME = "uvicorn.error.security"

logger = logging.getLogger(SECURITY_LOGGER_NAME)
# Reports a failure of this logger. Never calls back into this module.
failure_logger = logging.getLogger("uvicorn.error")


@dataclass(frozen=True)
class _Definition:
    event_type: str
    severity: int
    reason_code: str
    http_status: int


CREDENTIALS_MISSING = "CREDENTIALS_MISSING"
CREDENTIALS_INVALID = "CREDENTIALS_INVALID"
STAFF_ACCOUNT_UNAVAILABLE = "STAFF_ACCOUNT_UNAVAILABLE"
STAFF_MEMBERSHIP_NOT_MATCHED = "STAFF_MEMBERSHIP_NOT_MATCHED"
STAFF_MEMBERSHIP_INACTIVE = "STAFF_MEMBERSHIP_INACTIVE"
ROLE_NOT_PERMITTED = "ROLE_NOT_PERMITTED"
TENANT_MEMBERSHIP_MISMATCH = "TENANT_MEMBERSHIP_MISMATCH"
CROSS_TENANT_ACCESS_ATTEMPT = "CROSS_TENANT_ACCESS_ATTEMPT"

_EVENTS = {
    CREDENTIALS_MISSING: _Definition("authentication_failed", logging.WARNING, "no_bearer_token", 401),
    CREDENTIALS_INVALID: _Definition("authentication_failed", logging.WARNING, "invalid_or_expired_token", 401),
    # The token is genuine, but no active account has its ID: the lookup can't say which of the two.
    STAFF_ACCOUNT_UNAVAILABLE: _Definition("authentication_failed", logging.WARNING, "account_missing_or_inactive", 401),
    # The token is genuine, but names no membership of this user at this tenant.
    STAFF_MEMBERSHIP_NOT_MATCHED: _Definition("authentication_failed", logging.WARNING, "membership_not_matched", 401),
    # The token's own membership at this tenant exists, and is inactive.
    STAFF_MEMBERSHIP_INACTIVE: _Definition("authorization_denied", logging.WARNING, "membership_not_active", 403),
    ROLE_NOT_PERMITTED: _Definition("authorization_denied", logging.WARNING, "role_not_allowed_for_route", 403),
    # The requested tenant matches no active provider, so it can't be named safely.
    TENANT_MEMBERSHIP_MISMATCH: _Definition("tenant_access_denied", logging.WARNING, "requested_tenant_not_resolved", 403),
    # A real, different provider. Its verified ID is logged, not what the caller sent.
    CROSS_TENANT_ACCESS_ATTEMPT: _Definition("tenant_access_denied", logging.ERROR, "token_tenant_differs_from_requested", 403),
}


def _text(value: UUID | str | None) -> str | None:
    return None if value is None else str(value)


def _build_event(
    request: Request,
    event_code: str,
    actor_user_id: UUID | None,
    actor_membership_id: UUID | None,
    actor_tenant_id: UUID | None,
    actor_role: str | None,
    requested_tenant_id: UUID | None,
) -> dict[str, object]:
    definition = _EVENTS[event_code]
    return {
        "event_type": definition.event_type,
        "event_code": event_code,
        "severity": logging.getLevelName(definition.severity),
        "outcome": "denied",
        "reason_code": definition.reason_code,
        "http_status": definition.http_status,
        "http_method": request.method,
        # The template, never the concrete path, which can hold an appointment reference.
        "route_template": getattr(request.scope.get("route"), "path", "unknown"),
        "request_id": request.scope.get("state", {}).get("request_id"),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "actor_user_id": _text(actor_user_id),
        "actor_membership_id": _text(actor_membership_id),
        "actor_tenant_id": _text(actor_tenant_id),
        "actor_role": actor_role,
        "requested_tenant_id": _text(requested_tenant_id),
    }


def _report_failure(event_code: str, error: Exception) -> None:
    # The type only: an exception's message can hold anything.
    try:
        failure_logger.error("security_event_log_failed event_code=%s error_type=%s", event_code, type(error).__name__)
    except Exception:
        pass


def emit_security_event(
    request: Request,
    event_code: str,
    *,
    actor_user_id: UUID | None = None,
    actor_membership_id: UUID | None = None,
    actor_tenant_id: UUID | None = None,
    actor_role: str | None = None,
    requested_tenant_id: UUID | None = None,
) -> None:
    """Logs one event. Never raises, so a logging failure can't change the refusal it describes."""
    try:
        event = _build_event(
            request, event_code, actor_user_id, actor_membership_id, actor_tenant_id, actor_role, requested_tenant_id,
        )
        logger.log(
            _EVENTS[event_code].severity,
            "security_event %s",
            json.dumps(event, sort_keys=True),
            extra={"security_event": event},
        )
    except Exception as error:
        _report_failure(event_code, error)
