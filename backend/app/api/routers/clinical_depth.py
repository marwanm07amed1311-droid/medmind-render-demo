"""P0.5 longitudinal EHR, consultations and SOAP (gap analysis 4.3-4.5, 5.6).

POST/GET /staff/patients/{patient_id}/{vitals|diagnoses|medication-orders|treatment-plans|history-entries}
POST /medication-orders/{id}/finalize, /cancel
POST /encounters/{id}/participants
GET  /appointment-types, POST /appointment-types, GET /appointment-cancellation-reasons
POST /consultations, POST /consultations/{id}/transcript, POST /consultations/{id}/generate-soap
POST /soap-drafts/{id}/submit, POST /soap-drafts/{id}/decision
POST /clinical-notes/{id}/review
POST /clinical-notes/{id}/release   (alias: POST /medical-reports/{id}/release)
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.dependencies import CurrentProvider, CurrentStaff, DatabaseSession
from app.models.clinical_depth import AppointmentCancellationReason, AppointmentType
from app.security.ai_boundaries import reject_service_release
from app.security.permission_deps import StaffWith
from app.services.audit_writer import write_audit
from app.services.consultation_service import ClinicalDepthService

router = APIRouter(tags=["clinical depth and SOAP"])

# Permission-checked staff contexts (database-backed RBAC, app/security/permissions.py).
Can_clinical_note_release = StaffWith("clinical_note.release")
Can_clinical_note_write = StaffWith("clinical_note.write")
Can_consultation_manage = StaffWith("consultation.manage")
Can_patient_chart_read = StaffWith("patient.chart.read")
Can_patient_chart_write = StaffWith("patient.chart.write")
Can_provider_settings_manage = StaffWith("provider.settings.manage")
Can_soap_review = StaffWith("soap.review")



class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class VitalIn(BaseModel):
    encounter_id: UUID
    observation_type: Literal["heart_rate", "systolic_bp", "diastolic_bp", "respiratory_rate", "temperature", "spo2", "weight", "height", "bmi", "blood_glucose"]
    value: Decimal = Field(..., ge=0, le=100000)
    unit: str = Field(..., min_length=1, max_length=20)
    loinc_code: str | None = Field(default=None, max_length=20)
    recorded_at: datetime | None = None


class DiagnosisIn(BaseModel):
    encounter_id: UUID
    code: str = Field(..., min_length=2, max_length=20)
    code_system: Literal["ICD-10"] = "ICD-10"
    description: str = Field(..., min_length=2, max_length=300)
    diagnosis_rank: Literal["primary", "secondary"] = "primary"
    status: Literal["provisional", "confirmed", "refuted", "entered_in_error"] = "provisional"


class MedicationOrderIn(BaseModel):
    encounter_id: UUID
    medication_name: str = Field(..., min_length=2, max_length=200)
    medication_code: str | None = Field(default=None, max_length=40)
    dose: str | None = Field(default=None, max_length=100)
    route: str | None = Field(default=None, max_length=50)
    frequency: str | None = Field(default=None, max_length=100)
    duration_days: int | None = Field(default=None, ge=1, le=3650)
    instructions: str | None = Field(default=None, max_length=1000)


class TreatmentPlanIn(BaseModel):
    encounter_id: UUID
    title: str = Field(..., min_length=2, max_length=200)
    plan_text: str = Field(..., min_length=2, max_length=8000)
    status: Literal["draft", "active"] = "draft"
    review_date: date | None = None


class HistoryEntryIn(BaseModel):
    source_encounter_id: UUID | None = None
    category: Literal["past_medical", "surgical", "family", "social", "obstetric", "other"]
    entry_text: str = Field(..., min_length=2, max_length=2000)
    source: Literal["clinician", "patient_reported", "imported"] = "clinician"
    occurred_on: date | None = None


SCHEMAS = {"vitals": VitalIn, "diagnoses": DiagnosisIn, "medication-orders": MedicationOrderIn, "treatment-plans": TreatmentPlanIn, "history-entries": HistoryEntryIn}


class EntryOut(_Out):
    id: UUID
    provider_id: UUID
    patient_id: UUID
    created_at: datetime


class MedicationDecision(BaseModel):
    action: Literal["finalize", "cancel"]
    reason: str | None = Field(default=None, max_length=300)


class ParticipantIn(BaseModel):
    membership_id: UUID
    participant_role: Literal["attending", "consultant", "nurse", "technician", "scribe"]


class AppointmentTypeIn(BaseModel):
    code: str = Field(..., min_length=2, max_length=40)
    name_en: str = Field(..., max_length=100)
    name_ar: str = Field(..., max_length=100)
    modality: Literal["in_person", "tele", "home_sampling"]


class AppointmentTypeOut(_Out):
    id: UUID
    code: str
    name_en: str
    name_ar: str
    modality: str
    is_active: bool


class CancellationReasonOut(_Out):
    code: str
    initiated_by: str
    label_en: str
    label_ar: str


class ConsultationIn(BaseModel):
    patient_id: UUID
    encounter_id: UUID


class ConsultationOut(_Out):
    id: UUID
    patient_id: UUID
    encounter_id: UUID
    status: str
    started_at: datetime


class SegmentIn(BaseModel):
    speaker: Literal["clinician", "patient", "companion", "other"]
    start_ms: int = Field(..., ge=0)
    end_ms: int = Field(..., gt=0)
    text: str = Field(..., min_length=1, max_length=4000)


class TranscriptIn(BaseModel):
    source: Literal["live_stt", "upload", "manual"] = "manual"
    language: str = Field(default="ar", max_length=10)
    segments: list[SegmentIn] = Field(..., min_length=1, max_length=2000)


class TranscriptOut(_Out):
    id: UUID
    consultation_id: UUID
    version_no: int
    retention_until: date | None


class SoapDraftOut(_Out):
    id: UUID
    consultation_id: UUID
    extraction_id: UUID
    subjective: str
    objective: str
    assessment: str
    plan: str
    status: str
    clinical_note_id: UUID | None


class SoapDecision(BaseModel):
    accept: bool
    comment: str | None = Field(default=None, max_length=1000)
    edits: dict[Literal["subjective", "objective", "assessment", "plan"], str] | None = None


class NoteReviewIn(BaseModel):
    action: Literal["reviewed", "changes_requested"]
    comment: str | None = Field(default=None, max_length=1000)
    note_text: str | None = Field(default=None, max_length=20000)


class NoteReleaseIn(BaseModel):
    release: bool = True


class NoteStateOut(_Out):
    id: UUID
    status: str
    origin: str
    release_status: str
    released_at: datetime | None


def _register_entry_routes(kind: str, schema: type[BaseModel]) -> None:
    """Explicit paths per record kind (no catch-all segment that could shadow other staff routes)."""

    def create(patient_id: UUID, data: schema, provider: CurrentProvider, staff: Can_patient_chart_write, session: DatabaseSession) -> EntryOut:  # type: ignore[valid-type]
        row = ClinicalDepthService(session).create_entry(staff=staff, kind=kind, patient_id=patient_id, data=data.model_dump(exclude_none=True))
        return EntryOut.model_validate(row)

    def read(patient_id: UUID, provider: CurrentProvider, staff: Can_patient_chart_read, session: DatabaseSession) -> list[dict]:
        rows = ClinicalDepthService(session).list_entries(staff=staff, kind=kind, patient_id=patient_id)
        return [{c.name: getattr(r, c.name) for c in r.__table__.columns} for r in rows]

    create.__annotations__["data"] = schema  # a real class: this module uses postponed (string) annotations
    create.__name__ = f"create_{kind.replace('-', '_')}"
    read.__name__ = f"list_{kind.replace('-', '_')}"
    router.add_api_route(f"/staff/patients/{{patient_id}}/{kind}", create, methods=["POST"], response_model=EntryOut, status_code=status.HTTP_201_CREATED)
    router.add_api_route(f"/staff/patients/{{patient_id}}/{kind}", read, methods=["GET"])


for _kind, _schema in SCHEMAS.items():
    _register_entry_routes(_kind, _schema)


@router.post("/medication-orders/{order_id}/decision", response_model=EntryOut)
def medication_decision(order_id: UUID, data: MedicationDecision, provider: CurrentProvider, staff: Can_patient_chart_write, session: DatabaseSession) -> EntryOut:
    return EntryOut.model_validate(ClinicalDepthService(session).change_medication_order(staff=staff, order_id=order_id, action=data.action, reason=data.reason))


@router.post("/encounters/{encounter_id}/participants", status_code=status.HTTP_201_CREATED)
def add_participant(encounter_id: UUID, data: ParticipantIn, provider: CurrentProvider, staff: Can_patient_chart_write, session: DatabaseSession) -> dict:
    row = ClinicalDepthService(session).add_participant(staff=staff, encounter_id=encounter_id, membership_id=data.membership_id, role=data.participant_role)
    return {"id": row.id, "encounter_id": row.encounter_id, "membership_id": row.membership_id, "participant_role": row.participant_role}


@router.get("/appointment-types", response_model=list[AppointmentTypeOut])
def list_appointment_types(provider: CurrentProvider, staff: CurrentStaff, session: DatabaseSession) -> list[AppointmentTypeOut]:
    rows = session.scalars(select(AppointmentType).where(AppointmentType.provider_id == staff.provider_id).order_by(AppointmentType.code))
    return [AppointmentTypeOut.model_validate(r) for r in rows]


@router.post("/appointment-types", response_model=AppointmentTypeOut, status_code=status.HTTP_201_CREATED)
def create_appointment_type(data: AppointmentTypeIn, provider: CurrentProvider, staff: Can_provider_settings_manage, session: DatabaseSession) -> AppointmentTypeOut:
    row = AppointmentType(id=uuid4(), provider_id=staff.provider_id, is_active=True, **data.model_dump())
    session.add(row)
    write_audit(session, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id, action="appointment_type.create",
                resource_type="appointment_type", resource_id=row.id, outcome="success")
    session.commit()
    return AppointmentTypeOut.model_validate(row)


@router.get("/appointment-cancellation-reasons", response_model=list[CancellationReasonOut])
def list_cancellation_reasons(provider: CurrentProvider, staff: CurrentStaff, session: DatabaseSession) -> list[CancellationReasonOut]:
    rows = session.scalars(select(AppointmentCancellationReason).where(AppointmentCancellationReason.is_active == True).order_by(AppointmentCancellationReason.code))  # noqa: E712
    return [CancellationReasonOut.model_validate(r) for r in rows]


@router.post("/consultations", response_model=ConsultationOut, status_code=status.HTTP_201_CREATED)
def open_consultation(data: ConsultationIn, provider: CurrentProvider, staff: Can_consultation_manage, session: DatabaseSession) -> ConsultationOut:
    return ConsultationOut.model_validate(ClinicalDepthService(session).open_consultation(staff=staff, patient_id=data.patient_id, encounter_id=data.encounter_id))


@router.post("/consultations/{consultation_id}/transcript", response_model=TranscriptOut, status_code=status.HTTP_201_CREATED)
def ingest_transcript(consultation_id: UUID, data: TranscriptIn, provider: CurrentProvider, staff: Can_consultation_manage, session: DatabaseSession) -> TranscriptOut:
    for segment in data.segments:
        if segment.end_ms <= segment.start_ms:
            raise HTTPException(status_code=422, detail={"code": "SEGMENT_TIMING_INVALID", "message": "Each segment must end after it starts."})
    return TranscriptOut.model_validate(ClinicalDepthService(session).ingest_transcript(
        staff=staff, consultation_id=consultation_id, source=data.source, language=data.language, segments=data.segments,
    ))


@router.post("/consultations/{consultation_id}/generate-soap", response_model=SoapDraftOut, status_code=status.HTTP_201_CREATED)
def generate_soap(consultation_id: UUID, provider: CurrentProvider, staff: Can_consultation_manage, session: DatabaseSession) -> SoapDraftOut:
    return SoapDraftOut.model_validate(ClinicalDepthService(session).generate_soap(staff=staff, consultation_id=consultation_id))


@router.get("/soap-drafts/{draft_id}/evidence")
def soap_evidence(draft_id: UUID, provider: CurrentProvider, staff: Can_soap_review, session: DatabaseSession) -> dict:
    import json

    from app.models.clinical_depth import ClinicalExtraction

    draft, _ = ClinicalDepthService(session)._draft(staff, draft_id)
    extraction = session.get(ClinicalExtraction, draft.extraction_id)
    return {"model_name": extraction.model_name, "model_version": extraction.model_version, "validation_state": extraction.validation_state,
            "statements": json.loads(extraction.statements_json)}


@router.post("/soap-drafts/{draft_id}/submit", response_model=SoapDraftOut)
def submit_soap(draft_id: UUID, provider: CurrentProvider, staff: Can_soap_review, session: DatabaseSession) -> SoapDraftOut:
    return SoapDraftOut.model_validate(ClinicalDepthService(session).submit_draft(staff=staff, draft_id=draft_id))


@router.post("/soap-drafts/{draft_id}/decision", response_model=SoapDraftOut)
def decide_soap(draft_id: UUID, data: SoapDecision, provider: CurrentProvider, staff: Can_soap_review, session: DatabaseSession) -> SoapDraftOut:
    return SoapDraftOut.model_validate(ClinicalDepthService(session).decide_draft(staff=staff, draft_id=draft_id, accept=data.accept, comment=data.comment, edits=data.edits))


@router.post("/clinical-notes/{note_id}/review", response_model=NoteStateOut)
def review_note(note_id: UUID, data: NoteReviewIn, provider: CurrentProvider, staff: Can_clinical_note_write, session: DatabaseSession) -> NoteStateOut:
    return NoteStateOut.model_validate(ClinicalDepthService(session).review_note(staff=staff, note_id=note_id, action=data.action, comment=data.comment, note_text=data.note_text))


@router.post("/clinical-notes/{note_id}/release", response_model=NoteStateOut, dependencies=[Depends(reject_service_release)])
def release_note(note_id: UUID, provider: CurrentProvider, staff: Can_clinical_note_release, session: DatabaseSession, data: NoteReleaseIn | None = None) -> NoteStateOut:
    return NoteStateOut.model_validate(ClinicalDepthService(session).release_note(staff=staff, note_id=note_id, release=data.release if data else True))


@router.post("/medical-reports/{note_id}/release", response_model=NoteStateOut, dependencies=[Depends(reject_service_release)])
def release_medical_report(note_id: UUID, provider: CurrentProvider, staff: Can_clinical_note_release, session: DatabaseSession, data: NoteReleaseIn | None = None) -> NoteStateOut:
    """Blueprint name for the clinician-approved patient report publication."""
    return release_note(note_id, provider, staff, session, data)
