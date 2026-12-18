"""P0.5 longitudinal EHR and consultation/SOAP tables (gap analysis 4.3, 4.4, 4.5).

All clinical rows carry patient, provider and (where applicable) encounter with
composite foreign keys, a status and provenance (who recorded it, from which
encounter or source).
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    String,
    Unicode,
    UnicodeText,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mssql import UNIQUEIDENTIFIER
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models._common import created_at, ts, updated_at, uuid_fk, uuid_pk


def _profile_fk(table: str):
    return ForeignKeyConstraint(
        ["patient_id", "provider_id"],
        ["patient_provider_profiles.patient_id", "patient_provider_profiles.provider_id"],
        name=f"FK_{table}_profile",
    )


def _encounter_fk(table: str):
    return ForeignKeyConstraint(
        ["encounter_id", "provider_id", "patient_id"],
        ["ehr_encounters.id", "ehr_encounters.provider_id", "ehr_encounters.patient_id"],
        name=f"FK_{table}_encounter",
    )


def _doctor_fk(table: str, column: str):
    return ForeignKeyConstraint(
        [column, "provider_id"], ["doctors.id", "doctors.provider_id"], name=f"FK_{table}_doctor"
    )


class _ClinicalRow:
    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


# ------------------------------------------------------------------ 4.3 booking


class AppointmentType(Base):
    __tablename__ = "appointment_types"
    __table_args__ = (
        CheckConstraint("modality IN ('in_person','tele','home_sampling')", name="CK_appointment_types_modality"),
        UniqueConstraint("provider_id", "code", name="UQ_appointment_types_provider_code"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = uuid_fk("providers.id", name="FK_appointment_types_provider")
    code: Mapped[str] = mapped_column(String(40))
    name_en: Mapped[str] = mapped_column(Unicode(100))
    name_ar: Mapped[str] = mapped_column(Unicode(100))
    modality: Mapped[str] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("1"), default=True)
    created_at: Mapped[datetime] = created_at()


class AppointmentCancellationReason(Base):
    __tablename__ = "appointment_cancellation_reasons"
    __table_args__ = (
        CheckConstraint("initiated_by IN ('patient','provider','system')", name="CK_appointment_cancellation_reasons_by"),
        UniqueConstraint("code", name="UQ_appointment_cancellation_reasons_code"),
    )

    id: Mapped[UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(40))
    initiated_by: Mapped[str] = mapped_column(String(20))
    label_en: Mapped[str] = mapped_column(Unicode(120))
    label_ar: Mapped[str] = mapped_column(Unicode(120))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("1"), default=True)


class EncounterParticipant(Base):
    __tablename__ = "encounter_participants"
    __table_args__ = (
        ForeignKeyConstraint(
            ["encounter_id", "provider_id", "patient_id"],
            ["ehr_encounters.id", "ehr_encounters.provider_id", "ehr_encounters.patient_id"],
            name="FK_encounter_participants_encounter",
        ),
        ForeignKeyConstraint(
            ["membership_id", "user_id", "provider_id"],
            ["provider_memberships.id", "provider_memberships.user_id", "provider_memberships.provider_id"],
            name="FK_encounter_participants_membership",
        ),
        CheckConstraint(
            "participant_role IN ('attending','consultant','nurse','technician','scribe')",
            name="CK_encounter_participants_role",
        ),
        CheckConstraint("period_end IS NULL OR period_end > period_start", name="CK_encounter_participants_period"),
        UniqueConstraint("encounter_id", "membership_id", "participant_role", name="UQ_encounter_participants_role"),
        Index("IX_encounter_participants_member", "membership_id", "patient_id"),
    )

    id: Mapped[UUID] = uuid_pk()
    encounter_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    membership_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    participant_role: Mapped[str] = mapped_column(String(20))
    period_start: Mapped[datetime] = ts(nullable=False)
    period_end: Mapped[datetime | None] = ts()
    created_at: Mapped[datetime] = created_at()


# ------------------------------------------------------------------ 4.4 longitudinal EHR


class MedicationOrder(_ClinicalRow, Base):
    __tablename__ = "medication_orders"
    __table_args__ = (
        _profile_fk("medication_orders"),
        _encounter_fk("medication_orders"),
        _doctor_fk("medication_orders", "prescriber_doctor_id"),
        CheckConstraint("status IN ('draft','finalized','cancelled')", name="CK_medication_orders_status"),
        CheckConstraint(
            "(status = 'finalized' AND finalized_at IS NOT NULL) OR status <> 'finalized'",
            name="CK_medication_orders_finalized",
        ),
        Index("IX_medication_orders_patient", "provider_id", "patient_id", "created_at"),
    )

    encounter_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    prescriber_doctor_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    medication_name: Mapped[str] = mapped_column(Unicode(200))
    medication_code: Mapped[str | None] = mapped_column(String(40))
    dose: Mapped[str | None] = mapped_column(Unicode(100))
    route: Mapped[str | None] = mapped_column(Unicode(50))
    frequency: Mapped[str | None] = mapped_column(Unicode(100))
    duration_days: Mapped[int | None] = mapped_column(Integer)
    instructions: Mapped[str | None] = mapped_column(Unicode(1000))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'draft'"), default="draft")
    finalized_at: Mapped[datetime | None] = ts()
    cancelled_reason: Mapped[str | None] = mapped_column(Unicode(300))


class VitalSign(_ClinicalRow, Base):
    __tablename__ = "vital_signs"
    __table_args__ = (
        _profile_fk("vital_signs"),
        _encounter_fk("vital_signs"),
        CheckConstraint(
            "observation_type IN ('heart_rate','systolic_bp','diastolic_bp','respiratory_rate',"
            "'temperature','spo2','weight','height','bmi','blood_glucose')",
            name="CK_vital_signs_type",
        ),
        CheckConstraint("status IN ('final','entered_in_error')", name="CK_vital_signs_status"),
        Index("IX_vital_signs_patient", "provider_id", "patient_id", "recorded_at"),
    )

    encounter_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    observation_type: Mapped[str] = mapped_column(String(30))
    loinc_code: Mapped[str | None] = mapped_column(String(20))
    value: Mapped[Decimal] = mapped_column(Numeric(10, 3))
    unit: Mapped[str] = mapped_column(String(20))
    recorded_at: Mapped[datetime] = ts(nullable=False)
    recorded_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    status: Mapped[str] = mapped_column(String(20), server_default=text("'final'"), default="final")


class Diagnosis(_ClinicalRow, Base):
    __tablename__ = "diagnoses"
    __table_args__ = (
        _profile_fk("diagnoses"),
        _encounter_fk("diagnoses"),
        _doctor_fk("diagnoses", "clinician_doctor_id"),
        CheckConstraint(
            "status IN ('provisional','confirmed','refuted','entered_in_error')", name="CK_diagnoses_status"
        ),
        CheckConstraint("diagnosis_rank IN ('primary','secondary')", name="CK_diagnoses_rank"),
        Index("IX_diagnoses_patient", "provider_id", "patient_id", "created_at"),
    )

    encounter_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    clinician_doctor_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    code_system: Mapped[str] = mapped_column(String(20), server_default=text("'ICD-10'"), default="ICD-10")
    code: Mapped[str] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(Unicode(300))
    diagnosis_rank: Mapped[str] = mapped_column(String(10), server_default=text("'primary'"), default="primary")
    status: Mapped[str] = mapped_column(String(20), server_default=text("'provisional'"), default="provisional")


class TreatmentPlan(_ClinicalRow, Base):
    __tablename__ = "treatment_plans"
    __table_args__ = (
        _profile_fk("treatment_plans"),
        _encounter_fk("treatment_plans"),
        _doctor_fk("treatment_plans", "author_doctor_id"),
        CheckConstraint("status IN ('draft','active','completed','revoked')", name="CK_treatment_plans_status"),
        Index("IX_treatment_plans_patient", "provider_id", "patient_id", "created_at"),
    )

    encounter_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    author_doctor_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    title: Mapped[str] = mapped_column(Unicode(200))
    plan_text: Mapped[str] = mapped_column(UnicodeText)
    status: Mapped[str] = mapped_column(String(20), server_default=text("'draft'"), default="draft")
    review_date: Mapped[date | None] = mapped_column(Date)


class MedicalHistoryEntry(_ClinicalRow, Base):
    __tablename__ = "medical_history_entries"
    __table_args__ = (
        _profile_fk("medical_history_entries"),
        ForeignKeyConstraint(
            ["source_encounter_id", "provider_id", "patient_id"],
            ["ehr_encounters.id", "ehr_encounters.provider_id", "ehr_encounters.patient_id"],
            name="FK_medical_history_entries_encounter",
        ),
        CheckConstraint(
            "category IN ('past_medical','surgical','family','social','obstetric','other')",
            name="CK_medical_history_entries_category",
        ),
        CheckConstraint(
            "source IN ('clinician','patient_reported','imported')", name="CK_medical_history_entries_source"
        ),
        CheckConstraint("status IN ('active','entered_in_error')", name="CK_medical_history_entries_status"),
        Index("IX_medical_history_entries_patient", "provider_id", "patient_id", "created_at"),
    )

    source_encounter_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    category: Mapped[str] = mapped_column(String(20))
    entry_text: Mapped[str] = mapped_column(Unicode(2000))
    source: Mapped[str] = mapped_column(String(20))
    occurred_on: Mapped[date | None] = mapped_column(Date)
    recorded_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    status: Mapped[str] = mapped_column(String(20), server_default=text("'active'"), default="active")


# ------------------------------------------------------------------ 4.5 consultation and SOAP


class ConsultationSession(_ClinicalRow, Base):
    __tablename__ = "consultation_sessions"
    __table_args__ = (
        _profile_fk("consultation_sessions"),
        _encounter_fk("consultation_sessions"),
        _doctor_fk("consultation_sessions", "doctor_id"),
        CheckConstraint(
            "status IN ('open','transcribed','draft_generated','closed')", name="CK_consultation_sessions_status"
        ),
        UniqueConstraint("id", "provider_id", "patient_id", name="UQ_consultation_sessions_id_provider_patient"),
        Index("IX_consultation_sessions_encounter", "encounter_id"),
    )

    encounter_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    doctor_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    status: Mapped[str] = mapped_column(String(20), server_default=text("'open'"), default="open")
    started_at: Mapped[datetime] = ts(nullable=False)
    ended_at: Mapped[datetime | None] = ts()


class ConsultationTranscript(Base):
    __tablename__ = "consultation_transcripts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["consultation_id", "provider_id", "patient_id"],
            ["consultation_sessions.id", "consultation_sessions.provider_id", "consultation_sessions.patient_id"],
            name="FK_consultation_transcripts_session",
        ),
        CheckConstraint("source IN ('live_stt','upload','manual')", name="CK_consultation_transcripts_source"),
        UniqueConstraint("consultation_id", "version_no", name="UQ_consultation_transcripts_version"),
        UniqueConstraint("id", "consultation_id", name="UQ_consultation_transcripts_id_session"),
    )

    id: Mapped[UUID] = uuid_pk()
    consultation_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    version_no: Mapped[int] = mapped_column(Integer)
    source: Mapped[str] = mapped_column(String(20))
    language: Mapped[str] = mapped_column(String(10))
    # Transcripts are retained only until this date (retention policy engine, P1).
    retention_until: Mapped[date | None] = mapped_column(Date)
    created_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = created_at()


class TranscriptSegment(Base):
    __tablename__ = "transcript_segments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["transcript_id", "consultation_id"],
            ["consultation_transcripts.id", "consultation_transcripts.consultation_id"],
            name="FK_transcript_segments_transcript",
        ),
        CheckConstraint("speaker IN ('clinician','patient','companion','other')", name="CK_transcript_segments_speaker"),
        CheckConstraint("end_ms > start_ms AND start_ms >= 0", name="CK_transcript_segments_timing"),
        UniqueConstraint("transcript_id", "sequence_no", name="UQ_transcript_segments_sequence"),
    )

    id: Mapped[UUID] = uuid_pk()
    transcript_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    consultation_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    sequence_no: Mapped[int] = mapped_column(Integer)
    speaker: Mapped[str] = mapped_column(String(20))
    start_ms: Mapped[int] = mapped_column(Integer)
    end_ms: Mapped[int] = mapped_column(Integer)
    segment_text: Mapped[str] = mapped_column(Unicode(4000))


class ClinicalExtraction(Base):
    __tablename__ = "clinical_extractions"
    __table_args__ = (
        ForeignKeyConstraint(
            ["transcript_id", "consultation_id"],
            ["consultation_transcripts.id", "consultation_transcripts.consultation_id"],
            name="FK_clinical_extractions_transcript",
        ),
        CheckConstraint(
            "validation_state IN ('pending','valid','invalid')", name="CK_clinical_extractions_validation"
        ),
        UniqueConstraint("id", "consultation_id", name="UQ_clinical_extractions_id_session"),
    )

    id: Mapped[UUID] = uuid_pk()
    consultation_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    transcript_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    model_name: Mapped[str] = mapped_column(String(80))
    model_version: Mapped[str] = mapped_column(String(40))
    # Statements with their evidence links: [{"section", "text", "segment_ids": [...]}].
    statements_json: Mapped[str] = mapped_column(UnicodeText)
    validation_state: Mapped[str] = mapped_column(String(20))
    validation_errors_json: Mapped[str | None] = mapped_column(UnicodeText)
    created_by_service: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = created_at()


class SoapNoteDraft(Base):
    __tablename__ = "soap_note_drafts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["extraction_id", "consultation_id"],
            ["clinical_extractions.id", "clinical_extractions.consultation_id"],
            name="FK_soap_note_drafts_extraction",
        ),
        ForeignKeyConstraint(
            ["consultation_id", "provider_id", "patient_id"],
            ["consultation_sessions.id", "consultation_sessions.provider_id", "consultation_sessions.patient_id"],
            name="FK_soap_note_drafts_session",
        ),
        ForeignKeyConstraint(["clinical_note_id"], ["clinical_notes.id"], name="FK_soap_note_drafts_note"),
        CheckConstraint(
            "status IN ('draft','under_review','accepted','rejected')", name="CK_soap_note_drafts_status"
        ),
        CheckConstraint(
            "(status = 'accepted' AND clinical_note_id IS NOT NULL AND reviewed_by_user_id IS NOT NULL) "
            "OR status <> 'accepted'",
            name="CK_soap_note_drafts_accepted",
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    consultation_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    extraction_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    subjective: Mapped[str] = mapped_column(UnicodeText)
    objective: Mapped[str] = mapped_column(UnicodeText)
    assessment: Mapped[str] = mapped_column(UnicodeText)
    plan: Mapped[str] = mapped_column(UnicodeText)
    status: Mapped[str] = mapped_column(String(20), server_default=text("'draft'"), default="draft")
    clinical_note_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    reviewed_by_user_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    reviewed_at: Mapped[datetime | None] = ts()
    review_comment: Mapped[str | None] = mapped_column(Unicode(1000))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class ClinicalNoteVersion(Base):
    """Append-only history of a clinical note's text."""

    __tablename__ = "clinical_note_versions"
    __table_args__ = (
        CheckConstraint("author_type IN ('clinician','ai_draft')", name="CK_clinical_note_versions_author_type"),
        CheckConstraint("version_no >= 1", name="CK_clinical_note_versions_number"),
        UniqueConstraint("clinical_note_id", "version_no", name="UQ_clinical_note_versions_number"),
    )

    id: Mapped[UUID] = uuid_pk()
    clinical_note_id: Mapped[UUID] = uuid_fk("clinical_notes.id", name="FK_clinical_note_versions_note")
    version_no: Mapped[int] = mapped_column(Integer)
    note_text: Mapped[str] = mapped_column(UnicodeText)
    content_sha256: Mapped[str] = mapped_column(String(64))
    author_type: Mapped[str] = mapped_column(String(20))
    author_user_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = created_at()


