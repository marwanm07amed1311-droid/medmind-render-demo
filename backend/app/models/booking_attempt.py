"""One row per booking create attempt, so a success rate can be computed."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import CheckConstraint, Index, String, text
from sqlalchemy.dialects.mssql import DATETIMEOFFSET, UNIQUEIDENTIFIER
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class BookingAttempt(Base):
    """No PHI and no foreign keys (same privacy rule as staff_audit_logs)."""

    __tablename__ = "booking_attempts"

    __table_args__ = (
        CheckConstraint("outcome IN ('success', 'failed')", name="ck_booking_attempts_outcome"),
        Index("ix_booking_attempts_provider_created", "provider_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, primary_key=True, server_default=text("NEWID()"))
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    channel: Mapped[str | None] = mapped_column(String(20))
    outcome: Mapped[str] = mapped_column(String(10))
    error_code: Mapped[str | None] = mapped_column(String(100))
    appointment_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = mapped_column(
        DATETIMEOFFSET,
        server_default=text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')"),
    )
