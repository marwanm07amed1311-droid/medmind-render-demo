"""P0.1 identity and authorization tables.

Patient accounts and verified contacts, protected identifiers, database-backed
RBAC (roles, permissions, assignments), sessions with rotating refresh tokens,
access-token revocation, MFA factors, staff branch assignments, invitations and
break-glass events. Sensitive values (phones, e-mails, identifiers, TOTP
secrets) are stored encrypted with a keyed blind index for lookup; none is
stored in clear except the masked display form.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    Unicode,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mssql import UNIQUEIDENTIFIER
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models._common import created_at, ts, updated_at, uuid_fk, uuid_pk

STAFF_ROLES = ("provider_admin", "doctor", "receptionist", "lab_staff")


class PatientAccount(Base):
    """A patient's portal login. One account per global patient record."""

    __tablename__ = "patient_accounts"
    __table_args__ = (
        CheckConstraint(
            "identity_state IN ('unverified','contact_verified','identity_verified','suspended')",
            name="CK_patient_accounts_identity_state",
        ),
        CheckConstraint("failed_login_count >= 0", name="CK_patient_accounts_failed_logins"),
        UniqueConstraint("patient_id", name="UQ_patient_accounts_patient"),
        UniqueConstraint("login_identifier_hash", name="UQ_patient_accounts_login"),
    )

    id: Mapped[UUID] = uuid_pk()
    patient_id: Mapped[UUID] = uuid_fk("patients.id", name="FK_patient_accounts_patient")
    login_identifier_hash: Mapped[str] = mapped_column(String(64))
    password_hash: Mapped[str] = mapped_column(String(255))
    identity_state: Mapped[str] = mapped_column(String(30), server_default=text("'unverified'"), default="unverified")
    identity_verified_at: Mapped[datetime | None] = ts()
    identity_verification_method: Mapped[str | None] = mapped_column(String(40))
    failed_login_count: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    locked_until: Mapped[datetime | None] = ts()
    last_login_at: Mapped[datetime | None] = ts()
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("1"), default=True)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class PatientContact(Base):
    """A phone number or e-mail of a patient. Only verified contacts receive messages."""

    __tablename__ = "patient_contacts"
    __table_args__ = (
        CheckConstraint("contact_type IN ('phone','email')", name="CK_patient_contacts_type"),
        CheckConstraint(
            "(is_verified = 1 AND verified_at IS NOT NULL) OR (is_verified = 0 AND verified_at IS NULL)",
            name="CK_patient_contacts_verified",
        ),
        UniqueConstraint("patient_id", "contact_type", "value_hash", name="UQ_patient_contacts_value"),
        Index("IX_patient_contacts_lookup", "contact_type", "value_hash"),
    )

    id: Mapped[UUID] = uuid_pk()
    patient_id: Mapped[UUID] = uuid_fk("patients.id", name="FK_patient_contacts_patient")
    contact_type: Mapped[str] = mapped_column(String(10))
    value_hash: Mapped[str] = mapped_column(String(64))
    value_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    value_masked: Mapped[str] = mapped_column(Unicode(60))
    is_verified: Mapped[bool] = mapped_column(Boolean, server_default=text("0"), default=False)
    verified_at: Mapped[datetime | None] = ts()
    is_preferred: Mapped[bool] = mapped_column(Boolean, server_default=text("0"), default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("1"), default=True)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class PatientEmergencyContact(Base):
    __tablename__ = "patient_emergency_contacts"
    __table_args__ = (Index("IX_patient_emergency_contacts_patient", "patient_id"),)

    id: Mapped[UUID] = uuid_pk()
    patient_id: Mapped[UUID] = uuid_fk("patients.id", name="FK_patient_emergency_contacts_patient")
    full_name: Mapped[str] = mapped_column(Unicode(150))
    relationship: Mapped[str | None] = mapped_column(Unicode(60))
    phone_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    phone_masked: Mapped[str] = mapped_column(Unicode(40))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class PatientIdentifier(Base):
    """A government identifier, encrypted, with a keyed blind index for exact lookup.

    National IDs keep the existing hash (patients.national_id_hash) so that both
    lookups agree; the migration copies the existing values here.
    """

    __tablename__ = "patient_identifiers"
    __table_args__ = (
        CheckConstraint(
            "identifier_type IN ('national_id','passport','residence_card')",
            name="CK_patient_identifiers_type",
        ),
        UniqueConstraint("identifier_type", "issuing_country", "value_hash", name="UQ_patient_identifiers_value"),
        Index("IX_patient_identifiers_patient", "patient_id"),
    )

    id: Mapped[UUID] = uuid_pk()
    patient_id: Mapped[UUID] = uuid_fk("patients.id", name="FK_patient_identifiers_patient")
    identifier_type: Mapped[str] = mapped_column(String(20))
    issuing_country: Mapped[str] = mapped_column(String(2), server_default=text("'EG'"), default="EG")
    value_hash: Mapped[str] = mapped_column(String(64))
    value_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    value_last4: Mapped[str] = mapped_column(String(4))
    is_primary: Mapped[bool] = mapped_column(Boolean, server_default=text("0"), default=False)
    created_at: Mapped[datetime] = created_at()


