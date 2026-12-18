"""P0.3 diagnostic report review and release (gap analysis 5.4, 5.5; Addendum 2).

Lifecycle: draft -> under_review -> released -> amended. Content lives in
report_revisions; a released revision never changes (trigger + ORM guard).

Release is ONE database transaction: the revision and report status, the review
record, the service event, the record release event, the patient record index,
the ordering provider's report grant, the referral/order completion and the
outbox event are committed together or not at all. A notification failure later
can never change the released report (notifications only read the outbox).

Only a human staff member holding diagnostic_report.release (the
diagnostic_reviewer role) can release, only an approved revision, only
human-entered content (AI output is provenance), and by default not the person
who authored or submitted it (REPORT_RELEASE_REQUIRES_DISTINCT_REVIEWER).
"""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models._common import utcnow
from app.models.clinical_orders import LabOrder, RadiologyOrder, Referral, ServiceRequest
from app.models.diagnostic_reports import (
    DiagnosticAIReview,
    DiagnosticReport,
    MedicalDocument,
    ReportAccessGrant,
    ReportReview,
    ReportRevision,
)
from app.models.lab_report import LabReport
from app.models.lab_result import LabResult
from app.models.patient_record import PatientRecordIndex, RecordReleaseEvent, ServiceEvent
from app.models.radiology_report import RadiologyReport
from app.security.authorization import REPORT, Actor, AuthorizationEngine, ResourceRef
from app.security.permissions import has_permission
from app.security.staff_context import StaffContext
from app.services.access_control_service import ConsentService
from app.services.audit_writer import write_audit
from app.services.document_storage import releasable_scan_status
from app.services.outbox import add_outbox_event


def _error(http: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=http, detail={"code": code, "message": message})


def _not_found() -> HTTPException:
    return _error(status.HTTP_404_NOT_FOUND, "REPORT_NOT_FOUND", "No such diagnostic report.")


def canonical_content(content: dict) -> tuple[str, str]:
    text = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return text, hashlib.sha256(text.encode("utf-8")).hexdigest()


def locked_report_statement(report_id: UUID):
    """SELECT ... FROM diagnostic_reports WITH (UPDLOCK, ROWLOCK) on SQL Server (no hint elsewhere)."""
    return (
        select(DiagnosticReport)
        .where(DiagnosticReport.id == report_id)
        .with_hint(DiagnosticReport, "WITH (UPDLOCK, ROWLOCK)", "mssql")
        .execution_options(populate_existing=True)
    )


