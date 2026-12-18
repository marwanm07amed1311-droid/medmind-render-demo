"""Platform-level provider administration records."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    String,
    Unicode,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mssql import DATETIMEOFFSET, UNIQUEIDENTIFIER
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_NOW = text("TODATETIMEOFFSET(SYSUTCDATETIME(), '+00:00')")

RELATIONSHIP_TYPES = ("referral", "lab_partner", "affiliate")


class ProviderStatusHistory(Base):
    """Every activate / suspend decision on a provider."""

    __tablename__ = "provider_status_history"

    __table_args__ = (
        Index("ix_provider_status_history_provider", "provider_id", "created_at"),
    )

    id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, primary_key=True, server_default=text("NEWID()"))
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("providers.id"))
    from_active: Mapped[bool] = mapped_column(Boolean)
    to_active: Mapped[bool] = mapped_column(Boolean)
    # P0.1 lifecycle history; NULL on rows written before the lifecycle existed.
    from_status: Mapped[str | None] = mapped_column(String(30))
    to_status: Mapped[str | None] = mapped_column(String(30))
    reason: Mapped[str | None] = mapped_column(Unicode(500))
    changed_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = mapped_column(DATETIMEOFFSET, server_default=_NOW)


class ProviderRelationship(Base):
    """A directed relationship from one provider to another (referral, lab partner...)."""

    __tablename__ = "provider_relationships"

    __table_args__ = (
        UniqueConstraint(
            "provider_id", "related_provider_id", "relationship_type",
            name="uq_provider_relationships_pair_type",
        ),
        CheckConstraint("provider_id <> related_provider_id", name="ck_provider_relationships_distinct"),
        CheckConstraint(
            "relationship_type IN ('referral', 'lab_partner', 'affiliate')",
            name="ck_provider_relationships_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'active', 'suspended', 'revoked')", name="ck_provider_relationships_status"
        ),
        CheckConstraint(
            "valid_to IS NULL OR valid_from IS NULL OR valid_to > valid_from",
            name="ck_provider_relationships_validity",
        ),
        Index("ix_provider_relationships_related", "related_provider_id"),
        # Composite FK target for provider_service_agreements (source/target consistency).
        UniqueConstraint(
            "id", "provider_id", "related_provider_id", name="UQ_provider_relationships_id_source_target"
        ),
    )

    id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, primary_key=True, server_default=text("NEWID()"))
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("providers.id"))
    related_provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, ForeignKey("providers.id"))
    relationship_type: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'active'"))
    created_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = mapped_column(DATETIMEOFFSET, server_default=_NOW)
    updated_at: Mapped[datetime] = mapped_column(DATETIMEOFFSET, server_default=_NOW)
    # P0.1: validity window. provider_id is the SOURCE, related_provider_id the TARGET
    # (the columns keep their names so the existing API contract is unchanged).
    valid_from: Mapped[datetime | None] = mapped_column(DATETIMEOFFSET)
    valid_to: Mapped[datetime | None] = mapped_column(DATETIMEOFFSET)
