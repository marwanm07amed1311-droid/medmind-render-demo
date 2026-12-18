"""Blueprint gap: agent_execution_logs (agent, request id, outcome, numeric metrics, no PHI)

Revision ID: p9d1f3b5c7e8
Revises: o8c0e2a4b6d7
Create Date: 2026-11-22 10:00:00.000000

Additive: one new table, nothing existing is touched. Downgrade refuses to drop recorded rows.
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import mssql

revision: str = "p9d1f3b5c7e8"
down_revision: Union[str, Sequence[str], None] = "o8c0e2a4b6d7"
branch_labels = None
depends_on = None


def _offline() -> bool:
    return op.get_context().as_sql


def _exists() -> bool:
    if _offline():
        return False
    return "agent_execution_logs" in sa.inspect(op.get_bind()).get_table_names()


def upgrade() -> None:
    if _exists():
        return
    op.create_table(
        "agent_execution_logs",
        sa.Column("id", mssql.UNIQUEIDENTIFIER(), server_default=sa.text("NEWID()"), nullable=False),
        sa.Column("provider_id", mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column("agent", sa.String(length=60), nullable=False),
        sa.Column("request_id", sa.String(length=64), nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("metrics", sa.String(length=1000), nullable=True),
        sa.Column("error_code", sa.String(length=60), nullable=True),
        sa.Column("created_at", mssql.DATETIMEOFFSET(), server_default=sa.text("SYSUTCDATETIME()"), nullable=False),
        sa.CheckConstraint("outcome IN ('success','error','timeout','handoff')", name="CK_agent_execution_logs_outcome"),
        sa.ForeignKeyConstraint(["provider_id"], ["providers.id"], name="FK_agent_execution_logs_provider"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("agent", "request_id", name="UQ_agent_execution_logs_request"),
    )
    op.create_index("IX_agent_execution_logs_provider", "agent_execution_logs", ["provider_id", "created_at"], unique=False)


def downgrade() -> None:
    if _offline():
        op.execute("IF EXISTS (SELECT 1 FROM agent_execution_logs) THROW 50001, N'agent_execution_logs holds rows; refusing to drop.', 1;")
    elif op.get_bind().execute(sa.text("SELECT TOP 1 1 FROM agent_execution_logs")).first() is not None:
        raise RuntimeError("agent_execution_logs holds rows; refusing to drop.")
    op.drop_index("IX_agent_execution_logs_provider", table_name="agent_execution_logs")
    op.drop_table("agent_execution_logs")