class DiagnosticReportService:
    def __init__(self, session: Session, settings: Settings | None = None) -> None:
        self.db = session
        self.settings = settings or get_settings()
        self.engine = AuthorizationEngine(session)

    # ------------------------------------------------------------------ helpers
    def _audit(self, staff: StaffContext, report: DiagnosticReport, action: str, **kwargs) -> None:
        write_audit(
            self.db, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id,
            action=action, resource_type="diagnostic_report", resource_id=report.id, patient_id=report.patient_id,
            outcome="success", **kwargs,
        )

    def _review_row(self, staff: StaffContext, report: DiagnosticReport, revision: ReportRevision, action: str, comment: str | None = None) -> None:
        self.db.add(ReportReview(
            id=uuid4(), diagnostic_report_id=report.id, revision_id=revision.id, provider_id=report.provider_id,
            reviewer_user_id=staff.user_id, reviewer_membership_id=staff.membership_id, action=action, comment=comment,
        ))

    def _revision(self, report: DiagnosticReport, revision_no: int | None = None) -> ReportRevision:
        return self.db.scalar(
            select(ReportRevision).where(
                ReportRevision.diagnostic_report_id == report.id,
                ReportRevision.revision_no == (revision_no or report.current_revision_no),
            )
        )

    def resource(self, report: DiagnosticReport) -> ResourceRef:
        return ResourceRef(
            category=REPORT, owner_provider_id=report.provider_id, resource_type="diagnostic_report", resource_id=report.id,
            diagnostic_report_id=report.id, lab_order_id=report.lab_order_id, released=report.status in ("released", "amended"),
        )

    def _own(self, staff: StaffContext, report_id: UUID) -> DiagnosticReport:
        report = self.db.get(DiagnosticReport, report_id)
        if report is None or report.provider_id != staff.provider_id:
            raise _not_found()
        return report

    def _own_locked(self, staff: StaffContext, report_id: UUID) -> DiagnosticReport:
        """The report row, locked for this transaction and re-read, so two concurrent releases or
        amendments of one report run one after the other (audit D-16). SQLAlchemy's SQL Server
        dialect ignores with_for_update(), so the lock is an explicit table hint."""
        report = self._own(staff, report_id)
        return self.db.scalars(locked_report_statement(report.id)).one()

    @staticmethod
    def _conflict() -> HTTPException:
        return _error(status.HTTP_409_CONFLICT, "REPORT_CHANGED_CONCURRENTLY", "The report was changed by someone else. Reload it and try again.")

    def _require_permission(self, staff: StaffContext, code: str) -> None:
        if not has_permission(self.db, staff.user_id, staff.provider_id, staff.role, code):
            raise _error(status.HTTP_403_FORBIDDEN, "STAFF_PERMISSION_DENIED", "This staff role is not allowed to perform this operation.")

    # ------------------------------------------------------------------ drafts
    def create_draft(
        self, *, staff: StaffContext, patient_id: UUID, report_type: str, title: str, content: dict,
        lab_order_id: UUID | None = None, radiology_order_id: UUID | None = None, radiology_study_id: UUID | None = None,
        referral_id: UUID | None = None, lab_report_id: UUID | None = None, ai_lab_report_id: UUID | None = None,
        ai_radiology_report_id: UUID | None = None,
    ) -> dict:
        existing = None
        if lab_order_id is not None:
            existing = self.db.scalar(select(DiagnosticReport).where(DiagnosticReport.lab_order_id == lab_order_id))
        if radiology_order_id is not None:
            existing = self.db.scalar(select(DiagnosticReport).where(DiagnosticReport.radiology_order_id == radiology_order_id))
        if existing is not None:
            raise _error(status.HTTP_409_CONFLICT, "REPORT_EXISTS", "This order already has a report; amend it instead.")
        if ai_radiology_report_id is not None:
            ai = self.db.get(RadiologyReport, ai_radiology_report_id)
            if ai is None or ai.provider_id != staff.provider_id or ai.patient_id not in (None, patient_id):
                raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "AI_REPORT_INVALID", "The AI output does not belong to this order.")
        report = DiagnosticReport(
            id=uuid4(), provider_id=staff.provider_id, patient_id=patient_id, report_type=report_type, title=title,
            referral_id=referral_id, lab_order_id=lab_order_id, radiology_order_id=radiology_order_id,
            radiology_study_id=radiology_study_id, ai_lab_report_id=ai_lab_report_id, ai_radiology_report_id=ai_radiology_report_id,
            status="draft", current_revision_no=1, created_by_user_id=staff.user_id,
        )
        self.db.add(report)
        self.db.flush()
        text, digest = canonical_content(content)
        revision = ReportRevision(
            id=uuid4(), diagnostic_report_id=report.id, provider_id=report.provider_id, patient_id=patient_id, revision_no=1,
            status="draft", content_json=text, content_sha256=digest, lab_report_id=lab_report_id, created_by_user_id=staff.user_id,
        )
        self.db.add(revision)
        self._audit(staff, report, "diagnostic_report.draft")
        self.db.commit()
        return {"diagnostic_report_id": report.id, "revision_no": 1, "status": report.status}

    def record_ai_review(self, *, staff: StaffContext, report_id: UUID, decision: str, note: str | None) -> DiagnosticAIReview:
        report = self._own(staff, report_id)
        if report.ai_lab_report_id is None and report.ai_radiology_report_id is None:
            raise _error(status.HTTP_409_CONFLICT, "NO_AI_OUTPUT", "This report has no AI output to review.")
        self.db.execute(update(DiagnosticAIReview).where(DiagnosticAIReview.diagnostic_report_id == report.id).values(is_current=False))
        row = DiagnosticAIReview(
            id=uuid4(), provider_id=report.provider_id, diagnostic_report_id=report.id, lab_report_id=report.ai_lab_report_id,
            radiology_report_id=report.ai_radiology_report_id, decision=decision, reviewer_user_id=staff.user_id, note=note, is_current=True,
        )
        self.db.add(row)
        self._audit(staff, report, "diagnostic_report.ai_review", reason_code=decision)
        self.db.commit()
        return row

    # ------------------------------------------------------------------ submit / review
    def submit(self, *, staff: StaffContext, report_id: UUID) -> DiagnosticReport:
        self._require_permission(staff, "diagnostic_report.submit")
        report = self._own(staff, report_id)
        revision = self._revision(report)
        if revision.status != "draft":
            raise _error(status.HTTP_409_CONFLICT, "REVISION_NOT_DRAFT", "Only a draft can be submitted for review.")
        revision.status = "under_review"
        revision.submitted_at = utcnow()
        revision.submitted_by_user_id = staff.user_id
        if report.status == "draft":
            report.status = "under_review"
        self._review_row(staff, report, revision, "submit")
        self._audit(staff, report, "diagnostic_report.submit")
        self.db.commit()
        return report

    def review(self, *, staff: StaffContext, report_id: UUID, action: str, comment: str | None) -> DiagnosticReport:
        self._require_permission(staff, "diagnostic_report.review")
        report = self._own(staff, report_id)
        self.engine.require(Actor.from_staff(staff), report.patient_id, self.resource(report), "report_review", action="diagnostic_report.review")
        revision = self._revision(report)
        if revision.status != "under_review":
            raise _error(status.HTTP_409_CONFLICT, "REVISION_NOT_UNDER_REVIEW", "This revision is not waiting for review.")
        self._distinct(staff, revision)
        if action == "approve":
            revision.status = "approved"
            revision.approved_at = utcnow()
            revision.approved_by_user_id = staff.user_id
        else:
            if not comment or not comment.strip():
                raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "COMMENT_REQUIRED", "A rejection needs a comment.")
            revision.status = "draft"
            revision.submitted_at = None
            revision.submitted_by_user_id = None
            if report.status == "under_review":
                report.status = "draft"
        self._review_row(staff, report, revision, action, comment)
        self._audit(staff, report, f"diagnostic_report.{action}")
        self.db.commit()
        return report

    def _distinct(self, staff: StaffContext, revision: ReportRevision) -> None:
        if self.settings.report_release_requires_distinct_reviewer and staff.user_id in (
            revision.created_by_user_id, revision.submitted_by_user_id,
        ):
            raise _error(status.HTTP_403_FORBIDDEN, "REVIEWER_MUST_DIFFER", "A report must be reviewed by someone other than its author.")

    # ------------------------------------------------------------------ release (one transaction)
    def release(self, *, staff: StaffContext, report_id: UUID) -> DiagnosticReport:
        self._require_permission(staff, "diagnostic_report.release")
        report = self._own_locked(staff, report_id)
        self.engine.require(Actor.from_staff(staff), report.patient_id, self.resource(report), "report_review", action="diagnostic_report.release")
        revision = self._revision(report)
        if revision.status != "approved" or revision.approved_by_user_id is None:
            raise _error(status.HTTP_409_CONFLICT, "REVISION_NOT_APPROVED", "Only an approved revision can be released.")
        self._distinct(staff, revision)
        if report.report_type == "lab":
            lab = self.db.get(LabReport, revision.lab_report_id) if revision.lab_report_id else None
            if lab is None or lab.source != "manual_entry":
                # Diagnostic AI output never becomes a released report on its own.
                raise _error(status.HTTP_409_CONFLICT, "HUMAN_CONTENT_REQUIRED", "Only human-entered results can be released.")
        documents = list(self.db.scalars(select(MedicalDocument).where(MedicalDocument.diagnostic_report_id == report.id, MedicalDocument.status != "superseded")))
        for document in documents:
            if document.status != "active" or not releasable_scan_status(document.scan_status, self.settings):
                raise _error(status.HTTP_409_CONFLICT, "DOCUMENT_NOT_RELEASABLE", "An attached document is quarantined or not scanned clean.")

        now = utcnow()
        amendment = report.released_revision_no is not None
        try:
            if amendment:
                previous = self._revision(report, report.released_revision_no)
                previous.status = "superseded"
            revision.status = "released"
            revision.released_at = now
            revision.released_by_user_id = staff.user_id
            report.status = "amended" if amendment else "released"
            report.released_revision_no = revision.revision_no
            report.released_at = now
            report.released_by_user_id = staff.user_id
            self._review_row(staff, report, revision, "release")

            service_event = self.db.scalar(
                select(ServiceEvent).where(ServiceEvent.provider_id == report.provider_id, ServiceEvent.patient_id == report.patient_id,
                                           ServiceEvent.referral_id == report.referral_id)
            ) if report.referral_id else None
            if service_event is None:
                service_event = ServiceEvent(
                    id=uuid4(), provider_id=report.provider_id, patient_id=report.patient_id,
                    event_type="lab_test" if report.report_type == "lab" else "radiology_exam",
                    encounter_id=report.encounter_id, service_catalog_id=self._catalog_id(report), referral_id=report.referral_id,
                    title="Laboratory test" if report.report_type == "lab" else "Imaging exam", status="completed", occurred_at=now,
                )
                self.db.add(service_event)
                self.db.flush()
            release_event = RecordReleaseEvent(
                id=uuid4(), provider_id=report.provider_id, patient_id=report.patient_id, resource_type="diagnostic_report",
                diagnostic_report_id=report.id, revision_no=revision.revision_no, release_kind="amendment" if amendment else "initial",
                service_event_id=service_event.id, released_by_user_id=staff.user_id, released_at=now,
            )
            self.db.add(release_event)
            self.db.flush()
            self.db.execute(
                update(PatientRecordIndex)
                .where(PatientRecordIndex.diagnostic_report_id == report.id, PatientRecordIndex.is_current == True)  # noqa: E712
                .values(is_current=False)
            )
            self.db.add(PatientRecordIndex(
                id=uuid4(), patient_id=report.patient_id, source_provider_id=report.provider_id, resource_type="diagnostic_report",
                resource_id=report.id, diagnostic_report_id=report.id, release_id=release_event.id, service_event_id=service_event.id,
                category="lab" if report.report_type == "lab" else "radiology", title=report.title, released_at=now, is_current=True,
            ))
            for document in documents:
                document.release_status = "released"
                document.service_event_id = service_event.id
            self._grant_ordering_provider(report, now)
            self._complete_order(report, now)
            if amendment:
                event_type = "report.amended"
            else:
                event_type = "lab.report.released" if report.report_type == "lab" else "radiology.report.released"
            add_outbox_event(
                self.db, event_type=event_type, aggregate_type="diagnostic_report", aggregate_id=report.id,
                provider_id=report.provider_id, patient_id=report.patient_id,
                payload={"diagnostic_report_id": report.id, "revision_no": revision.revision_no, "release_id": release_event.id,
                         "service_event_id": service_event.id},
            )
            self._audit(staff, report, "diagnostic_report.release", reason_code="amendment" if amendment else "initial")
            self.db.commit()
        except IntegrityError as exc:
            # A concurrent release won (unique release event per report revision): answer 409, not 500.
            self.db.rollback()
            raise self._conflict() from exc
        except Exception:
            self.db.rollback()
            raise
        return report

    def _catalog_id(self, report: DiagnosticReport) -> UUID | None:
        if report.referral_id is None:
            return None
        referral = self.db.get(Referral, report.referral_id)
        return self.db.scalar(select(ServiceRequest.service_catalog_id).where(ServiceRequest.id == referral.service_request_id))

    def _grant_ordering_provider(self, report: DiagnosticReport, now) -> None:
        """The ordering provider may read this released report, while the patient's sharing consent lasts."""
        if report.referral_id is None:
            return
        referral = self.db.get(Referral, report.referral_id)
        consent = ConsentService(self.db).active(referral.source_provider_id, report.patient_id, "cross_provider_sharing")
        if consent is None:
            return
        existing = self.db.scalar(
            select(ReportAccessGrant).where(
                ReportAccessGrant.diagnostic_report_id == report.id,
                ReportAccessGrant.grantee_provider_id == referral.source_provider_id,
                ReportAccessGrant.revoked_at.is_(None),
            )
        )
        if existing is not None:
            return
        self.db.add(ReportAccessGrant(
            id=uuid4(), diagnostic_report_id=report.id, owner_provider_id=report.provider_id, patient_id=report.patient_id,
            grantee_provider_id=referral.source_provider_id, referral_id=referral.id, consent_id=consent.id,
            purpose="referral_results", granted_at=now, expires_at=now + timedelta(days=self.settings.referral_report_grant_days),
        ))

    def _complete_order(self, report: DiagnosticReport, now) -> None:
        for model, key in ((LabOrder, report.lab_order_id), (RadiologyOrder, report.radiology_order_id)):
            if key is not None:
                order = self.db.get(model, key)
                order.status = "resulted"
        if report.referral_id is not None:
            referral = self.db.get(Referral, report.referral_id)
            if referral.status == "accepted":
                referral.status = "completed"
                referral.completed_at = now
            request = self.db.get(ServiceRequest, referral.service_request_id)
            if request.status == "referred":
                request.status = "completed"

    # ------------------------------------------------------------------ amend
    def amend(self, *, staff: StaffContext, report_id: UUID, reason: str, results=None, findings: str | None = None, impression: str | None = None) -> dict:
        self._require_permission(staff, "diagnostic_report.amend")
        report = self._own_locked(staff, report_id)
        if report.status not in ("released", "amended"):
            raise _error(status.HTTP_409_CONFLICT, "REPORT_NOT_RELEASED", "Only a released report can be amended; edit the draft instead.")
        current = self._revision(report)
        if current.status not in ("released", "superseded"):
            raise _error(status.HTTP_409_CONFLICT, "AMENDMENT_IN_PROGRESS", "An amendment is already in progress.")
        released = json.loads(self._revision(report, report.released_revision_no).content_json)
        lab_report_id = None
        if report.report_type == "lab":
            if not results:
                raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "RESULTS_REQUIRED", "An amended lab report needs its corrected results.")
            lab = LabReport(
                id=uuid4(), patient_id=report.patient_id, provider_id=report.provider_id, document_type="lab_result",
                status="processed", source="manual_entry", lab_order_id=report.lab_order_id, entered_by_user_id=staff.user_id,
            )
            self.db.add(lab)
            self.db.flush()
            for index, item in enumerate(results):
                self.db.add(LabResult(
                    id=uuid4(), lab_report_id=lab.id, result_index=index, panel=item.panel, raw_name=item.name,
                    canonical_name=item.canonical_name, value=item.value, unit=item.unit, reference_min=item.reference_min,
                    reference_max=item.reference_max, reference_text=item.reference_text, flag=item.flag, mapping_status="manual",
                ))
            lab_report_id = lab.id
            content = {**released, "results": [
                {k: (str(v) if v is not None and k in ("value", "reference_min", "reference_max") else v) for k, v in item.model_dump().items()}
                for item in results
            ]}
        else:
            if not findings or not impression:
                raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "TEXT_REQUIRED", "An amended imaging report needs findings and impression.")
            content = {**released, "findings": findings, "impression": impression}
        text, digest = canonical_content(content)
        revision = ReportRevision(
            id=uuid4(), diagnostic_report_id=report.id, provider_id=report.provider_id, patient_id=report.patient_id,
            revision_no=report.current_revision_no + 1, status="draft", content_json=text, content_sha256=digest,
            lab_report_id=lab_report_id, change_reason=reason.strip(), created_by_user_id=staff.user_id,
        )
        self.db.add(revision)
        report.current_revision_no = revision.revision_no
        try:
            self.db.flush()
        except IntegrityError as exc:
            self.db.rollback()
            raise self._conflict() from exc
        self._review_row(staff, report, revision, "amend", reason.strip())
        self._audit(staff, report, "diagnostic_report.amend")
        self.db.commit()
        return {"diagnostic_report_id": report.id, "revision_no": revision.revision_no, "status": report.status}

    # ------------------------------------------------------------------ reads
    def read_for_staff(self, *, staff: StaffContext, report_id: UUID) -> tuple[DiagnosticReport, ReportRevision, str]:
        """Own provider: the current revision. Another provider: only the released revision, with a grant."""
        report = self.db.get(DiagnosticReport, report_id)
        if report is None:
            raise _not_found()
        purpose = "lab_processing" if staff.role == "lab_staff" else "treatment"
        if report.provider_id == staff.provider_id and has_permission(
            self.db, staff.user_id, staff.provider_id, staff.role, "diagnostic_report.review"
        ):
            purpose = "report_review"
        try:
            decision = self.engine.require(Actor.from_staff(staff), report.patient_id, self.resource(report), purpose, action="diagnostic_report.read")
        except HTTPException as exc:
            raise _not_found() from exc
        if report.provider_id == staff.provider_id:
            revision = self._revision(report)
        else:
            revision = self._revision(report, report.released_revision_no)
        if report.provider_id == staff.provider_id and decision.basis in ("own_provider", "reviewer_role", "care_relationship"):
            write_audit(self.db, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id,
                        action="diagnostic_report.read", resource_type="diagnostic_report", resource_id=report.id,
                        patient_id=report.patient_id, outcome="success", purpose=purpose, access_basis=decision.basis, commit=True)
        return report, revision, decision.basis

    def revisions(self, *, staff: StaffContext, report_id: UUID) -> list[ReportRevision]:
        report = self._own(staff, report_id)
        self.read_for_staff(staff=staff, report_id=report.id)
        return list(self.db.scalars(select(ReportRevision).where(ReportRevision.diagnostic_report_id == report.id).order_by(ReportRevision.revision_no)))

    def released_view(self, report: DiagnosticReport, revision: ReportRevision) -> dict:
        return {
            "id": report.id, "provider_id": report.provider_id, "patient_id": report.patient_id, "report_type": report.report_type,
            "title": report.title, "status": report.status, "revision_no": revision.revision_no,
            "revision_status": revision.status, "released_at": revision.released_at, "content": json.loads(revision.content_json),
            "content_sha256": revision.content_sha256, "change_reason": revision.change_reason,
            "amended": report.status == "amended",
        }
