"""Staff maintenance of a patient's call consent and contact preferences.

Automated outbound calls are refused unless a consent of status "granted"
exists for the provider + patient (see outbound_call_service.py).
"""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import (
    CurrentProvider,
    OutboundCallServiceDependency,
    StaffAuditServiceDependency,
)
from app.schemas.outbound_call import (
    CommunicationPreferenceOut,
    CommunicationPreferenceUpsert,
    ConsentOut,
    ConsentUpsert,
)
from app.security.rbac import require_staff_roles
from app.security.staff_context import StaffContext

router = APIRouter(
    prefix="/staff/patients/{patient_id}",
    tags=["patient consent"],
)

ConsentStaff = Annotated[
    StaffContext,
    Depends(require_staff_roles("provider_admin", "receptionist")),
]


@router.put("/call-consent", response_model=ConsentOut)
def set_call_consent(
    patient_id: UUID,
    data: ConsentUpsert,
    provider: CurrentProvider,
    staff: ConsentStaff,
    service: OutboundCallServiceDependency,
    audit: StaffAuditServiceDependency,
) -> ConsentOut:
    consent = service.set_consent(
        provider_id=provider.id,
        patient_id=patient_id,
        data=data,
        recorded_by_user_id=staff.user_id,
        audit=audit.patient_write_hook(
            staff=staff,
            action=f"call_consent.{data.status}",
            resource_type="patient_consent",
            patient_id=patient_id,
        ),
    )
    return ConsentOut.model_validate(consent)


@router.get("/call-consent", response_model=ConsentOut)
def get_call_consent(
    patient_id: UUID,
    provider: CurrentProvider,
    staff: ConsentStaff,
    service: OutboundCallServiceDependency,
    audit: StaffAuditServiceDependency,
) -> ConsentOut:
    consent = service.get_consent(provider_id=provider.id, patient_id=patient_id)

    audit.record(
        provider_id=staff.provider_id,
        user_id=staff.user_id,
        membership_id=staff.membership_id,
        patient_id=patient_id,
        action="call_consent.read",
        resource_type="patient_consent",
        resource_id=str(consent.id),
        outcome="success",
    )

    return ConsentOut.model_validate(consent)


@router.put("/communication-preferences", response_model=CommunicationPreferenceOut)
def set_communication_preferences(
    patient_id: UUID,
    data: CommunicationPreferenceUpsert,
    provider: CurrentProvider,
    staff: ConsentStaff,
    service: OutboundCallServiceDependency,
    audit: StaffAuditServiceDependency,
) -> CommunicationPreferenceOut:
    preference = service.set_preference(
        provider_id=provider.id,
        patient_id=patient_id,
        data=data,
        updated_by_user_id=staff.user_id,
        audit=audit.patient_write_hook(
            staff=staff,
            action="communication_preferences.update",
            resource_type="patient_communication_preference",
            patient_id=patient_id,
        ),
    )
    return CommunicationPreferenceOut.model_validate(preference)


@router.get("/communication-preferences", response_model=CommunicationPreferenceOut)
def get_communication_preferences(
    patient_id: UUID,
    provider: CurrentProvider,
    staff: ConsentStaff,
    service: OutboundCallServiceDependency,
) -> CommunicationPreferenceOut:
    preference = service.get_preference(provider_id=provider.id, patient_id=patient_id)

    if preference is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "code": "PREFERENCES_NOT_FOUND",
                "message": "No contact preferences are stored; there is no restriction.",
            },
        )

    return CommunicationPreferenceOut.model_validate(preference)
