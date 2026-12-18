"""Outbound call jobs, their dial attempts and the de-duplicated status events."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mssql import DATETIMEOFFSET, UNIQUEIDENTIFIER
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_NOW = text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')")

CALL_PURPOSES = ("appointment_reminder", "appointment_confirmation", "follow_up", "test")
CALL_STATUSES = (
    "queued", "dialing", "ringing", "in_progress",
    "completed", "failed", "no_answer", "busy", "cancelled",
)
TERMINAL_CALL_STATUSES = frozenset({"completed", "failed", "no_answer", "busy", "cancelled"})


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{v}'" for v in values) + ")"


class OutboundCall(Base):
    """A consented outbound call job (queued here, dialled by the voice gateway)."""

    __tablename__ = "outbound_calls"

    __table_args__ = (
        CheckConstraint(_in("purpose", CALL_PURPOSES), name="ck_outbound_calls_purpose"),
        CheckConstraint(_in("status", CALL_STATUSES), name="ck_outbound_calls_status"),
        CheckConstraint("attempt_count >= 0", name="ck_outbound_calls_attempt_count"),
        CheckConstraint("max_attempts BETWEEN 1 AND 5", name="ck_outbound_calls_max_attempts"),
        Index("ix_outbound_calls_provider_status", "provider_id", "status", "scheduled_for"),
        Index("ix_outbound_calls_patient", "patient_id"),
        Index(
            "uq_outbound_calls_provider_idempotency",
            "provider_id",
            "idempotency_key",
            unique=True,
            mssql_where=text("idempotency_key IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, primary_key=True, server_default=text("NEWID()"))
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("providers.id"))
    patient_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("patients.id"))
    appointment_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("appointments.id"))
    consent_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("patient_consents.id"))
    purpose: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'queued'"))
    recipient_phone: Mapped[str] = mapped_column(String(30))
    preferred_language: Mapped[str] = mapped_column(String(10), server_default=text("'ar'"))
    scheduled_for: Mapped[datetime] = mapped_column(DATETIMEOFFSET)
    attempt_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    max_attempts: Mapped[int] = mapped_column(Integer, server_default=text("3"))
    idempotency_key: Mapped[str | None] = mapped_column(String(128))
    requested_by_user_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    claimed_by_service: Mapped[str | None] = mapped_column(String(50))
    external_call_id: Mapped[str | None] = mapped_column(String(100))
    outcome: Mapped[str | None] = mapped_column(String(30))
    last_error_code: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = mapped_column(DATETIMEOFFSET, server_default=_NOW)
    updated_at: Mapped[datetime] = mapped_column(DATETIMEOFFSET, server_default=_NOW)
    completed_at: Mapped[datetime | None] = mapped_column(DATETIMEOFFSET)


class OutboundCallAttempt(Base):
    """One dial attempt of a call (created when the gateway claims the job)."""

    __tablename__ = "outbound_call_attempts"

    __table_args__ = (
        UniqueConstraint("call_id", "attempt_number", name="uq_outbound_call_attempts_call_number"),
        CheckConstraint("attempt_number >= 1", name="ck_outbound_call_attempts_number"),
        CheckConstraint(
            _in("status", ("dialing", "ringing", "answered", "completed", "failed", "no_answer", "busy")),
            name="ck_outbound_call_attempts_status",
        ),
        Index("ix_outbound_call_attempts_provider", "provider_id", "call_id"),
    )

    id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, primary_key=True, server_default=text("NEWID()"))
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("providers.id"))
    call_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("outbound_calls.id"))
    attempt_number: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), server_default=text("'dialing'"))
    started_at: Mapped[datetime] = mapped_column(DATETIMEOFFSET, server_default=_NOW)
    ended_at: Mapped[datetime | None] = mapped_column(DATETIMEOFFSET)
    duration_seconds: Mapped[int | None] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(60))


class OutboundCallEvent(Base):
    """A received status callback; (provider_id, event_id) makes retries harmless."""

    __tablename__ = "outbound_call_events"

    __table_args__ = (
        UniqueConstraint("provider_id", "event_id", name="uq_outbound_call_events_provider_event"),
        CheckConstraint(
            _in("event_type", ("ringing", "answered", "completed", "failed", "no_answer", "busy")),
            name="ck_outbound_call_events_type",
        ),
        Index("ix_outbound_call_events_call", "call_id"),
    )

    id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, primary_key=True, server_default=text("NEWID()"))
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("providers.id"))
    call_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("outbound_calls.id"))
    event_id: Mapped[str] = mapped_column(String(100))
    event_type: Mapped[str] = mapped_column(String(20))
    attempt_number: Mapped[int | None] = mapped_column(Integer)
    source_service: Mapped[str] = mapped_column(String(50))
    occurred_at: Mapped[datetime] = mapped_column(DATETIMEOFFSET)
    received_at: Mapped[datetime] = mapped_column(DATETIMEOFFSET, server_default=_NOW)
    applied: Mapped[bool] = mapped_column(server_default=text("1"))
