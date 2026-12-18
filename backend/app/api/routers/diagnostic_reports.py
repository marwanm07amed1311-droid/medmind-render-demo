"""P0.3 diagnostic report review/release, documents and secure retrieval (gap analysis 5.4, 5.5).

GET  /diagnostic-reports/{id}                    own provider: current revision; others: released only, with a grant
GET  /diagnostic-reports/{id}/revisions          version history (own provider)
POST /diagnostic-reports/{id}/submit             lab staff
POST /diagnostic-reports/{id}/review             qualified reviewer: approve | reject
POST /diagnostic-reports/{id}/release            qualified reviewer, one transaction
POST /diagnostic-reports/{id}/amend              new revision of a released report
POST /diagnostic-reports/{id}/ai-review          human decision on the AI output
POST /diagnostic-reports/{id}/documents          upload (scanned, private storage)
GET  /medical-documents/{id}/download-url        short-lived signed URL
POST /medical-documents/{id}/resolve-quarantine
GET  /files/{token}                              the signed download itself (audited)
GET  /diagnostics/jobs/{attachment_id}           AI extraction job status
GET  /providers/{provider_id}/shared-records/{patient_id}   professional cross-provider view
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.api.dependencies import CurrentProvider, CurrentStaff, DatabaseSession
from app.models.diagnostic_attachment import DiagnosticAttachment
from app.models.diagnostic_reports import DiagnosticReport, MedicalDocument
from app.models.lab_report import LabReport
from app.models.patient_record import PatientRecordIndex
from app.models.radiology_report import RadiologyReport
from app.schemas.clinical_orders import DraftReportOut, LabResultItem
from app.security.authorization import HISTORY, REPORT, Actor, AuthorizationEngine, ResourceRef
from app.security.permission_deps import StaffWith
from app.services.diagnostic_report_service import DiagnosticReportService
from app.repositories.ehr_record_repository import EHRRecordRepository
from app.services.medical_document_service import MedicalDocumentService

router = APIRouter(tags=["diagnostic reports"])

# Permission-checked staff contexts (database-backed RBAC, app/security/permissions.py).
Can_diagnostic_report_amend = StaffWith("diagnostic_report.amend")
Can_diagnostic_report_read = StaffWith("diagnostic_report.read")
Can_diagnostic_report_release = StaffWith("diagnostic_report.release")
Can_diagnostic_report_review = StaffWith("diagnostic_report.review")
Can_diagnostic_report_submit = StaffWith("diagnostic_report.submit")
Can_lab_result_enter = StaffWith("lab_result.enter")


class ReportView(BaseModel):
    id: UUID
    provider_id: UUID
    patient_id: UUID
    report_type: str
    title: str
    status: str
    revision_no: int
    revision_status: str
    released_at: datetime | None
    content: dict
    content_sha256: str
    change_reason: str | None
    amended: bool


class RevisionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    revision_no: int
    status: str
    content_sha256: str
    change_reason: str | None
    created_by_user_id: UUID
    submitted_by_user_id: UUID | None
    approved_by_user_id: UUID | None
    released_by_user_id: UUID | None
    released_at: datetime | None
    created_at: datetime


class ReviewAction(BaseModel):
    action: Literal["approve", "reject"]
    comment: str | None = Field(default=None, max_length=1000)


class AmendRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)
    results: list[LabResultItem] | None = Field(default=None, max_length=500)
    findings: str | None = Field(default=None, max_length=8000)
    impression: str | None = Field(default=None, max_length=4000)


class AIReviewRequest(BaseModel):
    decision: Literal["accepted", "corrected", "rejected"]
    note: str | None = Field(default=None, max_length=500)


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    diagnostic_report_id: UUID | None
    document_type: str
    mime_type: str
    size_bytes: int
    content_sha256: str
    scan_status: str
    status: str
    release_status: str


class DownloadUrlOut(BaseModel):
    url: str
    expires_at: int


class QuarantineResolve(BaseModel):
    note: str = Field(..., min_length=5, max_length=500)


class JobStatusOut(BaseModel):
    attachment_id: str
    status: str
    lab_report_id: UUID | None
    radiology_report_id: UUID | None


class SharedRecordsOut(BaseModel):
    owner_provider_id: UUID
    patient_id: UUID
    access_basis: list[str]
    medical_history: dict | None
    released_reports: list[dict]


def _view(service: DiagnosticReportService, staff, report_id: UUID) -> ReportView:
    report, revision, _ = service.read_for_staff(staff=staff, report_id=report_id)
    return ReportView(**service.released_view(report, revision))


@router.get("/diagnostic-reports/{report_id}", response_model=ReportView)
def get_report(report_id: UUID, provider: CurrentProvider, staff: Can_diagnostic_report_read, session: DatabaseSession) -> ReportView:
    return _view(DiagnosticReportService(session), staff, report_id)


@router.get("/diagnostic-reports/{report_id}/revisions", response_model=list[RevisionOut])
def list_revisions(report_id: UUID, provider: CurrentProvider, staff: Can_diagnostic_report_read, session: DatabaseSession) -> list[RevisionOut]:
    return [RevisionOut.model_validate(r) for r in DiagnosticReportService(session).revisions(staff=staff, report_id=report_id)]


@router.post("/diagnostic-reports/{report_id}/submit", response_model=ReportView)
def submit_report(report_id: UUID, provider: CurrentProvider, staff: Can_diagnostic_report_submit, session: DatabaseSession) -> ReportView:
    service = DiagnosticReportService(session)
    service.submit(staff=staff, report_id=report_id)
    return _view(service, staff, report_id)


@router.post("/diagnostic-reports/{report_id}/review", response_model=ReportView)
def review_report(report_id: UUID, data: ReviewAction, provider: CurrentProvider, staff: Can_diagnostic_report_review, session: DatabaseSession) -> ReportView:
    service = DiagnosticReportService(session)
    service.review(staff=staff, report_id=report_id, action=data.action, comment=data.comment)
    return _view(service, staff, report_id)


@router.post("/diagnostic-reports/{report_id}/release", response_model=ReportView)
def release_report(report_id: UUID, provider: CurrentProvider, staff: Can_diagnostic_report_release, session: DatabaseSession) -> ReportView:
    service = DiagnosticReportService(session)
    service.release(staff=staff, report_id=report_id)
    return _view(service, staff, report_id)


@router.post("/diagnostic-reports/{report_id}/amend", response_model=DraftReportOut)
def amend_report(report_id: UUID, data: AmendRequest, provider: CurrentProvider, staff: Can_diagnostic_report_amend, session: DatabaseSession) -> DraftReportOut:
    return DraftReportOut(**DiagnosticReportService(session).amend(
        staff=staff, report_id=report_id, reason=data.reason, results=data.results, findings=data.findings, impression=data.impression,
    ))


@router.post("/diagnostic-reports/{report_id}/ai-review", status_code=status.HTTP_204_NO_CONTENT)
def ai_review(report_id: UUID, data: AIReviewRequest, provider: CurrentProvider, staff: Can_diagnostic_report_submit, session: DatabaseSession) -> None:
    DiagnosticReportService(session).record_ai_review(staff=staff, report_id=report_id, decision=data.decision, note=data.note)


@router.post("/diagnostic-reports/{report_id}/documents", response_model=DocumentOut, status_code=status.HTTP_201_CREATED)
async def upload_document(
    report_id: UUID,
    provider: CurrentProvider,
    staff: Can_lab_result_enter,
    session: DatabaseSession,
    file: Annotated[UploadFile, File()],
    document_type: Annotated[str, Form(max_length=40)] = "report_pdf",
    declared_national_id_last4: Annotated[str | None, Form(min_length=4, max_length=4)] = None,
    declared_date_of_birth: Annotated[date | None, Form()] = None,
) -> DocumentOut:
    report = session.get(DiagnosticReport, report_id)
    if report is None or report.provider_id != staff.provider_id:
        raise HTTPException(status_code=404, detail={"code": "REPORT_NOT_FOUND", "message": "No such diagnostic report."})
    data = await file.read()
    document = MedicalDocumentService(session).upload(
        staff=staff, report=report, data=data, declared_type=(file.content_type or "").lower(), document_type=document_type,
        declared_last4=declared_national_id_last4, declared_birth_date=declared_date_of_birth,
    )
    return DocumentOut.model_validate(document)


@router.get("/medical-documents/{document_id}/download-url", response_model=DownloadUrlOut)
def staff_download_url(document_id: UUID, provider: CurrentProvider, staff: Can_diagnostic_report_read, session: DatabaseSession) -> DownloadUrlOut:
    document = session.get(MedicalDocument, document_id)
    if document is None or document.diagnostic_report_id is None:
        raise HTTPException(status_code=404, detail={"code": "DOCUMENT_NOT_FOUND", "message": "No such document."})
    report, _, _ = DiagnosticReportService(session).read_for_staff(staff=staff, report_id=document.diagnostic_report_id)
    if report.provider_id != staff.provider_id and document.release_status != "released":
        raise HTTPException(status_code=404, detail={"code": "DOCUMENT_NOT_FOUND", "message": "No such document."})
    token, expires = MedicalDocumentService(session).download_token(
        document=document, actor_key=f"staff:{staff.user_id}|{staff.membership_id}", for_patient=False,
    )
    return DownloadUrlOut(url=f"/api/v1/files/{token}", expires_at=expires)


@router.post("/medical-documents/{document_id}/resolve-quarantine", response_model=DocumentOut)
def resolve_quarantine(document_id: UUID, data: QuarantineResolve, provider: CurrentProvider, staff: Can_diagnostic_report_review, session: DatabaseSession) -> DocumentOut:
    return DocumentOut.model_validate(MedicalDocumentService(session).resolve_quarantine(staff=staff, document_id=document_id, note=data.note))


@router.get("/files/{token}")
def download_file(token: str, session: DatabaseSession) -> Response:
    document, data, _ = MedicalDocumentService(session).open_token(token)
    return Response(
        content=data,
        media_type=document.mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="medmind-{document.id}"',
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get("/diagnostics/jobs/{attachment_id}", response_model=JobStatusOut)
def diagnostic_job(attachment_id: str, provider: CurrentProvider, staff: Can_diagnostic_report_read, session: DatabaseSession) -> JobStatusOut:
    attachment = session.scalar(select(DiagnosticAttachment).where(DiagnosticAttachment.attachment_id == attachment_id))
    if attachment is None or attachment.provider_id != staff.provider_id:
        raise HTTPException(status_code=404, detail={"code": "JOB_NOT_FOUND", "message": "No such diagnostic job."})
    lab = session.scalar(select(LabReport.id).where(LabReport.diagnostic_attachment_id == attachment.id))
    rad = session.scalar(select(RadiologyReport.id).where(RadiologyReport.diagnostic_attachment_id == attachment.id))
    return JobStatusOut(attachment_id=attachment.attachment_id, status=attachment.status, lab_report_id=lab, radiology_report_id=rad)


@router.get("/providers/{owner_provider_id}/shared-records/{patient_id}", response_model=SharedRecordsOut)
def shared_records(owner_provider_id: UUID, patient_id: UUID, provider: CurrentProvider, staff: CurrentStaff, session: DatabaseSession) -> SharedRecordsOut:
    """What another provider holds for this patient, limited to the scope of an active grant (default deny)."""
    engine = AuthorizationEngine(session)
    actor = Actor.from_staff(staff)
    bases: list[str] = []
    history = None
    history_decision = engine.authorize(actor, patient_id, ResourceRef(category=HISTORY, owner_provider_id=owner_provider_id), "treatment")
    if history_decision.allowed:
        engine.require(actor, patient_id, ResourceRef(category=HISTORY, owner_provider_id=owner_provider_id, resource_type="shared_history"), "treatment", action="shared_records.history.read")
        repo = EHRRecordRepository(session)
        kwargs = {"provider_id": owner_provider_id, "patient_id": patient_id}
        history = {
            "conditions": [{"name": c.condition_name, "icd10_code": c.icd10_code, "status": c.clinical_status} for c in repo.list_conditions(**kwargs)],
            "allergies": [{"allergen": a.allergen, "severity": a.severity, "status": a.status} for a in repo.list_allergies(**kwargs)],
            "medications": [{"name": m.medication_name, "dosage": m.dosage, "status": m.status} for m in repo.list_medications(**kwargs)],
        }
        bases.append(history_decision.basis)
    reports = []
    rows = session.scalars(
        select(PatientRecordIndex).where(
            PatientRecordIndex.patient_id == patient_id, PatientRecordIndex.source_provider_id == owner_provider_id,
            PatientRecordIndex.resource_type == "diagnostic_report", PatientRecordIndex.is_current == True,  # noqa: E712
        )
    ).all()
    for row in rows:
        resource = ResourceRef(category=REPORT, owner_provider_id=owner_provider_id, resource_type="diagnostic_report",
                               resource_id=row.diagnostic_report_id, diagnostic_report_id=row.diagnostic_report_id, released=True)
        decision = engine.authorize(actor, patient_id, resource, "treatment")
        if decision.allowed:
            engine.require(actor, patient_id, resource, "treatment", action="shared_records.report.list")
            reports.append({"diagnostic_report_id": str(row.diagnostic_report_id), "title": row.title, "category": row.category, "released_at": row.released_at.isoformat()})
            bases.append(decision.basis)
    if history is None and not reports:
        # Same answer as an unknown patient: nothing reveals whether records exist (and the denial is audited).
        engine.require(actor, patient_id, ResourceRef(category=HISTORY, owner_provider_id=owner_provider_id, resource_type="shared_history"), "treatment", action="shared_records.read")
    return SharedRecordsOut(owner_provider_id=owner_provider_id, patient_id=patient_id, access_basis=sorted(set(bases)), medical_history=history, released_reports=reports)
