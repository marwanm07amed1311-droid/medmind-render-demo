"""SQLAlchemy mappings for the existing MedMind_Booking_DB tables."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UnicodeText,
    func,
    text,
)
from sqlalchemy.dialects.mssql import DATETIMEOFFSET, UNIQUEIDENTIFIER
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class LabReport(Base):
    """A persisted lab report extracted from an attachment."""

    __tablename__ = "lab_reports"

    __table_args__ = (
        # P0.3: an attachment is optional (manually entered results); still one report per attachment.
        Index(
            "UX_lab_reports_diagnostic_attachment",
            "diagnostic_attachment_id",
            unique=True,
            mssql_where=text("diagnostic_attachment_id IS NOT NULL"),
            sqlite_where=text("diagnostic_attachment_id IS NOT NULL"),
        ),
        ForeignKeyConstraint(
            ["lab_order_id", "provider_id", "patient_id"],
            ["lab_orders.id", "lab_orders.performing_provider_id", "lab_orders.patient_id"],
            name="FK_lab_reports_lab_order",
        ),
        CheckConstraint("source IN ('ai_extraction','manual_entry')", name="CK_lab_reports_source"),
        CheckConstraint(
            "source <> 'ai_extraction' OR diagnostic_attachment_id IS NOT NULL",
            name="CK_lab_reports_ai_attachment",
        ),
        ForeignKeyConstraint(
            ["encounter_id", "provider_id", "patient_id"],
            ["ehr_encounters.id", "ehr_encounters.provider_id", "ehr_encounters.patient_id"],
            name="FK_lab_reports_encounter_provider_patient",
        ),
        Index("IX_lab_reports_patient_created", "patient_id", "created_at"),
        Index("IX_lab_reports_provider_created", "provider_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(
        UNIQUEIDENTIFIER,
        primary_key=True,
        server_default=func.newid(),
    )
    patient_id: Mapped[UUID | None] = mapped_column(
        UNIQUEIDENTIFIER,
        ForeignKey("patients.id", name="FK_lab_reports_patient"),
    )
    provider_id: Mapped[UUID] = mapped_column(
        UNIQUEIDENTIFIER,
        ForeignKey("providers.id", name="FK_lab_reports_provider"),
    )
    encounter_id: Mapped[UUID | None] = mapped_column(
        UNIQUEIDENTIFIER,
        ForeignKey("ehr_encounters.id", name="FK_lab_reports_encounter"),
    )
    diagnostic_attachment_id: Mapped[UUID | None] = mapped_column(
        UNIQUEIDENTIFIER,
        ForeignKey("diagnostic_attachments.id", name="FK_lab_reports_diagnostic_attachment"),
    )
    document_type: Mapped[str | None] = mapped_column(
        String(50),
    )
    unreadable_fields_json: Mapped[str | None] = mapped_column(
        UnicodeText(),
    )
    status: Mapped[str] = mapped_column(
        String(20),
        server_default=text("'pending'"),
    )
    # P0.3: ai_extraction rows are AI output (provenance only); manual_entry rows are
    # human-entered results that a diagnostic report revision may publish.
    source: Mapped[str] = mapped_column(String(20), server_default=text("'ai_extraction'"), default="ai_extraction")
    lab_order_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    entered_by_user_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = mapped_column(
        DATETIMEOFFSET,
        server_default=func.sysutcdatetime(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DATETIMEOFFSET,
        server_default=func.sysutcdatetime(),
    )
