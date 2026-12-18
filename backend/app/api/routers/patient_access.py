"""API Blueprint patient routes that were missing.

GET  /patients                 staff directory of this provider's patients
POST /patient-identity/verify  hands off: national id + phone isn't an approved proof (Q4)

(POST /patients is the existing POST /patients/resolve, registered in
patients.py under both paths.)
"""

import threading
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.api.dependencies import (
    CurrentProvider,
    PatientServiceDependency,
    StaffAuditServiceDependency,
)
from app.core.config import get_settings
from app.core.front_desk_handoff import front_desk_handoff
from app.schemas.patient_directory import (
    PatientDirectoryItem,
    PatientIdentityVerifyRequest,
    PatientIdentityVerifyResponse,
)
from app.security.booking_auth import require_booking_service
from app.security.branch_scope import staff_branch_scope
from app.security.login_throttle import LoginThrottle
from app.security.rbac import require_staff_roles
from app.security.staff_context import StaffContext

directory_router = APIRouter(prefix="/patients", tags=["patients"])

# Same caller check as the other routes the MCP server calls (booking_auth.py).
identity_router = APIRouter(
    prefix="/patient-identity",
    tags=["patients"],
    dependencies=[Depends(require_booking_service)],
)

DirectoryStaff = Annotated[
    StaffContext,
    Depends(require_staff_roles("provider_admin", "receptionist")),
]


@directory_router.get("", response_model=list[PatientDirectoryItem])
def list_patients(
    provider: CurrentProvider,
    staff: DirectoryStaff,
    service: PatientServiceDependency,
    audit: StaffAuditServiceDependency,
    # WP-0 §2 / NC-3: no directory listing without a search term (owner decision
    # 2026-11-13). A missing or blank q is refused with 422 before any read.
    q: Annotated[str, Query(min_length=2, max_length=100)],
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0, le=10_000)] = 0,
) -> list[PatientDirectoryItem]:
    """Patients registered with the caller's provider only (name, exact phone or code in q)."""
    if not q.strip():
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "SEARCH_TERM_REQUIRED", "message": "A search term is required."},
        )
    patients = service.list_directory(
        provider_id=provider.id,
        query=q.strip(),
        branch_ids=staff_branch_scope(service.repository.session, staff),
        limit=limit,
        offset=offset,
    )

    audit.record(
        provider_id=staff.provider_id,
        user_id=staff.user_id,
        membership_id=staff.membership_id,
        action="patient.list",
        resource_type="patient",
        outcome="success",
    )

    return [PatientDirectoryItem(**patient.model_dump(exclude={"existing_patient"})) for patient in patients]


# Wrong national-id + phone pairs per patient, on the staff first-visit check, so it
# can't be used to guess a patient's phone number. Process-local, like the staff login throttle.
_verify_throttle: LoginThrottle | None = None
_verify_throttle_lock = threading.Lock()


def get_identity_verify_throttle() -> LoginThrottle:
    global _verify_throttle

    with _verify_throttle_lock:
        if _verify_throttle is None:
            settings = get_settings()
            _verify_throttle = LoginThrottle(
                max_failures=settings.staff_login_max_failures,
                window_seconds=settings.staff_login_window_minutes * 60,
            )
        return _verify_throttle


@identity_router.post("/verify", response_model=PatientIdentityVerifyResponse)
def verify_patient_identity(
    data: PatientIdentityVerifyRequest,
) -> PatientIdentityVerifyResponse:
    """Owner decision Q4: national id + phone is not approved as proof of identity, so
    this answers nothing about them, reads no record, and can't be used as an oracle."""
    raise front_desk_handoff()
