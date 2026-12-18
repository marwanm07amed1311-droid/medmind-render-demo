"""Authentication before tenant lookup, for the staff appointment routes.

Order, each step depending on the one before it, so FastAPI runs them in this order:

    get_verified_staff_claims   the bearer token: no database access
    get_authorized_provider     X-Tenant-ID, which must be the token's own tenant
    get_authorized_staff        the account and membership, against the database:
                                missing or inactive account 401, inactive membership 403
    require_appointment_writer  the role

FastAPI validates headers and the body only after a route's dependencies have run, so a caller
without a valid token gets 401 whatever else it sent. The one exception is malformed JSON,
which FastAPI refuses before it runs any dependency: that answer depends on no tenant.

Other routes keep get_current_provider and get_current_staff in app/api/dependencies.py, which
look up the tenant first. Only routes that use this module have this order.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials

from app.api.dependencies import (
    enforce_session_and_mfa,
    CatalogServiceDependency,
    StaffAccessServiceDependency,
    staff_bearer_scheme,
)
from app.models.auth import ProviderMembership
from app.models.provider import Provider
from app.services.staff_access_service import StaffAccessService
from app.security.security_events import (
    CREDENTIALS_INVALID,
    CREDENTIALS_MISSING,
    CROSS_TENANT_ACCESS_ATTEMPT,
    ROLE_NOT_PERMITTED,
    STAFF_ACCOUNT_UNAVAILABLE,
    STAFF_MEMBERSHIP_INACTIVE,
    STAFF_MEMBERSHIP_NOT_MATCHED,
    TENANT_MEMBERSHIP_MISMATCH,
    emit_security_event,
)
from app.security.staff_context import StaffContext
from app.security.tokens import AccessTokenClaims, TokenError, decode_access_token

APPOINTMENT_WRITER_ROLES = frozenset({"provider_admin", "receptionist"})


def _refusal(status_code: int, code: str, message: str, **kwargs) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message}, **kwargs)


def get_verified_staff_claims(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(staff_bearer_scheme)],
) -> AccessTokenClaims:
    if credentials is None:
        emit_security_event(request, CREDENTIALS_MISSING)
        raise _refusal(
            status.HTTP_401_UNAUTHORIZED,
            "STAFF_AUTH_REQUIRED",
            "A valid staff access token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        return decode_access_token(credentials.credentials)
    except TokenError as exc:
        emit_security_event(request, CREDENTIALS_INVALID)
        raise _refusal(
            status.HTTP_401_UNAUTHORIZED,
            "INVALID_ACCESS_TOKEN",
            "The staff access token is invalid or expired.",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


VerifiedStaffClaims = Annotated[AccessTokenClaims, Depends(get_verified_staff_claims)]


def get_authorized_provider(
    request: Request,
    claims: VerifiedStaffClaims,
    service: CatalogServiceDependency,
    tenant_key: Annotated[str, Header(alias="X-Tenant-ID", min_length=1, max_length=100)],
) -> Provider:
    """The requested provider, if it is the token's. An unknown one answers the same as another's."""
    provider = service.get_provider(tenant_key.strip())

    if provider is None or provider.id != claims.provider_id:
        emit_security_event(
            request,
            TENANT_MEMBERSHIP_MISMATCH if provider is None else CROSS_TENANT_ACCESS_ATTEMPT,
            actor_user_id=claims.user_id,
            actor_membership_id=claims.membership_id,
            actor_tenant_id=claims.provider_id,
            requested_tenant_id=None if provider is None else provider.id,
        )
        raise _refusal(
            status.HTTP_403_FORBIDDEN,
            "STAFF_TENANT_MISMATCH",
            "The access token does not belong to this provider.",
        )

    return provider


AuthorizedProvider = Annotated[Provider, Depends(get_authorized_provider)]


def _classify_session_refusal(
    service: StaffAccessService,
    claims: AccessTokenClaims,
    provider: Provider,
) -> str:
    """Why resolve_current_staff refused, read from the rows and never from the error's text.

    That service is shared with other routes and answers all of these with one 401, so this asks
    again, only after a refusal. Its repository can only find active memberships, hence the read
    through its session. An unavailable account outranks an inactive membership, as in the service.
    """
    if service.repository.get_active_user_by_id(user_id=claims.user_id) is None:
        return STAFF_ACCOUNT_UNAVAILABLE

    membership = service.repository.session.get(ProviderMembership, claims.membership_id)
    if (
        membership is not None
        and membership.user_id == claims.user_id
        and membership.provider_id == provider.id
        and not membership.is_active
    ):
        return STAFF_MEMBERSHIP_INACTIVE

    return STAFF_MEMBERSHIP_NOT_MATCHED


def get_authorized_staff(
    request: Request,
    claims: VerifiedStaffClaims,
    provider: AuthorizedProvider,
    service: StaffAccessServiceDependency,
) -> StaffContext:
    try:
        user, membership = service.resolve_current_staff(
            provider_id=provider.id,
            user_id=claims.user_id,
            membership_id=claims.membership_id,
            token_provider_id=claims.provider_id,
        )
    except HTTPException as exc:
        actor = {
            "actor_user_id": claims.user_id,
            "actor_membership_id": claims.membership_id,
            "actor_tenant_id": claims.provider_id,
        }

        # The service's own tenant check. get_authorized_provider has already made the same one.
        if exc.status_code != status.HTTP_401_UNAUTHORIZED:
            emit_security_event(request, CROSS_TENANT_ACCESS_ATTEMPT, requested_tenant_id=provider.id, **actor)
            raise

        refusal = _classify_session_refusal(service, claims, provider)
        emit_security_event(request, refusal, **actor)

        if refusal == STAFF_MEMBERSHIP_INACTIVE:
            raise _refusal(
                status.HTTP_403_FORBIDDEN,
                "STAFF_MEMBERSHIP_INACTIVE",
                "This staff membership is not active.",
            ) from exc

        raise

    enforce_session_and_mfa(service, claims, membership.role)

    return StaffContext(
        user_id=user.id,
        membership_id=membership.id,
        provider_id=provider.id,
        role=membership.role,
        doctor_id=membership.doctor_id,
    )


def require_appointment_writer(
    request: Request,
    staff: Annotated[StaffContext, Depends(get_authorized_staff)],
) -> StaffContext:
    if staff.role not in APPOINTMENT_WRITER_ROLES:
        emit_security_event(
            request,
            ROLE_NOT_PERMITTED,
            actor_user_id=staff.user_id,
            actor_membership_id=staff.membership_id,
            actor_tenant_id=staff.provider_id,
            actor_role=staff.role,
        )
        raise _refusal(
            status.HTTP_403_FORBIDDEN,
            "STAFF_PERMISSION_DENIED",
            "This staff role is not allowed to perform this operation.",
        )

    return staff
