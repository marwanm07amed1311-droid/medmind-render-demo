"""add outbound calls, consent, conversations, provider admin and booking attempts

Revision ID: g1b7d4c9e2a8
Revises: c3d9e6a2f8b1
Create Date: 2026-10-28 12:00:00.000000

Tables for the weekly plan (Omar / Ahmed): outbound call jobs with attempts and
de-duplicated events, patient consent and contact preferences, persisted AI
conversation metadata and human escalations, provider status history and
provider relationships, and booking attempts for the booking-success rate.
Every table is new; no existing table is changed. The same objects are
available as an idempotent script: Database_latest/09_weekly_plan_tables.sql.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mssql


revision: str = "g1b7d4c9e2a8"
down_revision: Union[str, Sequence[str], None] = "c3d9e6a2f8b1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Safe to run after Database_latest/09_weekly_plan_tables.sql (or twice):
    # a table that already exists is left as it is.
    if op.get_context().as_sql:
        existing: set[str] = set()
    else:
        existing = set(sa.inspect(op.get_bind()).get_table_names())

    if "patient_consents" not in existing:
        op.create_table('patient_consents',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('consent_type', sa.String(length=40), nullable=False),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('source', sa.String(length=30), nullable=False),
        sa.Column('granted_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('revoked_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('recorded_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')"), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')"), nullable=False),
        sa.CheckConstraint("consent_type IN ('outbound_voice_call')", name='ck_patient_consents_type'),
        sa.CheckConstraint("source IN ('staff', 'patient_voice', 'patient_app', 'import')", name='ck_patient_consents_source'),
        sa.CheckConstraint("status IN ('granted', 'revoked')", name='ck_patient_consents_status'),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('provider_id', 'patient_id', 'consent_type', name='uq_patient_consents_provider_patient_type')
        )
        op.create_index('ix_patient_consents_patient', 'patient_consents', ['patient_id'], unique=False)

    if "patient_communication_preferences" not in existing:
        op.create_table('patient_communication_preferences',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('allow_voice_calls', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.Column('quiet_hours_start', sa.Time(), nullable=True),
        sa.Column('quiet_hours_end', sa.Time(), nullable=True),
        sa.Column('updated_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')"), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')"), nullable=False),
        sa.CheckConstraint('(quiet_hours_start IS NULL AND quiet_hours_end IS NULL) OR (quiet_hours_start IS NOT NULL AND quiet_hours_end IS NOT NULL)', name='ck_patient_comm_prefs_quiet_pair'),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('provider_id', 'patient_id', name='uq_patient_comm_prefs_provider_patient')
        )

    if "outbound_calls" not in existing:
        op.create_table('outbound_calls',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('appointment_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('consent_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('purpose', sa.String(length=40), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'queued'"), nullable=False),
        sa.Column('recipient_phone', sa.String(length=30), nullable=False),
        sa.Column('preferred_language', sa.String(length=10), server_default=sa.text("'ar'"), nullable=False),
        sa.Column('scheduled_for', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('attempt_count', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('max_attempts', sa.Integer(), server_default=sa.text('3'), nullable=False),
        sa.Column('idempotency_key', sa.String(length=128), nullable=True),
        sa.Column('requested_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('claimed_by_service', sa.String(length=50), nullable=True),
        sa.Column('external_call_id', sa.String(length=100), nullable=True),
        sa.Column('outcome', sa.String(length=30), nullable=True),
        sa.Column('last_error_code', sa.String(length=60), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')"), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')"), nullable=False),
        sa.Column('completed_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.CheckConstraint("purpose IN ('appointment_reminder', 'appointment_confirmation', 'follow_up', 'test')", name='ck_outbound_calls_purpose'),
        sa.CheckConstraint("status IN ('queued', 'dialing', 'ringing', 'in_progress', 'completed', 'failed', 'no_answer', 'busy', 'cancelled')", name='ck_outbound_calls_status'),
        sa.CheckConstraint('attempt_count >= 0', name='ck_outbound_calls_attempt_count'),
        sa.CheckConstraint('max_attempts BETWEEN 1 AND 5', name='ck_outbound_calls_max_attempts'),
        sa.ForeignKeyConstraint(['appointment_id'], ['appointments.id'], ),
        sa.ForeignKeyConstraint(['consent_id'], ['patient_consents.id'], ),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], ),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], ),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('ix_outbound_calls_patient', 'outbound_calls', ['patient_id'], unique=False)
        op.create_index('ix_outbound_calls_provider_status', 'outbound_calls', ['provider_id', 'status', 'scheduled_for'], unique=False)
        op.create_index('uq_outbound_calls_provider_idempotency', 'outbound_calls', ['provider_id', 'idempotency_key'], unique=True, mssql_where=sa.text('idempotency_key IS NOT NULL'))

    if "outbound_call_attempts" not in existing:
        op.create_table('outbound_call_attempts',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('call_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('attempt_number', sa.Integer(), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'dialing'"), nullable=False),
        sa.Column('started_at', mssql.DATETIMEOFFSET(), server_default=sa.text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')"), nullable=False),
        sa.Column('ended_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('duration_seconds', sa.Integer(), nullable=True),
        sa.Column('error_code', sa.String(length=60), nullable=True),
        sa.CheckConstraint("status IN ('dialing', 'ringing', 'answered', 'completed', 'failed', 'no_answer', 'busy')", name='ck_outbound_call_attempts_status'),
        sa.CheckConstraint('attempt_number >= 1', name='ck_outbound_call_attempts_number'),
        sa.ForeignKeyConstraint(['call_id'], ['outbound_calls.id'], ),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('call_id', 'attempt_number', name='uq_outbound_call_attempts_call_number')
        )
        op.create_index('ix_outbound_call_attempts_provider', 'outbound_call_attempts', ['provider_id', 'call_id'], unique=False)

    if "outbound_call_events" not in existing:
        op.create_table('outbound_call_events',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('call_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('event_id', sa.String(length=100), nullable=False),
        sa.Column('event_type', sa.String(length=20), nullable=False),
        sa.Column('attempt_number', sa.Integer(), nullable=True),
        sa.Column('source_service', sa.String(length=50), nullable=False),
        sa.Column('occurred_at', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('received_at', mssql.DATETIMEOFFSET(), server_default=sa.text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')"), nullable=False),
        sa.Column('applied', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.CheckConstraint("event_type IN ('ringing', 'answered', 'completed', 'failed', 'no_answer', 'busy')", name='ck_outbound_call_events_type'),
        sa.ForeignKeyConstraint(['call_id'], ['outbound_calls.id'], ),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('provider_id', 'event_id', name='uq_outbound_call_events_provider_event')
        )
        op.create_index('ix_outbound_call_events_call', 'outbound_call_events', ['call_id'], unique=False)

    if "conversation_sessions" not in existing:
        op.create_table('conversation_sessions',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('ai_session_hash', sa.String(length=64), nullable=False),
        sa.Column('service_name', sa.String(length=50), nullable=False),
        sa.Column('channel', sa.String(length=20), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
        sa.Column('started_at', mssql.DATETIMEOFFSET(), server_default=sa.text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')"), nullable=False),
        sa.Column('escalated_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('closed_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.CheckConstraint("channel IN ('voice', 'whatsapp', 'web', 'mobile')", name='ck_conversation_sessions_channel'),
        sa.CheckConstraint("status IN ('active', 'escalated', 'closed')", name='ck_conversation_sessions_status'),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('provider_id', 'ai_session_hash', name='uq_conversation_sessions_provider_session')
        )
        op.create_index('ix_conversation_sessions_provider_started', 'conversation_sessions', ['provider_id', 'started_at'], unique=False)

    if "human_escalations" not in existing:
        op.create_table('human_escalations',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('conversation_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('reason', sa.String(length=30), nullable=False),
        sa.Column('priority', sa.String(length=10), server_default=sa.text("'normal'"), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'open'"), nullable=False),
        sa.Column('note', sa.Unicode(length=500), nullable=True),
        sa.Column('requested_by_service', sa.String(length=50), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')"), nullable=False),
        sa.Column('resolved_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.CheckConstraint("priority IN ('normal', 'urgent')", name='ck_human_escalations_priority'),
        sa.CheckConstraint("reason IN ('patient_request', 'agent_unable', 'safety', 'complaint', 'other')", name='ck_human_escalations_reason'),
        sa.CheckConstraint("status IN ('open', 'resolved')", name='ck_human_escalations_status'),
        sa.ForeignKeyConstraint(['conversation_id'], ['conversation_sessions.id'], ),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], ),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('ix_human_escalations_conversation', 'human_escalations', ['conversation_id'], unique=False)
        op.create_index('ix_human_escalations_provider_status', 'human_escalations', ['provider_id', 'status', 'created_at'], unique=False)

    if "provider_status_history" not in existing:
        op.create_table('provider_status_history',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('from_active', sa.Boolean(), nullable=False),
        sa.Column('to_active', sa.Boolean(), nullable=False),
        sa.Column('reason', sa.Unicode(length=500), nullable=True),
        sa.Column('changed_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')"), nullable=False),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], ),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('ix_provider_status_history_provider', 'provider_status_history', ['provider_id', 'created_at'], unique=False)

    if "provider_relationships" not in existing:
        op.create_table('provider_relationships',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('related_provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('relationship_type', sa.String(length=30), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'active'"), nullable=False),
        sa.Column('created_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')"), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')"), nullable=False),
        sa.CheckConstraint("relationship_type IN ('referral', 'lab_partner', 'affiliate')", name='ck_provider_relationships_type'),
        sa.CheckConstraint("status IN ('active', 'revoked')", name='ck_provider_relationships_status'),
        sa.CheckConstraint('provider_id <> related_provider_id', name='ck_provider_relationships_distinct'),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], ),
        sa.ForeignKeyConstraint(['related_provider_id'], ['providers.id'], ),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('provider_id', 'related_provider_id', 'relationship_type', name='uq_provider_relationships_pair_type')
        )
        op.create_index('ix_provider_relationships_related', 'provider_relationships', ['related_provider_id'], unique=False)

    if "booking_attempts" not in existing:
        op.create_table('booking_attempts',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('channel', sa.String(length=20), nullable=True),
        sa.Column('outcome', sa.String(length=10), nullable=False),
        sa.Column('error_code', sa.String(length=100), nullable=True),
        sa.Column('appointment_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')"), nullable=False),
        sa.CheckConstraint("outcome IN ('success', 'failed')", name='ck_booking_attempts_outcome'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('ix_booking_attempts_provider_created', 'booking_attempts', ['provider_id', 'created_at'], unique=False)


def downgrade() -> None:
    op.drop_table('booking_attempts')

    op.drop_table('provider_relationships')

    op.drop_table('provider_status_history')

    op.drop_table('human_escalations')

    op.drop_table('conversation_sessions')

    op.drop_table('outbound_call_events')

    op.drop_table('outbound_call_attempts')

    op.drop_table('outbound_calls')

    op.drop_table('patient_communication_preferences')

    op.drop_table('patient_consents')