class IdentityVerificationToken(Base):
    """A one-time code (stored only as a keyed hash) for contact verification or password reset."""

    __tablename__ = "identity_verification_tokens"
    __table_args__ = (
        CheckConstraint(
            "purpose IN ('contact_verification','password_reset','identity_verification')",
            name="CK_identity_verification_tokens_purpose",
        ),
        CheckConstraint("attempts >= 0 AND attempts <= max_attempts", name="CK_identity_verification_tokens_attempts"),
        CheckConstraint(
            "(patient_account_id IS NOT NULL AND user_id IS NULL) OR (patient_account_id IS NULL AND user_id IS NOT NULL)",
            name="CK_identity_verification_tokens_subject",
        ),
        Index("IX_identity_verification_tokens_account", "patient_account_id", "purpose", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    purpose: Mapped[str] = mapped_column(String(30))
    patient_account_id: Mapped[UUID | None] = uuid_fk(
        "patient_accounts.id", name="FK_identity_verification_tokens_account", nullable=True
    )
    user_id: Mapped[UUID | None] = uuid_fk("user_accounts.id", name="FK_identity_verification_tokens_user", nullable=True)
    contact_id: Mapped[UUID | None] = uuid_fk(
        "patient_contacts.id", name="FK_identity_verification_tokens_contact", nullable=True
    )
    code_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, server_default=text("5"), default=5)
    expires_at: Mapped[datetime] = ts(nullable=False)
    consumed_at: Mapped[datetime | None] = ts()
    created_at: Mapped[datetime] = created_at()


# ---------------------------------------------------------------- RBAC


class Role(Base):
    __tablename__ = "roles"
    __table_args__ = (
        CheckConstraint("scope IN ('platform','provider','patient')", name="CK_roles_scope"),
        UniqueConstraint("code", name="UQ_roles_code"),
    )

    id: Mapped[UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(Unicode(100))
    scope: Mapped[str] = mapped_column(String(20))
    is_system: Mapped[bool] = mapped_column(Boolean, server_default=text("1"), default=True)
    created_at: Mapped[datetime] = created_at()


class Permission(Base):
    __tablename__ = "permissions"
    __table_args__ = (UniqueConstraint("code", name="UQ_permissions_code"),)

    id: Mapped[UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(Unicode(200))
    created_at: Mapped[datetime] = created_at()


class RolePermission(Base):
    __tablename__ = "role_permissions"
    __table_args__ = (UniqueConstraint("role_id", "permission_id", name="UQ_role_permissions_pair"),)

    id: Mapped[UUID] = uuid_pk()
    role_id: Mapped[UUID] = uuid_fk("roles.id", name="FK_role_permissions_role")
    permission_id: Mapped[UUID] = uuid_fk("permissions.id", name="FK_role_permissions_permission")
    created_at: Mapped[datetime] = created_at()


class UserRoleAssignment(Base):
    """An additional role held by a staff account, scoped to one provider (or the platform).

    Membership roles (provider_memberships.role) stay the primary staff role; this
    table adds qualifications such as ``diagnostic_reviewer`` and records
    ``super_admin`` holders. Nobody holds an assignment until one is created.
    """

    __tablename__ = "user_role_assignments"
    __table_args__ = (
        Index(
            "UX_user_role_assignments_active",
            "user_id",
            "role_id",
            "provider_id",
            unique=True,
            mssql_where=text("revoked_at IS NULL"),
            sqlite_where=text("revoked_at IS NULL"),
        ),
        Index("IX_user_role_assignments_provider", "provider_id", "role_id"),
    )

    id: Mapped[UUID] = uuid_pk()
    user_id: Mapped[UUID] = uuid_fk("user_accounts.id", name="FK_user_role_assignments_user")
    role_id: Mapped[UUID] = uuid_fk("roles.id", name="FK_user_role_assignments_role")
    provider_id: Mapped[UUID | None] = uuid_fk("providers.id", name="FK_user_role_assignments_provider", nullable=True)
    assigned_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = created_at()
    revoked_at: Mapped[datetime | None] = ts()
    revoked_by_user_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)


# ---------------------------------------------------------------- sessions


class UserSession(Base):
    """One login session of a staff member or a patient. Refresh tokens rotate inside it."""

    __tablename__ = "user_sessions"
    __table_args__ = (
        CheckConstraint("subject_type IN ('staff','patient')", name="CK_user_sessions_subject_type"),
        CheckConstraint(
            "(subject_type = 'staff' AND user_id IS NOT NULL AND membership_id IS NOT NULL "
            "AND provider_id IS NOT NULL AND patient_account_id IS NULL) OR "
            "(subject_type = 'patient' AND patient_account_id IS NOT NULL AND user_id IS NULL "
            "AND membership_id IS NULL)",
            name="CK_user_sessions_subject",
        ),
        CheckConstraint("expires_at > created_at", name="CK_user_sessions_expiry"),
        Index("IX_user_sessions_user", "user_id", "revoked_at"),
        Index("IX_user_sessions_patient_account", "patient_account_id", "revoked_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    subject_type: Mapped[str] = mapped_column(String(10))
    user_id: Mapped[UUID | None] = uuid_fk("user_accounts.id", name="FK_user_sessions_user", nullable=True)
    membership_id: Mapped[UUID | None] = uuid_fk(
        "provider_memberships.id", name="FK_user_sessions_membership", nullable=True
    )
    provider_id: Mapped[UUID | None] = uuid_fk("providers.id", name="FK_user_sessions_provider", nullable=True)
    patient_account_id: Mapped[UUID | None] = uuid_fk(
        "patient_accounts.id", name="FK_user_sessions_patient_account", nullable=True
    )
    mfa_verified: Mapped[bool] = mapped_column(Boolean, server_default=text("0"), default=False)
    created_at: Mapped[datetime] = created_at()
    last_seen_at: Mapped[datetime | None] = ts()
    expires_at: Mapped[datetime] = ts(nullable=False)
    revoked_at: Mapped[datetime | None] = ts()
    revoke_reason: Mapped[str | None] = mapped_column(String(40))


class RefreshToken(Base):
    """A refresh token, stored only as SHA-256. Reuse of a rotated token revokes the session."""

    __tablename__ = "refresh_tokens"
    __table_args__ = (
        UniqueConstraint("token_hash", name="UQ_refresh_tokens_hash"),
        CheckConstraint("expires_at > issued_at", name="CK_refresh_tokens_expiry"),
        Index("IX_refresh_tokens_session", "session_id"),
    )

    id: Mapped[UUID] = uuid_pk()
    session_id: Mapped[UUID] = uuid_fk("user_sessions.id", name="FK_refresh_tokens_session")
    token_hash: Mapped[str] = mapped_column(String(64))
    issued_at: Mapped[datetime] = created_at()
    expires_at: Mapped[datetime] = ts(nullable=False)
    used_at: Mapped[datetime | None] = ts()
    revoked_at: Mapped[datetime | None] = ts()
    replaced_by_id: Mapped[UUID | None] = uuid_fk("refresh_tokens.id", name="FK_refresh_tokens_replaced_by", nullable=True)


class RevokedAccessToken(Base):
    """Access-token revocation list (jti). Rows can be purged after expires_at."""

    __tablename__ = "revoked_access_tokens"
    __table_args__ = (Index("IX_revoked_access_tokens_expiry", "expires_at"),)

    jti: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER, primary_key=True)
    session_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    expires_at: Mapped[datetime] = ts(nullable=False)
    revoked_at: Mapped[datetime] = created_at()
    reason: Mapped[str] = mapped_column(String(40))


class UserMfaFactor(Base):
    """A TOTP factor. The shared secret is encrypted (MFA_ENCRYPTION_KEY)."""

    __tablename__ = "user_mfa_factors"
    __table_args__ = (
        CheckConstraint("factor_type IN ('totp')", name="CK_user_mfa_factors_type"),
        CheckConstraint(
            "(user_id IS NOT NULL AND patient_account_id IS NULL) OR (user_id IS NULL AND patient_account_id IS NOT NULL)",
            name="CK_user_mfa_factors_subject",
        ),
        Index(
            "UX_user_mfa_factors_user_active",
            "user_id",
            "factor_type",
            unique=True,
            mssql_where=text("is_active = 1 AND user_id IS NOT NULL"),
            sqlite_where=text("is_active = 1 AND user_id IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    user_id: Mapped[UUID | None] = uuid_fk("user_accounts.id", name="FK_user_mfa_factors_user", nullable=True)
    patient_account_id: Mapped[UUID | None] = uuid_fk(
        "patient_accounts.id", name="FK_user_mfa_factors_patient_account", nullable=True
    )
    factor_type: Mapped[str] = mapped_column(String(10), server_default=text("'totp'"), default="totp")
    secret_encrypted: Mapped[bytes] = mapped_column(LargeBinary)
    confirmed_at: Mapped[datetime | None] = ts()
    last_used_step: Mapped[int | None] = mapped_column(BigInteger)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("1"), default=True)
    created_at: Mapped[datetime] = created_at()


# ---------------------------------------------------------------- staff scope


class StaffBranchAssignment(Base):
    """WP-4 / NC-2: the branches a staff membership may work in."""

    __tablename__ = "staff_branch_assignments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["membership_id", "user_id", "provider_id"],
            ["provider_memberships.id", "provider_memberships.user_id", "provider_memberships.provider_id"],
            name="FK_staff_branch_assignments_membership",
        ),
        ForeignKeyConstraint(
            ["branch_id", "provider_id"],
            ["branches.id", "branches.provider_id"],
            name="FK_staff_branch_assignments_branch",
        ),
        UniqueConstraint("membership_id", "branch_id", name="UQ_staff_branch_assignments_pair"),
        Index("IX_staff_branch_assignments_membership", "membership_id", "is_active"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    membership_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    branch_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("1"), default=True)
    created_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class ProviderInvitation(Base):
    """An expiring invitation for a provider admin or a staff member. Only the token's SHA-256 is stored."""

    __tablename__ = "provider_invitations"
    __table_args__ = (
        CheckConstraint("kind IN ('provider_admin','staff')", name="CK_provider_invitations_kind"),
        CheckConstraint(
            "role IN ('provider_admin','doctor','receptionist','lab_staff')", name="CK_provider_invitations_role"
        ),
        CheckConstraint(
            "status IN ('pending','accepted','revoked','expired')", name="CK_provider_invitations_status"
        ),
        CheckConstraint("expires_at > created_at", name="CK_provider_invitations_expiry"),
        CheckConstraint(
            "(status = 'accepted' AND accepted_at IS NOT NULL AND accepted_user_id IS NOT NULL) OR "
            "(status <> 'accepted' AND accepted_at IS NULL)",
            name="CK_provider_invitations_accepted",
        ),
        CheckConstraint("role <> 'doctor' OR doctor_id IS NOT NULL", name="CK_provider_invitations_doctor"),
        ForeignKeyConstraint(
            ["doctor_id", "provider_id"], ["doctors.id", "doctors.provider_id"], name="FK_provider_invitations_doctor"
        ),
        UniqueConstraint("token_hash", name="UQ_provider_invitations_token"),
        Index("IX_provider_invitations_provider", "provider_id", "status"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = uuid_fk("providers.id", name="FK_provider_invitations_provider")
    kind: Mapped[str] = mapped_column(String(20))
    invited_email: Mapped[str] = mapped_column(Unicode(255))
    role: Mapped[str] = mapped_column(String(30))
    doctor_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    branch_ids_json: Mapped[str | None] = mapped_column(Unicode(2000))
    token_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"), default="pending")
    invited_by_user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    accepted_user_id: Mapped[UUID | None] = uuid_fk(
        "user_accounts.id", name="FK_provider_invitations_accepted_user", nullable=True
    )
    accepted_at: Mapped[datetime | None] = ts()
    expires_at: Mapped[datetime] = ts(nullable=False)
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class BreakGlassEvent(Base):
    """Emergency access: mandatory reason, restricted scope, short expiry, mandatory later review."""

    __tablename__ = "break_glass_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["membership_id", "user_id", "provider_id"],
            ["provider_memberships.id", "provider_memberships.user_id", "provider_memberships.provider_id"],
            name="FK_break_glass_events_membership",
        ),
        CheckConstraint("scope IN ('history_only','reports_only','full_record')", name="CK_break_glass_events_scope"),
        CheckConstraint("expires_at > started_at", name="CK_break_glass_events_expiry"),
        CheckConstraint("LEN(LTRIM(RTRIM(reason_text))) >= 10", name="CK_break_glass_events_reason"),
        CheckConstraint(
            "review_status IN ('pending_review','justified','unjustified')", name="CK_break_glass_events_review"
        ),
        CheckConstraint(
            "(review_status = 'pending_review' AND reviewed_at IS NULL) OR "
            "(review_status <> 'pending_review' AND reviewed_at IS NOT NULL AND reviewed_by_user_id IS NOT NULL)",
            name="CK_break_glass_events_reviewed",
        ),
        Index("IX_break_glass_events_actor", "membership_id", "patient_id", "expires_at"),
        Index("IX_break_glass_events_review", "provider_id", "review_status", "started_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    provider_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    user_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    membership_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    patient_id: Mapped[UUID] = uuid_fk("patients.id", name="FK_break_glass_events_patient")
    owner_provider_id: Mapped[UUID | None] = uuid_fk(
        "providers.id", name="FK_break_glass_events_owner_provider", nullable=True
    )
    scope: Mapped[str] = mapped_column(String(20))
    reason_code: Mapped[str] = mapped_column(String(40))
    reason_text: Mapped[str] = mapped_column(Unicode(500))
    started_at: Mapped[datetime] = created_at()
    expires_at: Mapped[datetime] = ts(nullable=False)
    ended_at: Mapped[datetime | None] = ts()
    review_status: Mapped[str] = mapped_column(
        String(20), server_default=text("'pending_review'"), default="pending_review"
    )
    reviewed_by_user_id: Mapped[UUID | None] = mapped_column(UNIQUEIDENTIFIER)
    reviewed_at: Mapped[datetime | None] = ts()
    review_note: Mapped[str | None] = mapped_column(Unicode(500))
