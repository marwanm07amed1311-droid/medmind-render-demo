"""P0.4 unified patient record (Addendum 2).

The index references source records through typed foreign keys; it never
copies clinical data. Ownership stays with the source provider.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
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
from app.models._common import created_at, ts, uuid_fk, uuid_pk


class ServiceEvent(Base):
    """A completed care activity of a patient at a provider (a lab test, an imaging exam, a consultation)."""

    __tablename__ = "service_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["patient_id", "provider_id"],
            ["patient_provider_profiles.patient_id", "patient_provider_profiles.provider_id"],
            name="FK_service_events_profile",
        ),
        ForeignKeyConstraint(
            ["encounter_id", "provider_id", "patient_id"],
            ["ehr_encounters.id", "ehr_encounters.provider_id", "ehr_encounters.patient_id"],
            name="FK_service_events_encounter",
        ),
        ForeignKeyConstraint(["service_catalog_id"], ["service_catalog.id"], name="FK_service_events_service"),
        ForeignKeyConstraint(["referral_id"], ["referrals.id"], name="FK_service_events_referral"),
        CheckConstraint(
            "event_type IN ('lab_test','radiology_exam','consultation','procedure')", name="CK_service_events_type"
        ),
        CheckConstraint("status IN ('completed','cancelled')", name="CK_service_events_status"),
        UniqueConstraint("id", "provider_id", "patient_id", name="UQ_service_events_id_provider_patient"),
        Index("IX_service_events_patient", "patient_id", "occurred_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    event_type: Mapped[str] = mapped_column(String(20))
    encounter_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    service_catalog_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    referral_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    # Neutral, non-clinical title shown in the timeline ("Laboratory test").
    title: Mapped[str] = mapped_column(Unicode(200))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'completed'"), default="completed")
    occurred_at: Mapped[datetime] = ts(nullable=False)
    created_at: Mapped[datetime] = created_at()


class RecordReleaseEvent(Base):
    """Durable fact that an artifact became patient-visible (initial release or amendment)."""

    __tablename__ = "record_release_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["diagnostic_report_id", "provider_id", "patient_id"],
            ["diagnostic_reports.id", "diagnostic_reports.provider_id", "diagnostic_reports.patient_id"],
            name="FK_record_release_events_report",
        ),
        ForeignKeyConstraint(["clinical_note_id"], ["clinical_notes.id"], name="FK_record_release_events_note"),
        ForeignKeyConstraint(
            ["service_event_id", "provider_id", "patient_id"],
            ["service_events.id", "service_events.provider_id", "service_events.patient_id"],
            name="FK_record_release_events_service_event",
        ),
        CheckConstraint("release_kind IN ('initial','amendment')", name="CK_record_release_events_kind"),
        CheckConstraint(
            "resource_type IN ('diagnostic_report','clinical_note')", name="CK_record_release_events_resource_type"
        ),
        CheckConstraint(
            "(resource_type = 'diagnostic_report' AND diagnostic_report_id IS NOT NULL AND clinical_note_id IS NULL) OR "
            "(resource_type = 'clinical_note' AND clinical_note_id IS NOT NULL AND diagnostic_report_id IS NULL)",
            name="CK_record_release_events_typed",
        ),
        # Filtered: SQL Server treats NULLs as equal in a UNIQUE constraint.
        Index(
            "UX_record_release_events_report_revision",
            "diagnostic_report_id",
            "revision_no",
            unique=True,
            mssql_where=text("diagnostic_report_id IS NOT NULL"),
            sqlite_where=text("diagnostic_report_id IS NOT NULL"),
        ),
        Index(
            "UX_record_release_events_note_revision",
            "clinical_note_id",
            "revision_no",
            unique=True,
            mssql_where=text("clinical_note_id IS NOT NULL"),
            sqlite_where=text("clinical_note_id IS NOT NULL"),
        ),
        Index("IX_record_release_events_patient", "patient_id", "released_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    resource_type: Mapped[str] = mapped_column(String(30))
    diagnostic_report_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    clinical_note_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    revision_no: Mapped[int] = mapped_column(Integer)
    release_kind: Mapped[str] = mapped_column(String(20))
    service_event_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    released_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    released_at: Mapped[datetime] = ts(nullable=False)
    created_at: Mapped[datetime] = created_at()


class PatientRecordIndex(Base):
    """The patient's unified timeline: one row per released artifact version, by typed reference."""

    __tablename__ = "patient_record_index"
    __table_args__ = (
        ForeignKeyConstraint(["release_id"], ["record_release_events.id"], name="FK_patient_record_index_release"),
        ForeignKeyConstraint(
            ["diagnostic_report_id", "source_provider_id", "patient_id"],
            ["diagnostic_reports.id", "diagnostic_reports.provider_id", "diagnostic_reports.patient_id"],
            name="FK_patient_record_index_report",
        ),
        ForeignKeyConstraint(["clinical_note_id"], ["clinical_notes.id"], name="FK_patient_record_index_note"),
        ForeignKeyConstraint(
            ["service_event_id", "source_provider_id", "patient_id"],
            ["service_events.id", "service_events.provider_id", "service_events.patient_id"],
            name="FK_patient_record_index_service_event",
        ),
        ForeignKeyConstraint(["source_provider_id"], ["providers.id"], name="FK_patient_record_index_provider"),
        CheckConstraint(
            "resource_type IN ('diagnostic_report','clinical_note')", name="CK_patient_record_index_resource_type"
        ),
        CheckConstraint(
            "(resource_type = 'diagnostic_report' AND diagnostic_report_id IS NOT NULL "
            "AND clinical_note_id IS NULL AND resource_id = diagnostic_report_id) OR "
            "(resource_type = 'clinical_note' AND clinical_note_id IS NOT NULL "
            "AND diagnostic_report_id IS NULL AND resource_id = clinical_note_id)",
            name="CK_patient_record_index_typed",
        ),
        UniqueConstraint(
            "patient_id", "source_provider_id", "resource_type", "resource_id", "release_id",
            name="UQ_patient_record_index_entry",
        ),
        Index("IX_patient_record_index_timeline", "patient_id", "is_current", "released_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    patient_id: Mapped[UUID] = uuid_fk("patients.id", name="FK_patient_record_index_patient")
    source_provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    resource_type: Mapped[str] = mapped_column(String(30))
    resource_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    diagnostic_report_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    clinical_note_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    release_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    service_event_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    category: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(Unicode(200))
    released_at: Mapped[datetime] = ts(nullable=False)
    # Only the newest released version of an artifact is current; older ones stay for history.
    is_current: Mapped[bool] = mapped_column(Boolean, server_default=text("1"), default=True)
    created_at: Mapped[datetime] = created_at()
