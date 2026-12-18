"""Staff create, cancel and reschedule.

These reuse the AppointmentService methods the AI booking routes use, so slot
locking, availability and state rules are the same. The appointment, its history,
the audit row and the idempotency receipt share one commit.

Authentication comes before the tenant lookup here: see app/security/staff_route_auth.py.
"""

import logging
from typing import Annotated

from fastapi import (
    APIRouter,
    Depends,
    Header,
    HTTPException,
    status,
)

from app.api.dependencies import (
    AppointmentServiceDependency,
    StaffAuditServiceDependency,
)
from app.api.routers.patient_access import (
    get_identity_verify_throttle,
)
from app.schemas.appointment import (
    AppointmentCancelResponse,
    AppointmentCreateResponse,
    AppointmentRescheduleResponse,
    StaffAppointmentCancelRequest,
    StaffAppointmentCreateRequest,
    StaffAppointmentRescheduleRequest,
    StaffBookingCancel,
    StaffBookingCreate,
    StaffBookingReschedule,
)
from app.security.login_throttle import (
    LoginThrottle,
)
from app.services.patient_branch_profile_service import (
    INACTIVE_REGISTRATION_CODE,
    LEGACY_INACTIVE_PROFILE_CODE,
    LEGACY_INACTIVE_PROFILE_MESSAGE,
)
from app.security.staff_context import (
    StaffContext,
)
from app.security.staff_route_auth import (
    AuthorizedProvider,
    require_appointment_writer,
)

logger = logging.getLogger("uvicorn.error")

router = APIRouter(
    prefix="/staff/appointments",
    tags=["staff appointments"],
)


StaffAppointmentWriter = Annotated[
    StaffContext,
    Depends(require_appointment_writer),
]

RequiredIdempotencyKey = Annotated[
    str,
    Header(
        alias="Idempotency-Key",
        min_length=8,
        max_length=128,
        # The service strips the key, and refuses one left empty.
        pattern=r"\S",
    ),
]


@router.post(
    "",
    response_model=AppointmentCreateResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_staff_appointment(
    data: StaffAppointmentCreateRequest,
    provider: AuthorizedProvider,
    staff: StaffAppointmentWriter,
    service: AppointmentServiceDependency,
    audit: StaffAuditServiceDependency,
    identity_throttle: Annotated[
        LoginThrottle,
        Depends(get_identity_verify_throttle),
    ],
    idempotency_key: RequiredIdempotencyKey,
) -> AppointmentCreateResponse:

    try:
        return service.create_confirmed_booking(
            provider_id=provider.id,
            provider_timezone=provider.timezone,
            data=StaffBookingCreate(
                **data.model_dump(),
                created_by_reference=str(staff.user_id),
            ),
            idempotency_key=idempotency_key,
            audit=audit.appointment_write_hook(
                staff=staff,
                action="appointment.create",
            ),
            registration_audit=audit.first_visit_registration_hook(
                staff=staff,
            ),
            identity_throttle=identity_throttle,
        )
    except HTTPException as exc:
        # CD-1 Option B compatibility shim: this route keeps its legacy wire code.
        if isinstance(exc.detail, dict) and exc.detail.get("code") == INACTIVE_REGISTRATION_CODE:
            logger.info("legacy_error_code_mapped route=staff_appointments.create code=%s", LEGACY_INACTIVE_PROFILE_CODE)
            raise HTTPException(
                status_code=exc.status_code,
                detail={"code": LEGACY_INACTIVE_PROFILE_CODE, "message": LEGACY_INACTIVE_PROFILE_MESSAGE},
            ) from exc
        raise


@router.post(
    "/{appointment_reference}/cancel",
    response_model=AppointmentCancelResponse,
)
def cancel_staff_appointment(
    appointment_reference: str,
    data: StaffAppointmentCancelRequest,
    provider: AuthorizedProvider,
    staff: StaffAppointmentWriter,
    service: AppointmentServiceDependency,
    audit: StaffAuditServiceDependency,
    idempotency_key: RequiredIdempotencyKey,
) -> AppointmentCancelResponse:

    return service.cancel_booking(
        provider_id=provider.id,
        appointment_reference=appointment_reference,
        data=StaffBookingCancel(
            **data.model_dump(),
            actor_reference=str(staff.user_id),
        ),
        idempotency_key=idempotency_key,
        audit=audit.appointment_write_hook(
            staff=staff,
            action="appointment.cancel",
        ),
    )


@router.post(
    "/{appointment_reference}/reschedule",
    response_model=AppointmentRescheduleResponse,
)
def reschedule_staff_appointment(
    appointment_reference: str,
    data: StaffAppointmentRescheduleRequest,
    provider: AuthorizedProvider,
    staff: StaffAppointmentWriter,
    service: AppointmentServiceDependency,
    audit: StaffAuditServiceDependency,
    idempotency_key: RequiredIdempotencyKey,
) -> AppointmentRescheduleResponse:

    return service.reschedule_booking(
        provider_id=provider.id,
        provider_timezone=provider.timezone,
        appointment_reference=appointment_reference,
        data=StaffBookingReschedule(
            **data.model_dump(),
            actor_reference=str(staff.user_id),
        ),
        idempotency_key=idempotency_key,
        audit=audit.appointment_write_hook(
            staff=staff,
            action="appointment.reschedule",
        ),
    )
