"""Persisted AI conversation records and human-handoff requests.

Only metadata is stored: the raw AI session id is never persisted (SHA-256
only) and there is no message text, so the tables hold no PHI.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Unicode,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mssql import DATETIMEOFFSET, UNIQUEIDENTIFIER
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_NOW = text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')")

CONVERSATION_CHANNELS = ("voice", "whatsapp", "web", "mobile")
ESCALATION_REASONS = ("patient_request", "agent_unable", "safety", "complaint", "other")


class ConversationSession(Base):
    __tablename__ = "conversation_sessions"

    __table_args__ = (
        UniqueConstraint("provider_id", "ai_session_hash", name="uq_conversation_sessions_provider_session"),
        CheckConstraint(
            "channel IN ('voice', 'whatsapp', 'web', 'mobile')",
            name="ck_conversation_sessions_channel",
        ),
        CheckConstraint(
            "status IN ('active', 'escalated', 'closed')",
            name="ck_conversation_sessions_status",
        ),
        Index("ix_conversation_sessions_provider_started", "provider_id", "started_at"),
    )

    id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, primary_key=True, server_default=text("NEWID()"))
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("providers.id"))
    ai_session_hash: Mapped[str] = mapped_column(String(64))
    service_name: Mapped[str] = mapped_column(String(50))
    channel: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'active'"))
    started_at: Mapped[datetime] = mapped_column(DATETIMEOFFSET, server_default=_NOW)
    escalated_at: Mapped[datetime | None] = mapped_column(DATETIMEOFFSET)
    closed_at: Mapped[datetime | None] = mapped_column(DATETIMEOFFSET)


class HumanEscalation(Base):
    __tablename__ = "human_escalations"

    __table_args__ = (
        CheckConstraint(
            "reason IN ('patient_request', 'agent_unable', 'safety', 'complaint', 'other')",
            name="ck_human_escalations_reason",
        ),
        CheckConstraint("priority IN ('normal', 'urgent')", name="ck_human_escalations_priority"),
        CheckConstraint("status IN ('open', 'resolved')", name="ck_human_escalations_status"),
        Index("ix_human_escalations_provider_status", "provider_id", "status", "created_at"),
        Index("ix_human_escalations_conversation", "conversation_id"),
    )

    id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, primary_key=True, server_default=text("NEWID()"))
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("providers.id"))
    conversation_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("conversation_sessions.id"))
    reason: Mapped[str] = mapped_column(String(30))
    priority: Mapped[str] = mapped_column(String(10), server_default=text("'normal'"))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'open'"))
    # Free text from the agent: callers must not put patient data in it.
    note: Mapped[str | None] = mapped_column(Unicode(500))
    requested_by_service: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DATETIMEOFFSET, server_default=_NOW)
    resolved_at: Mapped[datetime | None] = mapped_column(DATETIMEOFFSET)
