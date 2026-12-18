from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ConversationRegisterRequest(BaseModel):
    # The server-issued id from POST /ai/sessions or /ai/voice/session.
    session_id: str = Field(min_length=8, max_length=200, repr=False)


class EscalationRequest(BaseModel):
    reason: Literal["patient_request", "agent_unable", "safety", "complaint", "other"]
    priority: Literal["normal", "urgent"] = "normal"
    # Free text for the human agent. Do not put patient data in it.
    note: str | None = Field(default=None, max_length=500)


class EscalationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    reason: str
    priority: str
    status: str
    note: str | None = None
    created_at: datetime
    resolved_at: datetime | None = None


class ConversationOut(BaseModel):
    id: UUID
    provider_id: UUID
    channel: str
    status: str
    started_at: datetime
    escalated_at: datetime | None = None
    closed_at: datetime | None = None
    escalations: list[EscalationOut] = Field(default_factory=list)
