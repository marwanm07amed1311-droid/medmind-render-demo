"""The central authorization engine: authorize(actor, patient, resource, purpose).

Gap analysis 5.1. Checks run in this order and the first failure denies:

 1. authenticated actor
 2. tenant and membership (the staff account and membership are still active)
 3. role (which roles may reach which record category, for which purpose)
 4. branch scope (receptionist / lab staff assignments, NC-2)
 5. patient identity state (active patient; a portal account must be identity-verified)
 6. care relationship (treating doctor, encounter participant, ordering doctor,
    or the performing provider's assigned order)
 7. active access grant (patient_access_grants, report_access_grants) or break-glass
 8. grant scope (full_record / history_only / reports_only), purpose and expiry
 9. consent or other legal basis (the consent behind a grant is still granted)
10. current provider status (the actor's provider is active and verified)

Default deny. Every denial answers the same 404 as an unknown patient, so the
API never reveals whether a record exists elsewhere. Cross-provider decisions
(allowed or denied), break-glass use and patient self-access are written to the
audit log with the purpose; own-provider reads are audited by their routes.

Service identities (AI receptionist, voice, MCP, WhatsApp) get no clinical
access here (AI_PATIENT_IDENTITY_MECHANISM_APPROVED stays False).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.models._common import as_utc, utcnow
from app.models.appointment import Appointment
from app.models.auth import ProviderMembership, UserAccount
from app.models.clinical_depth import EncounterParticipant
from app.models.clinical_orders import LabOrder, RadiologyOrder, ServiceRequest
from app.models.diagnostic_reports import ReportAccessGrant
from app.models.ehr_encounter import EHREncounter
from app.models.identity import BreakGlassEvent, PatientAccount
from app.models.patient import Patient
from app.models.patient_access_grant import PatientAccessGrant
from app.models.patient_consent import PatientConsent
from app.models.patient_provider_profile import PatientProviderProfile
from app.models.provider import Provider
from app.security.branch_scope import staff_branch_scope
from app.security.permissions import has_permission
from app.security.staff_context import StaffContext
from app.services.audit_writer import write_audit

# Record categories.
HISTORY = "history"  # conditions, allergies, medications, encounters, vitals, diagnoses, plans
NOTE = "note"  # clinical notes
REPORT = "report"  # diagnostic reports and released documents
ORDER = "order"  # an order assigned to the performing provider (minimum necessary demographics)

PURPOSES = frozenset(
    {"treatment", "lab_processing", "report_review", "patient_access", "emergency", "operations", "audit"}
)

SCOPE_COVERS = {
    "full_record": frozenset({HISTORY, NOTE, REPORT}),
    "history_only": frozenset({HISTORY, NOTE}),
    "reports_only": frozenset({REPORT}),
}

# Grant purposes that can serve a requested purpose.
GRANT_PURPOSES_FOR = {
    "treatment": frozenset(
        {"treatment", "referral_results", "continuity_of_care", "second_opinion", "patient_request"}
    ),
    "emergency": frozenset({"emergency", "treatment", "continuity_of_care"}),
}

# Role -> categories it may ever read (step 3). Mirrors the existing staff EHR policy:
# receptionists and provider admins have no clinical access.
ROLE_CATEGORIES = {
    "doctor": frozenset({HISTORY, NOTE, REPORT}),
    "lab_staff": frozenset({ORDER, REPORT}),
    "provider_admin": frozenset(),
    "receptionist": frozenset(),
}

CARE_APPOINTMENT_STATUSES = ("confirmed", "completed")


@dataclass(frozen=True)
class Actor:
    kind: str  # staff | patient | service
    provider_id: UUID | None = None
    user_id: UUID | None = None
    membership_id: UUID | None = None
    role: str | None = None
    doctor_id: UUID | None = None
    patient_account_id: UUID | None = None
    patient_id: UUID | None = None
    service_name: str | None = None

    @classmethod
    def from_staff(cls, staff: StaffContext) -> "Actor":
        return cls(
            kind="staff",
            provider_id=staff.provider_id,
            user_id=staff.user_id,
            membership_id=staff.membership_id,
            role=staff.role,
            doctor_id=staff.doctor_id,
        )

    @classmethod
    def patient(cls, *, patient_account_id: UUID, patient_id: UUID) -> "Actor":
        return cls(kind="patient", patient_account_id=patient_account_id, patient_id=patient_id)

    @classmethod
    def service(cls, *, service_name: str, provider_id: UUID | None) -> "Actor":
        return cls(kind="service", service_name=service_name, provider_id=provider_id)


@dataclass(frozen=True)
class ResourceRef:
    category: str
    owner_provider_id: UUID
    resource_type: str = "patient_record"
    resource_id: UUID | None = None
    branch_id: UUID | None = None
    diagnostic_report_id: UUID | None = None
    lab_order_id: UUID | None = None
    radiology_order_id: UUID | None = None
    # Only released artifacts are visible outside the owning provider's own staff.
    released: bool = False


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason_code: str
    basis: str | None = None
    scope: str | None = None
    grant_id: UUID | None = None

    @classmethod
    def deny(cls, reason: str) -> "Decision":
        return cls(False, reason)


def not_found() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={"code": "PATIENT_NOT_FOUND", "message": "No patient record with this id is available."},
    )


class AuthorizationEngine:
    def __init__(self, session: Session) -> None:
        self.session = session

    # ------------------------------------------------------------------ public
    def authorize(self, actor: Actor, patient_id: UUID, resource: ResourceRef, purpose: str) -> Decision:
        if purpose not in PURPOSES:
            return Decision.deny("UNKNOWN_PURPOSE")
        if actor.kind == "patient":
            return self._authorize_patient(actor, patient_id, resource, purpose)
        if actor.kind == "service":
            return Decision.deny("SERVICE_IDENTITY_NO_CLINICAL_ACCESS")
        if actor.kind != "staff":
            return Decision.deny("UNAUTHENTICATED")
        return self._authorize_staff(actor, patient_id, resource, purpose)

    def require(
        self,
        actor: Actor,
        patient_id: UUID,
        resource: ResourceRef,
        purpose: str,
        *,
        action: str = "record.read",
    ) -> Decision:
        """authorize() + audit; raises the uniform 404 on denial.

        On a denial the caller's unfinished work is rolled back BEFORE the denial is audited and
        committed, so a refused request can never commit a partial write (audit D-12).
        """
        decision = self.authorize(actor, patient_id, resource, purpose)
        if not decision.allowed:
            self.session.rollback()
        cross = actor.kind == "staff" and actor.provider_id != resource.owner_provider_id
        if cross or actor.kind != "staff" or decision.basis == "break_glass" or not decision.allowed:
            self._audit(actor, patient_id, resource, purpose, decision, action)
        if not decision.allowed:
            raise not_found()
        return decision

    # ------------------------------------------------------------------ staff
    def _authorize_staff(self, actor: Actor, patient_id: UUID, resource: ResourceRef, purpose: str) -> Decision:
        # 1. authenticated actor
        if actor.user_id is None or actor.membership_id is None or actor.provider_id is None:
            return Decision.deny("UNAUTHENTICATED")
        # 2. tenant and membership still active
        membership = self.session.scalar(
            select(ProviderMembership)
            .join(UserAccount, UserAccount.id == ProviderMembership.user_id)
            .where(
                ProviderMembership.id == actor.membership_id,
                ProviderMembership.user_id == actor.user_id,
                ProviderMembership.provider_id == actor.provider_id,
                ProviderMembership.is_active == True,  # noqa: E712
                UserAccount.is_active == True,  # noqa: E712
            )
        )
        if membership is None or membership.role != actor.role:
            return Decision.deny("MEMBERSHIP_INACTIVE")
        # 3. role
        if resource.category not in ROLE_CATEGORIES.get(actor.role or "", frozenset()):
            return Decision.deny("ROLE_NOT_PERMITTED")
        # 4. branch scope: the same rule as the directory (STAFF_BRANCH_SCOPE_MODE, audit D-10).
        #    Applies when the caller supplies the resource's branch; diagnostic orders carry no
        #    branch yet (open item D-31, see docs/clinical_network/audit_2026-11-21/C_DEFECT_REGISTER.md).
        if resource.branch_id is not None:
            branches = staff_branch_scope(self.session, StaffContext(
                user_id=actor.user_id, membership_id=actor.membership_id, provider_id=actor.provider_id,
                role=actor.role, doctor_id=actor.doctor_id,
            ))
            if branches is not None and resource.branch_id not in branches:
                return Decision.deny("BRANCH_OUT_OF_SCOPE")
        # 5. patient identity state
        patient = self.session.get(Patient, patient_id)
        if patient is None or not patient.is_active:
            return Decision.deny("PATIENT_UNAVAILABLE")
        # 10 (checked early, needed by every path). current provider status: own-provider work
        # needs an active (not suspended/archived) provider; cross-provider sharing needs a
        # verified, fully active one.
        cross = resource.owner_provider_id != actor.provider_id
        if not self._provider_active(actor.provider_id, strict=cross):
            return Decision.deny("PROVIDER_NOT_ACTIVE")

        if resource.owner_provider_id == actor.provider_id:
            return self._own_provider(actor, patient_id, resource, purpose)
        return self._cross_provider(actor, patient_id, resource, purpose)

    def _own_provider(self, actor: Actor, patient_id: UUID, resource: ResourceRef, purpose: str) -> Decision:
        if not self._has_profile(patient_id, actor.provider_id):
            return Decision.deny("NO_PROFILE_AT_PROVIDER")
        if actor.role == "doctor":
            if purpose not in ("treatment", "emergency", "report_review"):
                return Decision.deny("PURPOSE_NOT_PERMITTED")
            if self._doctor_in_care(actor, patient_id, actor.provider_id):
                return Decision(True, "OK", basis="care_relationship")
            # Report-review purpose: a doctor holding the reviewer qualification at this provider.
            if purpose == "report_review" and resource.category == REPORT and has_permission(
                self.session, actor.user_id, actor.provider_id, actor.role, "diagnostic_report.review"
            ):
                return Decision(True, "OK", basis="reviewer_role")
            bg = self._break_glass(actor, patient_id, resource)
            return bg or Decision.deny("NO_CARE_RELATIONSHIP")
        if actor.role == "lab_staff":
            if purpose not in ("lab_processing", "report_review"):
                return Decision.deny("PURPOSE_NOT_PERMITTED")
            if resource.category == ORDER and not self._order_assigned(actor.provider_id, patient_id, resource):
                return Decision.deny("ORDER_NOT_ASSIGNED")
            if purpose == "report_review" and not has_permission(
                self.session, actor.user_id, actor.provider_id, actor.role, "diagnostic_report.review"
            ):
                return Decision.deny("NOT_A_QUALIFIED_REVIEWER")
            return Decision(True, "OK", basis="order_assignment" if resource.category == ORDER else "own_provider")
        return Decision.deny("ROLE_NOT_PERMITTED")

    def _cross_provider(self, actor: Actor, patient_id: UUID, resource: ResourceRef, purpose: str) -> Decision:
        if actor.role != "doctor":
            return Decision.deny("CROSS_PROVIDER_ROLE_NOT_PERMITTED")
        if purpose not in GRANT_PURPOSES_FOR:
            return Decision.deny("PURPOSE_NOT_PERMITTED")
        # Outside the owner provider only released reports are ever visible.
        if resource.category == REPORT and not resource.released:
            return Decision.deny("NOT_RELEASED")
        # 6. the doctor must be in care of the patient at their own provider, unless a grant names them.
        in_care = self._has_profile(patient_id, actor.provider_id) and self._doctor_in_care(
            actor, patient_id, actor.provider_id
        )
        now = utcnow()

        # 7-9. patient-level grant
        grants = self.session.scalars(
            select(PatientAccessGrant).where(
                PatientAccessGrant.patient_id == patient_id,
                PatientAccessGrant.owner_provider_id == resource.owner_provider_id,
                PatientAccessGrant.grantee_provider_id == actor.provider_id,
                PatientAccessGrant.revoked_at.is_(None),
            )
        ).all()
        for grant in grants:
            if grant.expires_at is not None and as_utc(grant.expires_at) <= now:
                continue
            if resource.category not in SCOPE_COVERS.get(grant.scope, frozenset()):
                continue
            if grant.purpose not in GRANT_PURPOSES_FOR[purpose]:
                continue
            if grant.grantee_user_id is not None and grant.grantee_user_id != actor.user_id:
                continue
            if grant.grantee_user_id is None and not in_care:
                continue
            if grant.consent_id is not None and not self._consent_valid(grant.consent_id, now):
                continue
            if not self._provider_active(resource.owner_provider_id, allow_suspended=True):
                continue
            return Decision(True, "OK", basis="access_grant", scope=grant.scope, grant_id=grant.id)

        # report-level grant (ordering provider after release)
        if resource.category == REPORT and resource.diagnostic_report_id is not None and in_care:
            report_grant = self.session.scalar(
                select(ReportAccessGrant).where(
                    ReportAccessGrant.diagnostic_report_id == resource.diagnostic_report_id,
                    ReportAccessGrant.grantee_provider_id == actor.provider_id,
                    ReportAccessGrant.patient_id == patient_id,
                    ReportAccessGrant.revoked_at.is_(None),
                )
            )
            if report_grant is not None and as_utc(report_grant.expires_at) > now:
                if report_grant.consent_id is None or self._consent_valid(report_grant.consent_id, now):
                    return Decision(True, "OK", basis="report_grant", scope="report", grant_id=report_grant.id)

        bg = self._break_glass(actor, patient_id, resource)
        return bg or Decision.deny("NO_ACTIVE_GRANT")

    # ------------------------------------------------------------------ patient
    def _authorize_patient(self, actor: Actor, patient_id: UUID, resource: ResourceRef, purpose: str) -> Decision:
        if actor.patient_account_id is None or actor.patient_id is None:
            return Decision.deny("UNAUTHENTICATED")
        if purpose != "patient_access":
            return Decision.deny("PURPOSE_NOT_PERMITTED")
        if actor.patient_id != patient_id:
            return Decision.deny("NOT_OWN_RECORD")
        account = self.session.get(PatientAccount, actor.patient_account_id)
        if account is None or not account.is_active or account.patient_id != patient_id:
            return Decision.deny("ACCOUNT_INACTIVE")
        if account.identity_state != "identity_verified":
            return Decision.deny("IDENTITY_NOT_VERIFIED")
        patient = self.session.get(Patient, patient_id)
        if patient is None or not patient.is_active:
            return Decision.deny("PATIENT_UNAVAILABLE")
        if resource.category in (REPORT, NOTE) and not resource.released:
            return Decision.deny("NOT_RELEASED")
        if resource.category == ORDER:
            return Decision.deny("ROLE_NOT_PERMITTED")
        return Decision(True, "OK", basis="patient_self")

    # ------------------------------------------------------------------ helpers
    def _provider_active(self, provider_id: UUID | None, *, strict: bool = True, allow_suspended: bool = False) -> bool:
        provider = self.session.get(Provider, provider_id) if provider_id else None
        if provider is None:
            return False
        if allow_suspended:
            # The record owner may be suspended later; its patients' records stay shareable, not archived ones.
            return provider.lifecycle_status != "archived"
        if not strict:
            return bool(provider.is_active) and provider.lifecycle_status not in ("suspended", "archived")
        return bool(provider.is_active) and provider.lifecycle_status == "active" and provider.verification_status == "verified"

    def _has_profile(self, patient_id: UUID, provider_id: UUID | None) -> bool:
        return bool(
            self.session.scalar(
                select(
                    exists().where(
                        PatientProviderProfile.patient_id == patient_id,
                        PatientProviderProfile.provider_id == provider_id,
                        PatientProviderProfile.is_active == True,  # noqa: E712
                    )
                )
            )
        )

    def _doctor_in_care(self, actor: Actor, patient_id: UUID, provider_id: UUID | None) -> bool:
        conditions = []
        if actor.doctor_id is not None:
            conditions.append(
                exists().where(
                    EHREncounter.provider_id == provider_id,
                    EHREncounter.patient_id == patient_id,
                    EHREncounter.doctor_id == actor.doctor_id,
                )
            )
            conditions.append(
                exists().where(
                    Appointment.provider_id == provider_id,
                    Appointment.patient_id == patient_id,
                    Appointment.doctor_id == actor.doctor_id,
                    Appointment.status.in_(CARE_APPOINTMENT_STATUSES),
                )
            )
            conditions.append(
                exists().where(
                    ServiceRequest.provider_id == provider_id,
                    ServiceRequest.patient_id == patient_id,
                    ServiceRequest.requesting_doctor_id == actor.doctor_id,
                )
            )
        conditions.append(
            exists().where(
                EncounterParticipant.provider_id == provider_id,
                EncounterParticipant.patient_id == patient_id,
                EncounterParticipant.membership_id == actor.membership_id,
            )
        )
        for condition in conditions:
            if self.session.scalar(select(condition)):
                return True
        return False

    def _order_assigned(self, provider_id: UUID | None, patient_id: UUID, resource: ResourceRef) -> bool:
        if resource.lab_order_id is not None:
            order = self.session.get(LabOrder, resource.lab_order_id)
        elif resource.radiology_order_id is not None:
            order = self.session.get(RadiologyOrder, resource.radiology_order_id)
        else:
            return False
        return (
            order is not None
            and order.performing_provider_id == provider_id
            and order.patient_id == patient_id
            and order.status != "cancelled"
        )

    def _consent_valid(self, consent_id: UUID, now: datetime) -> bool:
        consent = self.session.get(PatientConsent, consent_id)
        if consent is None or consent.status != "granted":
            return False
        if consent.valid_from is not None and as_utc(consent.valid_from) > now:
            return False
        if consent.valid_to is not None and as_utc(consent.valid_to) <= now:
            return False
        return True

    def _break_glass(self, actor: Actor, patient_id: UUID, resource: ResourceRef) -> Decision | None:
        if actor.role != "doctor":
            return None
        now = utcnow()
        events = self.session.scalars(
            select(BreakGlassEvent).where(
                BreakGlassEvent.membership_id == actor.membership_id,
                BreakGlassEvent.patient_id == patient_id,
                BreakGlassEvent.ended_at.is_(None),
            )
        ).all()
        for event_row in events:
            if as_utc(event_row.expires_at) <= now:
                continue
            if event_row.owner_provider_id is not None and event_row.owner_provider_id != resource.owner_provider_id:
                continue
            if resource.category not in SCOPE_COVERS.get(event_row.scope, frozenset()):
                continue
            if resource.category == REPORT and resource.owner_provider_id != actor.provider_id and not resource.released:
                continue
            return Decision(True, "OK", basis="break_glass", scope=event_row.scope, grant_id=event_row.id)
        return None

    def _audit(self, actor: Actor, patient_id: UUID, resource: ResourceRef, purpose: str, decision: Decision, action: str) -> None:
        provider_id = actor.provider_id or resource.owner_provider_id
        write_audit(
            self.session,
            provider_id=provider_id,
            action=action,
            resource_type=resource.resource_type,
            resource_id=resource.resource_id,
            outcome="success" if decision.allowed else "denied",
            actor_type=actor.kind if actor.kind in ("staff", "patient", "service") else "system",
            user_id=actor.user_id,
            membership_id=actor.membership_id,
            patient_account_id=actor.patient_account_id,
            service_name=actor.service_name,
            patient_id=patient_id,
            purpose=purpose,
            branch_id=resource.branch_id,
            reason_code=decision.reason_code,
            access_basis=decision.basis,
            grant_id=decision.grant_id,
            commit=True,
        )


def authorize(session: Session, actor: Actor, patient_id: UUID, resource: ResourceRef, purpose: str) -> Decision:
    """Functional entry point required by the specification."""
    return AuthorizationEngine(session).authorize(actor, patient_id, resource, purpose)
