"""P1 compliance: retention policies, data-subject requests, external systems (gap analysis 4.8).

Nothing here approves anything legally. Retention policies stay
'pending_legal_review' until a reviewer's recorded decision is entered, and only an
approved policy can be marked enforced (CK_data_retention_policies_enforced).
evaluate_retention() REPORTS what an enforced policy would affect; it deletes only
operational rows with no clinical value (expired revoked-token entries, delivered
notification logs) and never clinical records.
"""

from __future__ import annotations

import json
from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models._common import utcnow
from app.models.clinical_depth import ConsultationTranscript
from app.models.compliance import DataAccessRequest, DataRetentionPolicy, ExternalIdentifier, ExternalSystem, IntegrationCredential
from app.models.diagnostic_reports import DiagnosticReport, ReportRevision
from app.models.messaging import NotificationDeliveryLog
from app.models.patient import Patient
from app.models.patient_record import PatientRecordIndex
from app.services.audit_writer import write_audit

RETENTION_TARGETS = {
    # data_class: (model, timestamp column, may be deleted automatically)
    "consultation_transcript": (ConsultationTranscript, ConsultationTranscript.created_at, False),
    "notification_delivery_log": (NotificationDeliveryLog, NotificationDeliveryLog.created_at, True),
}
REQUEST_DUE_DAYS = 30  # operational target only; the legal deadline is pending Egyptian legal review


def _error(http: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=http, detail={"code": code, "message": message})


def evaluate_retention(session: Session) -> dict:
    report = {}
    for policy in session.scalars(select(DataRetentionPolicy).where(DataRetentionPolicy.is_enforced == True)):  # noqa: E712
        target = RETENTION_TARGETS.get(policy.data_class)
        if target is None:
            report[policy.data_class] = {"status": "unsupported_data_class"}
            continue
        model, column, deletable = target
        cutoff = utcnow() - timedelta(days=policy.retention_days)
        count = session.scalar(select(func.count()).select_from(model).where(column < cutoff)) or 0
        deleted = 0
        if deletable and policy.action == "delete" and count:
            deleted = session.execute(delete(model).where(column < cutoff)).rowcount or 0
        report[policy.data_class] = {"eligible": int(count), "deleted": int(deleted), "action": policy.action}
    session.commit()
    return report


