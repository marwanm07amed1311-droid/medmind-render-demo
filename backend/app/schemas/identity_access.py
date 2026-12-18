"""Request/response contracts for P0.1 identity, RBAC, invitations, consent, grants and break-glass."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

GrantScope = Literal["full_record", "history_only", "reports_only"]
GrantPurpose = Literal["treatment", "referral_results", "second_opinion", "continuity_of_care", "emergency", "patient_request"]
ConsentType = Literal["outbound_voice_call", "cross_provider_sharing", "report_notification", "data_processing"]
# The generic staff consent route covers the clinical-network consents only; outbound call consent
# keeps its own route (PUT /staff/patients/{id}/call-consent) and rules (audit D-08).
StaffConsentType = Literal["cross_provider_sharing", "report_notification", "data_processing"]
StaffRole = Literal["provider_admin", "doctor", "receptionist", "lab_staff"]


# No new dependency (email-validator is not in requirements): a strict, simple pattern.
EmailText = Field(..., min_length=5, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------- patient auth


class PatientRegisterRequest(BaseModel):
    national_id: str = Field(..., min_length=14, max_length=14)
    phone: str = Field(..., min_length=6, max_length=30)
    password: str = Field(..., min_length=10, max_length=256)


class PatientVerifyRequest(BaseModel):
    national_id: str = Field(..., min_length=14, max_length=14)
    code: str = Field(..., min_length=6, max_length=6)
    # The password chosen at registration: the code verifies only that registration (audit D-02).
    password: str = Field(..., min_length=1, max_length=256)


class PatientLoginRequest(BaseModel):
    national_id: str = Field(..., min_length=14, max_length=14)
    password: str = Field(..., min_length=1, max_length=256)


class PasswordResetRequest(BaseModel):
    national_id: str = Field(..., min_length=14, max_length=14)


class PasswordResetConfirm(BaseModel):
    national_id: str = Field(..., min_length=14, max_length=14)
    code: str = Field(..., min_length=6, max_length=6)
    new_password: str = Field(..., min_length=10, max_length=256)


class AcceptedResponse(BaseModel):
    status: Literal["accepted"] = "accepted"
    message: str


class PatientTokenResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    refresh_token: str
    refresh_expires_in: int
    identity_state: str


class PatientAccountStateOut(BaseModel):
    patient_account_id: UUID
    identity_state: str


class ContactCreate(BaseModel):
    email: str = EmailText


class ContactVerify(BaseModel):
    code: str = Field(..., min_length=6, max_length=6)


class ContactOut(_Out):
    id: UUID
    contact_type: str
    value_masked: str
    is_verified: bool
    is_preferred: bool


# ---------------------------------------------------------------- RBAC


class RoleOut(_Out):
    id: UUID
    code: str
    name: str
    scope: str
    permissions: list[str] = []


class PermissionOut(_Out):
    id: UUID
    code: str
    description: str


class ProviderUserOut(BaseModel):
    user_id: UUID
    membership_id: UUID
    role: str
    is_active: bool
    additional_roles: list[str]
    branch_ids: list[UUID]
    mfa_enrolled: bool


class RoleAssignmentCreate(BaseModel):
    role_code: Literal["diagnostic_reviewer"]


class RoleAssignmentOut(_Out):
    id: UUID
    user_id: UUID
    role_id: UUID
    provider_id: UUID | None
    created_at: datetime
    revoked_at: datetime | None


# ---------------------------------------------------------------- invitations and branches


class InvitationCreate(BaseModel):
    email: str = EmailText
    role: StaffRole
    doctor_id: UUID | None = None
    branch_ids: list[UUID] = Field(default_factory=list, max_length=50)


class InvitationOut(_Out):
    id: UUID
    provider_id: UUID
    kind: str
    role: str
    status: str
    expires_at: datetime
    # Returned once, only when INVITATION_DELIVERY_MODE=response.
    invitation_token: str | None = None


class InvitationAccept(BaseModel):
    token: str = Field(..., min_length=20, max_length=200)
    password: str = Field(..., min_length=12, max_length=256)


class InvitationAcceptOut(BaseModel):
    user_id: UUID
    membership_id: UUID
    provider_id: UUID
    role: str


class BranchAssignmentSet(BaseModel):
    branch_ids: list[UUID] = Field(..., max_length=100)


class BranchAssignmentOut(BaseModel):
    membership_id: UUID
    branch_ids: list[UUID]


# ---------------------------------------------------------------- consent


class ConsentSet(BaseModel):
    status: Literal["granted", "revoked"]
    purpose: str | None = Field(default=None, max_length=60)
    scope: Literal["provider", "network"] = "provider"
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    # Recorded by staff, so the source is always "staff" (a staff user cannot claim the patient
    # gave it in the app; audit D-08).
    source: Literal["staff"] = "staff"


class ConsentOut(_Out):
    id: UUID
    provider_id: UUID
    patient_id: UUID
    consent_type: str
    status: str
    source: str
    purpose: str | None
    scope: str
    valid_from: datetime | None
    valid_to: datetime | None
    granted_at: datetime | None
    revoked_at: datetime | None


class PatientConsentSet(BaseModel):
    provider_id: UUID
    consent_type: Literal["cross_provider_sharing", "report_notification", "data_processing"]
    status: Literal["granted", "revoked"]
    valid_to: datetime | None = None


# ---------------------------------------------------------------- access grants and break-glass


class AccessGrantCreate(BaseModel):
    grantee_provider_id: UUID
    scope: GrantScope
    purpose: GrantPurpose = "treatment"
    expires_at: datetime | None = None
    grantee_user_id: UUID | None = None


class PatientAccessGrantCreate(AccessGrantCreate):
    owner_provider_id: UUID


class AccessGrantRevoke(BaseModel):
    reason: str | None = Field(default=None, max_length=300)


class AccessGrantOut(_Out):
    id: UUID
    patient_id: UUID
    owner_provider_id: UUID
    grantee_provider_id: UUID
    grantee_user_id: UUID | None
    scope: str
    purpose: str
    granted_by: str
    granted_at: datetime
    expires_at: datetime | None
    revoked_at: datetime | None
    consent_id: UUID | None


class BreakGlassCreate(BaseModel):
    patient_id: UUID
    owner_provider_id: UUID | None = None
    reason_code: Literal["life_threatening", "unconscious_patient", "urgent_treatment", "other_emergency"]
    reason_text: str = Field(..., min_length=10, max_length=500)

    @field_validator("reason_text")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if len(value.strip()) < 10:
            raise ValueError("a reason of at least 10 characters is required")
        return value.strip()


class BreakGlassReview(BaseModel):
    outcome: Literal["justified", "unjustified"]
    note: str | None = Field(default=None, max_length=500)


class BreakGlassOut(_Out):
    id: UUID
    provider_id: UUID
    user_id: UUID
    patient_id: UUID
    owner_provider_id: UUID | None
    scope: str
    reason_code: str
    started_at: datetime
    expires_at: datetime
    ended_at: datetime | None
    review_status: str
    reviewed_at: datetime | None
