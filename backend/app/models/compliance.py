"""P1 integrations, compliance and operations tables (gap analysis 4.1, 4.7, 4.8).

Integration secrets are never stored: integration_credentials holds a
secret-manager reference (CK_integration_credentials_reference). Retention
policies carry an explicit legal-review state; nothing here is a legal
approval.
"""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Unicode,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mssql import UNIQUEIDENTIFIER
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models._common import created_at, ts, updated_at, uuid_fk, uuid_pk


class ProviderSetting(Base):
    """Per-tenant key/value preferences (gap analysis 4.1 provider_settings)."""

    __tablename__ = "provider_settings"
    __table_args__ = (UniqueConstraint("provider_id", "setting_key", name="UQ_provider_settings_key"),)

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = uuid_fk("providers.id", name="FK_provider_settings_provider")
    setting_key: Mapped[str] = mapped_column(String(80))
    setting_value: Mapped[str] = mapped_column(Unicode(1000))
    updated_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class DoctorSpecialty(Base):
    """Many-to-many doctor specialties (doctors.specialty_id stays the primary one)."""

    __tablename__ = "doctor_specialties"
    __table_args__ = (
        ForeignKeyConstraint(["doctor_id", "provider_id"], ["doctors.id", "doctors.provider_id"], name="FK_doctor_specialties_doctor"),
        ForeignKeyConstraint(
            ["specialty_id", "provider_id"], ["specialties.id", "specialties.provider_id"], name="FK_doctor_specialties_specialty"
        ),
        UniqueConstraint("doctor_id", "specialty_id", name="UQ_doctor_specialties_pair"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    doctor_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    specialty_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = created_at()


class ExternalSystem(Base):
    __tablename__ = "external_systems"
    __table_args__ = (
        CheckConstraint(
            "system_type IN ('lis','ris','pacs','his','fhir_server','messaging','other')",
            name="CK_external_systems_type",
        ),
        UniqueConstraint("provider_id", "code", name="UQ_external_systems_provider_code"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = uuid_fk("providers.id", name="FK_external_systems_provider")
    code: Mapped[str] = mapped_column(String(50))
    system_type: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(Unicode(150))
    base_url: Mapped[str | None] = mapped_column(String(300))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("1"), default=True)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class ExternalIdentifier(Base):
    """A local resource's id in an external system (typed by resource_type)."""

    __tablename__ = "external_identifiers"
    __table_args__ = (
        CheckConstraint(
            "resource_type IN ('patient','encounter','lab_order','radiology_order','diagnostic_report','specimen')",
            name="CK_external_identifiers_resource_type",
        ),
        UniqueConstraint("external_system_id", "resource_type", "external_value", name="UQ_external_identifiers_value"),
        UniqueConstraint("external_system_id", "resource_type", "local_id", name="UQ_external_identifiers_local"),
    )

    id: Mapped[UUID] = uuid_pk()
    external_system_id: Mapped[UUID] = uuid_fk("external_systems.id", name="FK_external_identifiers_system")
    resource_type: Mapped[str] = mapped_column(String(30))
    local_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    external_value: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = created_at()


class IntegrationCredential(Base):
    """Where an integration's secret is kept (vault://, env:// or kms://), never the secret itself."""

    __tablename__ = "integration_credentials"
    __table_args__ = (
        CheckConstraint(
            "secret_ref LIKE 'vault://%' OR secret_ref LIKE 'env://%' OR secret_ref LIKE 'kms://%'",
            name="CK_integration_credentials_reference",
        ),
        CheckConstraint("credential_type IN ('api_key','oauth_client','hmac_secret','certificate')", name="CK_integration_credentials_type"),
        UniqueConstraint("external_system_id", "credential_type", "version", name="UQ_integration_credentials_version"),
    )

    id: Mapped[UUID] = uuid_pk()
    external_system_id: Mapped[UUID] = uuid_fk("external_systems.id", name="FK_integration_credentials_system")
    credential_type: Mapped[str] = mapped_column(String(20))
    secret_ref: Mapped[str] = mapped_column(String(300))
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), default=1)
    rotated_at: Mapped[datetime | None] = ts()
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("1"), default=True)
    created_at: Mapped[datetime] = created_at()


