from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.front_desk_handoff import (
    REASON_PATIENT_DATA_CHANGE,
    front_desk_handoff,
)
from app.security.booking_auth import require_booking_service
from app.schemas.patient import (
    PatientLookupRequest,
    PatientLookupResponse,
    PatientResolveRequest,
    PatientResolution,
    PatientProfileUpdateRequest,
    PatientProfileUpdateResponse,
)


# Every route here is called by the MCP server for the AI agent: the booking
# service credential is checked before the tenant lookup
# (app/security/booking_auth.py).
#
# Owner decision Q4: that credential doesn't prove who the caller is, and neither
# does a national ID or phone number. So these routes read no patient record. They
# can't show whether a national ID belongs to anyone, so they can't be used to
# enumerate patients. Authorized staff use /staff/patients and /patients.
router = APIRouter(
    prefix="/patients",
    tags=["patients"],
    dependencies=[Depends(require_booking_service)],
)


# API Blueprint path: POST /patients is the same handler as POST /patients/resolve.
@router.post(
    "",
    response_model=PatientResolution,
)
@router.post(
    "/resolve",
    response_model=PatientResolution,
)
def resolve_patient(
    data: PatientResolveRequest,
) -> PatientResolution:
    raise front_desk_handoff()


@router.post(
    "/lookup",
    response_model=PatientLookupResponse,
)
def lookup_patient(
    data: PatientLookupRequest,
) -> PatientLookupResponse:
    raise front_desk_handoff()


# Owner decision: only authorized staff may change global name and phone. No staff
# permission for that exists yet, so no path in the application changes them.
@router.patch(
    "/{patient_id}/profile",
    response_model=PatientProfileUpdateResponse,
)
def update_patient_profile(
    patient_id: UUID,
    data: PatientProfileUpdateRequest,
) -> PatientProfileUpdateResponse:
    raise front_desk_handoff(REASON_PATIENT_DATA_CHANGE)
