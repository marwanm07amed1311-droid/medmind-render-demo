from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Branch,
    Provider,
    ProviderMembership,
    ProviderRelationship,
    UserAccount,
)


class AdminProviderRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    def add(self, row):
        self.session.add(row)
        self.session.flush()
        return row

    def get_provider(self, provider_id: UUID) -> Provider | None:
        return self.session.scalar(select(Provider).where(Provider.id == provider_id))

    def list_providers(
        self,
        *,
        org_type: str | None,
        is_active: bool | None,
        limit: int,
        offset: int,
    ) -> list[Provider]:
        statement = select(Provider)
        if org_type:
            statement = statement.where(Provider.org_type == org_type)
        if is_active is not None:
            statement = statement.where(Provider.is_active == (1 if is_active else 0))
        statement = statement.order_by(Provider.name, Provider.id).offset(offset).limit(limit)
        return list(self.session.scalars(statement).all())

    def provider_key_exists(self, *, tenant_key: str, slug: str) -> bool:
        return (
            self.session.scalar(
                select(Provider.id).where(
                    (Provider.tenant_key == tenant_key) | (Provider.slug == slug)
                )
            )
            is not None
        )

    def branch_conflict_exists(self, *, provider_id: UUID, code: str, mrn_code: str | None) -> bool:
        clash = Branch.code == code
        if mrn_code:
            clash = clash | (Branch.mrn_code == mrn_code)
        return (
            self.session.scalar(
                select(Branch.id).where(Branch.provider_id == provider_id, clash)
            )
            is not None
        )

    def get_user_by_email(self, email: str) -> UserAccount | None:
        return self.session.scalar(select(UserAccount).where(UserAccount.email == email))

    def get_membership(self, *, user_id: UUID, provider_id: UUID) -> ProviderMembership | None:
        return self.session.scalar(
            select(ProviderMembership).where(
                ProviderMembership.user_id == user_id,
                ProviderMembership.provider_id == provider_id,
            )
        )

    def get_relationship(
        self, *, provider_id: UUID, related_provider_id: UUID, relationship_type: str
    ) -> ProviderRelationship | None:
        return self.session.scalar(
            select(ProviderRelationship).where(
                ProviderRelationship.provider_id == provider_id,
                ProviderRelationship.related_provider_id == related_provider_id,
                ProviderRelationship.relationship_type == relationship_type,
            )
        )

    def list_relationships(self, *, provider_id: UUID) -> list[ProviderRelationship]:
        return list(
            self.session.scalars(
                select(ProviderRelationship)
                .where(ProviderRelationship.provider_id == provider_id)
                .order_by(ProviderRelationship.created_at)
            ).all()
        )
