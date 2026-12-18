"""Provider relationships (API Blueprint: POST /provider-relationships).

A provider_admin links their own provider (X-Tenant-ID) to another active
provider: referral, lab partner or affiliate. The source is always the caller's
provider; it cannot be chosen in the body, so one tenant cannot create links
on behalf of another.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.api.dependencies import (
    AdminProviderServiceDependency,
    CurrentProvider,
    StaffAuditServiceDependency,
)
from app.schemas.admin_providers import (
    ProviderRelationshipCreate,
    ProviderRelationshipOut,
)
from app.security.rbac import require_staff_roles
from app.security.staff_context import StaffContext

router = APIRouter(prefix="/provider-relationships", tags=["provider relationships"])

ProviderAdmin = Annotated[
    StaffContext,
    Depends(require_staff_roles("provider_admin")),
]


@router.post(
    "",
    response_model=ProviderRelationshipOut,
    status_code=status.HTTP_201_CREATED,
)
def create_provider_relationship(
    data: ProviderRelationshipCreate,
    response: Response,
    provider: CurrentProvider,
    staff: ProviderAdmin,
    service: AdminProviderServiceDependency,
    audit: StaffAuditServiceDependency,
) -> ProviderRelationshipOut:
    """201 for a new link; 200 with the existing one when it is already active."""
    relationship, created = service.create_relationship(
        provider_id=provider.id,
        created_by_user_id=staff.user_id,
        data=data,
        audit=audit.write_hook(
            staff=staff,
            action="provider_relationship.create",
            resource_type="provider_relationship",
        ),
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return ProviderRelationshipOut.model_validate(relationship)


@router.get("", response_model=list[ProviderRelationshipOut])
def list_provider_relationships(
    provider: CurrentProvider,
    staff: ProviderAdmin,
    service: AdminProviderServiceDependency,
) -> list[ProviderRelationshipOut]:
    return [
        ProviderRelationshipOut.model_validate(r)
        for r in service.list_relationships(provider_id=provider.id)
    ]
