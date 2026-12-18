"""Outbound calls (Proposed contract in the weekly plan).

POST /outbound-calls            enqueue a consented call        (staff: provider_admin, receptionist)
GET  /outbound-calls/{id}       track it                        (staff)
POST /outbound-calls/{id}/cancel cancel a queued call           (staff)
POST /outbound-calls/claim      the voice gateway takes due jobs (trusted gateway service)
POST /outbound-calls/events     authenticated status callback    (trusted gateway service)

``claim`` is the hand-off seam to the voice gateway / Asterisk. It is the
only place the recipient phone number is returned, and only to a configured
gateway service that is allowed for the X-Tenant-ID provider. These routes
queue and track calls; placing the real call is the voice-gateway side.
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Response, status

from app.api.dependencies import (
    CurrentProvider,
    OutboundCallServiceDependency,
    StaffAuditServiceDependency,
)
from app.schemas.outbound_call import (
    OutboundCallClaimRequest,
    OutboundCallClaimResponse,
    OutboundCallCreate,
    OutboundCallEventIn,
    OutboundCallEventOut,
    OutboundCallOut,
)
from app.security.rbac import require_staff_roles
from app.security.service_auth import AuthorizedService, require_gateway_service
from app.security.staff_context import StaffContext

router = APIRouter(prefix="/outbound-calls", tags=["outbound calls"])

CallStaff = Annotated[
    StaffContext,
    Depends(require_staff_roles("provider_admin", "receptionist")),
]

IdempotencyKey = Annotated[
    str | None,
    Header(alias="Idempotency-Key", min_length=8, max_length=128),
]


@router.post(
    "",
    response_model=OutboundCallOut,
    status_code=status.HTTP_201_CREATED,
)
def create_outbound_call(
    data: OutboundCallCreate,
    response: Response,
    provider: CurrentProvider,
    staff: CallStaff,
    service: OutboundCallServiceDependency,
    audit: StaffAuditServiceDependency,
    idempotency_key: IdempotencyKey = None,
) -> OutboundCallOut:
    """Queue a call. 403 CONSENT_REQUIRED / CONTACT_PREFERENCE_BLOCKED if the
    patient may not be called; 409 QUIET_HOURS inside the patient's quiet hours.
    A repeat with the same Idempotency-Key returns the same call with 200."""
    call, created = service.create_call(
        provider_id=provider.id,
        provider_timezone=provider.timezone,
        requested_by_user_id=staff.user_id,
        data=data,
        idempotency_key=idempotency_key,
        audit=audit.patient_write_hook(
            staff=staff,
            action="outbound_call.create",
            resource_type="outbound_call",
            patient_id=data.patient_id,
        ),
    )

    if not created:
        response.status_code = status.HTTP_200_OK

    return call


# Gateway-only routes. Declared before "/{call_id}" routes; the token and the
# gateway identity are checked before any tenant lookup.
@router.post(
    "/claim",
    response_model=OutboundCallClaimResponse,
    dependencies=[Depends(require_gateway_service)],
)
def claim_outbound_calls(
    data: OutboundCallClaimRequest,
    provider: CurrentProvider,
    caller: AuthorizedService,
    service: OutboundCallServiceDependency,
) -> OutboundCallClaimResponse:
    claimed = service.claim_calls(
        provider_id=provider.id,
        provider_timezone=provider.timezone,
        service_name=caller.name,
        limit=data.limit,
    )
    return OutboundCallClaimResponse(calls=claimed)


@router.post(
    "/events",
    response_model=OutboundCallEventOut,
    dependencies=[Depends(require_gateway_service)],
)
def receive_outbound_call_event(
    data: OutboundCallEventIn,
    provider: CurrentProvider,
    caller: AuthorizedService,
    service: OutboundCallServiceDependency,
) -> OutboundCallEventOut:
    """Status callback. The same event_id sent again changes nothing
    (duplicate=true); an event for a finished call is accepted but not applied."""
    return service.record_event(
        provider_id=provider.id,
        service_name=caller.name,
        event=data,
    )


@router.get(
    "/{call_id}",
    response_model=OutboundCallOut,
)
def get_outbound_call(
    call_id: UUID,
    provider: CurrentProvider,
    staff: CallStaff,
    service: OutboundCallServiceDependency,
    audit: StaffAuditServiceDependency,
) -> OutboundCallOut:
    call = service.get_call(provider_id=provider.id, call_id=call_id)

    audit.record(
        provider_id=staff.provider_id,
        user_id=staff.user_id,
        membership_id=staff.membership_id,
        patient_id=call.patient_id,
        action="outbound_call.read",
        resource_type="outbound_call",
        resource_id=str(call.id),
        outcome="success",
    )

    return call


@router.post(
    "/{call_id}/cancel",
    response_model=OutboundCallOut,
)
def cancel_outbound_call(
    call_id: UUID,
    provider: CurrentProvider,
    staff: CallStaff,
    service: OutboundCallServiceDependency,
    audit: StaffAuditServiceDependency,
) -> OutboundCallOut:
    return service.cancel_call(
        provider_id=provider.id,
        call_id=call_id,
        audit=audit.write_hook(
            staff=staff,
            action="outbound_call.cancel",
            resource_type="outbound_call",
        ),
    )
