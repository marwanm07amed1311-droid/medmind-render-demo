from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field


class PatientDirectoryItem(BaseModel):
    patient_id: UUID
    patient_code: str
    display_name: str
    masked_national_id: str
    phone: str


class PatientIdentityVerifyRequest(BaseModel):
    national_id: str = Field(min_length=14, max_length=14, repr=False)
    # Second factor: the phone number on file for this patient.
    phone: str = Field(min_length=8, max_length=30, repr=False)


class PatientIdentityVerifyResponse(BaseModel):
    verified: bool
    # Present only when verified is true.
    patient_id: UUID | None = None
