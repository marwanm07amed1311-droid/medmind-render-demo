"""Blueprint-contract endpoints (PDF blueprint section 5 and addenda).

Real additions (nothing equivalent existed):
  POST /encounters, GET /encounters/{id}
  POST /lab-orders                       service request + referral + lab order in one call
  POST|GET /time-off, DELETE /time-off/{id}   doctor time off, honoured by slot generation
  GET|POST /patients/{id}/consents       provider-scoped consent list / record
  POST /clinical-notes/{id}/sign         id-only form of the staff sign route
  GET /patients/{id}/conditions|allergies|medications

Blueprint paths served by the SAME handler (and therefore the same authorization) as the
implemented route; see ``_ALIASES``. Nothing here weakens an existing check.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.routing import APIRoute
from sqlalchemy import select

from app.api.dependencies import (
    CurrentProvider,
    DatabaseSession,
    EHRRecordServiceDependency,
    StaffAuditServiceDependency,
)
from app.schemas.blueprint_contract import (
    ConsentCreate,
    EncounterCreate,
    EncounterOut,
    LabOrderCreate,
    LabOrderCreated,
    TimeOffCreate,
    TimeOffOut,
)
from app.schemas.clinical_orders import ServiceRequestCreate
from app.schemas.identity_access import ConsentOut
from app.schemas.staff_ehr import AllergyOut, ClinicalNoteOut, ConditionOut, MedicationOut
from app.security.ai_boundaries import reject_service_signing
from app.security.permission_deps import StaffWith
from app.security.rbac import require_staff_roles
from app.security.staff_context import StaffContext
from app.services.access_control_service import ConsentService
from app.services.clinical_order_service import ClinicalOrderService
from app.services.encounter_service import EncounterService
from app.services.time_off_service import TimeOffService

router = APIRouter(tags=["blueprint contract"])

ChartReader = StaffWith("patient.chart.read")
ChartWriter = StaffWith("patient.chart.write")
Can_service_request_create = StaffWith("service_request.create")
Can_referral_create = StaffWith("referral.create")
ProviderAdmin = Annotated[StaffContext, Depends(require_staff_roles("provider_admin"))]
Doctor = Annotated[StaffContext, Depends(require_staff_roles("doctor"))]


# ---------------------------------------------------------------- encounters
@router.post("/encounters", response_model=EncounterOut, status_code=status.HTTP_201_CREATED)
def create_encounter(data: EncounterCreate, provider: CurrentProvider, staff: ChartWriter, session: DatabaseSession) -> EncounterOut:
    encounter = EncounterService(session).create(
        staff=staff, patient_id=data.patient_id, appointment_id=data.appointment_id, encounter_type=data.encounter_type
    )
    return EncounterOut.model_validate(encounter)


@router.get("/encounters/{encounter_id}", response_model=EncounterOut)
def get_encounter(encounter_id: UUID, provider: CurrentProvider, staff: ChartReader, session: DatabaseSession) -> EncounterOut:
    return EncounterOut.model_validate(EncounterService(session).get(staff=staff, encounter_id=encounter_id))


# ---------------------------------------------------------------- lab orders
@router.post("/lab-orders", response_model=LabOrderCreated, status_code=status.HTTP_201_CREATED)
def create_lab_order(
    data: LabOrderCreate, provider: CurrentProvider, staff: Can_service_request_create, referrer: Can_referral_create, session: DatabaseSession
) -> LabOrderCreated:
    """Cross-provider lab order (blueprint 5 / addendum 6): one call creates the service request and the
    referral, which creates the performing lab's order. Every check of the two steps still applies
    (relationship, agreement, consent, provider status, same patient and encounter)."""
    from app.models.clinical_orders import ServiceRequest

    service = ClinicalOrderService(session)
    entry = service.catalog_entry(data.service_code)
    if entry.category != "lab_test":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, {"code": "NOT_A_LAB_TEST", "message": "This service is not a laboratory test."})
    request = service.create_service_request(
        staff=staff,
        data=ServiceRequestCreate(
            patient_id=data.patient_id, encounter_id=data.encounter_id, service_code=data.service_code,
            priority=data.priority, clinical_question=data.clinical_question,
        ),
    )
    try:
        referral = service.create_referral(staff=staff, service_request_id=request.id, destination_provider_id=data.performing_provider_id)
    except HTTPException:
        # Do not leave an orphan active request behind when the referral is refused.
        session.rollback()
        orphan = session.get(ServiceRequest, request.id)
        if orphan is not None and orphan.status == "active":
            orphan.status = "cancelled"
            session.commit()
        raise
    out = service.referral_out(referral)
    return LabOrderCreated(
        lab_order_id=out["lab_order_id"], referral_id=referral.id, service_request_id=request.id,
        authorization_reference=referral.authorization_reference, performing_provider_id=referral.destination_provider_id,
        status=referral.status,
    )


# ---------------------------------------------------------------- time off
@router.post("/time-off", response_model=TimeOffOut, status_code=status.HTTP_201_CREATED)
def create_time_off(data: TimeOffCreate, provider: CurrentProvider, staff: ProviderAdmin, session: DatabaseSession) -> TimeOffOut:
    row = TimeOffService(session).create(staff=staff, **data.model_dump())
    return TimeOffOut.model_validate(row)


@router.get("/time-off", response_model=list[TimeOffOut])
def list_time_off(
    provider: CurrentProvider, staff: ProviderAdmin, session: DatabaseSession,
    doctor_id: UUID | None = None, date_from: date | None = None, date_to: date | None = None,
) -> list[TimeOffOut]:
    rows = TimeOffService(session).list(provider_id=staff.provider_id, doctor_id=doctor_id, date_from=date_from, date_to=date_to)
    return [TimeOffOut.model_validate(r) for r in rows]


@router.delete("/time-off/{exception_id}", status_code=status.HTTP_204_NO_CONTENT)
def cancel_time_off(exception_id: UUID, provider: CurrentProvider, staff: ProviderAdmin, session: DatabaseSession) -> None:
    TimeOffService(session).cancel(staff=staff, exception_id=exception_id)


# ---------------------------------------------------------------- consents (staff, provider scoped)
@router.get("/patients/{patient_id}/consents", response_model=list[ConsentOut])
def list_patient_consents(patient_id: UUID, provider: CurrentProvider, session: DatabaseSession, staff: Annotated[StaffContext, Depends(require_staff_roles("provider_admin", "receptionist", "doctor"))]) -> list[ConsentOut]:
    from app.api.routers.identity_access import _require_care_if_doctor

    service = ConsentService(session)
    service._require_profile(staff.provider_id, patient_id)
    _require_care_if_doctor(session, staff, patient_id, "consent.list")
    return [ConsentOut.model_validate(c) for c in service.list_for_patient(patient_id) if c.provider_id == staff.provider_id]


@router.post("/patients/{patient_id}/consents", response_model=ConsentOut)
def record_patient_consent(
    patient_id: UUID, data: ConsentCreate, provider: CurrentProvider, session: DatabaseSession,
    staff: Annotated[StaffContext, Depends(require_staff_roles("provider_admin", "receptionist", "doctor"))],
) -> ConsentOut:
    from app.api.routers.identity_access import set_consent

    return set_consent(patient_id, data.consent_type, data, provider, staff, session)


# ---------------------------------------------------------------- EHR views by patient id
@router.get("/patients/{patient_id}/conditions", response_model=list[ConditionOut])
def patient_conditions(patient_id: UUID, provider: CurrentProvider, staff: Doctor, service: EHRRecordServiceDependency, audit: StaffAuditServiceDependency) -> list[ConditionOut]:
    from app.api.routers.staff_ehr import get_medical_history

    return get_medical_history(patient_id, provider, staff, service, audit).conditions


@router.get("/patients/{patient_id}/allergies", response_model=list[AllergyOut])
def patient_allergies(patient_id: UUID, provider: CurrentProvider, staff: Doctor, service: EHRRecordServiceDependency, audit: StaffAuditServiceDependency) -> list[AllergyOut]:
    from app.api.routers.staff_ehr import get_medical_history

    return get_medical_history(patient_id, provider, staff, service, audit).allergies


@router.get("/patients/{patient_id}/medications", response_model=list[MedicationOut])
def patient_medications(patient_id: UUID, provider: CurrentProvider, staff: Doctor, service: EHRRecordServiceDependency, audit: StaffAuditServiceDependency) -> list[MedicationOut]:
    from app.api.routers.staff_ehr import get_medical_history

    return get_medical_history(patient_id, provider, staff, service, audit).medications


# ---------------------------------------------------------------- id-only note signing
@router.post("/clinical-notes/{note_id}/sign", response_model=ClinicalNoteOut, dependencies=[Depends(reject_service_signing)])
def sign_note_by_id(
    note_id: UUID, provider: CurrentProvider, staff: Doctor, session: DatabaseSession,
    service: EHRRecordServiceDependency, audit: StaffAuditServiceDependency,
) -> ClinicalNoteOut:
    from app.api.routers.staff_ehr import sign_clinical_note
    from app.models.clinical_note import ClinicalNote

    # Looked up inside the caller's own provider only: another tenant's note answers the same 404.
    patient_id = session.scalar(select(ClinicalNote.patient_id).where(ClinicalNote.id == note_id, ClinicalNote.provider_id == staff.provider_id))
    if patient_id is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "NOTE_NOT_FOUND", "message": "No such clinical note."})
    return sign_clinical_note(patient_id, note_id, provider, staff, service, audit)


# ---------------------------------------------------------------- aliases (same handler, same authorization)
# (source router attribute, method, implemented full path, blueprint path)
_ALIASES = [
    ("diagnostic_reports", "POST", "/diagnostic-reports/{report_id}/release", "/lab-reports/{report_id}/release"),
    ("patient_portal", "GET", "/patients/me/notifications", "/notifications"),
    ("staff_ehr", "GET", "/staff/patients/{patient_id}/medical-history", "/patients/{patient_id}/ehr"),
    ("staff_ehr", "GET", "/staff/patients/{patient_id}/visits", "/patients/{patient_id}/encounters"),
    ("identity_access", "POST", "/staff/invitations", "/users"),
    ("admin_providers", "POST", "/admin/providers", "/providers"),
    ("admin_providers", "POST", "/admin/providers/{provider_id}/branches", "/providers/{provider_id}/branches"),
    ("admin_working_hours", "POST", "/admin/working-hours", "/schedules"),
    ("diagnostics", "POST", "/diagnostics/attachments", "/diagnostics/lab/upload"),
    ("diagnostics", "POST", "/diagnostics/attachments", "/diagnostics/radiology/upload"),
]


def _register_aliases() -> None:
    import importlib

    for module_name, method, source_path, new_path in _ALIASES:
        module = importlib.import_module(f"app.api.routers.{module_name}")
        source = next(
            (r for r in module.router.routes if isinstance(r, APIRoute) and r.path == source_path and method in r.methods), None
        )
        if source is None:
            raise RuntimeError(f"blueprint alias source not found: {method} {source_path}")
        router.add_api_route(
            new_path, source.endpoint, methods=[method], response_model=source.response_model, status_code=source.status_code,
            dependencies=list(source.dependencies), responses=source.responses, summary=f"Blueprint path for {source_path}",
            name=f"alias_{source.name}_{new_path.strip('/').replace('/', '_').replace('{', '').replace('}', '')}",
        )


_register_aliases()
