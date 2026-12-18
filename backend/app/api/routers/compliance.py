"""P1 compliance and integration APIs (gap analysis 4.8, 5.9).

POST/GET  /patients/me/data-requests            access / export / correction requests
GET       /patients/me/export                   self-service export of own released records
GET       /compliance/data-requests             provider queue      POST /compliance/data-requests/{id}/status
POST/GET  /compliance/retention-policies        platform admin       POST /compliance/retention-policies/{id}/legal-review
POST /compliance/retention/evaluate             platform admin (report-first, never deletes clinical data)
POST/GET  /integrations/external-systems        POST .../{id}/credentials (secret references only), .../{id}/identifiers
GET/PUT   /provider-settings/{key}
GET/PUT   /doctors/{doctor_id}/specialties    additional specialties of one doctor (gap analysis 4.1)
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.dependencies import CurrentProvider, CurrentStaff, DatabaseSession
from app.models.compliance import DataAccessRequest, DataRetentionPolicy, DoctorSpecialty, ExternalSystem, ProviderSetting
from app.models._common import utcnow
from app.security.patient_auth import CurrentPatient
from app.security.permission_deps import StaffWith
from app.security.platform_admin import PlatformAdmin
from app.services.audit_writer import write_audit
from app.services.compliance_service import ComplianceService, evaluate_retention

router = APIRouter(tags=["compliance and integrations"])

# Permission-checked staff contexts (database-backed RBAC, app/security/permissions.py).
Can_compliance_manage = StaffWith("compliance.manage")
Can_provider_settings_manage = StaffWith("provider.settings.manage")


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class DataRequestIn(BaseModel):
    request_type: Literal["access", "export", "correction"]
    provider_id: UUID | None = None
    details: str | None = Field(default=None, max_length=2000)


class DataRequestOut(_Out):
    id: UUID
    request_type: str
    status: str
    provider_id: UUID | None
    due_by: date | None
    created_at: datetime
    resolved_at: datetime | None
    resolution_note: str | None


class DataRequestStatus(BaseModel):
    status: Literal["in_progress", "completed", "rejected"]
    note: str = Field(..., min_length=3, max_length=1000)


class RetentionPolicyIn(BaseModel):
    data_class: str = Field(..., min_length=3, max_length=60, pattern=r"^[a-z_]+$")
    jurisdiction: str = Field(default="EG", min_length=2, max_length=10)
    retention_days: int = Field(..., gt=0, le=36500)
    action: Literal["archive", "delete", "anonymize", "review"]
    legal_basis_note: str | None = Field(default=None, max_length=1000)


class RetentionPolicyOut(_Out):
    id: UUID
    data_class: str
    jurisdiction: str
    retention_days: int
    action: str
    legal_review_status: str
    is_enforced: bool
    version: int


class LegalReviewIn(BaseModel):
    outcome: Literal["approved", "rejected", "pending_legal_review"]
    enforce: bool = False
    note: str = Field(..., min_length=5, max_length=1000, description="Reference to the legal reviewer's written decision.")


class ExternalSystemIn(BaseModel):
    code: str = Field(..., min_length=2, max_length=50)
    system_type: Literal["lis", "ris", "pacs", "his", "fhir_server", "messaging", "other"]
    name: str = Field(..., max_length=150)
    base_url: str | None = Field(default=None, max_length=300, pattern=r"^https://")


class ExternalSystemOut(_Out):
    id: UUID
    code: str
    system_type: str
    name: str
    base_url: str | None
    is_active: bool


class CredentialIn(BaseModel):
    credential_type: Literal["api_key", "oauth_client", "hmac_secret", "certificate"]
    secret_ref: str = Field(..., max_length=300, pattern=r"^(vault|env|kms)://[A-Za-z0-9_./:-]+$")


class CredentialOut(_Out):
    id: UUID
    credential_type: str
    secret_ref: str
    version: int
    is_active: bool


class IdentifierIn(BaseModel):
    resource_type: Literal["patient", "encounter", "lab_order", "radiology_order", "diagnostic_report", "specimen"]
    local_id: UUID
    external_value: str = Field(..., min_length=1, max_length=200)


class SettingIn(BaseModel):
    value: str = Field(..., max_length=1000)


# ---------------------------------------------------------------- patient data-subject requests


@router.post("/patients/me/data-requests", response_model=DataRequestOut, status_code=status.HTTP_201_CREATED)
def create_data_request(data: DataRequestIn, patient: CurrentPatient, session: DatabaseSession) -> DataRequestOut:
    return DataRequestOut.model_validate(ComplianceService(session).create_request(
        patient=patient, request_type=data.request_type, provider_id=data.provider_id, details=data.details))


@router.get("/patients/me/data-requests", response_model=list[DataRequestOut])
def my_data_requests(patient: CurrentPatient, session: DatabaseSession) -> list[DataRequestOut]:
    rows = session.scalars(select(DataAccessRequest).where(DataAccessRequest.patient_id == patient.patient_id).order_by(DataAccessRequest.created_at.desc()))
    return [DataRequestOut.model_validate(r) for r in rows]


@router.get("/patients/me/export")
def export_my_data(patient: CurrentPatient, session: DatabaseSession) -> dict:
    if patient.identity_state != "identity_verified":
        raise HTTPException(status_code=403, detail={"code": "IDENTITY_NOT_VERIFIED", "message": "Verify your identity first."})
    return ComplianceService(session).export_bundle(patient=patient)


@router.get("/compliance/data-requests", response_model=list[DataRequestOut])
def provider_data_requests(provider: CurrentProvider, staff: Can_compliance_manage, session: DatabaseSession) -> list[DataRequestOut]:
    rows = session.scalars(select(DataAccessRequest).where(DataAccessRequest.provider_id == staff.provider_id).order_by(DataAccessRequest.created_at))
    return [DataRequestOut.model_validate(r) for r in rows]


@router.post("/compliance/data-requests/{request_id}/status", response_model=DataRequestOut)
def resolve_data_request(request_id: UUID, data: DataRequestStatus, provider: CurrentProvider, staff: Can_compliance_manage, session: DatabaseSession) -> DataRequestOut:
    return DataRequestOut.model_validate(ComplianceService(session).resolve_request(staff=staff, request_id=request_id, new_status=data.status, note=data.note))


# ---------------------------------------------------------------- retention (platform)


@router.post("/compliance/retention-policies", response_model=RetentionPolicyOut, status_code=status.HTTP_201_CREATED)
def create_retention_policy(data: RetentionPolicyIn, admin: PlatformAdmin, session: DatabaseSession) -> RetentionPolicyOut:
    return RetentionPolicyOut.model_validate(ComplianceService(session).create_policy(data=data, user_id=admin.user_id, provider_id=admin.home_provider_id))


@router.get("/compliance/retention-policies", response_model=list[RetentionPolicyOut])
def list_retention_policies(admin: PlatformAdmin, session: DatabaseSession) -> list[RetentionPolicyOut]:
    return [RetentionPolicyOut.model_validate(p) for p in session.scalars(select(DataRetentionPolicy).order_by(DataRetentionPolicy.data_class, DataRetentionPolicy.version))]


@router.post("/compliance/retention-policies/{policy_id}/legal-review", response_model=RetentionPolicyOut)
def legal_review(policy_id: UUID, data: LegalReviewIn, admin: PlatformAdmin, session: DatabaseSession) -> RetentionPolicyOut:
    return RetentionPolicyOut.model_validate(ComplianceService(session).record_legal_review(
        policy_id=policy_id, outcome=data.outcome, enforce=data.enforce, note=data.note, user_id=admin.user_id, provider_id=admin.home_provider_id))


@router.post("/compliance/retention/evaluate")
def run_retention(admin: PlatformAdmin, session: DatabaseSession) -> dict:
    return evaluate_retention(session)


# ---------------------------------------------------------------- integrations


@router.post("/integrations/external-systems", response_model=ExternalSystemOut, status_code=status.HTTP_201_CREATED)
def create_external_system(data: ExternalSystemIn, provider: CurrentProvider, staff: Can_provider_settings_manage, session: DatabaseSession) -> ExternalSystemOut:
    return ExternalSystemOut.model_validate(ComplianceService(session).create_system(staff=staff, data=data))


@router.get("/integrations/external-systems", response_model=list[ExternalSystemOut])
def list_external_systems(provider: CurrentProvider, staff: Can_provider_settings_manage, session: DatabaseSession) -> list[ExternalSystemOut]:
    return [ExternalSystemOut.model_validate(s) for s in session.scalars(select(ExternalSystem).where(ExternalSystem.provider_id == staff.provider_id))]


@router.post("/integrations/external-systems/{system_id}/credentials", response_model=CredentialOut, status_code=status.HTTP_201_CREATED)
def add_credential(system_id: UUID, data: CredentialIn, provider: CurrentProvider, staff: Can_provider_settings_manage, session: DatabaseSession) -> CredentialOut:
    return CredentialOut.model_validate(ComplianceService(session).add_credential(staff=staff, system_id=system_id, credential_type=data.credential_type, secret_ref=data.secret_ref))


@router.post("/integrations/external-systems/{system_id}/identifiers", status_code=status.HTTP_201_CREATED)
def add_identifier(system_id: UUID, data: IdentifierIn, provider: CurrentProvider, staff: Can_provider_settings_manage, session: DatabaseSession) -> dict:
    row = ComplianceService(session).add_identifier(staff=staff, system_id=system_id, **data.model_dump())
    return {"id": row.id, "resource_type": row.resource_type, "local_id": row.local_id, "external_value": row.external_value}


# ---------------------------------------------------------------- provider settings


@router.get("/provider-settings")
def list_settings(provider: CurrentProvider, staff: Can_provider_settings_manage, session: DatabaseSession) -> dict:
    return {s.setting_key: s.setting_value for s in session.scalars(select(ProviderSetting).where(ProviderSetting.provider_id == staff.provider_id))}


@router.put("/provider-settings/{key}")
def put_setting(key: str, data: SettingIn, provider: CurrentProvider, staff: Can_provider_settings_manage, session: DatabaseSession) -> dict:
    if not key.replace("_", "").replace(".", "").isalnum() or len(key) > 80:
        raise HTTPException(status_code=422, detail={"code": "INVALID_KEY", "message": "Setting keys use letters, digits, '_' and '.'."})
    row = session.scalar(select(ProviderSetting).where(ProviderSetting.provider_id == staff.provider_id, ProviderSetting.setting_key == key))
    if row is None:
        row = ProviderSetting(id=uuid4(), provider_id=staff.provider_id, setting_key=key, setting_value=data.value, updated_by_user_id=staff.user_id)
        session.add(row)
    else:
        row.setting_value, row.updated_by_user_id, row.updated_at = data.value, staff.user_id, utcnow()
    write_audit(session, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id, action="provider_setting.put",
                resource_type="provider_setting", resource_id=key, outcome="success")
    session.commit()
    return {key: data.value}


# ---------------------------------------------------------------- doctor specialties (gap analysis 4.1)


class DoctorSpecialtiesIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # The complete set of ADDITIONAL specialties; the doctor's primary specialty (doctors.specialty_id)
    # stays where it is and is ignored if listed.
    specialty_ids: list[UUID] = Field(default_factory=list, max_length=20)


class SpecialtyRef(BaseModel):
    specialty_id: UUID
    code: str
    name_en: str
    name_ar: str


class DoctorSpecialtiesOut(BaseModel):
    doctor_id: UUID
    primary_specialty_id: UUID
    additional: list[SpecialtyRef]


def _own_doctor(session, provider_id: UUID, doctor_id: UUID):
    from app.models.doctor import Doctor

    doctor = session.get(Doctor, doctor_id)
    if doctor is None or doctor.provider_id != provider_id:  # same 404 for another provider's doctor
        raise HTTPException(status_code=404, detail={"code": "DOCTOR_NOT_FOUND", "message": "Doctor not found."})
    return doctor


def _specialties_out(session, doctor) -> DoctorSpecialtiesOut:
    from app.models.specialty import Specialty

    rows = session.execute(
        select(Specialty).join(DoctorSpecialty, DoctorSpecialty.specialty_id == Specialty.id)
        .where(DoctorSpecialty.doctor_id == doctor.id, DoctorSpecialty.provider_id == doctor.provider_id)
        .order_by(Specialty.code)
    ).scalars()
    return DoctorSpecialtiesOut(
        doctor_id=doctor.id, primary_specialty_id=doctor.specialty_id,
        additional=[SpecialtyRef(specialty_id=s.id, code=s.code, name_en=s.name_en, name_ar=s.name_ar) for s in rows],
    )


@router.get("/doctors/{doctor_id}/specialties", response_model=DoctorSpecialtiesOut)
def get_doctor_specialties(doctor_id: UUID, provider: CurrentProvider, staff: CurrentStaff, session: DatabaseSession) -> DoctorSpecialtiesOut:
    return _specialties_out(session, _own_doctor(session, staff.provider_id, doctor_id))


@router.put("/doctors/{doctor_id}/specialties", response_model=DoctorSpecialtiesOut)
def put_doctor_specialties(
    doctor_id: UUID, data: DoctorSpecialtiesIn, provider: CurrentProvider, staff: Can_provider_settings_manage, session: DatabaseSession
) -> DoctorSpecialtiesOut:
    from app.models.specialty import Specialty

    doctor = _own_doctor(session, staff.provider_id, doctor_id)
    wanted = {s for s in data.specialty_ids if s != doctor.specialty_id}
    if wanted:
        found = set(session.scalars(select(Specialty.id).where(
            Specialty.id.in_(wanted), Specialty.provider_id == staff.provider_id, Specialty.is_active == True,  # noqa: E712
        )))
        if found != wanted:  # another provider's or an inactive specialty: never linked
            raise HTTPException(status_code=422, detail={"code": "SPECIALTY_NOT_FOUND", "message": "Use active specialties of this provider."})
    current = {row.specialty_id: row for row in session.scalars(select(DoctorSpecialty).where(DoctorSpecialty.doctor_id == doctor.id))}
    for specialty_id, row in current.items():
        if specialty_id not in wanted:
            session.delete(row)
    for specialty_id in wanted - set(current):
        session.add(DoctorSpecialty(id=uuid4(), provider_id=staff.provider_id, doctor_id=doctor.id, specialty_id=specialty_id))
    write_audit(session, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id,
                action="doctor_specialties.put", resource_type="doctor", resource_id=doctor.id, outcome="success")
    session.commit()
    return _specialties_out(session, doctor)
