"""Closure: coded appointment cancellation reasons (gap analysis 4.3)

Revision ID: o8c0e2a4b6d7
Revises: n7b9d1f3a5c6
Create Date: 2026-11-21 16:30:00.000000

Additive and backward compatible: appointments gains a nullable
cancellation_reason_code referencing appointment_cancellation_reasons(code)
(seeded in P0.5, UNIQUE). The existing free-text cancellation_reason and
CK_appointments_cancellation are unchanged. A new CHECK keeps the code on
cancelled rows only. The downgrade refuses to drop recorded codes.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "o8c0e2a4b6d7"
down_revision: Union[str, Sequence[str], None] = "n7b9d1f3a5c6"
branch_labels = None
depends_on = None


def _offline() -> bool:
    return op.get_context().as_sql


def _column_exists(table: str, column: str) -> bool:
    if _offline():
        return False
    return any(c["name"] == column for c in sa.inspect(op.get_bind()).get_columns(table))


def _object_exists(name: str) -> bool:
    if _offline():
        return False
    found = op.get_bind().execute(
        sa.text("SELECT 1 FROM sys.objects WHERE name = :n UNION ALL SELECT 1 FROM sys.indexes WHERE name = :n"),
        {"n": name},
    ).first()
    return found is not None


def _refuse_if(sql: str, message: str) -> None:
    """Explicit irreversible-step guard for downgrades: stop rather than destroy data."""
    if _offline():
        op.execute(f"IF EXISTS ({sql}) THROW 50001, N'{message}', 1;")
        return
    if op.get_bind().execute(sa.text(sql)).first() is not None:
        raise RuntimeError(message)


def upgrade() -> None:
    if not _column_exists("appointments", "cancellation_reason_code"):
        op.add_column("appointments", sa.Column("cancellation_reason_code", sa.String(length=40), nullable=True))
    if _offline() or not _object_exists("FK_appointments_cancellation_reason"):
        op.create_foreign_key(
            "FK_appointments_cancellation_reason", "appointments", "appointment_cancellation_reasons",
            ["cancellation_reason_code"], ["code"],
        )
    if _offline() or not _object_exists("CK_appointments_cancellation_code"):
        op.create_check_constraint(
            "CK_appointments_cancellation_code", "appointments", "cancellation_reason_code IS NULL OR status='cancelled'",
        )


def downgrade() -> None:
    _refuse_if(
        "SELECT 1 FROM appointments WHERE cancellation_reason_code IS NOT NULL",
        "Downgrade refused: appointments carry coded cancellation reasons.",
    )
    if _offline() or _object_exists("CK_appointments_cancellation_code"):
        op.drop_constraint("CK_appointments_cancellation_code", "appointments", type_="check")
    if _offline() or _object_exists("FK_appointments_cancellation_reason"):
        op.drop_constraint("FK_appointments_cancellation_reason", "appointments", type_="foreignkey")
    if _offline() or _column_exists("appointments", "cancellation_reason_code"):
        op.drop_column("appointments", "cancellation_reason_code")
