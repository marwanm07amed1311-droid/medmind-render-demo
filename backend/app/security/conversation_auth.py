"""Who may read a conversation: the gateway that registered it, or provider staff.

Same two-credential pattern as appointment confirmation (booking_auth.py):
a service token (trusted gateway, never the booking-only mcp_server) or a staff
bearer token of a provider_admin / receptionist of the X-Tenant-ID provider.
Credentials are checked before the tenant lookup; sending both is a 400.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials

from app.api.dependencies import (
    CurrentProvider,
    StaffAccessServiceDependency,
    get_current_staff,
    staff_bearer_scheme,
)
from app.core.config import get_settings
from app.security.service_auth import (
    SERVICE_TOKEN_HEADER,
    ServiceContext,
    authenticate_service_token,
    check_service_tenant,
    require_gateway_service,
)
from app.security.staff_context import StaffContext

READ_STAFF_ROLES = frozenset({"provider_admin", "receptionist"})

ServiceToken = Annotated[str | None, Header(alias=SERVICE_TOKEN_HEADER)]
StaffBearer = Annotated[
    HTTPAuthorizationCredentials | None,
    Depends(staff_bearer_scheme),
]


def _error(status_code: int, code: str, message: str, **kwargs) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message},
        **kwargs,
    )


def require_conversation_credentials(
    token: ServiceToken = None,
    credentials: StaffBearer = None,
) -> ServiceContext | None:
    """Runs before the tenant lookup. None means a staff token to verify next."""
    if token is not None and credentials is not None:
        raise _error(
            status.HTTP_400_BAD_REQUEST,
            "MULTIPLE_CREDENTIALS",
            "Send either a service credential or a staff token, not both.",
        )

    if token is not None:
        return require_gateway_service(authenticate_service_token(token, get_settings()))

    if credentials is None:
        raise _error(
            status.HTTP_401_UNAUTHORIZED,
            "AUTH_REQUIRED",
            "A trusted service credential or staff access token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return None


def require_conversation_reader(
    service_caller: Annotated[
        ServiceContext | None,
        Depends(require_conversation_credentials),
    ],
    provider: CurrentProvider,
    access: StaffAccessServiceDependency,
    credentials: StaffBearer = None,
) -> ServiceContext | StaffContext:
    if service_caller is not None:
        return check_service_tenant(service_caller, provider)

    staff = get_current_staff(provider, access, credentials)

    if staff.role not in READ_STAFF_ROLES:
        raise _error(
            status.HTTP_403_FORBIDDEN,
            "STAFF_PERMISSION_DENIED",
            "This staff role is not allowed to perform this operation.",
        )

    return staff


ConversationReader = Annotated[
    ServiceContext | StaffContext,
    Depends(require_conversation_reader),
]
