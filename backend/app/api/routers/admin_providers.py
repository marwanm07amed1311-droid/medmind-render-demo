"""Platform administration of providers (API Blueprint "Admin" group).

Every route needs a platform administrator (app/security/platform_admin.py).
A provider-level admin cannot create, activate or suspend providers.
Each write and its audit row are committed together.
"""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.api.dependencies import (
    AdminProviderServiceDependency,
    StaffAuditServiceDependency,
)
from app.schemas.admin_providers import (
    AdminBranchCreate,
    AdminBranchOut,
    AdminProviderAdminCreate,
    AdminProviderAdminOut,
    AdminProviderCreate,
    AdminProviderOut,
    AdminProviderUpdate,
    OrgType,
    ProviderStatusChange,
)
from app.security.platform_admin import PlatformAdmin, require_platform_admin
from app.services.staff_audit_service import StaffAuditService

router = APIRouter(
    prefix="/admin/providers",
    tags=["admin providers"],
    dependencies=[Depends(require_platform_admin)],
)


def _hook(
    audit: StaffAuditService,
    admin: PlatformAdmin,
    action: str,
    provider_id: UUID | None = None,
):
    """Audit row for the target provider, attributed to the platform admin."""

    def stage(resource_id: str | None) -> None:
        # For "create" the target provider id is the new resource id.
        target = provider_id if provider_id is not None else UUID(resource_id)
        audit.stage(
            provider_id=target,
            user_id=admin.user_id,
            membership_id=admin.membership_id,
            action=action,
            resource_type="provider",
            resource_id=resource_id,
            outcome="success",
        )

    return stage


@router.post(
    "",
    response_model=AdminProviderOut,
    status_code=status.HTTP_201_CREATED,
)
def create_provider(
    data: AdminProviderCreate,
    admin: PlatformAdmin,
    service: AdminProviderServiceDependency,
    audit: StaffAuditServiceDependency,
) -> AdminProviderOut:
    """Created inactive and unverified: hidden from search until activated."""
    provider = service.create_provider(
        data=data, audit=_hook(audit, admin, "provider.create")
    )
    return AdminProviderOut.model_validate(provider)


@router.get("", response_model=list[AdminProviderOut])
def list_providers(
    admin: PlatformAdmin,
    service: AdminProviderServiceDependency,
    org_type: OrgType | None = None,
    is_active: bool | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[AdminProviderOut]:
    return [
        AdminProviderOut.model_validate(p)
        for p in service.list_providers(
            org_type=org_type, is_active=is_active, limit=limit, offset=offset
        )
    ]


@router.get("/{provider_id}", response_model=AdminProviderOut)
def get_provider(
    provider_id: UUID,
    admin: PlatformAdmin,
    service: AdminProviderServiceDependency,
) -> AdminProviderOut:
    return AdminProviderOut.model_validate(service.get_provider(provider_id))


@router.patch("/{provider_id}", response_model=AdminProviderOut)
def update_provider(
    provider_id: UUID,
    data: AdminProviderUpdate,
    admin: PlatformAdmin,
    service: AdminProviderServiceDependency,
    audit: StaffAuditServiceDependency,
) -> AdminProviderOut:
    provider = service.update_provider(
        provider_id=provider_id,
        data=data,
        audit=_hook(audit, admin, "provider.update", provider_id),
    )
    return AdminProviderOut.model_validate(provider)


@router.post("/{provider_id}/activate", response_model=AdminProviderOut)
def activate_provider(
    provider_id: UUID,
    admin: PlatformAdmin,
    service: AdminProviderServiceDependency,
    audit: StaffAuditServiceDependency,
    data: ProviderStatusChange | None = None,
) -> AdminProviderOut:
    """Marks the provider verified and active (visible to search and booking)."""
    provider = service.set_active(
        provider_id=provider_id,
        active=True,
        reason=data.reason if data else None,
        changed_by_user_id=admin.user_id,
        audit=_hook(audit, admin, "provider.activate", provider_id),
    )
    return AdminProviderOut.model_validate(provider)


@router.post("/{provider_id}/suspend", response_model=AdminProviderOut)
def suspend_provider(
    provider_id: UUID,
    admin: PlatformAdmin,
    service: AdminProviderServiceDependency,
    audit: StaffAuditServiceDependency,
    data: ProviderStatusChange | None = None,
) -> AdminProviderOut:
    """Hides the provider from search and stops new bookings; data is kept."""
    provider = service.set_active(
        provider_id=provider_id,
        active=False,
        reason=data.reason if data else None,
        changed_by_user_id=admin.user_id,
        audit=_hook(audit, admin, "provider.suspend", provider_id),
    )
    return AdminProviderOut.model_validate(provider)


@router.post(
    "/{provider_id}/branches",
    response_model=AdminBranchOut,
    status_code=status.HTTP_201_CREATED,
)
def create_provider_branch(
    provider_id: UUID,
    data: AdminBranchCreate,
    admin: PlatformAdmin,
    service: AdminProviderServiceDependency,
    audit: StaffAuditServiceDependency,
) -> AdminBranchOut:
    branch = service.create_branch(
        provider_id=provider_id,
        data=data,
        audit=_hook(audit, admin, "provider.branch_create", provider_id),
    )
    return AdminBranchOut.model_validate(branch)


@router.post(
    "/{provider_id}/admins",
    response_model=AdminProviderAdminOut,
    status_code=status.HTTP_201_CREATED,
)
def add_provider_admin(
    provider_id: UUID,
    data: AdminProviderAdminCreate,
    admin: PlatformAdmin,
    service: AdminProviderServiceDependency,
    audit: StaffAuditServiceDependency,
) -> AdminProviderAdminOut:
    return service.add_provider_admin(
        provider_id=provider_id,
        data=data,
        audit=_hook(audit, admin, "provider.admin_add", provider_id),
    )
