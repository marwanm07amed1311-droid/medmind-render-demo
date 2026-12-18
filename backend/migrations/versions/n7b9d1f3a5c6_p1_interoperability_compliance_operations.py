"""P1 interoperability, compliance and operations

Revision ID: n7b9d1f3a5c6
Revises: m6a8c0e2f4b5
Create Date: 2026-11-21 14:00:00.000000

Gap analysis 4.1 (provider_settings, doctor_specialties), 4.7
(conversation_messages, agent_tool_calls, inbound_voice_calls) and 4.8
(external_systems, external_identifiers, integration_credentials with
secret-manager references only, fhir_resource_mappings,
data_retention_policies with a legal-review gate, data_access_requests,
security_events). Makes staff_audit_logs append-only at the database level.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mssql


revision: str = "n7b9d1f3a5c6"
down_revision: Union[str, Sequence[str], None] = "m6a8c0e2f4b5"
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
    "doctor_specialties",
    "integration_credentials",
    "inbound_voice_calls",
    "external_identifiers",
    "data_access_requests",
    "conversation_messages",
    "agent_tool_calls",
    "provider_settings",
    "fhir_resource_mappings",
    "external_systems",
    "security_events",
    "data_retention_policies"
]


def upgrade() -> None:
    existing = _existing_tables()

    if "data_retention_policies" not in existing:
        op.create_table('data_retention_policies',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('data_class', sa.String(length=60), nullable=False),
        sa.Column('jurisdiction', sa.String(length=10), server_default=sa.text("'EG'"), nullable=False),
        sa.Column('retention_days', sa.Integer(), nullable=False),
        sa.Column('action', sa.String(length=20), nullable=False),
        sa.Column('legal_basis_note', sa.Unicode(length=1000), nullable=True),
        sa.Column('legal_review_status', sa.String(length=30), server_default=sa.text("'pending_legal_review'"), nullable=False),
        sa.Column('is_enforced', sa.Boolean(), server_default=sa.text('0'), nullable=False),
        sa.Column('version', sa.Integer(), server_default=sa.text('1'), nullable=False),
        sa.Column('created_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("action IN ('archive','delete','anonymize','review')", name='CK_data_retention_policies_action'),
        sa.CheckConstraint("legal_review_status = 'approved' OR is_enforced = 0", name='CK_data_retention_policies_enforced'),
        sa.CheckConstraint("legal_review_status IN ('pending_legal_review','approved','rejected')", name='CK_data_retention_policies_legal'),
        sa.CheckConstraint('retention_days > 0', name='CK_data_retention_policies_days'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('data_class', 'jurisdiction', 'version', name='UQ_data_retention_policies_version')
        )

    if "security_events" not in existing:
        op.create_table('security_events',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('event_code', sa.String(length=60), nullable=False),
        sa.Column('event_type', sa.String(length=60), nullable=False),
        sa.Column('severity', sa.String(length=10), nullable=False),
        sa.Column('http_status', sa.Integer(), nullable=True),
        sa.Column('route', sa.String(length=200), nullable=True),
        sa.Column('method', sa.String(length=10), nullable=True),
        sa.Column('request_id', sa.String(length=64), nullable=True),
        sa.Column('actor_user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('actor_tenant_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('occurred_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_security_events_tenant', 'security_events', ['actor_tenant_id', 'occurred_at'], unique=False)
        op.create_index('IX_security_events_time', 'security_events', ['occurred_at'], unique=False)

    if "external_systems" not in existing:
        op.create_table('external_systems',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('code', sa.String(length=50), nullable=False),
        sa.Column('system_type', sa.String(length=20), nullable=False),
        sa.Column('name', sa.Unicode(length=150), nullable=False),
        sa.Column('base_url', sa.String(length=300), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("system_type IN ('lis','ris','pacs','his','fhir_server','messaging','other')", name='CK_external_systems_type'),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], name='FK_external_systems_provider'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('provider_id', 'code', name='UQ_external_systems_provider_code')
        )

    if "fhir_resource_mappings" not in existing:
        op.create_table('fhir_resource_mappings',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('local_type', sa.String(length=40), nullable=False),
        sa.Column('local_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('fhir_type', sa.String(length=40), nullable=False),
        sa.Column('fhir_id', sa.String(length=64), nullable=False),
        sa.Column('version_id', sa.Integer(), server_default=sa.text('1'), nullable=False),
        sa.Column('last_updated', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint('version_id >= 1', name='CK_fhir_resource_mappings_version'),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], name='FK_fhir_resource_mappings_provider'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('fhir_type', 'fhir_id', name='UQ_fhir_resource_mappings_fhir'),
        sa.UniqueConstraint('local_type', 'local_id', name='UQ_fhir_resource_mappings_local')
        )

    if "provider_settings" not in existing:
        op.create_table('provider_settings',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('setting_key', sa.String(length=80), nullable=False),
        sa.Column('setting_value', sa.Unicode(length=1000), nullable=False),
        sa.Column('updated_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], name='FK_provider_settings_provider'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('provider_id', 'setting_key', name='UQ_provider_settings_key')
        )

    if "agent_tool_calls" not in existing:
        op.create_table('agent_tool_calls',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('conversation_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('tool_name', sa.String(length=80), nullable=False),
        sa.Column('authorization_result', sa.String(length=20), nullable=False),
        sa.Column('outcome', sa.String(length=20), nullable=False),
        sa.Column('duration_ms', sa.Integer(), nullable=False),
        sa.Column('error_code', sa.String(length=60), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("authorization_result IN ('allowed','denied','handoff')", name='CK_agent_tool_calls_authz'),
        sa.CheckConstraint("outcome IN ('success','error','timeout')", name='CK_agent_tool_calls_outcome'),
        sa.ForeignKeyConstraint(['conversation_id'], ['conversation_sessions.id'], name='FK_agent_tool_calls_conversation'),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], name='FK_agent_tool_calls_provider'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_agent_tool_calls_provider', 'agent_tool_calls', ['provider_id', 'created_at'], unique=False)

    if "conversation_messages" not in existing:
        op.create_table('conversation_messages',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('conversation_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('sequence_no', sa.Integer(), nullable=False),
        sa.Column('role', sa.String(length=20), nullable=False),
        sa.Column('content_ref', sa.String(length=300), nullable=True),
        sa.Column('content_sha256', sa.String(length=64), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("role IN ('user','assistant','system','tool')", name='CK_conversation_messages_role'),
        sa.ForeignKeyConstraint(['conversation_id'], ['conversation_sessions.id'], name='FK_conversation_messages_conversation'),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], name='FK_conversation_messages_provider'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('conversation_id', 'sequence_no', name='UQ_conversation_messages_sequence')
        )

    if "data_access_requests" not in existing:
        op.create_table('data_access_requests',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_account_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('request_type', sa.String(length=20), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'received'"), nullable=False),
        sa.Column('details', sa.Unicode(length=2000), nullable=True),
        sa.Column('due_by', sa.Date(), nullable=True),
        sa.Column('resolved_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('resolved_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('resolution_note', sa.Unicode(length=1000), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("(status IN ('completed','rejected') AND resolved_at IS NOT NULL) OR status IN ('received','in_progress')", name='CK_data_access_requests_resolved'),
        sa.CheckConstraint("request_type <> 'correction' OR details IS NOT NULL", name='CK_data_access_requests_correction_details'),
        sa.CheckConstraint("request_type IN ('access','export','correction')", name='CK_data_access_requests_type'),
        sa.CheckConstraint("status IN ('received','in_progress','completed','rejected')", name='CK_data_access_requests_status'),
        sa.ForeignKeyConstraint(['patient_account_id'], ['patient_accounts.id'], name='FK_data_access_requests_account'),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], name='FK_data_access_requests_patient'),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], name='FK_data_access_requests_provider'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_data_access_requests_patient', 'data_access_requests', ['patient_id', 'created_at'], unique=False)
        op.create_index('IX_data_access_requests_provider', 'data_access_requests', ['provider_id', 'status'], unique=False)

    if "external_identifiers" not in existing:
        op.create_table('external_identifiers',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('external_system_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('resource_type', sa.String(length=30), nullable=False),
        sa.Column('local_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('external_value', sa.String(length=200), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("resource_type IN ('patient','encounter','lab_order','radiology_order','diagnostic_report','specimen')", name='CK_external_identifiers_resource_type'),
        sa.ForeignKeyConstraint(['external_system_id'], ['external_systems.id'], name='FK_external_identifiers_system'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('external_system_id', 'resource_type', 'external_value', name='UQ_external_identifiers_value'),
        sa.UniqueConstraint('external_system_id', 'resource_type', 'local_id', name='UQ_external_identifiers_local')
        )

    if "inbound_voice_calls" not in existing:
        op.create_table('inbound_voice_calls',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('external_call_id', sa.String(length=100), nullable=False),
        sa.Column('conversation_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('caller_number_hash', sa.String(length=64), nullable=True),
        sa.Column('status', sa.String(length=20), nullable=False),
        sa.Column('started_at', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('ended_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('duration_seconds', sa.Integer(), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("status IN ('ringing','answered','completed','abandoned','transferred')", name='CK_inbound_voice_calls_status'),
        sa.ForeignKeyConstraint(['conversation_id'], ['conversation_sessions.id'], name='FK_inbound_voice_calls_conversation'),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], name='FK_inbound_voice_calls_provider'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('provider_id', 'external_call_id', name='UQ_inbound_voice_calls_external')
        )

    if "integration_credentials" not in existing:
        op.create_table('integration_credentials',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('external_system_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('credential_type', sa.String(length=20), nullable=False),
        sa.Column('secret_ref', sa.String(length=300), nullable=False),
        sa.Column('version', sa.Integer(), server_default=sa.text('1'), nullable=False),
        sa.Column('rotated_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("credential_type IN ('api_key','oauth_client','hmac_secret','certificate')", name='CK_integration_credentials_type'),
        sa.CheckConstraint("secret_ref LIKE 'vault://%' OR secret_ref LIKE 'env://%' OR secret_ref LIKE 'kms://%'", name='CK_integration_credentials_reference'),
        sa.ForeignKeyConstraint(['external_system_id'], ['external_systems.id'], name='FK_integration_credentials_system'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('external_system_id', 'credential_type', 'version', name='UQ_integration_credentials_version')
        )

    if "doctor_specialties" not in existing:
        op.create_table('doctor_specialties',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('doctor_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('specialty_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.ForeignKeyConstraint(['doctor_id', 'provider_id'], ['doctors.id', 'doctors.provider_id'], name='FK_doctor_specialties_doctor'),
        sa.ForeignKeyConstraint(['specialty_id', 'provider_id'], ['specialties.id', 'specialties.provider_id'], name='FK_doctor_specialties_specialty'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('doctor_id', 'specialty_id', name='UQ_doctor_specialties_pair')
        )


    # Audit log is append-only at the database level (tamper evidence, together with the hash chain).
    op.execute(
        """
        CREATE OR ALTER TRIGGER dbo.TR_staff_audit_logs_append_only
        ON dbo.staff_audit_logs
        AFTER UPDATE, DELETE
        AS
        BEGIN
            SET NOCOUNT ON;
            RAISERROR(N'Audit rows are append-only.', 16, 1);
            ROLLBACK TRANSACTION;
        END
        """
    )


def downgrade() -> None:

    op.execute("DROP TRIGGER IF EXISTS dbo.TR_staff_audit_logs_append_only")
    _drop_tables(NEW_TABLES_DROP_ORDER)
