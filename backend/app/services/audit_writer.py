"""One audit writer for every actor type (staff, patient, service, platform admin, system).

Rows go to staff_audit_logs (extended by WP-3 / P0.1) and are hash-chained per
provider by the flush listener in app/models/guards.py. Rows hold identifiers
and codes only: never names, phone numbers, identifiers or clinical values.
"""

from __future__ import annotations

from contextvars import ContextVar
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.models.staff_audit_log import StaffAuditLog

# An explicit correlation id (workers, jobs); HTTP requests fall back to the X-Request-ID that
# app.core.api_baseline.RequestIdMiddleware binds for every request (audit D-23).
correlation_id_var: ContextVar[str | None] = ContextVar("medmind_correlation_id", default=None)


def current_correlation_id() -> str | None:
    value = correlation_id_var.get()
    if value:
        return value[:64]
    from app.core.api_baseline import current_request_id

    request_id = current_request_id()
    return request_id[:64] if request_id else None

OUTCOMES = frozenset({"success", "not_found", "denied", "error"})


def write_audit(
    session: Session,
    *,
    provider_id: UUID,
    action: str,
    resource_type: str,
    outcome: str,
    actor_type: str = "staff",
    user_id: UUID | None = None,
    membership_id: UUID | None = None,
    patient_account_id: UUID | None = None,
    service_name: str | None = None,
    patient_id: UUID | None = None,
    resource_id: str | UUID | None = None,
    purpose: str | None = None,
    branch_id: UUID | None = None,
    reason_code: str | None = None,
    access_basis: str | None = None,
    grant_id: UUID | None = None,
    commit: bool = False,
) -> StaffAuditLog:
    if outcome not in OUTCOMES:
        raise ValueError("unknown audit outcome")
    row = StaffAuditLog(
        id=uuid4(),
        provider_id=provider_id,
        user_id=user_id,
        membership_id=membership_id,
        patient_id=patient_id,
        action=action[:100],
        resource_type=resource_type[:50],
        resource_id=None if resource_id is None else str(resource_id)[:100],
        outcome=outcome,
        actor_type=actor_type,
        patient_account_id=patient_account_id,
        service_name=service_name,
        purpose=purpose,
        branch_id=branch_id,
        correlation_id=current_correlation_id(),
        reason_code=reason_code,
        access_basis=access_basis,
        grant_id=grant_id,
    )
    session.add(row)
    session.flush()
    if commit:
        session.commit()
    return row
