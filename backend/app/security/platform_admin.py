"""Platform administrator authentication for the cross-provider /admin/providers routes.

Every other staff route is scoped to one provider (X-Tenant-ID). Creating,
activating and suspending providers is not, so it needs a separate identity:

* a valid staff access token (same JWT as every staff route), and
* the account's e-mail, read from the database, is listed in
  PLATFORM_ADMIN_EMAILS, and
* the account and the membership named in the token are still active.

PLATFORM_ADMIN_EMAILS empty or unset: nobody qualifies (fail closed). No
X-Tenant-ID header is needed; the token's home provider is only used to
attribute audit rows.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Annotated
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select

from app.api.dependencies import DatabaseSession, staff_bearer_scheme
from app.core.config import get_settings
from app.models.auth import ProviderMembership, UserAccount
from app.security.tokens import TokenError, decode_access_token

logger = logging.getLogger("uvicorn.error")


@dataclass(frozen=True)
class PlatformAdminContext:
    user_id: UUID
    membership_id: UUID
    home_provider_id: UUID


def _error(status_code: int, code: str, message: str, **kwargs) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message},
        **kwargs,
    )


def platform_admin_emails() -> frozenset[str]:
    raw = get_settings().platform_admin_emails or ""
    return frozenset(part.strip().lower() for part in raw.split(",") if part.strip())


def require_platform_admin(
    session: DatabaseSession,
    credentials: Annotated[
        HTTPAuthorizationCredentials | None,
        Depends(staff_bearer_scheme),
    ],
) -> PlatformAdminContext:
    if credentials is None:
        raise _error(
            status.HTTP_401_UNAUTHORIZED,
            "STAFF_AUTH_REQUIRED",
            "A valid staff access token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        claims = decode_access_token(credentials.credentials)
    except TokenError as exc:
        raise _error(
            status.HTTP_401_UNAUTHORIZED,
            "INVALID_ACCESS_TOKEN",
            "The staff access token is invalid or expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    from app.services.session_service import ensure_access_token_active

    ensure_access_token_active(session, jti=claims.jti, session_id=claims.session_id)

    denied = _error(
        status.HTTP_403_FORBIDDEN,
        "PLATFORM_ADMIN_REQUIRED",
        "This operation needs a platform administrator.",
    )

    allowed = platform_admin_emails()
    if not allowed:
        raise denied

    user = session.scalar(select(UserAccount).where(UserAccount.id == claims.user_id))
    if user is None or not user.is_active or user.email.strip().lower() not in allowed:
        logger.warning("platform_admin_denied reason=not_listed")
        raise denied

    membership = session.scalar(
        select(ProviderMembership).where(
            ProviderMembership.id == claims.membership_id,
            ProviderMembership.user_id == user.id,
            ProviderMembership.provider_id == claims.provider_id,
            ProviderMembership.is_active == 1,
        )
    )
    if membership is None:
        raise denied

    # P0.1 / audit D-09: platform administration is the most privileged access; under
    # MFA_ENFORCEMENT=required it needs a second factor whenever "super_admin" is listed.
    from app.core.config import get_settings

    settings = get_settings()
    if settings.mfa_enforcement == "required" and "super_admin" in settings.mfa_required_role_set and not getattr(claims, "mfa", False):
        raise _error(
            status.HTTP_403_FORBIDDEN,
            "MFA_REQUIRED",
            "Platform administration needs a second factor. Enroll at /api/v1/auth/mfa/totp/enroll.",
        )

    return PlatformAdminContext(
        user_id=user.id,
        membership_id=membership.id,
        home_provider_id=membership.provider_id,
    )


PlatformAdmin = Annotated[PlatformAdminContext, Depends(require_platform_admin)]
