"""P0.1 identity, RBAC, sessions, MFA, branch scope, consent and grants

Revision ID: h2c4e6a8b0d1
Revises: g1b7d4c9e2a8
Create Date: 2026-11-21 09:00:00.000000

Gap analysis sections 4.1, 4.2, 4.8, 4.9 and 5.1/5.2 (phase P0.1).

New tables: patient accounts and verified contacts, protected identifiers,
verification codes, roles/permissions/role_permissions/user_role_assignments
(seeded), user sessions and rotating refresh tokens, access-token revocation,
MFA factors, staff branch assignments, provider/staff invitations and
break-glass events.

Existing tables extended (additive; existing data preserved): providers
(lifecycle_status, backfilled from is_active/verification_status),
provider_status_history, provider_relationships (pending/suspended states,
validity window, composite-key target), patient_consents (generalized types,
purpose, scope, validity), patient_access_grants (purpose, consent, grantee
user, provenance), staff_audit_logs (WP-3 columns, actor types, hash chain;
user_id/membership_id become NULLable for non-staff actors), and the
encounters(patient_id, provider_id, started_at) index. Existing national IDs
are copied (not moved) into patient_identifiers.

Downgrade refuses, rather than destroys, data that the old schema cannot hold.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import mssql


revision: str = "h2c4e6a8b0d1"
down_revision: Union[str, Sequence[str], None] = "g1b7d4c9e2a8"
branch_labels = None
depends_on = None


def _offline() -> bool:
    return op.get_context().as_sql


def _existing_tables() -> set[str]:
    if _offline():
        return set()
    return set(sa.inspect(op.get_bind()).get_table_names())


def _column_exists(table: str, column: str) -> bool:
    if _offline():
        return False
    return any(c["name"] == column for c in sa.inspect(op.get_bind()).get_columns(table))


def _object_exists(name: str) -> bool:
    """A constraint, index or trigger name (SQL Server catalog)."""
    if _offline():
        return False
    bind = op.get_bind()
    found = bind.execute(
        sa.text(
            "SELECT 1 FROM sys.objects WHERE name = :n UNION ALL "
            "SELECT 1 FROM sys.indexes WHERE name = :n"
        ),
        {"n": name},
    ).first()
    return found is not None


def _add_column(table: str, column: sa.Column) -> None:
    if not _column_exists(table, column.name):
        op.add_column(table, column)


def _drop_column(table: str, name: str) -> None:
    if _offline() or _column_exists(table, name):
        op.drop_column(table, name, mssql_drop_default=True)


def _replace_check(table: str, name: str, condition: str) -> None:
    if _offline() or _object_exists(name):
        op.drop_constraint(name, table, type_="check")
    op.create_check_constraint(name, table, condition)


def _create_check(table: str, name: str, condition: str) -> None:
    if _offline() or not _object_exists(name):
        op.create_check_constraint(name, table, condition)


def _drop_constraint(table: str, name: str, type_: str) -> None:
    if _offline() or _object_exists(name):
        op.drop_constraint(name, table, type_=type_)


def _drop_index(table: str, name: str) -> None:
    if _offline() or _object_exists(name):
        op.drop_index(name, table_name=table)


def _drop_tables(names: list[str]) -> None:
    existing = _existing_tables()
    for name in names:
        if _offline() or name in existing:
            op.drop_table(name)


def _refuse_if(sql: str, message: str) -> None:
    """Explicit irreversible-step guard for downgrades: stop rather than destroy data."""
    if _offline():
        op.execute(f"IF EXISTS ({sql}) THROW 50001, N'{message}', 1;")
        return
    if op.get_bind().execute(sa.text(sql)).first() is not None:
        raise RuntimeError(message)


NEW_TABLES_DROP_ORDER = [
    "refresh_tokens",
    "user_sessions",
    "staff_branch_assignments",
    "break_glass_events",
    "provider_invitations",
    "user_mfa_factors",
    "identity_verification_tokens",
    "user_role_assignments",
    "role_permissions",
    "patient_identifiers",
    "patient_emergency_contacts",
    "patient_contacts",
    "patient_accounts",
    "roles",
    "revoked_access_tokens",
    "permissions"
]


def upgrade() -> None:
    existing = _existing_tables()

    if "permissions" not in existing:
        op.create_table('permissions',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('code', sa.String(length=80), nullable=False),
        sa.Column('description', sa.Unicode(length=200), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code', name='UQ_permissions_code')
        )

    if "revoked_access_tokens" not in existing:
        op.create_table('revoked_access_tokens',
        sa.Column('jti', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('session_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('expires_at', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('revoked_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('reason', sa.String(length=40), nullable=False),
        sa.PrimaryKeyConstraint('jti')
        )
        op.create_index('IX_revoked_access_tokens_expiry', 'revoked_access_tokens', ['expires_at'], unique=False)

    if "roles" not in existing:
        op.create_table('roles',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('code', sa.String(length=50), nullable=False),
        sa.Column('name', sa.Unicode(length=100), nullable=False),
        sa.Column('scope', sa.String(length=20), nullable=False),
        sa.Column('is_system', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("scope IN ('platform','provider','patient')", name='CK_roles_scope'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('code', name='UQ_roles_code')
        )

    if "patient_accounts" not in existing:
        op.create_table('patient_accounts',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('login_identifier_hash', sa.String(length=64), nullable=False),
        sa.Column('password_hash', sa.String(length=255), nullable=False),
        sa.Column('identity_state', sa.String(length=30), server_default=sa.text("'unverified'"), nullable=False),
        sa.Column('identity_verified_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('identity_verification_method', sa.String(length=40), nullable=True),
        sa.Column('failed_login_count', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('locked_until', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('last_login_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("identity_state IN ('unverified','contact_verified','identity_verified','suspended')", name='CK_patient_accounts_identity_state'),
        sa.CheckConstraint('failed_login_count >= 0', name='CK_patient_accounts_failed_logins'),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], name='FK_patient_accounts_patient'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('login_identifier_hash', name='UQ_patient_accounts_login'),
        sa.UniqueConstraint('patient_id', name='UQ_patient_accounts_patient')
        )

    if "patient_contacts" not in existing:
        op.create_table('patient_contacts',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('contact_type', sa.String(length=10), nullable=False),
        sa.Column('value_hash', sa.String(length=64), nullable=False),
        sa.Column('value_encrypted', mssql.VARBINARY('max'), nullable=False),
        sa.Column('value_masked', sa.Unicode(length=60), nullable=False),
        sa.Column('is_verified', sa.Boolean(), server_default=sa.text('0'), nullable=False),
        sa.Column('verified_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('is_preferred', sa.Boolean(), server_default=sa.text('0'), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("contact_type IN ('phone','email')", name='CK_patient_contacts_type'),
        sa.CheckConstraint('(is_verified = 1 AND verified_at IS NOT NULL) OR (is_verified = 0 AND verified_at IS NULL)', name='CK_patient_contacts_verified'),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], name='FK_patient_contacts_patient'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('patient_id', 'contact_type', 'value_hash', name='UQ_patient_contacts_value')
        )
        op.create_index('IX_patient_contacts_lookup', 'patient_contacts', ['contact_type', 'value_hash'], unique=False)

    if "patient_emergency_contacts" not in existing:
        op.create_table('patient_emergency_contacts',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('full_name', sa.Unicode(length=150), nullable=False),
        sa.Column('relationship', sa.Unicode(length=60), nullable=True),
        sa.Column('phone_encrypted', mssql.VARBINARY('max'), nullable=False),
        sa.Column('phone_masked', sa.Unicode(length=40), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], name='FK_patient_emergency_contacts_patient'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_patient_emergency_contacts_patient', 'patient_emergency_contacts', ['patient_id'], unique=False)

    if "patient_identifiers" not in existing:
        op.create_table('patient_identifiers',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('identifier_type', sa.String(length=20), nullable=False),
        sa.Column('issuing_country', sa.String(length=2), server_default=sa.text("'EG'"), nullable=False),
        sa.Column('value_hash', sa.String(length=64), nullable=False),
        sa.Column('value_encrypted', mssql.VARBINARY('max'), nullable=False),
        sa.Column('value_last4', sa.String(length=4), nullable=False),
        sa.Column('is_primary', sa.Boolean(), server_default=sa.text('0'), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("identifier_type IN ('national_id','passport','residence_card')", name='CK_patient_identifiers_type'),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], name='FK_patient_identifiers_patient'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('identifier_type', 'issuing_country', 'value_hash', name='UQ_patient_identifiers_value')
        )
        op.create_index('IX_patient_identifiers_patient', 'patient_identifiers', ['patient_id'], unique=False)

    if "role_permissions" not in existing:
        op.create_table('role_permissions',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('role_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('permission_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.ForeignKeyConstraint(['permission_id'], ['permissions.id'], name='FK_role_permissions_permission'),
        sa.ForeignKeyConstraint(['role_id'], ['roles.id'], name='FK_role_permissions_role'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('role_id', 'permission_id', name='UQ_role_permissions_pair')
        )

    if "user_role_assignments" not in existing:
        op.create_table('user_role_assignments',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('role_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('assigned_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('revoked_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('revoked_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], name='FK_user_role_assignments_provider'),
        sa.ForeignKeyConstraint(['role_id'], ['roles.id'], name='FK_user_role_assignments_role'),
        sa.ForeignKeyConstraint(['user_id'], ['user_accounts.id'], name='FK_user_role_assignments_user'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_user_role_assignments_provider', 'user_role_assignments', ['provider_id', 'role_id'], unique=False)
        op.create_index('UX_user_role_assignments_active', 'user_role_assignments', ['user_id', 'role_id', 'provider_id'], unique=True, mssql_where=sa.text('revoked_at IS NULL'), sqlite_where=sa.text('revoked_at IS NULL'))

    if "identity_verification_tokens" not in existing:
        op.create_table('identity_verification_tokens',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('purpose', sa.String(length=30), nullable=False),
        sa.Column('patient_account_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('contact_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('code_hash', sa.String(length=64), nullable=False),
        sa.Column('attempts', sa.Integer(), server_default=sa.text('0'), nullable=False),
        sa.Column('max_attempts', sa.Integer(), server_default=sa.text('5'), nullable=False),
        sa.Column('expires_at', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('consumed_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("purpose IN ('contact_verification','password_reset','identity_verification')", name='CK_identity_verification_tokens_purpose'),
        sa.CheckConstraint('(patient_account_id IS NOT NULL AND user_id IS NULL) OR (patient_account_id IS NULL AND user_id IS NOT NULL)', name='CK_identity_verification_tokens_subject'),
        sa.CheckConstraint('attempts >= 0 AND attempts <= max_attempts', name='CK_identity_verification_tokens_attempts'),
        sa.ForeignKeyConstraint(['contact_id'], ['patient_contacts.id'], name='FK_identity_verification_tokens_contact'),
        sa.ForeignKeyConstraint(['patient_account_id'], ['patient_accounts.id'], name='FK_identity_verification_tokens_account'),
        sa.ForeignKeyConstraint(['user_id'], ['user_accounts.id'], name='FK_identity_verification_tokens_user'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_identity_verification_tokens_account', 'identity_verification_tokens', ['patient_account_id', 'purpose', 'created_at'], unique=False)

    if "user_mfa_factors" not in existing:
        op.create_table('user_mfa_factors',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('patient_account_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('factor_type', sa.String(length=10), server_default=sa.text("'totp'"), nullable=False),
        sa.Column('secret_encrypted', mssql.VARBINARY('max'), nullable=False),
        sa.Column('confirmed_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('last_used_step', sa.BigInteger(), nullable=True),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("factor_type IN ('totp')", name='CK_user_mfa_factors_type'),
        sa.CheckConstraint('(user_id IS NOT NULL AND patient_account_id IS NULL) OR (user_id IS NULL AND patient_account_id IS NOT NULL)', name='CK_user_mfa_factors_subject'),
        sa.ForeignKeyConstraint(['patient_account_id'], ['patient_accounts.id'], name='FK_user_mfa_factors_patient_account'),
        sa.ForeignKeyConstraint(['user_id'], ['user_accounts.id'], name='FK_user_mfa_factors_user'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('UX_user_mfa_factors_user_active', 'user_mfa_factors', ['user_id', 'factor_type'], unique=True, mssql_where=sa.text('is_active = 1 AND user_id IS NOT NULL'), sqlite_where=sa.text('is_active = 1 AND user_id IS NOT NULL'))

    if "provider_invitations" not in existing:
        op.create_table('provider_invitations',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('kind', sa.String(length=20), nullable=False),
        sa.Column('invited_email', sa.Unicode(length=255), nullable=False),
        sa.Column('role', sa.String(length=30), nullable=False),
        sa.Column('doctor_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('branch_ids_json', sa.Unicode(length=2000), nullable=True),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=20), server_default=sa.text("'pending'"), nullable=False),
        sa.Column('invited_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('accepted_user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('accepted_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('expires_at', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.CheckConstraint("(status = 'accepted' AND accepted_at IS NOT NULL AND accepted_user_id IS NOT NULL) OR (status <> 'accepted' AND accepted_at IS NULL)", name='CK_provider_invitations_accepted'),
        sa.CheckConstraint("kind IN ('provider_admin','staff')", name='CK_provider_invitations_kind'),
        sa.CheckConstraint("role <> 'doctor' OR doctor_id IS NOT NULL", name='CK_provider_invitations_doctor'),
        sa.CheckConstraint("role IN ('provider_admin','doctor','receptionist','lab_staff')", name='CK_provider_invitations_role'),
        sa.CheckConstraint("status IN ('pending','accepted','revoked','expired')", name='CK_provider_invitations_status'),
        sa.CheckConstraint('expires_at > created_at', name='CK_provider_invitations_expiry'),
        sa.ForeignKeyConstraint(['accepted_user_id'], ['user_accounts.id'], name='FK_provider_invitations_accepted_user'),
        sa.ForeignKeyConstraint(['doctor_id', 'provider_id'], ['doctors.id', 'doctors.provider_id'], name='FK_provider_invitations_doctor'),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], name='FK_provider_invitations_provider'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash', name='UQ_provider_invitations_token')
        )
        op.create_index('IX_provider_invitations_provider', 'provider_invitations', ['provider_id', 'status'], unique=False)

    if "break_glass_events" not in existing:
        op.create_table('break_glass_events',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('membership_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('patient_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('owner_provider_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('scope', sa.String(length=20), nullable=False),
        sa.Column('reason_code', sa.String(length=40), nullable=False),
        sa.Column('reason_text', sa.Unicode(length=500), nullable=False),
        sa.Column('started_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('expires_at', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('ended_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('review_status', sa.String(length=20), server_default=sa.text("'pending_review'"), nullable=False),
        sa.Column('reviewed_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('reviewed_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('review_note', sa.Unicode(length=500), nullable=True),
        sa.CheckConstraint("(review_status = 'pending_review' AND reviewed_at IS NULL) OR (review_status <> 'pending_review' AND reviewed_at IS NOT NULL AND reviewed_by_user_id IS NOT NULL)", name='CK_break_glass_events_reviewed'),
        sa.CheckConstraint("review_status IN ('pending_review','justified','unjustified')", name='CK_break_glass_events_review'),
        sa.CheckConstraint("scope IN ('history_only','reports_only','full_record')", name='CK_break_glass_events_scope'),
        sa.CheckConstraint('LEN(LTRIM(RTRIM(reason_text))) >= 10', name='CK_break_glass_events_reason'),
        sa.CheckConstraint('expires_at > started_at', name='CK_break_glass_events_expiry'),
        sa.ForeignKeyConstraint(['membership_id', 'user_id', 'provider_id'], ['provider_memberships.id', 'provider_memberships.user_id', 'provider_memberships.provider_id'], name='FK_break_glass_events_membership'),
        sa.ForeignKeyConstraint(['owner_provider_id'], ['providers.id'], name='FK_break_glass_events_owner_provider'),
        sa.ForeignKeyConstraint(['patient_id'], ['patients.id'], name='FK_break_glass_events_patient'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_break_glass_events_actor', 'break_glass_events', ['membership_id', 'patient_id', 'expires_at'], unique=False)
        op.create_index('IX_break_glass_events_review', 'break_glass_events', ['provider_id', 'review_status', 'started_at'], unique=False)

    if "staff_branch_assignments" not in existing:
        op.create_table('staff_branch_assignments',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('membership_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('branch_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('is_active', sa.Boolean(), server_default=sa.text('1'), nullable=False),
        sa.Column('created_by_user_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('updated_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.ForeignKeyConstraint(['branch_id', 'provider_id'], ['branches.id', 'branches.provider_id'], name='FK_staff_branch_assignments_branch'),
        sa.ForeignKeyConstraint(['membership_id', 'user_id', 'provider_id'], ['provider_memberships.id', 'provider_memberships.user_id', 'provider_memberships.provider_id'], name='FK_staff_branch_assignments_membership'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('membership_id', 'branch_id', name='UQ_staff_branch_assignments_pair')
        )
        op.create_index('IX_staff_branch_assignments_membership', 'staff_branch_assignments', ['membership_id', 'is_active'], unique=False)

    if "user_sessions" not in existing:
        op.create_table('user_sessions',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('subject_type', sa.String(length=10), nullable=False),
        sa.Column('user_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('membership_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('provider_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('patient_account_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.Column('mfa_verified', sa.Boolean(), server_default=sa.text('0'), nullable=False),
        sa.Column('created_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('last_seen_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('expires_at', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('revoked_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('revoke_reason', sa.String(length=40), nullable=True),
        sa.CheckConstraint("(subject_type = 'staff' AND user_id IS NOT NULL AND membership_id IS NOT NULL AND provider_id IS NOT NULL AND patient_account_id IS NULL) OR (subject_type = 'patient' AND patient_account_id IS NOT NULL AND user_id IS NULL AND membership_id IS NULL)", name='CK_user_sessions_subject'),
        sa.CheckConstraint("subject_type IN ('staff','patient')", name='CK_user_sessions_subject_type'),
        sa.CheckConstraint('expires_at > created_at', name='CK_user_sessions_expiry'),
        sa.ForeignKeyConstraint(['membership_id'], ['provider_memberships.id'], name='FK_user_sessions_membership'),
        sa.ForeignKeyConstraint(['patient_account_id'], ['patient_accounts.id'], name='FK_user_sessions_patient_account'),
        sa.ForeignKeyConstraint(['provider_id'], ['providers.id'], name='FK_user_sessions_provider'),
        sa.ForeignKeyConstraint(['user_id'], ['user_accounts.id'], name='FK_user_sessions_user'),
        sa.PrimaryKeyConstraint('id')
        )
        op.create_index('IX_user_sessions_patient_account', 'user_sessions', ['patient_account_id', 'revoked_at'], unique=False)
        op.create_index('IX_user_sessions_user', 'user_sessions', ['user_id', 'revoked_at'], unique=False)

    if "refresh_tokens" not in existing:
        op.create_table('refresh_tokens',
        sa.Column('id', mssql.UNIQUEIDENTIFIER(), server_default=sa.text('NEWID()'), nullable=False),
        sa.Column('session_id', mssql.UNIQUEIDENTIFIER(), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('issued_at', mssql.DATETIMEOFFSET(), server_default=sa.text('SYSUTCDATETIME()'), nullable=False),
        sa.Column('expires_at', mssql.DATETIMEOFFSET(), nullable=False),
        sa.Column('used_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('revoked_at', mssql.DATETIMEOFFSET(), nullable=True),
        sa.Column('replaced_by_id', mssql.UNIQUEIDENTIFIER(), nullable=True),
        sa.CheckConstraint('expires_at > issued_at', name='CK_refresh_tokens_expiry'),
        sa.ForeignKeyConstraint(['replaced_by_id'], ['refresh_tokens.id'], name='FK_refresh_tokens_replaced_by'),
        sa.ForeignKeyConstraint(['session_id'], ['user_sessions.id'], name='FK_refresh_tokens_session'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('token_hash', name='UQ_refresh_tokens_hash')
        )
        op.create_index('IX_refresh_tokens_session', 'refresh_tokens', ['session_id'], unique=False)


    # ---- providers: one status lifecycle (gap analysis 4.1), derived from the existing flags.
    _add_column("providers", sa.Column("lifecycle_status", sa.String(length=30), server_default=sa.text("'active'"), nullable=False))
    op.execute(
        "UPDATE providers SET lifecycle_status = CASE "
        "WHEN is_active = 0 THEN 'suspended' "
        "WHEN verification_status = 'verified' THEN 'active' "
        "ELSE 'pending_verification' END"
    )
    _create_check(
        "providers",
        "CK_providers_lifecycle_status",
        "lifecycle_status IN ('draft','pending_verification','active','suspended','archived')",
    )
    _add_column("provider_status_history", sa.Column("from_status", sa.String(length=30), nullable=True))
    _add_column("provider_status_history", sa.Column("to_status", sa.String(length=30), nullable=True))

    # ---- provider relationships: pending/suspended states, validity window, composite key target.
    _replace_check(
        "provider_relationships",
        "ck_provider_relationships_status",
        "status IN ('pending', 'active', 'suspended', 'revoked')",
    )
    _add_column("provider_relationships", sa.Column("valid_from", mssql.DATETIMEOFFSET(), nullable=True))
    _add_column("provider_relationships", sa.Column("valid_to", mssql.DATETIMEOFFSET(), nullable=True))
    _create_check(
        "provider_relationships",
        "ck_provider_relationships_validity",
        "valid_to IS NULL OR valid_from IS NULL OR valid_to > valid_from",
    )
    if _offline() or not _object_exists("UQ_provider_relationships_id_source_target"):
        op.create_unique_constraint(
            "UQ_provider_relationships_id_source_target",
            "provider_relationships",
            ["id", "provider_id", "related_provider_id"],
        )

    # ---- generalized consent (gap analysis 4.2).
    _replace_check(
        "patient_consents",
        "ck_patient_consents_type",
        "consent_type IN ('outbound_voice_call','cross_provider_sharing','report_notification','data_processing')",
    )
    _add_column("patient_consents", sa.Column("purpose", sa.String(length=60), nullable=True))
    _add_column("patient_consents", sa.Column("scope", sa.String(length=20), server_default=sa.text("'provider'"), nullable=False))
    _add_column("patient_consents", sa.Column("valid_from", mssql.DATETIMEOFFSET(), nullable=True))
    _add_column("patient_consents", sa.Column("valid_to", mssql.DATETIMEOFFSET(), nullable=True))
    _create_check("patient_consents", "ck_patient_consents_scope", "scope IN ('provider','network')")
    _create_check(
        "patient_consents",
        "ck_patient_consents_validity",
        "valid_to IS NULL OR valid_from IS NULL OR valid_to > valid_from",
    )

    # ---- access grants: purpose, consent, grantee user, actor provenance (gap analysis 4.2).
    _add_column("patient_access_grants", sa.Column("purpose", sa.String(length=30), server_default=sa.text("'treatment'"), nullable=False))
    _add_column("patient_access_grants", sa.Column("consent_id", mssql.UNIQUEIDENTIFIER(), nullable=True))
    _add_column("patient_access_grants", sa.Column("grantee_user_id", mssql.UNIQUEIDENTIFIER(), nullable=True))
    _add_column("patient_access_grants", sa.Column("granted_by_user_id", mssql.UNIQUEIDENTIFIER(), nullable=True))
    _add_column("patient_access_grants", sa.Column("granted_by_patient_account_id", mssql.UNIQUEIDENTIFIER(), nullable=True))
    _add_column("patient_access_grants", sa.Column("revoked_by", sa.String(length=20), nullable=True))
    _create_check(
        "patient_access_grants",
        "CK_patient_access_grants_purpose",
        "purpose IN ('treatment','referral_results','second_opinion','continuity_of_care','emergency','patient_request')",
    )
    if _offline() or not _object_exists("FK_patient_access_grants_consent"):
        op.create_foreign_key(
            "FK_patient_access_grants_consent", "patient_access_grants", "patient_consents", ["consent_id"], ["id"]
        )
    if _offline() or not _object_exists("FK_patient_access_grants_grantee_user"):
        op.create_foreign_key(
            "FK_patient_access_grants_grantee_user", "patient_access_grants", "user_accounts", ["grantee_user_id"], ["id"]
        )

    # ---- audit log WP-3 columns, every actor type, tamper-evident chain (gap analysis 4.8).
    _drop_index("staff_audit_logs", "ix_staff_audit_logs_user_created")
    op.alter_column("staff_audit_logs", "user_id", existing_type=mssql.UNIQUEIDENTIFIER(), nullable=True)
    op.alter_column("staff_audit_logs", "membership_id", existing_type=mssql.UNIQUEIDENTIFIER(), nullable=True)
    op.create_index("ix_staff_audit_logs_user_created", "staff_audit_logs", ["user_id", "created_at"], unique=False)
    _add_column("staff_audit_logs", sa.Column("actor_type", sa.String(length=20), server_default=sa.text("'staff'"), nullable=False))
    for name, type_ in (
        ("patient_account_id", mssql.UNIQUEIDENTIFIER()),
        ("service_name", sa.String(length=50)),
        ("purpose", sa.String(length=40)),
        ("branch_id", mssql.UNIQUEIDENTIFIER()),
        ("correlation_id", sa.String(length=64)),
        ("reason_code", sa.String(length=60)),
        ("access_basis", sa.String(length=30)),
        ("grant_id", mssql.UNIQUEIDENTIFIER()),
        ("chain_seq", sa.BigInteger()),
        ("prev_hash", sa.String(length=64)),
        ("row_hash", sa.String(length=64)),
    ):
        _add_column("staff_audit_logs", sa.Column(name, type_, nullable=True))
    _create_check(
        "staff_audit_logs",
        "ck_staff_audit_logs_actor_type",
        "actor_type IN ('staff','patient','service','platform_admin','system')",
    )
    _create_check(
        "staff_audit_logs",
        "ck_staff_audit_logs_staff_actor",
        "actor_type <> 'staff' OR (user_id IS NOT NULL AND membership_id IS NOT NULL)",
    )
    _create_check(
        "staff_audit_logs", "ck_staff_audit_logs_patient_actor", "actor_type <> 'patient' OR patient_account_id IS NOT NULL"
    )
    if _offline() or not _object_exists("ix_staff_audit_logs_chain"):
        op.create_index("ix_staff_audit_logs_chain", "staff_audit_logs", ["provider_id", "chain_seq"], unique=False)
    if _offline() or not _object_exists("ix_staff_audit_logs_correlation"):
        op.create_index("ix_staff_audit_logs_correlation", "staff_audit_logs", ["correlation_id"], unique=False)

    # ---- gap analysis 4.9: encounters(patient_id, provider_id, started_at).
    if _offline() or not _object_exists("IX_ehr_encounters_patient_provider_started"):
        op.create_index(
            "IX_ehr_encounters_patient_provider_started", "ehr_encounters", ["patient_id", "provider_id", "started_at"], unique=False
        )

    # ---- copy existing national IDs into patient_identifiers (non-destructive, idempotent).
    op.execute(
        "INSERT INTO patient_identifiers (id, patient_id, identifier_type, issuing_country, value_hash, "
        "value_encrypted, value_last4, is_primary, created_at) "
        "SELECT NEWID(), p.id, 'national_id', 'EG', p.national_id_hash, p.national_id_encrypted, "
        "p.national_id_last4, 1, SYSUTCDATETIME() FROM patients p "
        "WHERE p.national_id_hash IS NOT NULL AND p.national_id_encrypted IS NOT NULL AND p.national_id_last4 IS NOT NULL "
        "AND NOT EXISTS (SELECT 1 FROM patient_identifiers i WHERE i.identifier_type = 'national_id' "
        "AND i.issuing_country = 'EG' AND i.value_hash = p.national_id_hash)"
    )

    # Seed roles and permissions (deterministic ids; idempotent).
    op.execute("IF NOT EXISTS (SELECT 1 FROM roles WHERE code = 'super_admin') INSERT INTO roles (id, code, name, scope, is_system, created_at) VALUES ('d27b7c29-4517-5b0c-85ae-122c2e8319d3', 'super_admin', N'Super Admin', 'platform', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM roles WHERE code = 'provider_admin') INSERT INTO roles (id, code, name, scope, is_system, created_at) VALUES ('e98eedc2-f0d6-5211-bc07-b80bda849f60', 'provider_admin', N'Provider administrator', 'provider', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM roles WHERE code = 'doctor') INSERT INTO roles (id, code, name, scope, is_system, created_at) VALUES ('d4dcef44-bad5-580c-81b4-b0afbd30ecd1', 'doctor', N'Doctor', 'provider', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM roles WHERE code = 'receptionist') INSERT INTO roles (id, code, name, scope, is_system, created_at) VALUES ('f5c93b79-22b3-51a2-b6e3-2a26b39f816d', 'receptionist', N'Receptionist', 'provider', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM roles WHERE code = 'lab_staff') INSERT INTO roles (id, code, name, scope, is_system, created_at) VALUES ('bf00892b-f263-5651-a5f3-8abcc6cf2e43', 'lab_staff', N'Laboratory staff', 'provider', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM roles WHERE code = 'diagnostic_reviewer') INSERT INTO roles (id, code, name, scope, is_system, created_at) VALUES ('76711d2f-2434-5684-8e47-5ef601bc0e5b', 'diagnostic_reviewer', N'Qualified diagnostic reviewer', 'provider', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM roles WHERE code = 'patient') INSERT INTO roles (id, code, name, scope, is_system, created_at) VALUES ('84eeceb4-0ef4-5f2b-ae22-ddd76e86f97e', 'patient', N'Patient', 'patient', 1, SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'provider.manage') INSERT INTO permissions (id, code, description, created_at) VALUES ('8a1bcde6-f670-58c4-b354-edf846ef4e6a', 'provider.manage', N'Create, activate and suspend providers (platform).', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'patient.directory.read') INSERT INTO permissions (id, code, description, created_at) VALUES ('f5f4c566-3669-512e-be77-d29fc468bec9', 'patient.directory.read', N'Search this provider''s patient directory.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'patient.chart.read') INSERT INTO permissions (id, code, description, created_at) VALUES ('804b4519-78e4-54ee-aed9-6ccf1952a751', 'patient.chart.read', N'Read a patient''s chart under the authorization engine.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'patient.chart.write') INSERT INTO permissions (id, code, description, created_at) VALUES ('2ad82d49-58fd-5bdd-aa7c-9737aa481d9a', 'patient.chart.write', N'Record clinical data for a patient in care.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'clinical_note.write') INSERT INTO permissions (id, code, description, created_at) VALUES ('50664c67-0b2c-5351-b33f-37580741303c', 'clinical_note.write', N'Write clinical notes.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'clinical_note.sign') INSERT INTO permissions (id, code, description, created_at) VALUES ('e9d243bc-e6e9-586f-929c-2ccae2290db2', 'clinical_note.sign', N'Sign own clinical notes (human clinicians only).', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'clinical_note.release') INSERT INTO permissions (id, code, description, created_at) VALUES ('25b01575-36e6-5095-8206-f0f1f3e501e2', 'clinical_note.release', N'Release a signed note to the patient portal.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'access_grant.manage') INSERT INTO permissions (id, code, description, created_at) VALUES ('32da9648-2593-528d-90b7-354612f3e93f', 'access_grant.manage', N'Create and revoke cross-provider access grants with patient consent.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'break_glass.invoke') INSERT INTO permissions (id, code, description, created_at) VALUES ('beef94e9-b61f-517e-bf9d-43a1a65959a5', 'break_glass.invoke', N'Start emergency access (reason, short expiry, review).', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'break_glass.review') INSERT INTO permissions (id, code, description, created_at) VALUES ('a4682f2f-bcbc-5129-a72f-a89a6cf4949c', 'break_glass.review', N'Review emergency access events.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'service_request.create') INSERT INTO permissions (id, code, description, created_at) VALUES ('c9f41eeb-ad3e-59f0-af2e-a514c4f9d5d0', 'service_request.create', N'Order a service for a patient in care.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'referral.create') INSERT INTO permissions (id, code, description, created_at) VALUES ('833ceaa4-9805-5aa6-a324-456028743b43', 'referral.create', N'Refer a service request to a partner provider.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'referral.receive') INSERT INTO permissions (id, code, description, created_at) VALUES ('48481485-4482-5e2d-85dd-4db7f3fa6f6b', 'referral.receive', N'Accept or reject incoming referrals.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'lab_order.process') INSERT INTO permissions (id, code, description, created_at) VALUES ('8836d84c-d378-5c66-be7a-3729fbe2936b', 'lab_order.process', N'Process authorized laboratory and imaging orders.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'specimen.collect') INSERT INTO permissions (id, code, description, created_at) VALUES ('70e71a5c-7f8c-54ba-ac5d-899e2693dfdc', 'specimen.collect', N'Record specimen collection.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'lab_result.enter') INSERT INTO permissions (id, code, description, created_at) VALUES ('e3695eff-f97b-596a-bb3e-48c51a170ada', 'lab_result.enter', N'Enter structured results as drafts.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'diagnostic_report.read') INSERT INTO permissions (id, code, description, created_at) VALUES ('9a1c32e4-65f0-584a-808f-264e8ccf73bd', 'diagnostic_report.read', N'Read diagnostic reports within scope.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'diagnostic_report.submit') INSERT INTO permissions (id, code, description, created_at) VALUES ('2b88a6dd-e0b3-5a5f-bc8e-b12b3e6dfe4f', 'diagnostic_report.submit', N'Submit a draft report for review.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'diagnostic_report.amend') INSERT INTO permissions (id, code, description, created_at) VALUES ('4f0c1f3c-3b82-520a-9712-ea2f769adaa8', 'diagnostic_report.amend', N'Start an amendment of a released report.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'diagnostic_report.review') INSERT INTO permissions (id, code, description, created_at) VALUES ('3106a2c3-69ff-5368-a186-ab7e091dbdbe', 'diagnostic_report.review', N'Approve or reject a report revision.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'diagnostic_report.release') INSERT INTO permissions (id, code, description, created_at) VALUES ('51de2263-39dd-554f-af78-e6f7281b382c', 'diagnostic_report.release', N'Release an approved report revision.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'service_agreement.manage') INSERT INTO permissions (id, code, description, created_at) VALUES ('8b080a31-96c7-545c-9885-f6b0d75bcd16', 'service_agreement.manage', N'Create and activate provider service agreements.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'staff.invite') INSERT INTO permissions (id, code, description, created_at) VALUES ('7331ad40-2429-5c46-bca1-9a90d041f313', 'staff.invite', N'Invite staff members.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'staff.branch_assign') INSERT INTO permissions (id, code, description, created_at) VALUES ('81dcf8f9-12b4-551f-b805-e86789125767', 'staff.branch_assign', N'Assign staff to branches.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'role.assign') INSERT INTO permissions (id, code, description, created_at) VALUES ('48210271-fb6f-5337-ba8a-772a29287297', 'role.assign', N'Assign provider-scoped roles.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'provider.settings.manage') INSERT INTO permissions (id, code, description, created_at) VALUES ('656053f2-141e-59b7-b4e4-bc91f51e04d0', 'provider.settings.manage', N'Manage provider settings and integrations.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'consultation.manage') INSERT INTO permissions (id, code, description, created_at) VALUES ('4ff27137-0245-5623-af8b-659f51d7e0cc', 'consultation.manage', N'Run consultations and transcripts.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'soap.review') INSERT INTO permissions (id, code, description, created_at) VALUES ('8a53a356-0725-591d-b3d9-b76f2edbad6d', 'soap.review', N'Review AI-assisted SOAP drafts.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'audit.read') INSERT INTO permissions (id, code, description, created_at) VALUES ('fe2246fc-4e54-53da-9766-e38c5ee20d42', 'audit.read', N'Read audit logs.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'ops.monitor') INSERT INTO permissions (id, code, description, created_at) VALUES ('4e6930b1-c105-567a-8c65-f72d6b146a52', 'ops.monitor', N'Read queue, retry and dead-letter monitoring.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'fhir.read') INSERT INTO permissions (id, code, description, created_at) VALUES ('7b48b0f5-2755-59cb-9d4a-5331b8ab5943', 'fhir.read', N'Read through the FHIR R4 API within scope.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'compliance.manage') INSERT INTO permissions (id, code, description, created_at) VALUES ('f9075bdb-6afd-59e6-9c2d-9c62dd54de4e', 'compliance.manage', N'Process data-subject requests and retention policies.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'patient.portal') INSERT INTO permissions (id, code, description, created_at) VALUES ('8e83054c-3eb0-5cc8-90e2-f73fde59a877', 'patient.portal', N'Use the patient portal for own records.', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd27b7c29-4517-5b0c-85ae-122c2e8319d3' AND permission_id = '8a1bcde6-f670-58c4-b354-edf846ef4e6a') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('49f60506-d663-5b1f-adad-d99f48a9d1e1', 'd27b7c29-4517-5b0c-85ae-122c2e8319d3', '8a1bcde6-f670-58c4-b354-edf846ef4e6a', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd27b7c29-4517-5b0c-85ae-122c2e8319d3' AND permission_id = '4e6930b1-c105-567a-8c65-f72d6b146a52') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('57d69ef9-e006-5775-8b88-76c91de40e8f', 'd27b7c29-4517-5b0c-85ae-122c2e8319d3', '4e6930b1-c105-567a-8c65-f72d6b146a52', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd27b7c29-4517-5b0c-85ae-122c2e8319d3' AND permission_id = 'f9075bdb-6afd-59e6-9c2d-9c62dd54de4e') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('3de26abb-c775-5dd3-848f-e5d6cfe05d56', 'd27b7c29-4517-5b0c-85ae-122c2e8319d3', 'f9075bdb-6afd-59e6-9c2d-9c62dd54de4e', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd27b7c29-4517-5b0c-85ae-122c2e8319d3' AND permission_id = 'fe2246fc-4e54-53da-9766-e38c5ee20d42') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('f196b4d6-012b-5339-a59c-32c9ee551172', 'd27b7c29-4517-5b0c-85ae-122c2e8319d3', 'fe2246fc-4e54-53da-9766-e38c5ee20d42', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = 'f5f4c566-3669-512e-be77-d29fc468bec9') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('2a49e4c6-6243-53fb-9f96-c40c3336c033', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', 'f5f4c566-3669-512e-be77-d29fc468bec9', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = '32da9648-2593-528d-90b7-354612f3e93f') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('d82294c3-9c78-561d-8a37-d3fcfed55e97', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', '32da9648-2593-528d-90b7-354612f3e93f', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = 'a4682f2f-bcbc-5129-a72f-a89a6cf4949c') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('91c97253-9975-5dcb-99df-25ff13b086fd', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', 'a4682f2f-bcbc-5129-a72f-a89a6cf4949c', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = '8b080a31-96c7-545c-9885-f6b0d75bcd16') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('3d3f0094-b235-5e54-8e5b-0fb741cf0d49', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', '8b080a31-96c7-545c-9885-f6b0d75bcd16', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = '7331ad40-2429-5c46-bca1-9a90d041f313') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('8a94fb1c-934c-53ce-8e7b-d0f7cbe02eaf', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', '7331ad40-2429-5c46-bca1-9a90d041f313', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = '81dcf8f9-12b4-551f-b805-e86789125767') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('df82a450-278b-54f4-98d0-f65f9824f5ca', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', '81dcf8f9-12b4-551f-b805-e86789125767', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = '48210271-fb6f-5337-ba8a-772a29287297') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('0823de40-3de2-5575-9b19-a982ed0d7ab9', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', '48210271-fb6f-5337-ba8a-772a29287297', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = '656053f2-141e-59b7-b4e4-bc91f51e04d0') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('f9c61a69-f325-54c0-ae21-d6a3df363a26', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', '656053f2-141e-59b7-b4e4-bc91f51e04d0', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = 'fe2246fc-4e54-53da-9766-e38c5ee20d42') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('747337a4-fbed-5ea1-9f7e-cda5c5c7b8e4', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', 'fe2246fc-4e54-53da-9766-e38c5ee20d42', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = '4e6930b1-c105-567a-8c65-f72d6b146a52') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('2706c41c-1c28-5709-856e-aae0bb6907c1', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', '4e6930b1-c105-567a-8c65-f72d6b146a52', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = 'f9075bdb-6afd-59e6-9c2d-9c62dd54de4e') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('103c9de0-ca74-5ee6-8a32-c02c0bb60bf9', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', 'f9075bdb-6afd-59e6-9c2d-9c62dd54de4e', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '804b4519-78e4-54ee-aed9-6ccf1952a751') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('e2411052-a1ec-59ac-892c-55a355ddd921', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '804b4519-78e4-54ee-aed9-6ccf1952a751', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '2ad82d49-58fd-5bdd-aa7c-9737aa481d9a') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('29e3499d-c479-5f9f-8270-74dc440dbc0f', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '2ad82d49-58fd-5bdd-aa7c-9737aa481d9a', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '50664c67-0b2c-5351-b33f-37580741303c') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('cf97dbae-37a6-502d-a092-b0d6a6f8cc13', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '50664c67-0b2c-5351-b33f-37580741303c', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = 'e9d243bc-e6e9-586f-929c-2ccae2290db2') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('cc11fb0d-cd62-5862-b201-33612a285666', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', 'e9d243bc-e6e9-586f-929c-2ccae2290db2', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '25b01575-36e6-5095-8206-f0f1f3e501e2') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('f9ab36ce-8970-51c0-9a52-52a100b3e417', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '25b01575-36e6-5095-8206-f0f1f3e501e2', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '32da9648-2593-528d-90b7-354612f3e93f') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('cf161d1d-e448-5741-a0c9-769bcb2625d2', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '32da9648-2593-528d-90b7-354612f3e93f', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = 'beef94e9-b61f-517e-bf9d-43a1a65959a5') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('0d34064b-fcb0-51e9-8fd2-2b39fa522f79', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', 'beef94e9-b61f-517e-bf9d-43a1a65959a5', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = 'c9f41eeb-ad3e-59f0-af2e-a514c4f9d5d0') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('941a113e-9d4c-5c91-853b-da61149ddeed', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', 'c9f41eeb-ad3e-59f0-af2e-a514c4f9d5d0', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '833ceaa4-9805-5aa6-a324-456028743b43') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('2932b5b1-fc19-5ec3-bdec-0d5189fadff0', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '833ceaa4-9805-5aa6-a324-456028743b43', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '9a1c32e4-65f0-584a-808f-264e8ccf73bd') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('ec388217-8ebe-52d4-a27f-0cce4d45b48d', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '9a1c32e4-65f0-584a-808f-264e8ccf73bd', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '4ff27137-0245-5623-af8b-659f51d7e0cc') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('cbbbd2c7-7ebb-5572-b132-7e9c09eaff3d', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '4ff27137-0245-5623-af8b-659f51d7e0cc', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '8a53a356-0725-591d-b3d9-b76f2edbad6d') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('f6315088-41f2-5e03-ae91-8dee43a2e05d', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '8a53a356-0725-591d-b3d9-b76f2edbad6d', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '7b48b0f5-2755-59cb-9d4a-5331b8ab5943') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('444fd6e7-7607-56b8-bced-4f11d421c629', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '7b48b0f5-2755-59cb-9d4a-5331b8ab5943', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'f5c93b79-22b3-51a2-b6e3-2a26b39f816d' AND permission_id = 'f5f4c566-3669-512e-be77-d29fc468bec9') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('0f1362fc-070a-5d31-b3f6-ac6a7b9c4958', 'f5c93b79-22b3-51a2-b6e3-2a26b39f816d', 'f5f4c566-3669-512e-be77-d29fc468bec9', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'bf00892b-f263-5651-a5f3-8abcc6cf2e43' AND permission_id = '48481485-4482-5e2d-85dd-4db7f3fa6f6b') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('ec26704a-1515-5965-b572-197b765ade69', 'bf00892b-f263-5651-a5f3-8abcc6cf2e43', '48481485-4482-5e2d-85dd-4db7f3fa6f6b', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'bf00892b-f263-5651-a5f3-8abcc6cf2e43' AND permission_id = '8836d84c-d378-5c66-be7a-3729fbe2936b') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('20e6e59b-0fe8-57da-a5cc-defff49635de', 'bf00892b-f263-5651-a5f3-8abcc6cf2e43', '8836d84c-d378-5c66-be7a-3729fbe2936b', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'bf00892b-f263-5651-a5f3-8abcc6cf2e43' AND permission_id = '70e71a5c-7f8c-54ba-ac5d-899e2693dfdc') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('1710099f-a7c5-5647-8250-51125bcc2006', 'bf00892b-f263-5651-a5f3-8abcc6cf2e43', '70e71a5c-7f8c-54ba-ac5d-899e2693dfdc', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'bf00892b-f263-5651-a5f3-8abcc6cf2e43' AND permission_id = 'e3695eff-f97b-596a-bb3e-48c51a170ada') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('969724fc-49de-5bf0-8133-9f0612e26b5c', 'bf00892b-f263-5651-a5f3-8abcc6cf2e43', 'e3695eff-f97b-596a-bb3e-48c51a170ada', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'bf00892b-f263-5651-a5f3-8abcc6cf2e43' AND permission_id = '2b88a6dd-e0b3-5a5f-bc8e-b12b3e6dfe4f') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('43ce54c2-bd2e-57c8-918a-fcd9b224c8a0', 'bf00892b-f263-5651-a5f3-8abcc6cf2e43', '2b88a6dd-e0b3-5a5f-bc8e-b12b3e6dfe4f', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'bf00892b-f263-5651-a5f3-8abcc6cf2e43' AND permission_id = '4f0c1f3c-3b82-520a-9712-ea2f769adaa8') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('7652339c-53a0-52ec-b220-fe4791f1fff0', 'bf00892b-f263-5651-a5f3-8abcc6cf2e43', '4f0c1f3c-3b82-520a-9712-ea2f769adaa8', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'bf00892b-f263-5651-a5f3-8abcc6cf2e43' AND permission_id = '9a1c32e4-65f0-584a-808f-264e8ccf73bd') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('8348a68f-2624-542c-b93a-c020c01f66ae', 'bf00892b-f263-5651-a5f3-8abcc6cf2e43', '9a1c32e4-65f0-584a-808f-264e8ccf73bd', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = '76711d2f-2434-5684-8e47-5ef601bc0e5b' AND permission_id = '3106a2c3-69ff-5368-a186-ab7e091dbdbe') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('d1643ded-94d9-53ce-90d9-1242520c813e', '76711d2f-2434-5684-8e47-5ef601bc0e5b', '3106a2c3-69ff-5368-a186-ab7e091dbdbe', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = '76711d2f-2434-5684-8e47-5ef601bc0e5b' AND permission_id = '51de2263-39dd-554f-af78-e6f7281b382c') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('27b20606-cb87-5f3d-96c7-96214d1c0a75', '76711d2f-2434-5684-8e47-5ef601bc0e5b', '51de2263-39dd-554f-af78-e6f7281b382c', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = '76711d2f-2434-5684-8e47-5ef601bc0e5b' AND permission_id = '9a1c32e4-65f0-584a-808f-264e8ccf73bd') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('6b5961bc-bb41-5b5f-b64a-40285c8e5eef', '76711d2f-2434-5684-8e47-5ef601bc0e5b', '9a1c32e4-65f0-584a-808f-264e8ccf73bd', SYSUTCDATETIME())")
    op.execute("IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = '84eeceb4-0ef4-5f2b-ae22-ddd76e86f97e' AND permission_id = '8e83054c-3eb0-5cc8-90e2-f73fde59a877') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('88971deb-e608-5083-9c07-816d16e07832', '84eeceb4-0ef4-5f2b-ae22-ddd76e86f97e', '8e83054c-3eb0-5cc8-90e2-f73fde59a877', SYSUTCDATETIME())")


def downgrade() -> None:

    # Irreversible steps are refused instead of silently destroying data.
    _refuse_if(
        "SELECT 1 FROM staff_audit_logs WHERE actor_type <> 'staff'",
        "Downgrade refused: non-staff audit rows exist and staff_audit_logs.user_id cannot become NOT NULL again.",
    )
    _refuse_if(
        "SELECT 1 FROM patient_consents WHERE consent_type <> 'outbound_voice_call'",
        "Downgrade refused: generalized consent rows exist; export and remove them deliberately first.",
    )
    _refuse_if(
        "SELECT 1 FROM provider_relationships WHERE status NOT IN ('active','revoked')",
        "Downgrade refused: provider relationships use the new pending/suspended states.",
    )
    _drop_index("ehr_encounters", "IX_ehr_encounters_patient_provider_started")
    for name in ("ix_staff_audit_logs_chain", "ix_staff_audit_logs_correlation"):
        _drop_index("staff_audit_logs", name)
    for name in ("ck_staff_audit_logs_actor_type", "ck_staff_audit_logs_staff_actor", "ck_staff_audit_logs_patient_actor"):
        _drop_constraint("staff_audit_logs", name, "check")
    for name in (
        "actor_type", "patient_account_id", "service_name", "purpose", "branch_id", "correlation_id",
        "reason_code", "access_basis", "grant_id", "chain_seq", "prev_hash", "row_hash",
    ):
        _drop_column("staff_audit_logs", name)
    _drop_index("staff_audit_logs", "ix_staff_audit_logs_user_created")
    op.alter_column("staff_audit_logs", "user_id", existing_type=mssql.UNIQUEIDENTIFIER(), nullable=False)
    op.alter_column("staff_audit_logs", "membership_id", existing_type=mssql.UNIQUEIDENTIFIER(), nullable=False)
    op.create_index("ix_staff_audit_logs_user_created", "staff_audit_logs", ["user_id", "created_at"], unique=False)

    _drop_constraint("patient_access_grants", "FK_patient_access_grants_consent", "foreignkey")
    _drop_constraint("patient_access_grants", "FK_patient_access_grants_grantee_user", "foreignkey")
    _drop_constraint("patient_access_grants", "CK_patient_access_grants_purpose", "check")
    for name in ("purpose", "consent_id", "grantee_user_id", "granted_by_user_id", "granted_by_patient_account_id", "revoked_by"):
        _drop_column("patient_access_grants", name)

    _drop_constraint("patient_consents", "ck_patient_consents_scope", "check")
    _drop_constraint("patient_consents", "ck_patient_consents_validity", "check")
    for name in ("purpose", "scope", "valid_from", "valid_to"):
        _drop_column("patient_consents", name)
    _replace_check("patient_consents", "ck_patient_consents_type", "consent_type IN ('outbound_voice_call')")

    _drop_constraint("provider_relationships", "UQ_provider_relationships_id_source_target", "unique")
    _drop_constraint("provider_relationships", "ck_provider_relationships_validity", "check")
    _drop_column("provider_relationships", "valid_from")
    _drop_column("provider_relationships", "valid_to")
    _replace_check("provider_relationships", "ck_provider_relationships_status", "status IN ('active', 'revoked')")

    _drop_column("provider_status_history", "from_status")
    _drop_column("provider_status_history", "to_status")
    _drop_constraint("providers", "CK_providers_lifecycle_status", "check")
    _drop_column("providers", "lifecycle_status")
    _drop_tables(NEW_TABLES_DROP_ORDER)
