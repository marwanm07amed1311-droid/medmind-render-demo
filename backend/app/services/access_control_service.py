"""P0.1 services: RBAC administration, invitations, staff branch assignments,
generalized consent, cross-provider access grants and break-glass.

Every write is audited (app/services/audit_writer.py). Provider and patient ids
always come from the verified token or a server-side lookup, never from the
request body alone.
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models._common import as_utc, utcnow
from app.models.auth import ProviderMembership, UserAccount
from app.models.branch import Branch
from app.models.doctor import Doctor
from app.models.identity import (
    BreakGlassEvent,
    Permission,
    ProviderInvitation,
    Role,
    RolePermission,
    StaffBranchAssignment,
    UserMfaFactor,
    UserRoleAssignment,
)
from app.models.patient_access_grant import PatientAccessGrant
from app.models.patient_consent import PatientConsent
from app.models.patient_provider_profile import PatientProviderProfile
from app.models.provider import Provider
from app.models.provider_admin import ProviderRelationship
from app.security.passwords import hash_password, verify_password
from app.security.permissions import clear_permission_cache
from app.security.signing import new_opaque_token, sha256_hex
from app.security.staff_context import StaffContext
from app.services.audit_writer import write_audit


def _error(http: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=http, detail={"code": code, "message": message})


def _not_found(code: str = "NOT_FOUND", message: str = "Not found.") -> HTTPException:
    return _error(status.HTTP_404_NOT_FOUND, code, message)


def _staff_audit(db: Session, staff: StaffContext, **kwargs) -> None:
    write_audit(db, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id, **kwargs)


# ====================================================================== RBAC


# Roles that can be added to a membership as a qualification, and the membership roles that may hold
# them (audit D-05). The membership role itself stays the staff member's role.
ASSIGNABLE_ROLES = {"diagnostic_reviewer": frozenset({"doctor", "lab_staff"})}


class RbacService:
    def __init__(self, session: Session) -> None:
        self.db = session

    def list_roles(self) -> list[tuple[Role, list[str]]]:
        roles = self.db.scalars(select(Role).order_by(Role.code)).all()
        perms = self.db.execute(
            select(RolePermission.role_id, Permission.code).join(Permission, Permission.id == RolePermission.permission_id)
        ).all()
        by_role: dict[UUID, list[str]] = {}
        for role_id, code in perms:
            by_role.setdefault(role_id, []).append(code)
        return [(role, sorted(by_role.get(role.id, []))) for role in roles]

    def list_permissions(self) -> list[Permission]:
        return list(self.db.scalars(select(Permission).order_by(Permission.code)).all())

    def list_users(self, provider_id: UUID) -> list[dict]:
        memberships = self.db.scalars(
            select(ProviderMembership).where(ProviderMembership.provider_id == provider_id).order_by(ProviderMembership.created_at)
        ).all()
        result = []
        for membership in memberships:
            extra = self.db.scalars(
                select(Role.code)
                .join(UserRoleAssignment, UserRoleAssignment.role_id == Role.id)
                .where(
                    UserRoleAssignment.user_id == membership.user_id,
                    UserRoleAssignment.provider_id == provider_id,
                    UserRoleAssignment.revoked_at.is_(None),
                )
            ).all()
            branches = self.db.scalars(
                select(StaffBranchAssignment.branch_id).where(
                    StaffBranchAssignment.membership_id == membership.id, StaffBranchAssignment.is_active == True  # noqa: E712
                )
            ).all()
            mfa = self.db.scalar(
                select(UserMfaFactor.id).where(
                    UserMfaFactor.user_id == membership.user_id,
                    UserMfaFactor.is_active == True,  # noqa: E712
                    UserMfaFactor.confirmed_at.is_not(None),
                )
            )
            result.append(
                {
                    "user_id": membership.user_id, "membership_id": membership.id, "role": membership.role,
                    "is_active": bool(membership.is_active), "additional_roles": sorted(extra),
                    "branch_ids": list(branches), "mfa_enrolled": mfa is not None,
                }
            )
        return result

    def assign(self, *, staff: StaffContext, user_id: UUID, role_code: str) -> UserRoleAssignment:
        membership = self.db.scalar(
            select(ProviderMembership).where(
                ProviderMembership.user_id == user_id,
                ProviderMembership.provider_id == staff.provider_id,
                ProviderMembership.is_active == True,  # noqa: E712
            )
        )
        if membership is None:
            raise _not_found("USER_NOT_FOUND", "No active staff member with this id at this provider.")
        role = self.db.scalar(select(Role).where(Role.code == role_code, Role.scope == "provider"))
        if role is None:
            raise _not_found("ROLE_NOT_FOUND", "Unknown role.")
        if membership.role not in ASSIGNABLE_ROLES.get(role_code, frozenset()):
            raise _error(
                status.HTTP_422_UNPROCESSABLE_ENTITY, "ROLE_NOT_ASSIGNABLE",
                "This role can only be given to a doctor or laboratory staff member.",
            )
        existing = self.db.scalar(
            select(UserRoleAssignment).where(
                UserRoleAssignment.user_id == user_id,
                UserRoleAssignment.role_id == role.id,
                UserRoleAssignment.provider_id == staff.provider_id,
                UserRoleAssignment.revoked_at.is_(None),
            )
        )
        if existing is not None:
            return existing
        assignment = UserRoleAssignment(
            id=uuid4(), user_id=user_id, role_id=role.id, provider_id=staff.provider_id, assigned_by_user_id=staff.user_id
        )
        self.db.add(assignment)
        _staff_audit(self.db, staff, action="role.assign", resource_type="user_role_assignment", resource_id=assignment.id, outcome="success", reason_code=role_code)
        self.db.commit()
        clear_permission_cache()
        return assignment

    def revoke(self, *, staff: StaffContext, assignment_id: UUID) -> UserRoleAssignment:
        assignment = self.db.get(UserRoleAssignment, assignment_id)
        if assignment is None or assignment.provider_id != staff.provider_id:
            raise _not_found("ROLE_ASSIGNMENT_NOT_FOUND", "No such role assignment at this provider.")
        if assignment.revoked_at is None:
            assignment.revoked_at = utcnow()
            assignment.revoked_by_user_id = staff.user_id
            _staff_audit(self.db, staff, action="role.revoke", resource_type="user_role_assignment", resource_id=assignment.id, outcome="success")
            self.db.commit()
            clear_permission_cache()
        return assignment


# ====================================================================== invitations


class InvitationService:
    def __init__(self, session: Session, settings: Settings | None = None, gateway=None) -> None:
        self.db = session
        self.settings = settings or get_settings()
        self.gateway = gateway

    def create(
        self, *, provider_id: UUID, kind: str, inviter_user_id: UUID, email: str, role: str,
        doctor_id: UUID | None, branch_ids: list[UUID], audit_staff: StaffContext | None,
    ) -> tuple[ProviderInvitation, str | None]:
        provider = self.db.get(Provider, provider_id)
        if provider is None:
            raise _not_found("PROVIDER_NOT_FOUND", "No such provider.")
        if role == "doctor":
            doctor = self.db.get(Doctor, doctor_id) if doctor_id else None
            if doctor is None or doctor.provider_id != provider_id:
                raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "DOCTOR_REQUIRED", "A doctor invitation needs a doctor of this provider.")
        elif doctor_id is not None:
            raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "DOCTOR_NOT_ALLOWED", "Only doctor invitations link a doctor.")
        self._check_branches(provider_id, branch_ids)
        token = new_opaque_token()
        invitation = ProviderInvitation(
            id=uuid4(), provider_id=provider_id, kind=kind, invited_email=email.strip().lower(), role=role,
            doctor_id=doctor_id, branch_ids_json=json.dumps([str(b) for b in branch_ids]) if branch_ids else None,
            token_hash=sha256_hex(token), status="pending", invited_by_user_id=inviter_user_id,
            created_at=utcnow(), expires_at=utcnow() + timedelta(hours=self.settings.invitation_valid_hours),
        )
        self.db.add(invitation)
        self.db.flush()
        returned: str | None = None
        if self.settings.invitation_delivery_mode == "response":
            returned = token
        else:
            if self.gateway is None or not self.gateway.available("email"):
                self.db.rollback()
                raise _error(status.HTTP_503_SERVICE_UNAVAILABLE, "INVITATION_DELIVERY_UNAVAILABLE", "Invitations cannot be e-mailed right now.")
            self.gateway.send(
                channel="email", destination=invitation.invited_email,
                text=f"You were invited to MedMind. Your one-time invitation code: {token}",
                idempotency_key=str(invitation.id),
            )
        write_audit(
            self.db, provider_id=provider_id, action=f"invitation.create.{kind}", resource_type="provider_invitation",
            resource_id=invitation.id, outcome="success", user_id=inviter_user_id,
            membership_id=audit_staff.membership_id if audit_staff else None,
            actor_type="staff" if audit_staff else "platform_admin",
        )
        self.db.commit()
        return invitation, returned

    def _check_branches(self, provider_id: UUID, branch_ids: list[UUID]) -> None:
        for branch_id in branch_ids:
            branch = self.db.get(Branch, branch_id)
            if branch is None or branch.provider_id != provider_id:
                raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "BRANCH_NOT_FOUND", "A branch does not belong to this provider.")

    def accept(self, *, token: str, password: str) -> tuple[UserAccount, ProviderMembership]:
        invitation = self.db.scalar(select(ProviderInvitation).where(ProviderInvitation.token_hash == sha256_hex(token)))
        invalid = _error(status.HTTP_400_BAD_REQUEST, "INVITATION_INVALID", "The invitation is invalid or has expired.")
        if invitation is None or invitation.status != "pending":
            raise invalid
        if as_utc(invitation.expires_at) <= utcnow():
            invitation.status = "expired"
            self.db.commit()
            raise invalid
        user = self.db.scalar(select(UserAccount).where(UserAccount.email == invitation.invited_email))
        if user is None:
            user = UserAccount(id=uuid4(), email=invitation.invited_email, password_hash=hash_password(password), is_active=True)
            self.db.add(user)
            self.db.flush()
        elif not user.is_active or not verify_password(password, user.password_hash):
            # An existing account joins a provider only when its owner proves it (audit D-07).
            raise invalid
        if self.db.scalar(
            select(ProviderMembership).where(ProviderMembership.user_id == user.id, ProviderMembership.provider_id == invitation.provider_id)
        ):
            raise _error(status.HTTP_409_CONFLICT, "MEMBERSHIP_EXISTS", "This account already belongs to the provider.")
        membership = ProviderMembership(
            id=uuid4(), user_id=user.id, provider_id=invitation.provider_id, role=invitation.role,
            doctor_id=invitation.doctor_id, is_active=True,
        )
        self.db.add(membership)
        self.db.flush()
        for branch in json.loads(invitation.branch_ids_json or "[]"):
            self.db.add(
                StaffBranchAssignment(
                    id=uuid4(), provider_id=invitation.provider_id, membership_id=membership.id, user_id=user.id,
                    branch_id=UUID(branch), is_active=True, created_by_user_id=invitation.invited_by_user_id,
                )
            )
        invitation.status = "accepted"
        invitation.accepted_user_id = user.id
        invitation.accepted_at = utcnow()
        write_audit(
            self.db, provider_id=invitation.provider_id, action="invitation.accept", resource_type="provider_invitation",
            resource_id=invitation.id, outcome="success", user_id=user.id, membership_id=membership.id,
        )
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise _error(status.HTTP_409_CONFLICT, "MEMBERSHIP_EXISTS", "This account already belongs to the provider.") from exc
        return user, membership

    def revoke(self, *, provider_id: UUID, invitation_id: UUID, staff: StaffContext) -> ProviderInvitation:
        invitation = self.db.get(ProviderInvitation, invitation_id)
        if invitation is None or invitation.provider_id != provider_id:
            raise _not_found("INVITATION_NOT_FOUND", "No such invitation.")
        if invitation.status == "pending":
            invitation.status = "revoked"
            _staff_audit(self.db, staff, action="invitation.revoke", resource_type="provider_invitation", resource_id=invitation.id, outcome="success")
            self.db.commit()
        return invitation


# ====================================================================== branch assignments


class StaffBranchService:
    def __init__(self, session: Session) -> None:
        self.db = session

    def set_branches(self, *, staff: StaffContext, membership_id: UUID, branch_ids: list[UUID]) -> list[UUID]:
        membership = self.db.get(ProviderMembership, membership_id)
        if membership is None or membership.provider_id != staff.provider_id:
            raise _not_found("MEMBERSHIP_NOT_FOUND", "No such staff membership at this provider.")
        for branch_id in branch_ids:
            branch = self.db.get(Branch, branch_id)
            if branch is None or branch.provider_id != staff.provider_id:
                raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "BRANCH_NOT_FOUND", "A branch does not belong to this provider.")
        wanted = set(branch_ids)
        existing = {a.branch_id: a for a in self.db.scalars(select(StaffBranchAssignment).where(StaffBranchAssignment.membership_id == membership_id))}
        for branch_id, row in existing.items():
            row.is_active = branch_id in wanted
        for branch_id in wanted - set(existing):
            self.db.add(
                StaffBranchAssignment(
                    id=uuid4(), provider_id=staff.provider_id, membership_id=membership_id, user_id=membership.user_id,
                    branch_id=branch_id, is_active=True, created_by_user_id=staff.user_id,
                )
            )
        _staff_audit(self.db, staff, action="staff.branches.set", resource_type="provider_membership", resource_id=membership_id, outcome="success")
        self.db.commit()
        return sorted(wanted, key=str)


# ====================================================================== consent


class ConsentService:
    def __init__(self, session: Session) -> None:
        self.db = session

    def _require_profile(self, provider_id: UUID, patient_id: UUID) -> None:
        profile = self.db.scalar(
            select(PatientProviderProfile).where(
                PatientProviderProfile.provider_id == provider_id, PatientProviderProfile.patient_id == patient_id
            )
        )
        if profile is None:
            raise _not_found("PATIENT_NOT_FOUND", "No patient with this id is registered at this provider.")

    def get(self, provider_id: UUID, patient_id: UUID, consent_type: str) -> PatientConsent | None:
        return self.db.scalar(
            select(PatientConsent).where(
                PatientConsent.provider_id == provider_id,
                PatientConsent.patient_id == patient_id,
                PatientConsent.consent_type == consent_type,
            )
        )

    def list_for_patient(self, patient_id: UUID) -> list[PatientConsent]:
        return list(self.db.scalars(select(PatientConsent).where(PatientConsent.patient_id == patient_id)).all())

    def set(
        self, *, provider_id: UUID, patient_id: UUID, consent_type: str, status_value: str, source: str,
        purpose: str | None, scope: str, valid_from: datetime | None, valid_to: datetime | None,
        recorded_by_user_id: UUID | None, audit: dict,
    ) -> PatientConsent:
        self._require_profile(provider_id, patient_id)
        if valid_from and valid_to and valid_to <= valid_from:
            raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_VALIDITY", "valid_to must be after valid_from.")
        now = utcnow()
        consent = self.get(provider_id, patient_id, consent_type)
        if consent is None:
            consent = PatientConsent(id=uuid4(), provider_id=provider_id, patient_id=patient_id, consent_type=consent_type, created_at=now)
            self.db.add(consent)
        consent.status = status_value
        consent.source = source
        consent.purpose = purpose
        consent.scope = scope
        consent.valid_from = valid_from
        consent.valid_to = valid_to
        consent.recorded_by_user_id = recorded_by_user_id
        consent.updated_at = now
        if status_value == "granted":
            consent.granted_at = now
            consent.revoked_at = None
        else:
            consent.revoked_at = now
            self._revoke_dependent_grants(consent)
        self.db.flush()
        write_audit(self.db, provider_id=provider_id, action=f"consent.{consent_type}.{status_value}", resource_type="patient_consent",
                    resource_id=consent.id, outcome="success", patient_id=patient_id, **audit)
        self.db.commit()
        return consent

    def _revoke_dependent_grants(self, consent: PatientConsent) -> None:
        """Withdrawing sharing consent ends the grants that relied on it (they would fail the engine anyway)."""
        for grant in self.db.scalars(
            select(PatientAccessGrant).where(PatientAccessGrant.consent_id == consent.id, PatientAccessGrant.revoked_at.is_(None))
        ):
            grant.revoked_at = utcnow()
            grant.revoked_reason = "consent_withdrawn"
            grant.revoked_by = "system"

    def active(self, provider_id: UUID, patient_id: UUID, consent_type: str) -> PatientConsent | None:
        consent = self.get(provider_id, patient_id, consent_type)
        now = utcnow()
        if consent is None or consent.status != "granted":
            return None
        if consent.valid_from is not None and as_utc(consent.valid_from) > now:
            return None
        if consent.valid_to is not None and as_utc(consent.valid_to) <= now:
            return None
        return consent


# ====================================================================== access grants


class AccessGrantService:
    def __init__(self, session: Session) -> None:
        self.db = session
        self.consents = ConsentService(session)

    def _check_grantee(self, owner_provider_id: UUID, grantee_provider_id: UUID, grantee_user_id: UUID | None) -> None:
        if owner_provider_id == grantee_provider_id:
            raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "GRANT_TO_SELF", "A provider cannot be granted its own records.")
        grantee = self.db.get(Provider, grantee_provider_id)
        if grantee is None or not grantee.is_active or grantee.lifecycle_status != "active" or grantee.verification_status != "verified":
            raise _not_found("PROVIDER_NOT_FOUND", "No active, verified provider with this id.")
        if grantee_user_id is not None:
            member = self.db.scalar(
                select(ProviderMembership).where(
                    ProviderMembership.user_id == grantee_user_id,
                    ProviderMembership.provider_id == grantee_provider_id,
                    ProviderMembership.is_active == True,  # noqa: E712
                    ProviderMembership.role == "doctor",
                )
            )
            if member is None:
                raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "GRANTEE_USER_INVALID", "The named clinician is not an active doctor of the grantee.")

    def create(
        self, *, patient_id: UUID, owner_provider_id: UUID, grantee_provider_id: UUID, scope: str, purpose: str,
        expires_at: datetime | None, grantee_user_id: UUID | None, granted_by: str, actor_audit: dict,
        granted_by_user_id: UUID | None = None, granted_by_patient_account_id: UUID | None = None,
    ) -> PatientAccessGrant:
        self.consents._require_profile(owner_provider_id, patient_id)
        self._check_grantee(owner_provider_id, grantee_provider_id, grantee_user_id)
        now = utcnow()
        if expires_at is not None and as_utc(expires_at) <= now:
            raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_EXPIRY", "expires_at must be in the future.")
        consent = self.consents.active(owner_provider_id, patient_id, "cross_provider_sharing")
        if consent is None and granted_by != "patient":
            # Staff may only record a grant the patient consented to (legal basis).
            raise _error(status.HTTP_409_CONFLICT, "CONSENT_REQUIRED", "The patient has not consented to cross-provider sharing.")
        existing = self.db.scalar(
            select(PatientAccessGrant).where(
                PatientAccessGrant.patient_id == patient_id,
                PatientAccessGrant.owner_provider_id == owner_provider_id,
                PatientAccessGrant.grantee_provider_id == grantee_provider_id,
                PatientAccessGrant.scope == scope,
                PatientAccessGrant.revoked_at.is_(None),
            )
        )
        if existing is not None:
            existing.revoked_at = now
            existing.revoked_reason = "superseded"
            existing.revoked_by = granted_by
            self.db.flush()
        grant = PatientAccessGrant(
            id=uuid4(), patient_id=patient_id, owner_provider_id=owner_provider_id, grantee_provider_id=grantee_provider_id,
            scope=scope, purpose=purpose, granted_by=granted_by, granted_at=now, created_at=now, expires_at=expires_at,
            consent_id=consent.id if consent else None, grantee_user_id=grantee_user_id,
            granted_by_user_id=granted_by_user_id, granted_by_patient_account_id=granted_by_patient_account_id,
        )
        self.db.add(grant)
        self.db.flush()
        write_audit(self.db, provider_id=owner_provider_id, action="access_grant.create", resource_type="patient_access_grant",
                    resource_id=grant.id, outcome="success", patient_id=patient_id, purpose=purpose, grant_id=grant.id, **actor_audit)
        self.db.commit()
        return grant

    def list_for_patient(self, *, patient_id: UUID, provider_id: UUID | None = None) -> list[PatientAccessGrant]:
        statement = select(PatientAccessGrant).where(PatientAccessGrant.patient_id == patient_id)
        if provider_id is not None:
            statement = statement.where(
                (PatientAccessGrant.owner_provider_id == provider_id) | (PatientAccessGrant.grantee_provider_id == provider_id)
            )
        return list(self.db.scalars(statement.order_by(PatientAccessGrant.granted_at.desc())).all())

    def revoke(self, *, grant_id: UUID, allowed: callable, revoked_by: str, reason: str | None, actor_audit: dict) -> PatientAccessGrant:
        grant = self.db.get(PatientAccessGrant, grant_id)
        if grant is None or not allowed(grant):
            raise _not_found("GRANT_NOT_FOUND", "No such access grant.")
        if grant.revoked_at is None:
            grant.revoked_at = utcnow()
            grant.revoked_reason = (reason or "revoked")[:300]
            grant.revoked_by = revoked_by
            write_audit(self.db, provider_id=grant.owner_provider_id, action="access_grant.revoke", resource_type="patient_access_grant",
                        resource_id=grant.id, outcome="success", patient_id=grant.patient_id, grant_id=grant.id, **actor_audit)
            self.db.commit()
        return grant


# ====================================================================== break-glass


class BreakGlassService:
    def __init__(self, session: Session, settings: Settings | None = None) -> None:
        self.db = session
        self.settings = settings or get_settings()

    def start(self, *, staff: StaffContext, patient_id: UUID, owner_provider_id: UUID | None, reason_code: str, reason_text: str) -> BreakGlassEvent:
        if staff.role != "doctor" or staff.doctor_id is None:
            raise _error(status.HTTP_403_FORBIDDEN, "STAFF_PERMISSION_DENIED", "Only doctors can start emergency access.")
        profile_exists = self.db.scalar(select(PatientProviderProfile.id).where(PatientProviderProfile.patient_id == patient_id))
        if profile_exists is None:
            raise _not_found("PATIENT_NOT_FOUND", "No patient record with this id is available.")
        now = utcnow()
        minutes = max(5, min(self.settings.break_glass_minutes, 240))
        event_row = BreakGlassEvent(
            id=uuid4(), provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id,
            patient_id=patient_id, owner_provider_id=owner_provider_id, scope=self.settings.break_glass_scope,
            reason_code=reason_code, reason_text=reason_text, started_at=now, expires_at=now + timedelta(minutes=minutes),
            review_status="pending_review",
        )
        self.db.add(event_row)
        self.db.flush()
        _staff_audit(self.db, staff, action="break_glass.start", resource_type="break_glass_event", resource_id=event_row.id,
                     outcome="success", patient_id=patient_id, purpose="emergency", reason_code=reason_code, access_basis="break_glass")
        self.db.commit()
        return event_row

    def end(self, *, staff: StaffContext, event_id: UUID) -> BreakGlassEvent:
        event_row = self.db.get(BreakGlassEvent, event_id)
        if event_row is None or event_row.membership_id != staff.membership_id:
            raise _not_found("BREAK_GLASS_NOT_FOUND", "No such emergency access.")
        if event_row.ended_at is None:
            event_row.ended_at = utcnow()
            _staff_audit(self.db, staff, action="break_glass.end", resource_type="break_glass_event", resource_id=event_row.id,
                         outcome="success", patient_id=event_row.patient_id)
            self.db.commit()
        return event_row

    def pending_reviews(self, provider_id: UUID) -> list[BreakGlassEvent]:
        return list(self.db.scalars(
            select(BreakGlassEvent).where(BreakGlassEvent.provider_id == provider_id, BreakGlassEvent.review_status == "pending_review")
            .order_by(BreakGlassEvent.started_at)
        ).all())

    def review(self, *, staff: StaffContext, event_id: UUID, outcome: str, note: str | None) -> BreakGlassEvent:
        event_row = self.db.get(BreakGlassEvent, event_id)
        if event_row is None or event_row.provider_id != staff.provider_id:
            raise _not_found("BREAK_GLASS_NOT_FOUND", "No such emergency access.")
        if event_row.user_id == staff.user_id:
            raise _error(status.HTTP_403_FORBIDDEN, "SELF_REVIEW_NOT_ALLOWED", "Emergency access must be reviewed by someone else.")
        if event_row.review_status != "pending_review":
            raise _error(status.HTTP_409_CONFLICT, "ALREADY_REVIEWED", "This emergency access was already reviewed.")
        event_row.review_status = outcome
        event_row.reviewed_by_user_id = staff.user_id
        event_row.reviewed_at = utcnow()
        event_row.review_note = note
        if event_row.ended_at is None:
            event_row.ended_at = utcnow()
        _staff_audit(self.db, staff, action="break_glass.review", resource_type="break_glass_event", resource_id=event_row.id,
                     outcome="success", patient_id=event_row.patient_id, reason_code=outcome)
        self.db.commit()
        return event_row


def relationship_active(session: Session, *, source_provider_id: UUID, target_provider_id: UUID, types: tuple[str, ...]) -> ProviderRelationship | None:
    now = utcnow()
    for rel in session.scalars(
        select(ProviderRelationship).where(
            ProviderRelationship.provider_id == source_provider_id,
            ProviderRelationship.related_provider_id == target_provider_id,
            ProviderRelationship.relationship_type.in_(types),
            ProviderRelationship.status == "active",
        )
    ):
        if rel.valid_from is not None and as_utc(rel.valid_from) > now:
            continue
        if rel.valid_to is not None and as_utc(rel.valid_to) <= now:
            continue
        return rel
    return None
