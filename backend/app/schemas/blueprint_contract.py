"""Schemas for the blueprint-contract endpoints (encounters, lab orders, time off, consents)."""

from __future__ import annotations

from datetime import date, datetime, time
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.identity_access import ConsentSet, StaffConsentType


class EncounterCreate(BaseModel):
    patient_id: UUID
    appointment_id: UUID
    encounter_type: Literal["outpatient", "inpatient", "emergency", "telehealth"] = "outpatient"


class EncounterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    provider_id: UUID
    doctor_id: UUID | None
    branch_id: UUID | None
    appointment_id: UUID | None
    encounter_type: str
    status: str
    started_at: datetime
    ended_at: datetime | None = None


class LabOrderCreate(BaseModel):
    patient_id: UUID
    encounter_id: UUID
    performing_provider_id: UUID
    service_code: str = Field(..., min_length=2, max_length=50)
    priority: Literal["routine", "urgent", "stat"] = "routine"
    clinical_question: str | None = Field(default=None, max_length=500)


class LabOrderCreated(BaseModel):
    lab_order_id: UUID
    referral_id: UUID
    service_request_id: UUID
    authorization_reference: str
    performing_provider_id: UUID
    status: str


class TimeOffCreate(BaseModel):
    doctor_id: UUID
    branch_id: UUID
    exception_date: date
    exception_type: Literal["unavailable", "custom_hours"] = "unavailable"
    start_time: time | None = None
    end_time: time | None = None
    reason: str | None = Field(default=None, max_length=300)

    @model_validator(mode="after")
    def _times(self) -> "TimeOffCreate":
        if self.exception_type == "unavailable" and (self.start_time or self.end_time):
            raise ValueError("an unavailable day has no start_time or end_time")
        if self.exception_type == "custom_hours":
            if self.start_time is None or self.end_time is None or self.end_time <= self.start_time:
                raise ValueError("custom_hours needs start_time and an end_time after it")
        return self


class TimeOffOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    doctor_id: UUID
    branch_id: UUID
    exception_date: date
    exception_type: str
    start_time: time | None
    end_time: time | None
    reason: str | None
    blocked_slots: int = 0


class ConsentCreate(ConsentSet):
    consent_type: StaffConsentType
