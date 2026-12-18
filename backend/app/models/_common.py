"""Column helpers shared by the clinical-network models (P0.1 to P1).

They produce the same SQL Server types the existing models use
(UNIQUEIDENTIFIER, DATETIMEOFFSET) and the same server defaults (NEWID(),
SYSUTCDATETIME()). They also set Python-side defaults so rows built by the
services carry an id and timestamps before the INSERT, which keeps the
composite foreign keys usable inside one unit of work.
"""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import ForeignKey, func
from sqlalchemy.dialects.mssql import DATETIMEOFFSET, UNIQUEIDENTIFIER
from sqlalchemy.orm import mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_utc(value: datetime | None) -> datetime | None:
    """A timezone-aware UTC datetime (rows read back from SQLite are naive)."""
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def uuid_pk():
    return mapped_column(UNIQUEIDENTIFIER, primary_key=True, server_default=func.newid(), default=uuid4)


def uuid_fk(target: str | None = None, *, name: str | None = None, nullable: bool = False):
    args = [ForeignKey(target, name=name)] if target else []
    return mapped_column(UNIQUEIDENTIFIER, *args, nullable=nullable)


def created_at():
    return mapped_column(DATETIMEOFFSET, server_default=func.sysutcdatetime(), default=utcnow, nullable=False)


def updated_at():
    return mapped_column(
        DATETIMEOFFSET, server_default=func.sysutcdatetime(), default=utcnow, onupdate=utcnow, nullable=False
    )


def ts(nullable: bool = True):
    return mapped_column(DATETIMEOFFSET, nullable=nullable)