class ComplianceService:
    def __init__(self, session: Session) -> None:
        self.db = session

    # ------------------------------------------------------------------ retention
    def create_policy(self, *, data, user_id: UUID, provider_id: UUID) -> DataRetentionPolicy:
        version = (self.db.scalar(select(func.max(DataRetentionPolicy.version)).where(
            DataRetentionPolicy.data_class == data.data_class, DataRetentionPolicy.jurisdiction == data.jurisdiction)) or 0) + 1
        policy = DataRetentionPolicy(id=uuid4(), version=version, created_by_user_id=user_id, legal_review_status="pending_legal_review",
                                     is_enforced=False, **data.model_dump())
        self.db.add(policy)
        write_audit(self.db, provider_id=provider_id, action="retention_policy.create", resource_type="data_retention_policy",
                    resource_id=policy.id, outcome="success", user_id=user_id, actor_type="platform_admin")
        self.db.commit()
        return policy

    def record_legal_review(self, *, policy_id: UUID, outcome: str, enforce: bool, note: str, user_id: UUID, provider_id: UUID) -> DataRetentionPolicy:
        policy = self.db.get(DataRetentionPolicy, policy_id)
        if policy is None:
            raise _error(status.HTTP_404_NOT_FOUND, "POLICY_NOT_FOUND", "No such retention policy.")
        if enforce and outcome != "approved":
            raise _error(status.HTTP_409_CONFLICT, "LEGAL_APPROVAL_REQUIRED", "Only a legally approved policy can be enforced.")
        policy.legal_review_status = outcome
        policy.is_enforced = enforce
        policy.legal_basis_note = note
        write_audit(self.db, provider_id=provider_id, action="retention_policy.legal_review", resource_type="data_retention_policy",
                    resource_id=policy.id, outcome="success", user_id=user_id, actor_type="platform_admin", reason_code=outcome)
        self.db.commit()
        return policy

    # ------------------------------------------------------------------ data-subject requests
    def create_request(self, *, patient, request_type: str, provider_id: UUID | None, details: str | None) -> DataAccessRequest:
        if patient.identity_state != "identity_verified":
            raise _error(status.HTTP_403_FORBIDDEN, "IDENTITY_NOT_VERIFIED", "Verify your identity first.")
        if request_type == "correction" and (provider_id is None or not details):
            raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "CORRECTION_DETAILS_REQUIRED", "Say which provider holds the record and what is wrong.")
        row = DataAccessRequest(id=uuid4(), patient_id=patient.patient_id, patient_account_id=patient.patient_account_id, provider_id=provider_id,
                                request_type=request_type, status="received", details=details,
                                due_by=(utcnow() + timedelta(days=REQUEST_DUE_DAYS)).date())
        self.db.add(row)
        self.db.flush()
        audit_provider = provider_id or self._any_provider(patient.patient_id)
        write_audit(self.db, provider_id=audit_provider, action=f"data_request.{request_type}", resource_type="data_access_request",
                    resource_id=row.id, outcome="success", actor_type="patient", patient_account_id=patient.patient_account_id, patient_id=patient.patient_id)
        self.db.commit()
        return row

    def _any_provider(self, patient_id: UUID) -> UUID:
        from app.models.patient_provider_profile import PatientProviderProfile

        return self.db.scalar(select(PatientProviderProfile.provider_id).where(PatientProviderProfile.patient_id == patient_id))

    def export_bundle(self, *, patient) -> dict:
        """The patient's own data: demographics and every released record version, as JSON."""
        from app.models.identity import PatientContact

        patient_row = self.db.get(Patient, patient.patient_id)
        reports = []
        for report in self.db.scalars(select(DiagnosticReport).where(DiagnosticReport.patient_id == patient.patient_id, DiagnosticReport.released_revision_no.is_not(None))):
            revisions = self.db.scalars(select(ReportRevision).where(
                ReportRevision.diagnostic_report_id == report.id, ReportRevision.status.in_(("released", "superseded"))).order_by(ReportRevision.revision_no))
            reports.append({"id": str(report.id), "provider_id": str(report.provider_id), "title": report.title, "type": report.report_type,
                            "versions": [{"revision_no": r.revision_no, "released_at": r.released_at.isoformat() if r.released_at else None,
                                          "change_reason": r.change_reason, "content": json.loads(r.content_json)} for r in revisions]})
        timeline = [{"resource_type": i.resource_type, "resource_id": str(i.resource_id), "title": i.title, "released_at": i.released_at.isoformat()}
                    for i in self.db.scalars(select(PatientRecordIndex).where(PatientRecordIndex.patient_id == patient.patient_id))]
        contacts = [{"type": c.contact_type, "value": c.value_masked, "verified": c.is_verified}
                    for c in self.db.scalars(select(PatientContact).where(PatientContact.patient_id == patient.patient_id))]
        row = self.create_request(patient=patient, request_type="export", provider_id=None, details=None)
        row.status, row.resolved_at, row.resolution_note = "completed", utcnow(), "self-service export"
        self.db.commit()
        return {"format": "medmind-export-v1", "generated_at": utcnow().isoformat(),
                "patient": {"patient_code": patient_row.patient_code, "name": patient_row.full_name_ar, "name_en": patient_row.full_name_en,
                            "date_of_birth": patient_row.date_of_birth.isoformat() if patient_row.date_of_birth else None,
                            "masked_national_id": f"**********{patient_row.national_id_last4}"},
                "contacts": contacts, "reports": reports, "timeline": timeline}

    def resolve_request(self, *, staff, request_id: UUID, new_status: str, note: str) -> DataAccessRequest:
        row = self.db.get(DataAccessRequest, request_id)
        if row is None or row.provider_id != staff.provider_id:
            raise _error(status.HTTP_404_NOT_FOUND, "REQUEST_NOT_FOUND", "No such request for this provider.")
        if row.status in ("completed", "rejected"):
            raise _error(status.HTTP_409_CONFLICT, "REQUEST_CLOSED", "This request is already closed.")
        row.status = new_status
        row.resolution_note = note
        if new_status in ("completed", "rejected"):
            row.resolved_at, row.resolved_by_user_id = utcnow(), staff.user_id
        write_audit(self.db, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id,
                    action=f"data_request.{new_status}", resource_type="data_access_request", resource_id=row.id,
                    patient_id=row.patient_id, outcome="success")
        self.db.commit()
        return row

    # ------------------------------------------------------------------ integrations
    def create_system(self, *, staff, data) -> ExternalSystem:
        row = ExternalSystem(id=uuid4(), provider_id=staff.provider_id, is_active=True, **data.model_dump())
        self.db.add(row)
        write_audit(self.db, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id,
                    action="external_system.create", resource_type="external_system", resource_id=row.id, outcome="success")
        self.db.commit()
        return row

    def _system(self, staff, system_id: UUID) -> ExternalSystem:
        row = self.db.get(ExternalSystem, system_id)
        if row is None or row.provider_id != staff.provider_id:
            raise _error(status.HTTP_404_NOT_FOUND, "SYSTEM_NOT_FOUND", "No such external system.")
        return row

    def add_credential(self, *, staff, system_id: UUID, credential_type: str, secret_ref: str) -> IntegrationCredential:
        system = self._system(staff, system_id)
        version = (self.db.scalar(select(func.max(IntegrationCredential.version)).where(
            IntegrationCredential.external_system_id == system.id, IntegrationCredential.credential_type == credential_type)) or 0) + 1
        for old in self.db.scalars(select(IntegrationCredential).where(IntegrationCredential.external_system_id == system.id,
                                                                       IntegrationCredential.credential_type == credential_type,
                                                                       IntegrationCredential.is_active == True)):  # noqa: E712
            old.is_active, old.rotated_at = False, utcnow()
        row = IntegrationCredential(id=uuid4(), external_system_id=system.id, credential_type=credential_type, secret_ref=secret_ref, version=version, is_active=True)
        self.db.add(row)
        write_audit(self.db, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id,
                    action="integration_credential.rotate", resource_type="integration_credential", resource_id=row.id, outcome="success")
        self.db.commit()
        return row

    def add_identifier(self, *, staff, system_id: UUID, resource_type: str, local_id: UUID, external_value: str) -> ExternalIdentifier:
        system = self._system(staff, system_id)
        row = ExternalIdentifier(id=uuid4(), external_system_id=system.id, resource_type=resource_type, local_id=local_id, external_value=external_value)
        self.db.add(row)
        self.db.commit()
        return row
