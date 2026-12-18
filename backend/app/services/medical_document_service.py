"""Medical documents: private storage, scanning, quarantine and short-lived signed downloads (gap analysis 5.5)."""

from __future__ import annotations

import hashlib
from datetime import date
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.models._common import utcnow
from app.models.diagnostic_reports import DiagnosticReport, MedicalDocument, PatientIdentityVerification
from app.models.patient import Patient
from app.security.signing import SignedUrlError, create_download_token, verify_download_token
from app.security.staff_context import StaffContext
from app.services.audit_writer import write_audit
from app.services.document_storage import get_scanner, get_storage, releasable_scan_status

ALLOWED = {"application/pdf": b"%PDF-", "image/png": b"\x89PNG\r\n\x1a\n", "image/jpeg": b"\xff\xd8\xff"}


def _error(http: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=http, detail={"code": code, "message": message})


class MedicalDocumentService:
    def __init__(self, session: Session, settings: Settings | None = None) -> None:
        self.db = session
        self.settings = settings or get_settings()

    def upload(
        self, *, staff: StaffContext, report: DiagnosticReport, data: bytes, declared_type: str, document_type: str,
        declared_last4: str | None = None, declared_birth_date: date | None = None,
    ) -> MedicalDocument:
        if report.provider_id != staff.provider_id:
            raise _error(status.HTTP_404_NOT_FOUND, "REPORT_NOT_FOUND", "No such diagnostic report.")
        if not data or len(data) > self.settings.diagnostic_max_upload_bytes:
            raise _error(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "FILE_TOO_LARGE", "The file is empty or too large.")
        magic = ALLOWED.get(declared_type)
        if magic is None or not data.startswith(magic):
            raise _error(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "UNSUPPORTED_FILE", "Only PDF, PNG and JPEG files whose content matches the type are accepted.")
        storage = get_storage(self.settings)
        key = storage.new_key(report.provider_id)
        scan = get_scanner(self.settings).scan(data)
        patient = self.db.get(Patient, report.patient_id)
        mismatch = (declared_last4 is not None and declared_last4 != patient.national_id_last4) or (
            declared_birth_date is not None and patient.date_of_birth is not None and declared_birth_date != patient.date_of_birth
        )
        document = MedicalDocument(
            id=uuid4(), provider_id=report.provider_id, patient_id=report.patient_id, diagnostic_report_id=report.id,
            document_type=document_type, storage_backend=storage.backend, storage_key=key,
            content_sha256=hashlib.sha256(data).hexdigest(), mime_type=declared_type, size_bytes=len(data),
            scan_status=scan, scanned_at=utcnow() if scan != "not_scanned" else None,
            status="quarantined" if (mismatch or scan == "infected") else "active", release_status="unreleased",
            uploaded_by_user_id=staff.user_id,
        )
        if scan != "infected":
            storage.put(key, data)  # infected bytes are never written to storage
        self.db.add(document)
        self.db.flush()
        if declared_last4 is not None or declared_birth_date is not None:
            self.db.add(PatientIdentityVerification(
                id=uuid4(), provider_id=report.provider_id, patient_id=report.patient_id, subject_type="medical_document",
                medical_document_id=document.id, matched_on="national_id_last4,date_of_birth",
                outcome="quarantined" if mismatch else "matched", verified_by_user_id=staff.user_id,
            ))
        write_audit(self.db, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id,
                    action="medical_document.upload", resource_type="medical_document", resource_id=document.id,
                    patient_id=report.patient_id, outcome="success", reason_code=f"scan:{scan}" + (":quarantined" if mismatch else ""))
        self.db.commit()
        return document

    def resolve_quarantine(self, *, staff: StaffContext, document_id: UUID, note: str) -> MedicalDocument:
        document = self.db.get(MedicalDocument, document_id)
        if document is None or document.provider_id != staff.provider_id:
            raise _error(status.HTTP_404_NOT_FOUND, "DOCUMENT_NOT_FOUND", "No such document.")
        if document.status != "quarantined" or document.scan_status == "infected":
            raise _error(status.HTTP_409_CONFLICT, "NOT_RESOLVABLE", "Only an identity quarantine can be resolved.")
        document.status = "active"
        self.db.add(PatientIdentityVerification(
            id=uuid4(), provider_id=document.provider_id, patient_id=document.patient_id, subject_type="medical_document",
            medical_document_id=document.id, matched_on="manual_review", outcome="resolved", verified_by_user_id=staff.user_id,
            resolution_note=note,
        ))
        write_audit(self.db, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id,
                    action="medical_document.quarantine_resolved", resource_type="medical_document", resource_id=document.id,
                    patient_id=document.patient_id, outcome="success")
        self.db.commit()
        return document

    def download_token(
        self, *, document: MedicalDocument, actor_key: str, for_patient: bool,
        session_id: UUID | None = None, jti: UUID | None = None,
    ) -> tuple[str, int]:
        if document.status != "active" or document.scan_status == "infected":
            raise _error(status.HTTP_404_NOT_FOUND, "DOCUMENT_NOT_FOUND", "No such document.")
        if for_patient and (document.release_status != "released" or not releasable_scan_status(document.scan_status, self.settings)):
            raise _error(status.HTTP_404_NOT_FOUND, "DOCUMENT_NOT_FOUND", "No such document.")
        # The issuing session travels in the signed token, so a logout ends the link too (D-27).
        extra = {"s": str(session_id), "j": str(jti)} if session_id is not None and jti is not None else None
        return create_download_token(document_id=document.id, actor_key=actor_key, purpose="download", settings=self.settings, extra=extra)

    def _link_invalid(self) -> HTTPException:
        return _error(status.HTTP_404_NOT_FOUND, "LINK_INVALID", "This download link is invalid or has expired.")

    def _reauthorize(self, claims: dict, document: MedicalDocument) -> None:
        """Re-check, at download time, that the actor who obtained the link may still read the
        document (audit D-27): revoked grants or consent, withdrawn release, a deactivated
        membership or account, or (patients) a revoked session end the link before its expiry.
        Denials by the engine are audited like any other read."""
        from app.models.auth import ProviderMembership, UserAccount
        from app.models.identity import PatientAccount

        kind, _, actor = claims["a"].partition(":")
        if document.diagnostic_report_id is None:
            raise self._link_invalid()
        try:
            if kind == "patient":
                from app.security.patient_auth import PatientContext
                from app.services.patient_portal_service import PatientPortalService
                from app.services.session_service import SessionService

                account = self.db.get(PatientAccount, UUID(actor))
                if account is None or not account.is_active or account.identity_state != "identity_verified":
                    raise self._link_invalid()
                session_id = UUID(claims["s"]) if claims.get("s") else None
                jti = UUID(claims["j"]) if claims.get("j") else None
                if session_id is not None and jti is not None and not SessionService(self.db).access_token_active(jti=jti, session_id=session_id):
                    raise self._link_invalid()
                context = PatientContext(
                    patient_account_id=account.id, patient_id=account.patient_id, session_id=session_id or uuid4(),
                    jti=jti or uuid4(), expires_at=utcnow(), identity_state=account.identity_state,
                )
                PatientPortalService(self.db).document_for_download(context, document.diagnostic_report_id, document.id)
            elif kind == "staff":
                from app.services.diagnostic_report_service import DiagnosticReportService

                user_id, _, membership_id = actor.partition("|")
                membership = self.db.get(ProviderMembership, UUID(membership_id))
                user = self.db.get(UserAccount, UUID(user_id))
                if (
                    membership is None or user is None or not membership.is_active or not getattr(user, "is_active", True)
                    or membership.user_id != user.id
                ):
                    raise self._link_invalid()
                staff = StaffContext(
                    user_id=user.id, membership_id=membership.id, provider_id=membership.provider_id,
                    role=membership.role, doctor_id=membership.doctor_id,
                )
                report, _, _ = DiagnosticReportService(self.db).read_for_staff(staff=staff, report_id=document.diagnostic_report_id)
                if report.provider_id != staff.provider_id and document.release_status != "released":
                    raise self._link_invalid()
            else:
                raise self._link_invalid()
        except HTTPException as exc:
            if exc.detail == self._link_invalid().detail:
                raise
            raise self._link_invalid() from exc

    def open_token(self, token: str) -> tuple[MedicalDocument, bytes, dict]:
        try:
            claims = verify_download_token(token, settings=self.settings)
        except SignedUrlError as exc:
            raise _error(status.HTTP_404_NOT_FOUND, "LINK_INVALID", "This download link is invalid or has expired.") from exc
        document = self.db.get(MedicalDocument, UUID(claims["d"]))
        if document is None or document.status != "active" or document.scan_status == "infected":
            raise _error(status.HTTP_404_NOT_FOUND, "LINK_INVALID", "This download link is invalid or has expired.")
        if claims["a"].startswith("patient:") and document.release_status != "released":
            raise _error(status.HTTP_404_NOT_FOUND, "LINK_INVALID", "This download link is invalid or has expired.")
        self._reauthorize(claims, document)
        data = get_storage(self.settings).get(document.storage_key)
        if hashlib.sha256(data).hexdigest() != document.content_sha256:
            raise _error(status.HTTP_409_CONFLICT, "INTEGRITY_FAILURE", "The stored file failed its integrity check.")
        kind, _, actor = claims["a"].partition(":")
        audit = {"actor_type": "patient", "patient_account_id": UUID(actor)} if kind == "patient" else {}
        if kind == "staff":
            user_id, _, membership_id = actor.partition("|")
            audit = {"actor_type": "staff", "user_id": UUID(user_id), "membership_id": UUID(membership_id)}
        write_audit(
            self.db, provider_id=document.provider_id, action="medical_document.download", resource_type="medical_document",
            resource_id=document.id, patient_id=document.patient_id, outcome="success", commit=True, **audit,
        )
        return document, data, claims