class FhirResourceMapping(Base):
    """Local type and id -> FHIR logical id and version (meta.versionId)."""

    __tablename__ = "fhir_resource_mappings"
    __table_args__ = (
        UniqueConstraint("local_type", "local_id", name="UQ_fhir_resource_mappings_local"),
        UniqueConstraint("fhir_type", "fhir_id", name="UQ_fhir_resource_mappings_fhir"),
        CheckConstraint("version_id >= 1", name="CK_fhir_resource_mappings_version"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = uuid_fk("providers.id", name="FK_fhir_resource_mappings_provider")
    local_type: Mapped[str] = mapped_column(String(40))
    local_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    fhir_type: Mapped[str] = mapped_column(String(40))
    fhir_id: Mapped[str] = mapped_column(String(64))
    version_id: Mapped[int] = mapped_column(Integer, server_default=text("1"), default=1)
    last_updated: Mapped[datetime] = updated_at()


class DataRetentionPolicy(Base):
    __tablename__ = "data_retention_policies"
    __table_args__ = (
        CheckConstraint("retention_days > 0", name="CK_data_retention_policies_days"),
        CheckConstraint("action IN ('archive','delete','anonymize','review')", name="CK_data_retention_policies_action"),
        CheckConstraint(
            "legal_review_status IN ('pending_legal_review','approved','rejected')",
            name="CK_data_retention_policies_legal",
        ),
        CheckConstraint(
            "legal_review_status = 'approved' OR is_enforced = 0", name="CK_data_retention_policies_enforced"
        ),
        UniqueConstraint("data_class", "jurisdiction", "version", name="UQ_data_retention_policies_version"),
    )

    id: Mapped[UUID] = uuid_pk()
    data_class: Mapped[str] = mapped_column(String(60))
    jurisdiction: Mapped[str] = mapped_column(String(10), server_default=text("'EG'"), default="EG")
    retention_days: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(20))
    legal_basis_note: Mapped[str | None] = mapped_column(Unicode(1000))
    legal_review_status: Mapped[str] = mapped_column(
        String(30), server_default=text("'pending_legal_review'"), default="pending_legal_review"
    )
    is_enforced: Mapped[bool] = mapped_column(Boolean, server_default=text("0"), default=False)
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"), default=1)
    created_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class DataAccessRequest(Base):
    """Patient data-subject requests: access, export and correction."""

    __tablename__ = "data_access_requests"
    __table_args__ = (
        CheckConstraint("request_type IN ('access','export','correction')", name="CK_data_access_requests_type"),
        CheckConstraint(
            "status IN ('received','in_progress','completed','rejected')", name="CK_data_access_requests_status"
        ),
        CheckConstraint(
            "request_type <> 'correction' OR details IS NOT NULL", name="CK_data_access_requests_correction_details"
        ),
        CheckConstraint(
            "(status IN ('completed','rejected') AND resolved_at IS NOT NULL) OR status IN ('received','in_progress')",
            name="CK_data_access_requests_resolved",
        ),
        Index("IX_data_access_requests_patient", "patient_id", "created_at"),
        Index("IX_data_access_requests_provider", "provider_id", "status"),
    )

    id: Mapped[UUID] = uuid_pk()
    patient_id: Mapped[UUID] = uuid_fk("patients.id", name="FK_data_access_requests_patient")
    patient_account_id: Mapped[UUID] = uuid_fk("patient_accounts.id", name="FK_data_access_requests_account")
    # The provider that must act on it (corrections); NULL = network-level request.
    provider_id: Mapped[UUID | None] = uuid_fk("providers.id", name="FK_data_access_requests_provider", nullable=True)
    request_type: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'received'"), default="received")
    details: Mapped[str | None] = mapped_column(Unicode(2000))
    due_by: Mapped[date | None] = mapped_column(Date)
    resolved_by_user_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    resolved_at: Mapped[datetime | None] = ts()
    resolution_note: Mapped[str | None] = mapped_column(Unicode(1000))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class SecurityEventRecord(Base):
    """Persisted security events (the logger in app/security/security_events.py is the source)."""

    __tablename__ = "security_events"
    __table_args__ = (Index("IX_security_events_time", "occurred_at"), Index("IX_security_events_tenant", "actor_tenant_id", "occurred_at"))

    id: Mapped[UUID] = uuid_pk()
    event_code: Mapped[str] = mapped_column(String(60))
    event_type: Mapped[str] = mapped_column(String(60))
    severity: Mapped[str] = mapped_column(String(10))
    http_status: Mapped[int | None] = mapped_column(Integer)
    route: Mapped[str | None] = mapped_column(String(200))
    method: Mapped[str | None] = mapped_column(String(10))
    request_id: Mapped[str | None] = mapped_column(String(64))
    actor_user_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    actor_tenant_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    occurred_at: Mapped[datetime] = created_at()


class ConversationMessage(Base):
    """Per-message metadata of an AI conversation; content is a reference, never stored in logs."""

    __tablename__ = "conversation_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user','assistant','system','tool')", name="CK_conversation_messages_role"),
        UniqueConstraint("conversation_id", "sequence_no", name="UQ_conversation_messages_sequence"),
    )

    id: Mapped[UUID] = uuid_pk()
    conversation_id: Mapped[UUID] = uuid_fk("conversation_sessions.id", name="FK_conversation_messages_conversation")
    provider_id: Mapped[UUID] = uuid_fk("providers.id", name="FK_conversation_messages_provider")
    sequence_no: Mapped[int] = mapped_column(Integer)
    role: Mapped[str] = mapped_column(String(20))
    content_ref: Mapped[str | None] = mapped_column(String(300))
    content_sha256: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = created_at()


