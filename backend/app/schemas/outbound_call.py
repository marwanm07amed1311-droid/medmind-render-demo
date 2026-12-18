"""Request/response schemas for outbound calls, consent and call events.

Responses to staff never contain the phone number; only the claim response to
the trusted voice gateway does (it has to dial).
"""

from __future__ import annotations

from datetime import datetime, time
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CallPurpose = Literal["appointment_reminder", "appointment_confirmation", "follow_up", "test"]
CallEventType = Literal["ringing", "answered", "completed", "failed", "no_answer", "busy"]


def _require_aware(value: datetime | None) -> datetime | None:
    if value is not None and value.utcoffset() is None:
        raise ValueError("must include a UTC offset")
    return value


class OutboundCallCreate(BaseModel):
    patient_id: UUID
    appointment_id: UUID | None = None
    purpose: CallPurpose
    # Default: as soon as possible. A UTC offset is required.
    scheduled_for: datetime | None = None
    max_attempts: int | None = Field(default=None, ge=1, le=5)

    @field_validator("scheduled_for")
    @classmethod
    def _aware(cls, value):
        return _require_aware(value)


class OutboundCallAttemptOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    attempt_number: int
    status: str
    started_at: datetime
    ended_at: datetime | None = None
    duration_seconds: int | None = None
    error_code: str | None = None


class OutboundCallOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider_id: UUID
    patient_id: UUID
    appointment_id: UUID | None = None
    purpose: str
    status: str
    scheduled_for: datetime
    attempt_count: int
    max_attempts: int
    outcome: str | None = None
    last_error_code: str | None = None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None = None
    attempts: list[OutboundCallAttemptOut] = Field(default_factory=list)


class OutboundCallClaimRequest(BaseModel):
    limit: int = Field(default=1, ge=1, le=10)


class ClaimedCallOut(BaseModel):
    call_id: UUID
    attempt_number: int
    recipient_phone: str
    preferred_language: str
    purpose: str
    appointment_id: UUID | None = None


class OutboundCallClaimResponse(BaseModel):
    calls: list[ClaimedCallOut]


class OutboundCallEventIn(BaseModel):
    # The sender's own unique id for this event; a retry re-sends the same id.
    event_id: str = Field(min_length=8, max_length=100, pattern=r"^[A-Za-z0-9._:-]+$")
    call_id: UUID
    attempt_number: int = Field(ge=1, le=10)
    event_type: CallEventType
    occurred_at: datetime
    duration_seconds: int | None = Field(default=None, ge=0, le=86400)
    error_code: str | None = Field(default=None, min_length=1, max_length=60, pattern=r"^[A-Za-z0-9_.-]+$")
    external_call_id: str | None = Field(default=None, min_length=1, max_length=100)

    @field_validator("occurred_at")
    @classmethod
    def _aware(cls, value):
        return _require_aware(value)


class OutboundCallEventOut(BaseModel):
    accepted: bool = True
    duplicate: bool
    applied: bool
    call_status: str


class ConsentUpsert(BaseModel):
    status: Literal["granted", "revoked"]
    source: Literal["staff", "patient_voice", "patient_app", "import"] = "staff"


class ConsentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    patient_id: UUID
    consent_type: str
    status: str
    source: str
    granted_at: datetime | None = None
    revoked_at: datetime | None = None
    updated_at: datetime


class CommunicationPreferenceUpsert(BaseModel):
    allow_voice_calls: bool = True
    quiet_hours_start: time | None = None
    quiet_hours_end: time | None = None

    @model_validator(mode="after")
    def _pair(self):
        if (self.quiet_hours_start is None) != (self.quiet_hours_end is None):
            raise ValueError("quiet_hours_start and quiet_hours_end must be set together")
        return self


class CommunicationPreferenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    patient_id: UUID
    allow_voice_calls: bool
    quiet_hours_start: time | None = None
    quiet_hours_end: time | None = None
