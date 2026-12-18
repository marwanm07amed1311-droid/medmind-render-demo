"""P0.5 clinical depth: longitudinal EHR, encounter participants, consultation and SOAP pipeline

Revision ID: m6a8c0e2f4b5
Revises: k5f7b9d1e3a4
Create Date: 2026-11-21 13:00:00.000000

Gap analysis 4.3 (appointment_types, appointment_cancellation_reasons,
encounter_participants), 4.4 (medication_orders, vital_signs, diagnoses,
treatment_plans, medical_history_entries) and 4.5 (consultation sessions,
transcripts, speaker-labelled segments, clinical extractions with evidence
links, SOAP drafts, append-only note versions, note reviews and clinical AI
audit events whose CHECK proves an AI sign/release attempt can only be
recorded as denied). clinical_notes gains a reviewed state and a patient
release decision; the existing signed-note trigger is unchanged.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mssql


revision: str = "m6a8c0e2f4b5"
down_revision: Union[str, Sequence[str], None] = "k5f7b9d1e3a4"
branch_labels = None
depends_on = None


def _offline() -> bool:
    return op.get_context().as_sql


def _existing_tables() -> set[str]:
    if _offline():
        return set()
    return set(sa.inspect(op.get_bind()).get_table_names())


def _column_exists(table: str, column: str) -> bool:
    if _offline():
        return False
    return any(c["name"] == column for c in sa.inspect(op.get_bind()).get_columns(table))


def _object_exists(name: str) -> bool:
    """A constraint, index or trigger name (SQL Server catalog)."""
    if _offline():
        return False
    bind = op.get_bind()
    found = bind.execute(
        sa.text(
            "SELECT 1 FROM sys.objects WHERE name = :n UNION ALL "
            "SELECT 1 FROM sys.indexes WHERE name = :n"
        ),
        {"n": name},
    ).first()
    return found is not None


def _add_column(table: str, column: sa.Column) -> None:
    if not _column_exists(table, column.name):
        op.add_column(table, column)


def _drop_column(table: str, name: str) -> None:
    if _offline() or _column_exists(table, name):
        op.drop_column(table, name, mssql_drop_default=True)


def _replace_check(table: str, name: str, condition: str) -> None:
    if _offline() or _object_exists(name):
        op.drop_constraint(name, table, type_="check")
    op.create_check_constraint(name, table, condition)


def _create_check(table: str, name: str, condition: str) -> None:
    if _offline() or not _object_exists(name):
        op.create_check_constraint(name, table, condition)


def _drop_constraint(table: str, name: str, type_: str) -> None:
    if _offline() or _object_exists(name):
        op.drop_constraint(name, table, type_=type_)


def _drop_index(table: str, name: str) -> None:
    if _offline() or _object_exists(name):
        op.drop_index(name, table_name=table)


def _drop_tables(names: list[str]) -> None:
    existing = _existing_tables()
    for name in names:
        if _offline() or name in existing:
            op.drop_table(name)


def _refuse_if(sql: str, message: str) -> None:
    """Explicit irreversible-step guard for downgrades: stop rather than destroy data."""
    if _offline():
        op.execute(f"IF EXISTS ({sql}) THROW 50001, N'{message}', 1;")
        return
    if op.get_bind().execute(sa.text(sql)).first() is not None:
        raise RuntimeError(message)


NEW_TABLES_DROP_ORDER = [
    "soap_note_drafts",
    "transcript_segments",
    "clinical_extractions",
    "consultation_transcripts",
    "clinical_note_versions",
    "clinical_note_reviews",
    "vital_signs",
    "treatment_plans",
    "medication_orders",
    "medical_history_entries",
    "encounter_participants",
    "diagnoses",
    "consultation_sessions",
    "clinical_ai_audit_events",
    "appointment_types",
    "appointment_cancellation_reasons"
]


def upgrade() -> None:
    existing = _existing_tables()

    if "appointment_cancellation_reasons" not in existing:
        op.create_table('appointment_cancellation_reasons',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('code', sa.String(length=40), nullable=False),
        sa.Column('initiated_by', sa.String(length=20), nullable=False),
        sa.Column('label_en', sa.Unicode(length=120), nullable=False),
        sa.Column('label_ar', sa.Unicode(length=120), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.CheckConstraint("initiated_by IN ('patient','provider','system')", name='CK_appointment_cancellation_reasons_by'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code', name='UQ_appointment_cancellation_reasons_code')
        )

    if "appointment_types" not in existing:
        op.create_table('appointment_types',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('code', sa.String(length=40), nullable=False),
        sa.Column('name_en', sa.Unicode(length=100), nullable=False),
        sa.Column('name_ar', sa.Unicode(length=100), nullable=False),
        sa.Column('modality', sa.String(length=20), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("modality IN ('in_person','tele','home_sampling')", name='CK_appointment_types_modality'),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], name='FK_appointment_types_provider'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('provider_id', 'code', name='UQ_appointment_types_provider_code')
        )

    if "clinical_ai_audit_events" not in existing:
        op.create_table('clinical_ai_audit_events',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('service_name', sa.String(length=50), nullable=False),
        sa.Column('model_name', sa.String(length=80), nullable=True),
        sa.Column('model_version', sa.String(length=40), nullable=True),
        sa.Column('operation', sa.String(length=30), nullable=False),
        sa.Column('decision', sa.String(length=20), nullable=False),
        sa.Column('consultation_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('clinical_note_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('diagnostic_report_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('reason_code', sa.String(length=60), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("decision IN ('allowed','denied','failed')", name='CK_clinical_ai_audit_events_decision'),
        sa.CheckConstraint("operation IN ('generate_soap','validate_extraction','sign_attempt','release_attempt','extract_report')", name='CK_clinical_ai_audit_events_operation'),
        sa.CheckConstraint("operation NOT IN ('sign_attempt','release_attempt') OR decision = 'denied'", name='CK_clinical_ai_audit_events_never_signs'),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], name='FK_clinical_ai_audit_events_provider'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_clinical_ai_audit_events_provider', 'clinical_ai_audit_events', ['provider_id', 'created_at'], unique=False)

    if "consultation_sessions" not in existing:
        op.create_table('consultation_sessions',
        sa.Column('encounter_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('doctor_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'open'"), nullable=False),
        sa.Column('started_at', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('ended_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("status IN ('open','transcribed','draft_generated','closed')", name='CK_consultation_sessions_status'),
        sa.ForeignKeyConstraint(['doctor_id', 'provider_id'], ['doctors.id', 'doctors.provider_id'], name='FK_consultation_sessions_doctor'),
        sa.ForeignKeyConstraint(['encounter_id', 'provider_id', 'patient_id'], ['ehr_encounters.id', 'ehr_encounters.provider_id', 'ehr_encounters.patient_id'], name='FK_consultation_sessions_encounter'),
        sa.ForeignKeyConstraint(['patient_id', 'provider_id'], ['patient_provider_profiles.patient_id', 'patient_provider_profiles.provider_id'], name='FK_consultation_sessions_profile'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'provider_id', 'patient_id', name='UQ_consultation_sessions_id_provider_patient')
        )
        op.create_index('IX_consultation_sessions_encounter', 'consultation_sessions', ['encounter_id'], unique=False)

    if "diagnoses" not in existing:
        op.create_table('diagnoses',
        sa.Column('encounter_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('clinician_doctor_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('code_system', sa.String(length=20), server_default=sa.text("'ICD-10'"), nullable=False),
        sa.Column('code', sa.String(length=20), nullable=False),
        sa.Column('description', sa.Unicode(length=300), nullable=False),
        sa.Column('diagnosis_rank', sa.String(length=10), server_default=sa.text("'primary'"), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'provisional'"), nullable=False),
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("diagnosis_rank IN ('primary','secondary')", name='CK_diagnoses_rank'),
        sa.CheckConstraint("status IN ('provisional','confirmed','refuted','entered_in_error')", name='CK_diagnoses_status'),
        sa.ForeignKeyConstraint(['clinician_doctor_id', 'provider_id'], ['doctors.id', 'doctors.provider_id'], name='FK_diagnoses_doctor'),
        sa.ForeignKeyConstraint(['encounter_id', 'provider_id', 'patient_id'], ['ehr_encounters.id', 'ehr_encounters.provider_id', 'ehr_encounters.patient_id'], name='FK_diagnoses_encounter'),
        sa.ForeignKeyConstraint(['patient_id', 'provider_id'], ['patient_provider_profiles.patient_id', 'patient_provider_profiles.provider_id'], name='FK_diagnoses_profile'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_diagnoses_patient', 'diagnoses', ['provider_id', 'patient_id', 'created_at'], unique=False)

    if "encounter_participants" not in existing:
        op.create_table('encounter_participants',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('encounter_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('membership_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('participant_role', sa.String(length=20), nullable=False),
        sa.Column('period_start', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('period_end', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("participant_role IN ('attending','consultant','nurse','technician','scribe')", name='CK_encounter_participants_role'),
        sa.CheckConstraint('period_end IS NULL OR period_end > period_start', name='CK_encounter_participants_period'),
        sa.ForeignKeyConstraint(['encounter_id', 'provider_id', 'patient_id'], ['ehr_encounters.id', 'ehr_encounters.provider_id', 'ehr_encounters.patient_id'], name='FK_encounter_participants_encounter'),
        sa.ForeignKeyConstraint(['membership_id', 'user_id', 'provider_id'], ['provider_memberships.id', 'provider_memberships.user_id', 'provider_memberships.provider_id'], name='FK_encounter_participants_membership'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('encounter_id', 'membership_id', 'participant_role', name='UQ_encounter_participants_role')
        )
        op.create_index('IX_encounter_participants_member', 'encounter_participants', ['membership_id', 'patient_id'], unique=False)

    if "medical_history_entries" not in existing:
        op.create_table('medical_history_entries',
        sa.Column('source_encounter_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('category', sa.String(length=20), nullable=False),
        sa.Column('entry_text', sa.Unicode(length=2000), nullable=False),
        sa.Column('source', sa.String(length=20), nullable=False),
        sa.Column('occurred_on', sa.Date(), nullable=True),
        sa.Column('recorded_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("category IN ('past_medical','surgical','family','social','obstetric','other')", name='CK_medical_history_entries_category'),
        sa.CheckConstraint("source IN ('clinician','patient_reported','imported')", name='CK_medical_history_entries_source'),
        sa.CheckConstraint("status IN ('active','entered_in_error')", name='CK_medical_history_entries_status'),
        sa.ForeignKeyConstraint(['patient_id', 'provider_id'], ['patient_provider_profiles.patient_id', 'patient_provider_profiles.provider_id'], name='FK_medical_history_entries_profile'),
        sa.ForeignKeyConstraint(['source_encounter_id', 'provider_id', 'patient_id'], ['ehr_encounters.id', 'ehr_encounters.provider_id', 'ehr_encounters.patient_id'], name='FK_medical_history_entries_encounter'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_medical_history_entries_patient', 'medical_history_entries', ['provider_id', 'patient_id', 'created_at'], unique=False)

    if "medication_orders" not in existing:
        op.create_table('medication_orders',
        sa.Column('encounter_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('prescriber_doctor_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('medication_name', sa.Unicode(length=200), nullable=False),
        sa.Column('medication_code', sa.String(length=40), nullable=True),
        sa.Column('dose', sa.Unicode(length=100), nullable=True),
        sa.Column('route', sa.Unicode(length=50), nullable=True),
        sa.Column('frequency', sa.Unicode(length=100), nullable=True),
        sa.Column('duration_days', sa.Integer(), nullable=True),
        sa.Column('instructions', sa.Unicode(length=1000), nullable=True),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'draft'"), nullable=False),
        sa.Column('finalized_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('cancelled_reason', sa.Unicode(length=300), nullable=True),
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("(status = 'finalized' AND finalized_at IS NOT NULL) OR status <> 'finalized'", name='CK_medication_orders_finalized'),
        sa.CheckConstraint("status IN ('draft','finalized','cancelled')", name='CK_medication_orders_status'),
        sa.ForeignKeyConstraint(['encounter_id', 'provider_id', 'patient_id'], ['ehr_encounters.id', 'ehr_encounters.provider_id', 'ehr_encounters.patient_id'], name='FK_medication_orders_encounter'),
        sa.ForeignKeyConstraint(['patient_id', 'provider_id'], ['patient_provider_profiles.patient_id', 'patient_provider_profiles.provider_id'], name='FK_medication_orders_profile'),
        sa.ForeignKeyConstraint(['prescriber_doctor_id', 'provider_id'], ['doctors.id', 'doctors.provider_id'], name='FK_medication_orders_doctor'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_medication_orders_patient', 'medication_orders', ['provider_id', 'patient_id', 'created_at'], unique=False)

    if "treatment_plans" not in existing:
        op.create_table('treatment_plans',
        sa.Column('encounter_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('author_doctor_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('title', sa.Unicode(length=200), nullable=False),
        sa.Column('plan_text', mssql.NVARCHAR(), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'draft'"), nullable=False),
        sa.Column('review_date', sa.Date(), nullable=True),
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("status IN ('draft','active','completed','revoked')", name='CK_treatment_plans_status'),
        sa.ForeignKeyConstraint(['author_doctor_id', 'provider_id'], ['doctors.id', 'doctors.provider_id'], name='FK_treatment_plans_doctor'),
        sa.ForeignKeyConstraint(['encounter_id', 'provider_id', 'patient_id'], ['ehr_encounters.id', 'ehr_encounters.provider_id', 'ehr_encounters.patient_id'], name='FK_treatment_plans_encounter'),
        sa.ForeignKeyConstraint(['patient_id', 'provider_id'], ['patient_provider_profiles.patient_id', 'patient_provider_profiles.provider_id'], name='FK_treatment_plans_profile'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_treatment_plans_patient', 'treatment_plans', ['provider_id', 'patient_id', 'created_at'], unique=False)

    if "vital_signs" not in existing:
        op.create_table('vital_signs',
        sa.Column('encounter_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('observation_type', sa.String(length=30), nullable=False),
        sa.Column('loinc_code', sa.String(length=20), nullable=True),
        sa.Column('value', sa.Numeric(precision=10, scale=3), nullable=False),
        sa.Column('unit', sa.String(length=20), nullable=False),
        sa.Column('recorded_at', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('recorded_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'final'"), nullable=False),
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("observation_type IN ('heart_rate','systolic_bp','diastolic_bp','respiratory_rate','temperature','spo2','weight','height','bmi','blood_glucose')", name='CK_vital_signs_type'),
        sa.CheckConstraint("status IN ('final','entered_in_error')", name='CK_vital_signs_status'),
        sa.ForeignKeyConstraint(['encounter_id', 'provider_id', 'patient_id'], ['ehr_encounters.id', 'ehr_encounters.provider_id', 'ehr_encounters.patient_id'], name='FK_vital_signs_encounter'),
        sa.ForeignKeyConstraint(['patient_id', 'provider_id'], ['patient_provider_profiles.patient_id', 'patient_provider_profiles.provider_id'], name='FK_vital_signs_profile'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_vital_signs_patient', 'vital_signs', ['provider_id', 'patient_id', 'recorded_at'], unique=False)

    if "clinical_note_reviews" not in existing:
        op.create_table('clinical_note_reviews',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('clinical_note_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('reviewer_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('action', sa.String(length=30), nullable=False),
        sa.Column('comment', sa.Unicode(length=1000), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("action IN ('reviewed','changes_requested','signed','released','release_withheld')", name='CK_clinical_note_reviews_action'),
        sa.ForeignKeyConstraint(['clinical_note_id'], ['clinical_notes.id'], name='FK_clinical_note_reviews_note'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_clinical_note_reviews_note', 'clinical_note_reviews', ['clinical_note_id', 'created_at'], unique=False)

    if "clinical_note_versions" not in existing:
        op.create_table('clinical_note_versions',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('clinical_note_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('version_no', sa.Integer(), nullable=False),
        sa.Column('note_text', mssql.NVARCHAR(), nullable=False),
        sa.Column('content_sha256', sa.String(length=64), nullable=False),
        sa.Column('author_type', sa.String(length=20), nullable=False),
        sa.Column('author_user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("author_type IN ('clinician','ai_draft')", name='CK_clinical_note_versions_author_type'),
        sa.CheckConstraint('version_no >= 1', name='CK_clinical_note_versions_number'),
        sa.ForeignKeyConstraint(['clinical_note_id'], ['clinical_notes.id'], name='FK_clinical_note_versions_note'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('clinical_note_id', 'version_no', name='UQ_clinical_note_versions_number')
        )

    if "consultation_transcripts" not in existing:
        op.create_table('consultation_transcripts',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('consultation_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('version_no', sa.Integer(), nullable=False),
        sa.Column('source', sa.String(length=20), nullable=False),
        sa.Column('language', sa.String(length=10), nullable=False),
        sa.Column('retention_until', sa.Date(), nullable=True),
        sa.Column('created_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("source IN ('live_stt','upload','manual')", name='CK_consultation_transcripts_source'),
        sa.ForeignKeyConstraint(['consultation_id', 'provider_id', 'patient_id'], ['consultation_sessions.id', 'consultation_sessions.provider_id', 'consultation_sessions.patient_id'], name='FK_consultation_transcripts_session'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('consultation_id', 'version_no', name='UQ_consultation_transcripts_version'),
        sa.UniqueConstraint('id', 'consultation_id', name='UQ_consultation_transcripts_id_session')
        )

    if "clinical_extractions" not in existing:
        op.create_table('clinical_extractions',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('consultation_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('transcript_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('model_name', sa.String(length=80), nullable=False),
        sa.Column('model_version', sa.String(length=40), nullable=False),
        sa.Column('statements_json', mssql.NVARCHAR(), nullable=False),
        sa.Column('validation_state', sa.String(length=20), nullable=False),
        sa.Column('validation_errors_json', mssql.NVARCHAR(), nullable=True),
        sa.Column('created_by_service', sa.String(length=50), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("validation_state IN ('pending','valid','invalid')", name='CK_clinical_extractions_validation'),
        sa.ForeignKeyConstraint(['transcript_id', 'consultation_id'], ['consultation_transcripts.id', 'consultation_transcripts.consultation_id'], name='FK_clinical_extractions_transcript'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'consultation_id', name='UQ_clinical_extractions_id_session')
        )

    if "transcript_segments" not in existing:
        op.create_table('transcript_segments',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('transcript_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('consultation_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('sequence_no', sa.Integer(), nullable=False),
        sa.Column('speaker', sa.String(length=20), nullable=False),
        sa.Column('start_ms', sa.Integer(), nullable=False),
        sa.Column('end_ms', sa.Integer(), nullable=False),
        sa.Column('segment_text', sa.Unicode(length=4000), nullable=False),
        sa.CheckConstraint("speaker IN ('clinician','patient','companion','other')", name='CK_transcript_segments_speaker'),
        sa.CheckConstraint('end_ms > start_ms AND start_ms >= 0', name='CK_transcript_segments_timing'),
        sa.ForeignKeyConstraint(['transcript_id', 'consultation_id'], ['consultation_transcripts.id', 'consultation_transcripts.consultation_id'], name='FK_transcript_segments_transcript'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('transcript_id', 'sequence_no', name='UQ_transcript_segments_sequence')
        )

    if "soap_note_drafts" not in existing:
        op.create_table('soap_note_drafts',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('consultation_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('extraction_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('subjective', mssql.NVARCHAR(), nullable=False),
        sa.Column('objective', mssql.NVARCHAR(), nullable=False),
        sa.Column('assessment', mssql.NVARCHAR(), nullable=False),
        sa.Column('plan', mssql.NVARCHAR(), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'draft'"), nullable=False),
        sa.Column('clinical_note_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('reviewed_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('reviewed_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('review_comment', sa.Unicode(length=1000), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("(status = 'accepted' AND clinical_note_id IS NOT NULL AND reviewed_by_user_id IS NOT NULL) OR status <> 'accepted'", name='CK_soap_note_drafts_accepted'),
        sa.CheckConstraint("status IN ('draft','under_review','accepted','rejected')", name='CK_soap_note_drafts_status'),
        sa.ForeignKeyConstraint(['clinical_note_id'], ['clinical_notes.id'], name='FK_soap_note_drafts_note'),
        sa.ForeignKeyConstraint(['consultation_id', 'provider_id', 'patient_id'], ['consultation_sessions.id', 'consultation_sessions.provider_id', 'consultation_sessions.patient_id'], name='FK_soap_note_drafts_session'),
        sa.ForeignKeyConstraint(['extraction_id', 'consultation_id'], ['clinical_extractions.id', 'clinical_extractions.consultation_id'], name='FK_soap_note_drafts_extraction'),
        sa.PrimaryKeyConstraint('id')
        )


    # ---- clinical notes: reviewed state, origin and patient release decision (gap analysis 4.5).
    _add_column("clinical_notes", sa.Column("origin", sa.String(length=20), server_default=sa.text("'clinician'"), nullable=False))
    _add_column("clinical_notes", sa.Column("reviewed_at", mssql.DATETIMEOFFSET(), nullable=True))
    _add_column("clinical_notes", sa.Column("reviewed_by_user_id", mssql.UNIQUEIDENTIFIER(), nullable=True))
    _add_column("clinical_notes", sa.Column("patient_releasable", sa.Boolean(), server_default=sa.text("0"), nullable=False))
    _add_column("clinical_notes", sa.Column("release_status", sa.String(length=20), server_default=sa.text("'not_released'"), nullable=False))
    _add_column("clinical_notes", sa.Column("released_at", mssql.DATETIMEOFFSET(), nullable=True))
    _add_column("clinical_notes", sa.Column("released_by_user_id", mssql.UNIQUEIDENTIFIER(), nullable=True))
    _replace_check("clinical_notes", "CK_clinical_notes_status", "status IN ('draft','reviewed','signed')")
    _replace_check(
        "clinical_notes",
        "CK_clinical_notes_signed",
        "(status = 'signed' AND signed_at IS NOT NULL) OR (status IN ('draft','reviewed') AND signed_at IS NULL)",
    )
    _create_check("clinical_notes", "CK_clinical_notes_release_status", "release_status IN ('not_released','released','withheld')")
    _create_check(
        "clinical_notes",
        "CK_clinical_notes_released",
        "release_status <> 'released' OR (status = 'signed' AND patient_releasable = 1 AND released_at IS NOT NULL)",
    )
    _create_check("clinical_notes", "CK_clinical_notes_origin", "origin IN ('clinician','ai_assisted')")

    # ---- provenance on existing longitudinal rows.
    for table, check_name in (
        ("patient_conditions", "CK_patient_conditions_verification"),
        ("patient_allergies", "CK_patient_allergies_verification"),
        ("patient_medications", "CK_patient_medications_verification"),
    ):
        _add_column(table, sa.Column("verification_status", sa.String(length=20), nullable=True))
        _create_check(
            table,
            check_name,
            "verification_status IS NULL OR verification_status IN ('unconfirmed','confirmed','refuted','entered_in_error')",
        )

    # ---- seeded coded cancellation reasons (reference data, no policy).
    for code, by, en, ar in (
        ("patient_request", "patient", "Patient request", "طلب المريض"),
        ("patient_no_longer_needed", "patient", "No longer needed", "لم يعد مطلوباً"),
        ("doctor_unavailable", "provider", "Doctor unavailable", "الطبيب غير متاح"),
        ("branch_closure", "provider", "Branch closure", "إغلاق الفرع"),
        ("duplicate_booking", "system", "Duplicate booking", "حجز مكرر"),
        ("other", "patient", "Other", "أخرى"),
    ):
        op.execute(
            f"IF NOT EXISTS (SELECT 1 FROM appointment_cancellation_reasons WHERE code = '{code}') "
            f"INSERT INTO appointment_cancellation_reasons (id, code, initiated_by, label_en, label_ar, is_active) "
            f"VALUES (NEWID(), '{code}', '{by}', N'{en}', N'{ar}', 1)"
        )

    # Note versions are append-only.
    op.execute(
        """
        CREATE OR ALTER TRIGGER dbo.TR_clinical_note_versions_append_only
        ON dbo.clinical_note_versions
        AFTER UPDATE, DELETE
        AS
        BEGIN
            SET NOCOUNT ON;
            RAISERROR(N'Clinical note versions are append-only.', 16, 1);
            ROLLBACK TRANSACTION;
        END
        """
    )


def downgrade() -> None:

    op.execute("DROP TRIGGER IF EXISTS dbo.TR_clinical_note_versions_append_only")
    _refuse_if(
        "SELECT 1 FROM clinical_notes WHERE status = 'reviewed' OR release_status <> 'not_released'",
        "Downgrade refused: reviewed or released clinical notes exist.",
    )
    for table, check_name in (
        ("patient_conditions", "CK_patient_conditions_verification"),
        ("patient_allergies", "CK_patient_allergies_verification"),
        ("patient_medications", "CK_patient_medications_verification"),
    ):
        _drop_constraint(table, check_name, "check")
        _drop_column(table, "verification_status")
    for name in ("CK_clinical_notes_release_status", "CK_clinical_notes_released", "CK_clinical_notes_origin"):
        _drop_constraint("clinical_notes", name, "check")
    _replace_check("clinical_notes", "CK_clinical_notes_status", "status IN ('draft','signed')")
    _replace_check(
        "clinical_notes",
        "CK_clinical_notes_signed",
        "(status = 'signed' AND signed_at IS NOT NULL) OR (status = 'draft' AND signed_at IS NULL)",
    )
    for name in ("origin", "reviewed_at", "reviewed_by_user_id", "patient_releasable", "release_status", "released_at", "released_by_user_id"):
        _drop_column("clinical_notes", name)
    _drop_tables(NEW_TABLES_DROP_ORDER)
