"""Patient consent and contact preferences (gate for automated outbound calls)."""

from __future__ import annotations

from datetime import datetime, time
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mssql import DATETIMEOFFSET, UNIQUEIDENTIFIER
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_NOW = text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')")

CONSENT_TYPES = (
    "outbound_voice_call",
    # P0.1: generalized consent (gap analysis 4.2).
    "cross_provider_sharing",
    "report_notification",
    "data_processing",
)
CONSENT_SCOPES = ("provider", "network")
CONSENT_STATUSES = ("granted", "revoked")
CONSENT_SOURCES = ("staff", "patient_voice", "patient_app", "import")


class PatientConsent(Base):
    """One consent decision per provider + patient + consent type.

    The row is toggled between granted and revoked; every change is audited
    (staff_audit_logs), so history is in the audit trail and not duplicated.
    """

    __tablename__ = "patient_consents"

    __table_args__ = (
        UniqueConstraint(
            "provider_id", "patient_id", "consent_type",
            name="uq_patient_consents_provider_patient_type",
        ),
        CheckConstraint(
            "consent_type IN ('outbound_voice_call','cross_provider_sharing','report_notification','data_processing')",
            name="ck_patient_consents_type",
        ),
        CheckConstraint("scope IN ('provider','network')", name="ck_patient_consents_scope"),
        CheckConstraint(
            "valid_to IS NULL OR valid_from IS NULL OR valid_to > valid_from", name="ck_patient_consents_validity"
        ),
        CheckConstraint("status IN ('granted', 'revoked')", name="ck_patient_consents_status"),
        CheckConstraint(
            "source IN ('staff', 'patient_voice', 'patient_app', 'import')",
            name="ck_patient_consents_source",
        ),
        Index("ix_patient_consents_patient", "patient_id"),
    )

    id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, primary_key=True, server_default=text("NEWID()"))
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("providers.id"))
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("patients.id"))
    consent_type: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(30))
    granted_at: Mapped[datetime | None] = mapped_column(DATETIMEOFFSET)
    revoked_at: Mapped[datetime | None] = mapped_column(DATETIMEOFFSET)
    # P0.1 generalization: why the consent exists, how far it reaches and when it is valid.
    purpose: Mapped[str | None] = mapped_column(String(60))
    scope: Mapped[str] = mapped_column(String(20), server_default=text("'provider'"), default="provider")
    valid_from: Mapped[datetime | None] = mapped_column(DATETIMEOFFSET)
    valid_to: Mapped[datetime | None] = mapped_column(DATETIMEOFFSET)
    recorded_by_user_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = mapped_column(DATETIMEOFFSET, server_default=_NOW)
    updated_at: Mapped[datetime] = mapped_column(DATETIMEOFFSET, server_default=_NOW)


class PatientCommunicationPreference(Base):
    """Per provider + patient contact preferences. No row = no restriction."""

    __tablename__ = "patient_communication_preferences"

    __table_args__ = (
        UniqueConstraint(
            "provider_id", "patient_id",
            name="uq_patient_comm_prefs_provider_patient",
        ),
        CheckConstraint(
            "(quiet_hours_start IS NULL AND quiet_hours_end IS NULL) "
            "OR (quiet_hours_start IS NOT NULL AND quiet_hours_end IS NOT NULL)",
            name="ck_patient_comm_prefs_quiet_pair",
        ),
    )

    id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, primary_key=True, server_default=text("NEWID()"))
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("providers.id"))
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("patients.id"))
    allow_voice_calls: Mapped[bool] = mapped_column(Boolean, server_default=text("1"))
    # Local time at the provider (providers.timezone). The window may cross midnight.
    quiet_hours_start: Mapped[time | None] = mapped_column(Time)
    quiet_hours_end: Mapped[time | None] = mapped_column(Time)
    updated_by_user_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = mapped_column(DATETIMEOFFSET, server_default=_NOW)
    updated_at: Mapped[datetime] = mapped_column(DATETIMEOFFSET, server_default=_NOW)
