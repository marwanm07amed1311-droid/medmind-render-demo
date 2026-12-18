from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    Field,
)

class StaffCurrentResponse(BaseModel):

    user_id: UUID
    membership_id: UUID
    provider_id: UUID
    role: str
    doctor_id: UUID | None = None
    
class StaffLoginRequest(BaseModel):

    email: str = Field(
        ...,
        min_length=1,
        max_length=254,
    )

    password: str = Field(
        ...,
        min_length=1,
        max_length=256,
    )


class StaffLoginResponse(BaseModel):

    access_token: str

    token_type: Literal[
        "bearer"
    ] = "bearer"

    expires_in: int

    user_id: UUID

    membership_id: UUID

    provider_id: UUID

    role: str

    # P0.1 additions (optional, backward compatible): session refresh and MFA state.
    refresh_token: str | None = None
    refresh_expires_in: int | None = None
    session_id: UUID | None = None
    mfa_verified: bool = False
    mfa_enrollment_required: bool = False


class RefreshRequest(BaseModel):
    refresh_token: str = Field(..., min_length=20, max_length=200)


class MfaVerifyRequest(BaseModel):
    mfa_token: str = Field(..., min_length=20, max_length=4000)
    code: str = Field(..., min_length=6, max_length=6)


class MfaCodeRequest(BaseModel):
    code: str = Field(..., min_length=6, max_length=6)


class MfaEnrollResponse(BaseModel):
    secret: str
    otpauth_uri: str


class TokenRefreshResponse(BaseModel):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int
    refresh_token: str
    refresh_expires_in: int