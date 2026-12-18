"""Platform-level provider administration and provider relationships.

A new provider starts inactive and unverified, so it never shows up in public
search until a platform administrator activates it. Activating marks it
verified and active; suspending turns it inactive (public catalog, search and
booking already hide inactive providers). Every status change is recorded in
provider_status_history, and every write is audited in the same commit.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.models import (
    Branch,
    Provider,
    ProviderMembership,
    ProviderRelationship,
    ProviderStatusHistory,
    UserAccount,
)
from app.repositories.admin_provider_repository import AdminProviderRepository
from app.schemas.admin_providers import (
    AdminBranchCreate,
    AdminProviderAdminCreate,
    AdminProviderAdminOut,
    AdminProviderCreate,
    AdminProviderUpdate,
    ProviderRelationshipCreate,
)
from app.security.passwords import hash_password

AuditHook = Callable[[str | None], None]


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"code": code, "message": message})


def _now() -> datetime:
    return datetime.now(timezone.utc)


class AdminProviderService:
    def __init__(self, repository: AdminProviderRepository) -> None:
        self.repository = repository

    # ------------------------------------------------------------------ helpers

    def _provider_or_404(self, provider_id: UUID) -> Provider:
        provider = self.repository.get_provider(provider_id)
        if provider is None:
            raise _error(
                status.HTTP_404_NOT_FOUND,
                "PROVIDER_NOT_FOUND",
                "The provider was not found.",
            )
        return provider

    def _commit(self, audit: AuditHook | None, resource_id: str | None) -> None:
        if audit is not None:
            audit(resource_id)
        self.repository.session.commit()

    # ---------------------------------------------------------------- providers

    def create_provider(
        self, *, data: AdminProviderCreate, audit: AuditHook | None = None
    ) -> Provider:
        session = self.repository.session
        try:
            if self.repository.provider_key_exists(tenant_key=data.tenant_key, slug=data.slug):
                raise self._exists()

            provider = Provider(
                id=uuid4(),
                tenant_key=data.tenant_key,
                name=data.name,
                slug=data.slug,
                org_type=data.org_type,
                verification_status="pending",
                default_language=data.default_language,
                timezone=data.timezone,
                currency_code=data.currency_code.upper(),
                phone=data.phone,
                email=data.email,
                address=data.address,
                is_active=False,
                # P0.1 lifecycle: a new provider waits for verification.
                lifecycle_status="pending_verification",
            )
            self.repository.add(provider)
            self._commit(audit, str(provider.id))
            return provider
        except HTTPException:
            session.rollback()
            raise
        except IntegrityError as exc:
            session.rollback()
            raise self._exists() from exc
        except Exception:
            session.rollback()
            raise

    @staticmethod
    def _exists() -> HTTPException:
        return _error(
            status.HTTP_409_CONFLICT,
            "PROVIDER_ALREADY_EXISTS",
            "A provider with this tenant_key or slug already exists.",
        )

    def list_providers(
        self, *, org_type: str | None, is_active: bool | None, limit: int, offset: int
    ) -> list[Provider]:
        return self.repository.list_providers(
            org_type=org_type, is_active=is_active, limit=limit, offset=offset
        )

    def get_provider(self, provider_id: UUID) -> Provider:
        return self._provider_or_404(provider_id)

    def update_provider(
        self, *, provider_id: UUID, data: AdminProviderUpdate, audit: AuditHook | None = None
    ) -> Provider:
        session = self.repository.session
        try:
            provider = self._provider_or_404(provider_id)
            for field in data.model_fields_set:
                value = getattr(data, field)
                if value is None and field in {"name", "default_language", "timezone"}:
                    continue  # these columns cannot be cleared
                setattr(provider, field, value)
            provider.updated_at = func.sysutcdatetime()
            self.repository.session.flush()
            self._commit(audit, str(provider.id))
            return provider
        except HTTPException:
            session.rollback()
            raise
        except Exception:
            session.rollback()
            raise

    def set_active(
        self,
        *,
        provider_id: UUID,
        active: bool,
        reason: str | None,
        changed_by_user_id: UUID,
        audit: AuditHook | None = None,
    ) -> Provider:
        """Activate (verified + active) or suspend. Repeating the same change is a no-op."""
        session = self.repository.session
        try:
            provider = self._provider_or_404(provider_id)

            already = bool(provider.is_active) == active and (
                not active or provider.verification_status == "verified"
            )
            if already:
                return provider

            new_status = "active" if active else "suspended"
            self.repository.add(
                ProviderStatusHistory(
                    id=uuid4(),
                    provider_id=provider.id,
                    from_active=bool(provider.is_active),
                    to_active=active,
                    reason=reason,
                    changed_by_user_id=changed_by_user_id,
                    created_at=_now(),
                    from_status=provider.lifecycle_status,
                    to_status=new_status,
                )
            )
            provider.is_active = active
            provider.lifecycle_status = new_status
            if active:
                provider.verification_status = "verified"
            provider.updated_at = func.sysutcdatetime()
            session.flush()
            self._commit(audit, str(provider.id))
            return provider
        except HTTPException:
            session.rollback()
            raise
        except Exception:
            session.rollback()
            raise

    # ----------------------------------------------------------------- branches

    def create_branch(
        self, *, provider_id: UUID, data: AdminBranchCreate, audit: AuditHook | None = None
    ) -> Branch:
        session = self.repository.session
        try:
            provider = self._provider_or_404(provider_id)

            conflict = _error(
                status.HTTP_409_CONFLICT,
                "BRANCH_ALREADY_EXISTS",
                "This provider already has a branch with this code or MRN code.",
            )
            if self.repository.branch_conflict_exists(
                provider_id=provider.id, code=data.code, mrn_code=data.mrn_code
            ):
                raise conflict

            branch = Branch(
                id=uuid4(),
                provider_id=provider.id,
                code=data.code,
                mrn_code=data.mrn_code,
                name_ar=data.name_ar,
                name_en=data.name_en,
                address_ar=data.address_ar,
                address_en=data.address_en,
                governorate=data.governorate,
                phone=data.phone,
                timezone=data.timezone or provider.timezone,
                is_active=True,
            )
            self.repository.add(branch)
            self._commit(audit, str(branch.id))
            return branch
        except HTTPException:
            session.rollback()
            raise
        except IntegrityError as exc:
            session.rollback()
            raise _error(
                status.HTTP_409_CONFLICT,
                "BRANCH_ALREADY_EXISTS",
                "This provider already has a branch with this code or MRN code.",
            ) from exc
        except Exception:
            session.rollback()
            raise

    # ------------------------------------------------------------ provider admins

    def add_provider_admin(
        self, *, provider_id: UUID, data: AdminProviderAdminCreate, audit: AuditHook | None = None
    ) -> AdminProviderAdminOut:
        """Give an e-mail the provider_admin role at this provider.

        An existing account keeps its password (the supplied one is ignored);
        a new account is created with the supplied password, stored as a hash.
        """
        session = self.repository.session
        try:
            provider = self._provider_or_404(provider_id)
            email = data.email.strip().lower()

            user = self.repository.get_user_by_email(email)
            account_created = user is None
            if user is None:
                user = UserAccount(
                    id=uuid4(),
                    email=email,
                    password_hash=hash_password(data.password),
                    is_active=True,
                )
                self.repository.add(user)
            elif self.repository.get_membership(user_id=user.id, provider_id=provider.id):
                raise _error(
                    status.HTTP_409_CONFLICT,
                    "PROVIDER_ADMIN_ALREADY_EXISTS",
                    "This account already has a role at this provider.",
                )

            membership = self.repository.add(
                ProviderMembership(
                    id=uuid4(),
                    user_id=user.id,
                    provider_id=provider.id,
                    role="provider_admin",
                    doctor_id=None,
                    is_active=True,
                )
            )
            self._commit(audit, str(membership.id))
            return AdminProviderAdminOut(
                user_id=user.id,
                membership_id=membership.id,
                provider_id=provider.id,
                email=user.email,
                role=membership.role,
                account_created=account_created,
            )
        except HTTPException:
            session.rollback()
            raise
        except IntegrityError as exc:
            session.rollback()
            raise _error(
                status.HTTP_409_CONFLICT,
                "PROVIDER_ADMIN_ALREADY_EXISTS",
                "This account already has a role at this provider.",
            ) from exc
        except Exception:
            session.rollback()
            raise

    # ------------------------------------------------------------ relationships

    def create_relationship(
        self,
        *,
        provider_id: UUID,
        created_by_user_id: UUID,
        data: ProviderRelationshipCreate,
        audit: AuditHook | None = None,
    ) -> tuple[ProviderRelationship, bool]:
        """Link this provider to another. Returns (relationship, created)."""
        session = self.repository.session
        try:
            if data.related_provider_id == provider_id:
                raise _error(
                    status.HTTP_422_UNPROCESSABLE_ENTITY,
                    "INVALID_RELATIONSHIP",
                    "A provider cannot be related to itself.",
                )

            related = self.repository.get_provider(data.related_provider_id)
            if related is None or not related.is_active:
                # Same answer for unknown and inactive providers.
                raise _error(
                    status.HTTP_404_NOT_FOUND,
                    "RELATED_PROVIDER_NOT_FOUND",
                    "The related provider was not found.",
                )

            existing = self.repository.get_relationship(
                provider_id=provider_id,
                related_provider_id=related.id,
                relationship_type=data.relationship_type,
            )
            if existing is not None:
                if existing.status == "active":
                    return existing, False
                existing.status = "active"
                existing.updated_at = _now()
                session.flush()
                self._commit(audit, str(existing.id))
                return existing, True

            relationship = self.repository.add(
                ProviderRelationship(
                    id=uuid4(),
                    provider_id=provider_id,
                    related_provider_id=related.id,
                    relationship_type=data.relationship_type,
                    status="active",
                    created_by_user_id=created_by_user_id,
                    created_at=_now(),
                    updated_at=_now(),
                )
            )
            self._commit(audit, str(relationship.id))
            return relationship, True
        except HTTPException:
            session.rollback()
            raise
        except IntegrityError:
            session.rollback()
            existing = self.repository.get_relationship(
                provider_id=provider_id,
                related_provider_id=data.related_provider_id,
                relationship_type=data.relationship_type,
            )
            if existing is None:
                raise
            return existing, False
        except Exception:
            session.rollback()
            raise

    def list_relationships(self, *, provider_id: UUID) -> list[ProviderRelationship]:
        return self.repository.list_relationships(provider_id=provider_id)
