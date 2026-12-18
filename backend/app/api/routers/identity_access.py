"""P0.1 staff-facing identity and authorization APIs.

GET  /roles, /permissions, /users                       RBAC as data (role.assign)
POST /users/{user_id}/role-assignments                  e.g. diagnostic_reviewer (role.assign)
DELETE /role-assignments/{assignment_id}
POST /staff/invitations, DELETE /staff/invitations/{id} staff invitations (staff.invite)
POST /admin/providers/{provider_id}/invitations         provider-admin invitation (platform admin)
POST /invitations/accept                                public: one-time token + password
PUT/GET /staff/memberships/{membership_id}/branches     branch scope, NC-2 (staff.branch_assign)
PUT/GET /staff/patients/{patient_id}/consents/{type}    generalized consent (front desk)
POST /staff/patients/{patient_id}/portal-identity/verify in-person identity check for the portal
POST/GET /patients/{patient_id}/access-grants, DELETE /access-grants/{id}
POST /break-glass, POST /break-glass/{id}/end, GET /break-glass/reviews, POST /break-glass/{id}/review
"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status

from app.api.dependencies import CurrentProvider, DatabaseSession, get_patient_identity_protector
from app.integrations.notification_channels import ChannelGateway, get_channel_gateway
from app.schemas.identity_access import (
    AccessGrantCreate,
    AccessGrantOut,
    AccessGrantRevoke,
    BranchAssignmentOut,
    BranchAssignmentSet,
    BreakGlassCreate,
    BreakGlassOut,
    BreakGlassReview,
    ConsentOut,
    ConsentSet,
    ConsentType,
    StaffConsentType,
    InvitationAccept,
    InvitationAcceptOut,
    InvitationCreate,
    InvitationOut,
    PatientAccountStateOut,
    PermissionOut,
    ProviderUserOut,
    RoleAssignmentCreate,
    RoleAssignmentOut,
    RoleOut,
)
from app.security.permission_deps import StaffWith
from app.security.platform_admin import PlatformAdmin
from app.security.rbac import require_staff_roles
from app.security.staff_context import StaffContext
from app.services.access_control_service import (
    AccessGrantService,
    BreakGlassService,
    ConsentService,
    InvitationService,
    RbacService,
    StaffBranchService,
)
from app.services.patient_account_service import PatientAccountService

router = APIRouter(tags=["identity and access"])

# Permission-checked staff contexts (database-backed RBAC, app/security/permissions.py).
Can_access_grant_manage = StaffWith("access_grant.manage")
Can_break_glass_invoke = StaffWith("break_glass.invoke")
Can_break_glass_review = StaffWith("break_glass.review")
Can_role_assign = StaffWith("role.assign")
Can_staff_branch_assign = StaffWith("staff.branch_assign")
Can_staff_invite = StaffWith("staff.invite")

Gateway = Annotated[ChannelGateway, Depends(get_channel_gateway)]
FrontDesk = Annotated[StaffContext, Depends(require_staff_roles("provider_admin", "receptionist", "doctor"))]


def _actor(staff: StaffContext) -> dict:
    return {"user_id": staff.user_id, "membership_id": staff.membership_id}


# ---------------------------------------------------------------- RBAC


@router.get("/roles", response_model=list[RoleOut])
def list_roles(provider: CurrentProvider, staff: Can_role_assign, session: DatabaseSession) -> list[RoleOut]:
    return [
        RoleOut(id=role.id, code=role.code, name=role.name, scope=role.scope, permissions=perms)
        for role, perms in RbacService(session).list_roles()
    ]


@router.get("/permissions", response_model=list[PermissionOut])
def list_permissions(provider: CurrentProvider, staff: Can_role_assign, session: DatabaseSession) -> list[PermissionOut]:
    return [PermissionOut.model_validate(p) for p in RbacService(session).list_permissions()]


@router.get("/users", response_model=list[ProviderUserOut])
def list_users(provider: CurrentProvider, staff: Can_role_assign, session: DatabaseSession) -> list[ProviderUserOut]:
    return [ProviderUserOut(**row) for row in RbacService(session).list_users(staff.provider_id)]


@router.post("/users/{user_id}/role-assignments", response_model=RoleAssignmentOut, status_code=status.HTTP_201_CREATED)
def assign_role(
    user_id: UUID, data: RoleAssignmentCreate, provider: CurrentProvider, staff: Can_role_assign, session: DatabaseSession
) -> RoleAssignmentOut:
    return RoleAssignmentOut.model_validate(RbacService(session).assign(staff=staff, user_id=user_id, role_code=data.role_code))


@router.delete("/role-assignments/{assignment_id}", response_model=RoleAssignmentOut)
def revoke_role(assignment_id: UUID, provider: CurrentProvider, staff: Can_role_assign, session: DatabaseSession) -> RoleAssignmentOut:
    return RoleAssignmentOut.model_validate(RbacService(session).revoke(staff=staff, assignment_id=assignment_id))


# ---------------------------------------------------------------- invitations


@router.post("/staff/invitations", response_model=InvitationOut, status_code=status.HTTP_201_CREATED)
def invite_staff(
    data: InvitationCreate, provider: CurrentProvider, staff: Can_staff_invite, session: DatabaseSession, gateway: Gateway
) -> InvitationOut:
    invitation, token = InvitationService(session, gateway=gateway).create(
        provider_id=staff.provider_id, kind="staff", inviter_user_id=staff.user_id, email=data.email, role=data.role,
        doctor_id=data.doctor_id, branch_ids=data.branch_ids, audit_staff=staff,
    )
    return InvitationOut.model_validate(invitation).model_copy(update={"invitation_token": token})


@router.delete("/staff/invitations/{invitation_id}", response_model=InvitationOut)
def revoke_invitation(invitation_id: UUID, provider: CurrentProvider, staff: Can_staff_invite, session: DatabaseSession) -> InvitationOut:
    return InvitationOut.model_validate(
        InvitationService(session).revoke(provider_id=staff.provider_id, invitation_id=invitation_id, staff=staff)
    )


@router.post("/admin/providers/{provider_id}/invitations", response_model=InvitationOut, status_code=status.HTTP_201_CREATED)
def invite_provider_admin(
    provider_id: UUID, data: InvitationCreate, admin: PlatformAdmin, session: DatabaseSession, gateway: Gateway
) -> InvitationOut:
    invitation, token = InvitationService(session, gateway=gateway).create(
        provider_id=provider_id, kind="provider_admin", inviter_user_id=admin.user_id, email=data.email,
        role="provider_admin", doctor_id=None, branch_ids=data.branch_ids, audit_staff=None,
    )
    return InvitationOut.model_validate(invitation).model_copy(update={"invitation_token": token})


@router.post("/invitations/accept", response_model=InvitationAcceptOut, status_code=status.HTTP_201_CREATED)
def accept_invitation(data: InvitationAccept, session: DatabaseSession) -> InvitationAcceptOut:
    user, membership = InvitationService(session).accept(token=data.token, password=data.password)
    return InvitationAcceptOut(user_id=user.id, membership_id=membership.id, provider_id=membership.provider_id, role=membership.role)


# ---------------------------------------------------------------- branch scope


@router.put("/staff/memberships/{membership_id}/branches", response_model=BranchAssignmentOut)
def set_branches(
    membership_id: UUID, data: BranchAssignmentSet, provider: CurrentProvider, staff: Can_staff_branch_assign, session: DatabaseSession
) -> BranchAssignmentOut:
    branches = StaffBranchService(session).set_branches(staff=staff, membership_id=membership_id, branch_ids=data.branch_ids)
    return BranchAssignmentOut(membership_id=membership_id, branch_ids=branches)


# ---------------------------------------------------------------- consent


@router.put("/staff/patients/{patient_id}/consents/{consent_type}", response_model=ConsentOut)
def set_consent(
    patient_id: UUID, consent_type: StaffConsentType, data: ConsentSet, provider: CurrentProvider, staff: FrontDesk, session: DatabaseSession
) -> ConsentOut:
    _require_care_if_doctor(session, staff, patient_id, f"consent.{consent_type}.set")
    consent = ConsentService(session).set(
        provider_id=staff.provider_id, patient_id=patient_id, consent_type=consent_type, status_value=data.status,
        source="staff", purpose=data.purpose, scope=data.scope, valid_from=data.valid_from, valid_to=data.valid_to,
        recorded_by_user_id=staff.user_id, audit=_actor(staff),
    )
    return ConsentOut.model_validate(consent)


@router.get("/staff/patients/{patient_id}/consents/{consent_type}", response_model=ConsentOut)
def get_consent(patient_id: UUID, consent_type: ConsentType, provider: CurrentProvider, staff: FrontDesk, session: DatabaseSession) -> ConsentOut:
    service = ConsentService(session)
    service._require_profile(staff.provider_id, patient_id)
    _require_care_if_doctor(session, staff, patient_id, f"consent.{consent_type}.read")
    consent = service.get(staff.provider_id, patient_id, consent_type)
    if consent is None:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail={"code": "CONSENT_NOT_RECORDED", "message": "No consent decision is recorded."})
    return ConsentOut.model_validate(consent)


@router.post("/staff/patients/{patient_id}/portal-identity/verify", response_model=PatientAccountStateOut)
def verify_portal_identity(
    patient_id: UUID,
    provider: CurrentProvider,
    staff: Annotated[StaffContext, Depends(require_staff_roles("provider_admin", "receptionist"))],
    session: DatabaseSession,
    gateway: Gateway,
) -> PatientAccountStateOut:
    ConsentService(session)._require_profile(staff.provider_id, patient_id)
    account = PatientAccountService(session, identity=get_patient_identity_protector(), gateway=gateway).verify_identity_in_person(
        patient_id=patient_id, staff_user_id=staff.user_id, staff_membership_id=staff.membership_id, provider_id=staff.provider_id
    )
    return PatientAccountStateOut(patient_account_id=account.id, identity_state=account.identity_state)


# ---------------------------------------------------------------- access grants


def _require_care_if_doctor(session, staff: StaffContext, patient_id: UUID, action: str) -> None:
    """WP-0 §1: a doctor acts only for patients connected to their own cases and appointments, so a
    doctor shares (or lists the sharing of) a record only with a care relationship (audit D-06).
    provider_admin keeps provider-wide access (§1)."""
    if staff.role != "doctor":
        return
    from app.security.authorization import HISTORY, Actor, AuthorizationEngine, ResourceRef

    AuthorizationEngine(session).require(
        Actor.from_staff(staff), patient_id,
        ResourceRef(category=HISTORY, owner_provider_id=staff.provider_id, resource_type="patient_access_grant"),
        "treatment", action=action,
    )


@router.post("/patients/{patient_id}/access-grants", response_model=AccessGrantOut, status_code=status.HTTP_201_CREATED)
def create_access_grant(
    patient_id: UUID, data: AccessGrantCreate, provider: CurrentProvider, staff: Can_access_grant_manage, session: DatabaseSession
) -> AccessGrantOut:
    _require_care_if_doctor(session, staff, patient_id, "access_grant.create")
    grant = AccessGrantService(session).create(
        patient_id=patient_id, owner_provider_id=staff.provider_id, grantee_provider_id=data.grantee_provider_id,
        scope=data.scope, purpose=data.purpose, expires_at=data.expires_at, grantee_user_id=data.grantee_user_id,
        granted_by="staff", granted_by_user_id=staff.user_id, actor_audit=_actor(staff),
    )
    return AccessGrantOut.model_validate(grant)


@router.get("/patients/{patient_id}/access-grants", response_model=list[AccessGrantOut])
def list_access_grants(patient_id: UUID, provider: CurrentProvider, staff: Can_access_grant_manage, session: DatabaseSession) -> list[AccessGrantOut]:
    ConsentService(session)._require_profile(staff.provider_id, patient_id)
    _require_care_if_doctor(session, staff, patient_id, "access_grant.list")
    grants = AccessGrantService(session).list_for_patient(patient_id=patient_id, provider_id=staff.provider_id)
    return [AccessGrantOut.model_validate(g) for g in grants]


@router.delete("/access-grants/{grant_id}", response_model=AccessGrantOut)
def revoke_access_grant(
    grant_id: UUID, provider: CurrentProvider, staff: Can_access_grant_manage, session: DatabaseSession,
    data: AccessGrantRevoke | None = None,
) -> AccessGrantOut:
    grant = AccessGrantService(session).revoke(
        grant_id=grant_id, allowed=lambda g: g.owner_provider_id == staff.provider_id, revoked_by="staff",
        reason=data.reason if data else None, actor_audit=_actor(staff),
    )
    return AccessGrantOut.model_validate(grant)


# ---------------------------------------------------------------- break-glass


@router.post("/break-glass", response_model=BreakGlassOut, status_code=status.HTTP_201_CREATED)
def start_break_glass(data: BreakGlassCreate, provider: CurrentProvider, staff: Can_break_glass_invoke, session: DatabaseSession) -> BreakGlassOut:
    event_row = BreakGlassService(session).start(
        staff=staff, patient_id=data.patient_id, owner_provider_id=data.owner_provider_id,
        reason_code=data.reason_code, reason_text=data.reason_text,
    )
    return BreakGlassOut.model_validate(event_row)


@router.post("/break-glass/{event_id}/end", response_model=BreakGlassOut)
def end_break_glass(event_id: UUID, provider: CurrentProvider, staff: Can_break_glass_invoke, session: DatabaseSession) -> BreakGlassOut:
    return BreakGlassOut.model_validate(BreakGlassService(session).end(staff=staff, event_id=event_id))


@router.get("/break-glass/reviews", response_model=list[BreakGlassOut])
def pending_break_glass_reviews(provider: CurrentProvider, staff: Can_break_glass_review, session: DatabaseSession) -> list[BreakGlassOut]:
    return [BreakGlassOut.model_validate(e) for e in BreakGlassService(session).pending_reviews(staff.provider_id)]


@router.post("/break-glass/{event_id}/review", response_model=BreakGlassOut)
def review_break_glass(
    event_id: UUID, data: BreakGlassReview, provider: CurrentProvider, staff: Can_break_glass_review, session: DatabaseSession
) -> BreakGlassOut:
    return BreakGlassOut.model_validate(BreakGlassService(session).review(staff=staff, event_id=event_id, outcome=data.outcome, note=data.note))