class ClinicalNoteReview(Base):
    __tablename__ = "clinical_note_reviews"
    __table_args__ = (
        CheckConstraint(
            "action IN ('reviewed','changes_requested','signed','released','release_withheld')",
            name="CK_clinical_note_reviews_action",
        ),
        Index("IX_clinical_note_reviews_note", "clinical_note_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    clinical_note_id: Mapped[UUID] = uuid_fk("clinical_notes.id", name="FK_clinical_note_reviews_note")
    reviewer_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    action: Mapped[str] = mapped_column(String(30))
    comment: Mapped[str | None] = mapped_column(Unicode(1000))
    created_at: Mapped[datetime] = created_at()


class ClinicalAIAuditEvent(Base):
    """Every AI operation on clinical content and its decision; proves no AI identity signed or released."""

    __tablename__ = "clinical_ai_audit_events"
    __table_args__ = (
        CheckConstraint(
            "operation IN ('generate_soap','validate_extraction','sign_attempt','release_attempt','extract_report')",
            name="CK_clinical_ai_audit_events_operation",
        ),
        CheckConstraint("decision IN ('allowed','denied','failed')", name="CK_clinical_ai_audit_events_decision"),
        CheckConstraint(
            "operation NOT IN ('sign_attempt','release_attempt') OR decision = 'denied'",
            name="CK_clinical_ai_audit_events_never_signs",
        ),
        Index("IX_clinical_ai_audit_events_provider", "provider_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = uuid_fk("providers.id", name="FK_clinical_ai_audit_events_provider")
    service_name: Mapped[str] = mapped_column(String(50))
    model_name: Mapped[str | None] = mapped_column(String(80))
    model_version: Mapped[str | None] = mapped_column(String(40))
    operation: Mapped[str] = mapped_column(String(30))
    decision: Mapped[str] = mapped_column(String(20))
    consultation_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    clinical_note_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    diagnostic_report_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    reason_code: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = created_at()
