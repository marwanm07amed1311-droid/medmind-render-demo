"""Persist security events (gap analysis 4.8 security_events): a logging handler on
uvicorn.error.security that writes each structured event to the security_events table.

It never raises into the request (failures are reported by type only) and writes in its
own short session, so a refusal is persisted even when the request's own transaction is
rolled back.
"""

from __future__ import annotations

import logging
from uuid import UUID, uuid4

from app.security.security_events import SECURITY_LOGGER_NAME

_SEVERITY = {logging.WARNING: "warning", logging.ERROR: "error", logging.CRITICAL: "critical", logging.INFO: "info"}


def _uuid(value) -> UUID | None:
    try:
        return UUID(str(value)) if value else None
    except ValueError:
        return None


class SecurityEventDbHandler(logging.Handler):
    def __init__(self, session_factory) -> None:
        super().__init__(level=logging.INFO)
        self.session_factory = session_factory

    def emit(self, record: logging.LogRecord) -> None:
        event = getattr(record, "security_event", None)
        if not isinstance(event, dict):
            return
        try:
            from app.models.compliance import SecurityEventRecord

            with self.session_factory() as session:
                session.add(SecurityEventRecord(
                    id=uuid4(), event_code=str(event.get("event_code", ""))[:60], event_type=str(event.get("event_type", ""))[:60],
                    severity=_SEVERITY.get(record.levelno, "info"), http_status=event.get("http_status"),
                    route=str(event.get("route_template") or "")[:200] or None, method=str(event.get("http_method") or "")[:10] or None,
                    request_id=str(event.get("request_id") or "")[:64] or None,
                    actor_user_id=_uuid(event.get("actor_user_id")), actor_tenant_id=_uuid(event.get("actor_tenant_id")),
                ))
                session.commit()
        except Exception as error:  # never let persistence change the refusal it records
            logging.getLogger("uvicorn.error").error("security_event_persist_failed error_type=%s", type(error).__name__)


def install_security_event_persistence(session_factory) -> SecurityEventDbHandler:
    logger = logging.getLogger(SECURITY_LOGGER_NAME)
    for handler in logger.handlers:
        if isinstance(handler, SecurityEventDbHandler):
            return handler
    handler = SecurityEventDbHandler(session_factory)
    logger.addHandler(handler)
    # Persisted events must not be dropped by an inherited WARNING threshold.
    if logger.getEffectiveLevel() > logging.INFO:
        logger.setLevel(logging.INFO)
    return handler