class AgentToolCall(Base):
    """Agent tool execution metrics: tool, authorization result, duration; no PHI."""

    __tablename__ = "agent_tool_calls"
    __table_args__ = (
        CheckConstraint("authorization_result IN ('allowed','denied','handoff')", name="CK_agent_tool_calls_authz"),
        CheckConstraint("outcome IN ('success','error','timeout')", name="CK_agent_tool_calls_outcome"),
        Index("IX_agent_tool_calls_provider", "provider_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = uuid_fk("providers.id", name="FK_agent_tool_calls_provider")
    conversation_id: Mapped[UUID | None] = uuid_fk(
        "conversation_sessions.id", name="FK_agent_tool_calls_conversation", nullable=True
    )
    tool_name: Mapped[str] = mapped_column(String(80))
    authorization_result: Mapped[str] = mapped_column(String(20))
    outcome: Mapped[str] = mapped_column(String(20))
    duration_ms: Mapped[int] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = created_at()


class AgentExecutionLog(Base):
    """One row per AI agent execution: agent, request id, outcome and numeric metrics only (blueprint G, no PHI)."""

    __tablename__ = "agent_execution_logs"
    __table_args__ = (
        CheckConstraint("outcome IN ('success','error','timeout','handoff')", name="CK_agent_execution_logs_outcome"),
        UniqueConstraint("agent", "request_id", name="UQ_agent_execution_logs_request"),
        Index("IX_agent_execution_logs_provider", "provider_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID | None] = uuid_fk("providers.id", name="FK_agent_execution_logs_provider", nullable=True)
    agent: Mapped[str] = mapped_column(String(60))
    request_id: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(20))
    duration_ms: Mapped[int] = mapped_column(Integer)
    # JSON object of numeric counters only (tokens, tool calls, retries); validated by agent_execution_log.record().
    metrics: Mapped[str | None] = mapped_column(String(1000))
    error_code: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = created_at()


class InboundVoiceCall(Base):
    __tablename__ = "inbound_voice_calls"
    __table_args__ = (
        CheckConstraint(
            "status IN ('ringing','answered','completed','abandoned','transferred')", name="CK_inbound_voice_calls_status"
        ),
        UniqueConstraint("provider_id", "external_call_id", name="UQ_inbound_voice_calls_external"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = uuid_fk("providers.id", name="FK_inbound_voice_calls_provider")
    external_call_id: Mapped[str] = mapped_column(String(100))
    conversation_id: Mapped[UUID | None] = uuid_fk(
        "conversation_sessions.id", name="FK_inbound_voice_calls_conversation", nullable=True
    )
    caller_number_hash: Mapped[str | None] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20))
    started_at: Mapped[datetime] = ts(nullable=False)
    ended_at: Mapped[datetime | None] = ts()
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = created_at()
