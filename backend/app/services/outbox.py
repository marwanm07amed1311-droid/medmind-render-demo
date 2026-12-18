"""Transactional outbox writer: events are added in the SAME unit of work as the state change.

Nothing is committed here; the caller's commit makes the state change and its
events durable together (or neither). Payloads carry identifiers only.
"""

from __future__ import annotations

import json
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.models.messaging import OutboxEvent
from app.services.audit_writer import current_correlation_id

FORBIDDEN_PAYLOAD_KEYS = frozenset({"name", "phone", "email", "national_id", "value", "values", "results", "diagnosis", "findings", "impression"})


def add_outbox_event(
    session: Session, *, event_type: str, aggregate_type: str, aggregate_id: UUID, provider_id: UUID,
    patient_id: UUID | None, payload: dict,
) -> OutboxEvent:
    leaked = FORBIDDEN_PAYLOAD_KEYS & set(payload)
    if leaked:
        raise ValueError(f"outbox payloads carry identifiers only (refused keys: {sorted(leaked)})")
    event = OutboxEvent(
        id=uuid4(), event_type=event_type, aggregate_type=aggregate_type, aggregate_id=aggregate_id,
        provider_id=provider_id, patient_id=patient_id,
        payload_json=json.dumps({k: str(v) if isinstance(v, UUID) else v for k, v in payload.items()}, sort_keys=True),
        correlation_id=current_correlation_id(), publish_attempts=0,
    )
    session.add(event)
    session.flush()
    return event
