"""P0.4 unified patient record, outbox/inbox, notifications, webhooks, background jobs

Revision ID: k5f7b9d1e3a4
Revises: j4e6a8c0d2f3
Create Date: 2026-11-21 12:00:00.000000

Gap analysis 4.6.1 (Addendum 2) and 4.7: service_events,
record_release_events (append-only trigger), patient_record_index
(UNIQUE(patient_id, source_provider_id, resource_type, resource_id,
release_id), typed links instead of a polymorphic reference), outbox_events,
inbox_events (UNIQUE(consumer_name, event_id)), notification_templates
(seeded, neutral wording enforced by a CHECK), patient notification
preferences, notification_jobs (UNIQUE(dedupe_key)), delivery logs,
webhook_receipts (replay protection) and background_jobs.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mssql


revision: str = "k5f7b9d1e3a4"
down_revision: Union[str, Sequence[str], None] = "j4e6a8c0d2f3"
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
    "patient_record_index",
    "record_release_events",
    "service_events",
    "notification_delivery_logs",
    "notification_jobs",
    "patient_notification_preferences",
    "outbox_events",
    "webhook_receipts",
    "notification_templates",
    "inbox_events",
    "background_jobs"
]


def upgrade() -> None:
    existing = _existing_tables()

    if "background_jobs" not in existing:
        op.create_table('background_jobs',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('job_type', sa.String(length=60), nullable=False),
        sa.Column('state', sa.String(length=20), server_default=sa.text("'queued'"), nullable=False),
        sa.Column('retry_count', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('max_retries', sa.Integer(), server_default=sa.text('5'), nullable=False),
        sa.Column('run_after', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('dedupe_key', sa.String(length=120), nullable=True),
        sa.Column('correlation_id', sa.String(length=64), nullable=True),
        sa.Column('payload_json', mssql.NVARCHAR(), nullable=True),
        sa.Column('locked_by', sa.String(length=80), nullable=True),
        sa.Column('started_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('finished_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('last_error_code', sa.String(length=60), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("state IN ('queued','running','succeeded','failed','dead_letter')", name='CK_background_jobs_state'),
        sa.CheckConstraint('retry_count >= 0', name='CK_background_jobs_retry_count'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_background_jobs_due', 'background_jobs', ['state', 'run_after'], unique=False)
        op.create_index('UX_background_jobs_dedupe', 'background_jobs', ['dedupe_key'], unique=True, mssql_where=sa.text('dedupe_key IS NOT NULL'), sqlite_where=sa.text('dedupe_key IS NOT NULL'))

    if "inbox_events" not in existing:
        op.create_table('inbox_events',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('consumer_name', sa.String(length=60), nullable=False),
        sa.Column('event_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('event_type', sa.String(length=60), nullable=False),
        sa.Column('processed_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('consumer_name', 'event_id', name='UQ_inbox_events_consumer_event')
        )

    if "notification_templates" not in existing:
        op.create_table('notification_templates',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('code', sa.String(length=60), nullable=False),
        sa.Column('event_type', sa.String(length=60), nullable=False),
        sa.Column('channel', sa.String(length=20), nullable=False),
        sa.Column('locale', sa.String(length=5), nullable=False),
        sa.Column('title_text', sa.Unicode(length=120), nullable=True),
        sa.Column('body_text', sa.Unicode(length=500), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("body_text NOT LIKE '%{%' AND body_text NOT LIKE '%http%'", name='CK_notification_templates_neutral'),
        sa.CheckConstraint("channel IN ('in_app','push','sms','whatsapp','email')", name='CK_notification_templates_channel'),
        sa.CheckConstraint("locale IN ('ar','en')", name='CK_notification_templates_locale'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code', 'channel', 'locale', name='UQ_notification_templates_code_channel_locale')
        )

    if "webhook_receipts" not in existing:
        op.create_table('webhook_receipts',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('source', sa.String(length=40), nullable=False),
        sa.Column('external_event_id', sa.String(length=120), nullable=False),
        sa.Column('event_type', sa.String(length=60), nullable=False),
        sa.Column('signature_verified', sa.Boolean(), nullable=False),
        sa.Column('payload_sha256', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('error_code', sa.String(length=60), nullable=True),
        sa.Column('received_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('processed_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.CheckConstraint("status IN ('accepted','rejected','processed','failed')", name='CK_webhook_receipts_status'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('source', 'external_event_id', name='UQ_webhook_receipts_external_event')
        )

    if "outbox_events" not in existing:
        op.create_table('outbox_events',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('event_type', sa.String(length=60), nullable=False),
        sa.Column('aggregate_type', sa.String(length=40), nullable=False),
        sa.Column('aggregate_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('payload_json', mssql.NVARCHAR(), nullable=False),
        sa.Column('correlation_id', sa.String(length=64), nullable=True),
        sa.Column('occurred_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('published_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('publish_attempts', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('last_error_code', sa.String(length=60), nullable=True),
        sa.CheckConstraint('publish_attempts >= 0', name='CK_outbox_events_attempts'),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], name='FK_outbox_events_patient'),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], name='FK_outbox_events_provider'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_outbox_events_aggregate', 'outbox_events', ['aggregate_type', 'aggregate_id'], unique=False)
        op.create_index('IX_outbox_events_unpublished', 'outbox_events', ['published_at', 'occurred_at'], unique=False)

    if "patient_notification_preferences" not in existing:
        op.create_table('patient_notification_preferences',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('channel', sa.String(length=20), nullable=False),
        sa.Column('opt_in', sa.Boolean(), server_default=sa.text('0'), nullable=False),
        sa.Column('locale', sa.String(length=5), server_default=sa.text("'ar'"), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("channel IN ('in_app','push','sms','whatsapp','email')", name='CK_patient_notification_preferences_channel'),
        sa.CheckConstraint("locale IN ('ar','en')", name='CK_patient_notification_preferences_locale'),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], name='FK_patient_notification_preferences_patient'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('patient_id', 'channel', name='UQ_patient_notification_preferences_channel')
        )

    if "notification_jobs" not in existing:
        op.create_table('notification_jobs',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('event_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('channel', sa.String(length=20), nullable=False),
        sa.Column('template_code', sa.String(length=60), nullable=False),
        sa.Column('locale', sa.String(length=5), nullable=False),
        sa.Column('destination_contact_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('dedupe_key', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'pending'"), nullable=False),
        sa.Column('attempts', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('max_attempts', sa.Integer(), server_default=sa.text('5'), nullable=False),
        sa.Column('next_attempt_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('provider_message_id', sa.String(length=120), nullable=True),
        sa.Column('last_error_code', sa.String(length=60), nullable=True),
        sa.Column('sent_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('read_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("channel = 'in_app' OR destination_contact_id IS NOT NULL OR channel = 'push'", name='CK_notification_jobs_destination'),
        sa.CheckConstraint("channel IN ('in_app','push','sms','whatsapp','email')", name='CK_notification_jobs_channel'),
        sa.CheckConstraint("status IN ('pending','sending','sent','retry','dead_letter','cancelled')", name='CK_notification_jobs_status'),
        sa.CheckConstraint('attempts >= 0 AND attempts <= max_attempts', name='CK_notification_jobs_attempts'),
        sa.ForeignKeyConstraint(['destination_contact_id'], ['patient_contacts.id'], name='FK_notification_jobs_contact'),
        sa.ForeignKeyConstraint(['event_id'], ['outbox_events.id'], name='FK_notification_jobs_event'),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], name='FK_notification_jobs_patient'),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], name='FK_notification_jobs_provider'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('dedupe_key', name='UQ_notification_jobs_dedupe_key')
        )
        op.create_index('IX_notification_jobs_due', 'notification_jobs', ['status', 'next_attempt_at'], unique=False)
        op.create_index('IX_notification_jobs_patient_inbox', 'notification_jobs', ['patient_id', 'channel', 'created_at'], unique=False)

    if "notification_delivery_logs" not in existing:
        op.create_table('notification_delivery_logs',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('job_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('attempt_no', sa.Integer(), nullable=False),
        sa.Column('outcome', sa.String(length=20), nullable=False),
        sa.Column('error_code', sa.String(length=60), nullable=True),
        sa.Column('provider_message_id', sa.String(length=120), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("outcome IN ('sent','failed','delivered','undeliverable','dead_letter')", name='CK_notification_delivery_logs_outcome'),
        sa.ForeignKeyConstraint(['job_id'], ['notification_jobs.id'], name='FK_notification_delivery_logs_job'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('job_id', 'attempt_no', 'outcome', name='UQ_notification_delivery_logs_attempt')
        )

    if "service_events" not in existing:
        op.create_table('service_events',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('event_type', sa.String(length=20), nullable=False),
        sa.Column('encounter_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('service_catalog_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('referral_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('title', sa.Unicode(length=200), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'completed'"), nullable=False),
        sa.Column('occurred_at', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("event_type IN ('lab_test','radiology_exam','consultation','procedure')", name='CK_service_events_type'),
        sa.CheckConstraint("status IN ('completed','cancelled')", name='CK_service_events_status'),
        sa.ForeignKeyConstraint(['encounter_id', 'provider_id', 'patient_id'], ['ehr_encounters.id', 'ehr_encounters.provider_id', 'ehr_encounters.patient_id'], name='FK_service_events_encounter'),
        sa.ForeignKeyConstraint(['patient_id', 'provider_id'], ['patient_provider_profiles.patient_id', 'patient_provider_profiles.provider_id'], name='FK_service_events_profile'),
        sa.ForeignKeyConstraint(['referral_id'], ['referrals.id'], name='FK_service_events_referral'),
        sa.ForeignKeyConstraint(['service_catalog_id'], ['service_catalog.id'], name='FK_service_events_service'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('id', 'provider_id', 'patient_id', name='UQ_service_events_id_provider_patient')
        )
        op.create_index('IX_service_events_patient', 'service_events', ['patient_id', 'occurred_at'], unique=False)

    if "record_release_events" not in existing:
        op.create_table('record_release_events',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('resource_type', sa.String(length=30), nullable=False),
        sa.Column('diagnostic_report_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('clinical_note_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('revision_no', sa.Integer(), nullable=False),
        sa.Column('release_kind', sa.String(length=20), nullable=False),
        sa.Column('service_event_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('released_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('released_at', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("(resource_type = 'diagnostic_report' AND diagnostic_report_id IS NOT NULL AND clinical_note_id IS NULL) OR (resource_type = 'clinical_note' AND clinical_note_id IS NOT NULL AND diagnostic_report_id IS NULL)", name='CK_record_release_events_typed'),
        sa.CheckConstraint("release_kind IN ('initial','amendment')", name='CK_record_release_events_kind'),
        sa.CheckConstraint("resource_type IN ('diagnostic_report','clinical_note')", name='CK_record_release_events_resource_type'),
        sa.ForeignKeyConstraint(['clinical_note_id'], ['clinical_notes.id'], name='FK_record_release_events_note'),
        sa.ForeignKeyConstraint(['diagnostic_report_id', 'provider_id', 'patient_id'], ['diagnostic_reports.id', 'diagnostic_reports.provider_id', 'diagnostic_reports.patient_id'], name='FK_record_release_events_report'),
        sa.ForeignKeyConstraint(['service_event_id', 'provider_id', 'patient_id'], ['service_events.id', 'service_events.provider_id', 'service_events.patient_id'], name='FK_record_release_events_service_event'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_record_release_events_patient', 'record_release_events', ['patient_id', 'released_at'], unique=False)
        op.create_index('UX_record_release_events_note_revision', 'record_release_events', ['clinical_note_id', 'revision_no'], unique=True, mssql_where=sa.text('clinical_note_id IS NOT NULL'), sqlite_where=sa.text('clinical_note_id IS NOT NULL'))
        op.create_index('UX_record_release_events_report_revision', 'record_release_events', ['diagnostic_report_id', 'revision_no'], unique=True, mssql_where=sa.text('diagnostic_report_id IS NOT NULL'), sqlite_where=sa.text('diagnostic_report_id IS NOT NULL'))

    if "patient_record_index" not in existing:
        op.create_table('patient_record_index',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('source_provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('resource_type', sa.String(length=30), nullable=False),
        sa.Column('resource_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('diagnostic_report_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('clinical_note_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('release_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('service_event_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('category', sa.String(length=30), nullable=False),
        sa.Column('title', sa.Unicode(length=200), nullable=False),
        sa.Column('released_at', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('is_current', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("(resource_type = 'diagnostic_report' AND diagnostic_report_id IS NOT NULL AND clinical_note_id IS NULL AND resource_id = diagnostic_report_id) OR (resource_type = 'clinical_note' AND clinical_note_id IS NOT NULL AND diagnostic_report_id IS NULL AND resource_id = clinical_note_id)", name='CK_patient_record_index_typed'),
        sa.CheckConstraint("resource_type IN ('diagnostic_report','clinical_note')", name='CK_patient_record_index_resource_type'),
        sa.ForeignKeyConstraint(['clinical_note_id'], ['clinical_notes.id'], name='FK_patient_record_index_note'),
        sa.ForeignKeyConstraint(['diagnostic_report_id', 'source_provider_id', 'patient_id'], ['diagnostic_reports.id', 'diagnostic_reports.provider_id', 'diagnostic_reports.patient_id'], name='FK_patient_record_index_report'),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], name='FK_patient_record_index_patient'),
        sa.ForeignKeyConstraint(['release_id'], ['record_release_events.id'], name='FK_patient_record_index_release'),
        sa.ForeignKeyConstraint(['service_event_id', 'source_provider_id', 'patient_id'], ['service_events.id', 'service_events.provider_id', 'service_events.patient_id'], name='FK_patient_record_index_service_event'),
        sa.ForeignKeyConstraint(['source_provider_id'], ['providers.id'], name='FK_patient_record_index_provider'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('patient_id', 'source_provider_id', 'resource_type', 'resource_id', 'release_id', name='UQ_patient_record_index_entry')
        )
        op.create_index('IX_patient_record_index_timeline', 'patient_record_index', ['patient_id', 'is_current', 'released_at'], unique=False)


    if _offline() or not _object_exists("FK_medical_documents_service_event"):
        op.create_foreign_key(
            "FK_medical_documents_service_event", "medical_documents", "service_events", ["service_event_id"], ["id"]
        )

    # The release history is append-only.
    op.execute(
        """
        CREATE OR ALTER TRIGGER dbo.TR_record_release_events_append_only
        ON dbo.record_release_events
        AFTER UPDATE, DELETE
        AS
        BEGIN
            SET NOCOUNT ON;
            RAISERROR(N'Record release events are append-only.', 16, 1);
            ROLLBACK TRANSACTION;
        END
        """
    )

    # Neutral templates: no values, diagnoses, identifiers or links (gap analysis 5.7).
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'in_app' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('5f95ff83-857f-5c5f-87d6-8f09684587df', 'lab_report_ready', 'lab.report.released', 'in_app', 'ar', N'تقرير المعمل جاهز', N'تقرير المعمل الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'push' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('44bc2472-4933-54de-b67e-05546c610cd7', 'lab_report_ready', 'lab.report.released', 'push', 'ar', N'تقرير المعمل جاهز', N'تقرير المعمل الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'sms' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('24bc904d-7933-50dd-aebe-f34e3f57522a', 'lab_report_ready', 'lab.report.released', 'sms', 'ar', N'تقرير المعمل جاهز', N'تقرير المعمل الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'whatsapp' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('f166d56f-f74c-5e87-8b8d-9a66c18dcf6d', 'lab_report_ready', 'lab.report.released', 'whatsapp', 'ar', N'تقرير المعمل جاهز', N'تقرير المعمل الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'email' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('793db1c4-057e-584c-b574-b4fac12301bd', 'lab_report_ready', 'lab.report.released', 'email', 'ar', N'تقرير المعمل جاهز', N'تقرير المعمل الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'in_app' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('5de45ee6-4c78-5c1e-8ef7-933cb1dd89de', 'lab_report_ready', 'lab.report.released', 'in_app', 'en', N'Laboratory report ready', N'Your laboratory report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'push' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('0bdca5af-5f7b-58b1-af6a-c48df1a3c87d', 'lab_report_ready', 'lab.report.released', 'push', 'en', N'Laboratory report ready', N'Your laboratory report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'sms' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('c264643e-7045-5944-bddf-7f8938856dda', 'lab_report_ready', 'lab.report.released', 'sms', 'en', N'Laboratory report ready', N'Your laboratory report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'whatsapp' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('7f00bab7-286d-50da-b3f7-62004cd52ab0', 'lab_report_ready', 'lab.report.released', 'whatsapp', 'en', N'Laboratory report ready', N'Your laboratory report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'email' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('e00b7698-780e-58fa-bb18-941900e6812d', 'lab_report_ready', 'lab.report.released', 'email', 'en', N'Laboratory report ready', N'Your laboratory report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'in_app' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('23009ca9-7f4d-5968-87b2-b6ccf8ca677a', 'radiology_report_ready', 'radiology.report.released', 'in_app', 'ar', N'تقرير الأشعة جاهز', N'تقرير الأشعة الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'push' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('bed6202b-7e49-5c70-bdf2-933d37b3bdbd', 'radiology_report_ready', 'radiology.report.released', 'push', 'ar', N'تقرير الأشعة جاهز', N'تقرير الأشعة الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'sms' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('21bf3326-c303-526a-9140-ec712ee8e4fa', 'radiology_report_ready', 'radiology.report.released', 'sms', 'ar', N'تقرير الأشعة جاهز', N'تقرير الأشعة الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'whatsapp' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('47da9b74-2fec-5720-bccd-98af42a50aec', 'radiology_report_ready', 'radiology.report.released', 'whatsapp', 'ar', N'تقرير الأشعة جاهز', N'تقرير الأشعة الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'email' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('af807f20-209b-54e9-8338-94b7a687e824', 'radiology_report_ready', 'radiology.report.released', 'email', 'ar', N'تقرير الأشعة جاهز', N'تقرير الأشعة الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'in_app' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('a4fc0283-c4fe-57d3-a31e-0b55bbd996ee', 'radiology_report_ready', 'radiology.report.released', 'in_app', 'en', N'Imaging report ready', N'Your imaging report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'push' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('fe5a57f7-e78b-529f-a83c-7bea094aa1a8', 'radiology_report_ready', 'radiology.report.released', 'push', 'en', N'Imaging report ready', N'Your imaging report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'sms' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('cf07b31c-4b6b-5814-bc70-a0a9a442d603', 'radiology_report_ready', 'radiology.report.released', 'sms', 'en', N'Imaging report ready', N'Your imaging report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'whatsapp' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('93ba20bb-b275-55fb-8f91-9c3532243c14', 'radiology_report_ready', 'radiology.report.released', 'whatsapp', 'en', N'Imaging report ready', N'Your imaging report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'email' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('40ad1cdf-38c0-5a19-ae41-77faa3ab73c2', 'radiology_report_ready', 'radiology.report.released', 'email', 'en', N'Imaging report ready', N'Your imaging report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'in_app' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('cf875ef4-bc8f-538a-9964-7047fc6ec7ec', 'report_amended', 'report.amended', 'in_app', 'ar', N'تم تحديث تقرير', N'تم تحديث أحد تقاريرك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'push' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('5805a3a4-65ee-5c20-8a18-fa7e11d6f546', 'report_amended', 'report.amended', 'push', 'ar', N'تم تحديث تقرير', N'تم تحديث أحد تقاريرك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'sms' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('7413ca8c-1e9d-5258-9718-4fb8ded09150', 'report_amended', 'report.amended', 'sms', 'ar', N'تم تحديث تقرير', N'تم تحديث أحد تقاريرك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'whatsapp' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('c59d1d44-ee43-504f-8973-da588ad1fa8c', 'report_amended', 'report.amended', 'whatsapp', 'ar', N'تم تحديث تقرير', N'تم تحديث أحد تقاريرك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'email' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('eba684ab-c438-5725-aa87-7c7a41786e80', 'report_amended', 'report.amended', 'email', 'ar', N'تم تحديث تقرير', N'تم تحديث أحد تقاريرك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'in_app' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('6b69383a-35e9-5db9-bc2e-9f6cafe2aaaf', 'report_amended', 'report.amended', 'in_app', 'en', N'A report was updated', N'One of your reports was updated. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'push' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('8010623c-3060-5b3f-b897-7127b6d058f8', 'report_amended', 'report.amended', 'push', 'en', N'A report was updated', N'One of your reports was updated. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'sms' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('cbb4df8f-ffdd-57ad-8990-c843ecd62fa8', 'report_amended', 'report.amended', 'sms', 'en', N'A report was updated', N'One of your reports was updated. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'whatsapp' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('224a9b99-638e-5dd7-8544-c4b44e788d75', 'report_amended', 'report.amended', 'whatsapp', 'en', N'A report was updated', N'One of your reports was updated. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'email' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('5d1bcad0-7dc0-5aa5-9558-d7b7e5579742', 'report_amended', 'report.amended', 'email', 'en', N'A report was updated', N'One of your reports was updated. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'in_app' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('7aec40b5-0c00-5d3e-b9d1-17d6e9a40007', 'medical_record_released', 'service.released', 'in_app', 'ar', N'سجل طبي جديد', N'يوجد سجل طبي جديد في حسابك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'push' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('dd6989e4-85f8-5151-806e-9b1ad45ca9ca', 'medical_record_released', 'service.released', 'push', 'ar', N'سجل طبي جديد', N'يوجد سجل طبي جديد في حسابك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'sms' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('b5ca0cd9-0e07-52d7-a132-8ca42b1ad4ce', 'medical_record_released', 'service.released', 'sms', 'ar', N'سجل طبي جديد', N'يوجد سجل طبي جديد في حسابك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'whatsapp' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('8a75fc79-16a5-5e7d-b871-5858538137ed', 'medical_record_released', 'service.released', 'whatsapp', 'ar', N'سجل طبي جديد', N'يوجد سجل طبي جديد في حسابك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'email' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('bf2f79d4-6bf2-5b37-8817-8167ad3d2c93', 'medical_record_released', 'service.released', 'email', 'ar', N'سجل طبي جديد', N'يوجد سجل طبي جديد في حسابك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'in_app' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('b9cd9690-f59e-5be0-aeaf-94180376b001', 'medical_record_released', 'service.released', 'in_app', 'en', N'New medical record', N'A new medical record is available. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'push' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('7c9d372f-14ae-52bb-b794-2f7f942a75a0', 'medical_record_released', 'service.released', 'push', 'en', N'New medical record', N'A new medical record is available. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'sms' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('f0f912f4-1fa2-537b-9036-6c4a11a54f7d', 'medical_record_released', 'service.released', 'sms', 'en', N'New medical record', N'A new medical record is available. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'whatsapp' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('e8308033-3428-58ea-992f-bfa641a2f7a7', 'medical_record_released', 'service.released', 'whatsapp', 'en', N'New medical record', N'A new medical record is available. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'email' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('f502a5bd-aa2d-5aa0-a022-78a5e2132d83', 'medical_record_released', 'service.released', 'email', 'en', N'New medical record', N'A new medical record is available. Sign in to MedMind to view it.', 1, SYSUTCDATETIME())")


def downgrade() -> None:

    op.execute("DROP TRIGGER IF EXISTS dbo.TR_record_release_events_append_only")
    _drop_constraint("medical_documents", "FK_medical_documents_service_event", "foreignkey")
    _drop_tables(NEW_TABLES_DROP_ORDER)
