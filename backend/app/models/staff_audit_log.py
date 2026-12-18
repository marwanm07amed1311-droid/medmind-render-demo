"""SQLAlchemy mappings for the existing MedMind_Booking_DB tables."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Index,
    String,
    func,
    text,
)
from sqlalchemy.dialects.mssql import DATETIMEOFFSET, UNIQUEIDENTIFIER
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class StaffAuditLog(Base):
    """Privacy-safe audit log of staff actions (no PII, no foreign keys)."""

    __tablename__ = "staff_audit_logs"

    __table_args__ = (
        CheckConstraint((
            "outcome='error' "
            "OR outcome='denied' "
            "OR outcome='not_found' "
            "OR outcome='success'"
        ), name="ck_staff_audit_logs_outcome"),
        Index("ix_staff_audit_logs_patient_created", "patient_id", "created_at"),
        Index("ix_staff_audit_logs_provider_created", "provider_id", "created_at"),
        Index("ix_staff_audit_logs_user_created", "user_id", "created_at"),
        # WP-3 / P0.1: one audit log for every actor type, hash-chained per provider.
        CheckConstraint(
            "actor_type IN ('staff','patient','service','platform_admin','system')",
            name="ck_staff_audit_logs_actor_type",
        ),
        CheckConstraint(
            "actor_type <> 'staff' OR (user_id IS NOT NULL AND membership_id IS NOT NULL)",
            name="ck_staff_audit_logs_staff_actor",
        ),
        CheckConstraint(
            "actor_type <> 'patient' OR patient_account_id IS NOT NULL",
            name="ck_staff_audit_logs_patient_actor",
        ),
        Index("ix_staff_audit_logs_chain", "provider_id", "chain_seq"),
        Index("ix_staff_audit_logs_correlation", "correlation_id"),
    )

    id: Mapped[UUID] = mapped_column(
        UNIQUEIDENTIFIER,
        primary_key=True,
        server_default=func.newid(),
    )
    provider_id: Mapped[UUID] = mapped_column(
        UNIQUEIDENTIFIER,
    )
    # NULL only for non-staff actors (ck_staff_audit_logs_staff_actor).
    user_id: Mapped[UUID | None] = mapped_column(
        UNIQUEIDENTIFIER,
    )
    membership_id: Mapped[UUID | None] = mapped_column(
        UNIQUEIDENTIFIER,
    )
    patient_id: Mapped[UUID | None] = mapped_column(
        UNIQUEIDENTIFIER,
    )
    action: Mapped[str] = mapped_column(
        String(100),
    )
    resource_type: Mapped[str] = mapped_column(
        String(50),
    )
    resource_id: Mapped[str | None] = mapped_column(
        String(100),
    )
    outcome: Mapped[str] = mapped_column(
        String(30),
    )
    created_at: Mapped[datetime] = mapped_column(
        DATETIMEOFFSET,
        server_default=text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')"),
    )
    # ---- WP-3 extension (gap analysis 4.8 "audit_logs"); nullable for legacy rows.
    actor_type: Mapped[str] = mapped_column(String(20), server_default=text("'staff'"), default="staff")
    patient_account_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    service_name: Mapped[str | None] = mapped_column(String(50))
    purpose: Mapped[str | None] = mapped_column(String(40))
    branch_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    reason_code: Mapped[str | None] = mapped_column(String(60))
    access_basis: Mapped[str | None] = mapped_column(String(30))
    grant_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    # Tamper evidence: row_hash = SHA-256(prev_hash || canonical row); chain per provider.
    chain_seq: Mapped[int | None] = mapped_column(BigInteger)
    prev_hash: Mapped[str | None] = mapped_column(String(64))
    row_hash: Mapped[str | None] = mapped_column(String(64))
