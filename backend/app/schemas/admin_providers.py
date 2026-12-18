from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

OrgType = Literal["clinic", "hospital", "diagnostic_lab", "pharmacy"]
_TENANT_PATTERN = r"^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$"
_EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
_SLUG_PATTERN = r"^[a-z0-9][a-z0-9-]{1,148}[a-z0-9]$"


def _check_timezone(value: str | None) -> str | None:
    if value is None:
        return value
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ValueError("unknown IANA time zone") from exc
    return value


class AdminProviderCreate(BaseModel):
    tenant_key: str = Field(pattern=_TENANT_PATTERN)
    name: str = Field(min_length=2, max_length=200)
    slug: str = Field(pattern=_SLUG_PATTERN)
    org_type: OrgType
    default_language: Literal["ar", "en"] = "ar"
    timezone: str = Field(default="Africa/Cairo", max_length=64)
    currency_code: str = Field(default="EGP", min_length=3, max_length=3)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=254, pattern=_EMAIL_PATTERN)
    address: str | None = Field(default=None, max_length=500)

    _tz = field_validator("timezone")(_check_timezone)


class AdminProviderUpdate(BaseModel):
    """tenant_key, slug and org_type never change (they identify the tenant)."""

    name: str | None = Field(default=None, min_length=2, max_length=200)
    default_language: Literal["ar", "en"] | None = None
    timezone: str | None = Field(default=None, max_length=64)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=254, pattern=_EMAIL_PATTERN)
    address: str | None = Field(default=None, max_length=500)

    _tz = field_validator("timezone")(_check_timezone)

    @model_validator(mode="after")
    def _require_change(self):
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided")
        return self


class AdminProviderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_key: str
    name: str
    slug: str
    org_type: str
    verification_status: str
    is_active: bool
    default_language: str
    timezone: str
    currency_code: str
    phone: str | None = None
    email: str | None = None
    address: str | None = None
    created_at: datetime
    updated_at: datetime


class ProviderStatusChange(BaseModel):
    reason: str | None = Field(default=None, max_length=500)


class AdminBranchCreate(BaseModel):
    code: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]{0,48}$")
    mrn_code: str | None = Field(default=None, pattern=r"^[A-Z0-9]{3}$")
    name_ar: str = Field(min_length=2, max_length=200)
    name_en: str = Field(min_length=2, max_length=200)
    address_ar: str | None = Field(default=None, max_length=500)
    address_en: str | None = Field(default=None, max_length=500)
    governorate: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=30)
    timezone: str | None = Field(default=None, max_length=64)

    _tz = field_validator("timezone")(_check_timezone)


class AdminBranchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider_id: UUID
    code: str
    mrn_code: str | None = None
    name_ar: str
    name_en: str
    address_ar: str | None = None
    address_en: str | None = None
    governorate: str | None = None
    phone: str | None = None
    timezone: str
    is_active: bool


class AdminProviderAdminCreate(BaseModel):
    email: str = Field(max_length=254, pattern=_EMAIL_PATTERN)
    # Used only when the account does not exist yet; never returned or logged.
    password: str = Field(min_length=12, max_length=72, repr=False)


class AdminProviderAdminOut(BaseModel):
    user_id: UUID
    membership_id: UUID
    provider_id: UUID
    email: str
    role: str
    account_created: bool


class ProviderRelationshipCreate(BaseModel):
    related_provider_id: UUID
    relationship_type: Literal["referral", "lab_partner", "affiliate"]


class ProviderRelationshipOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    provider_id: UUID
    related_provider_id: UUID
    relationship_type: str
    status: str
    created_at: datetime
