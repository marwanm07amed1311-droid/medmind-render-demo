"""Patient portal reads (gap analysis 5.3; Addendum 2 unified record).

Everything goes through the authorization engine with the patient actor:
own record only, identity-verified account only, released artifacts only. The
timeline is read from patient_record_index (references, not copies).
"""

from __future__ import annotations

import json
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.clinical_note import ClinicalNote
from app.models.diagnostic_reports import DiagnosticReport, MedicalDocument, ReportRevision
from app.models.identity import PatientAccount, PatientContact
from app.models.messaging import NotificationJob, NotificationTemplate, PatientNotificationPreference
from app.models.patient import Patient
from app.models.patient_provider_profile import PatientProviderProfile
from app.models.patient_record import PatientRecordIndex, ServiceEvent
from app.models.provider import Provider
from app.security.authorization import NOTE, REPORT, AuthorizationEngine, ResourceRef
from app.security.patient_auth import PatientContext


def _not_found(code: str = "NOT_FOUND") -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": code, "message": "Not found."})


def _require_identity(patient: PatientContext) -> None:
    """Notifications tell that a clinical event happened: identity-verified accounts only (audit D-01)."""
    if patient.identity_state != "identity_verified":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "IDENTITY_NOT_VERIFIED", "message": "Verify your identity to see notifications."},
        )


class PatientPortalService:
    def __init__(self, session: Session) -> None:
        self.db = session
        self.engine = AuthorizationEngine(session)

    def _first_provider(self, patient_id: UUID) -> UUID:
        provider_id = self.db.scalar(
            select(PatientProviderProfile.provider_id).where(PatientProviderProfile.patient_id == patient_id).order_by(PatientProviderProfile.created_at)
        )
        if provider_id is None:
            raise _not_found("PATIENT_NOT_FOUND")
        return provider_id

    def authorize_record_access(self, patient: PatientContext, *, owner_provider_id: UUID | None = None, resource_id: UUID | None = None, action: str) -> None:
        owner = owner_provider_id or self._first_provider(patient.patient_id)
        self.engine.require(
            patient.actor, patient.patient_id,
            ResourceRef(category=REPORT, owner_provider_id=owner, resource_type="patient_record", resource_id=resource_id, released=True),
            "patient_access", action=action,
        )

    # ------------------------------------------------------------------ profile
    def me(self, patient: PatientContext) -> dict:
        row = self.db.get(Patient, patient.patient_id)
        account = self.db.get(PatientAccount, patient.patient_account_id)
        contacts = self.db.scalars(select(PatientContact).where(PatientContact.patient_id == patient.patient_id, PatientContact.is_active == True))  # noqa: E712
        contact_list = [{"id": c.id, "contact_type": c.contact_type, "value_masked": c.value_masked, "is_verified": c.is_verified} for c in contacts]
        if account.identity_state != "identity_verified":
            # Until identity is verified the portal shows the account itself, never record data:
            # no name, birth date or list of providers the patient has visited (audit D-01).
            return {
                "patient_id": row.id, "display_name": None, "display_name_en": None, "date_of_birth": None,
                "masked_national_id": f"**********{row.national_id_last4}", "identity_state": account.identity_state,
                "providers": [], "contacts": contact_list,
            }
        providers = self.db.execute(
            select(Provider.id, Provider.name, Provider.org_type)
            .join(PatientProviderProfile, PatientProviderProfile.provider_id == Provider.id)
            .where(PatientProviderProfile.patient_id == patient.patient_id, PatientProviderProfile.is_active == True)  # noqa: E712
        ).all()
        return {
            "patient_id": row.id, "display_name": row.full_name_ar, "display_name_en": row.full_name_en,
            "date_of_birth": row.date_of_birth, "masked_national_id": f"**********{row.national_id_last4}",
            "identity_state": account.identity_state,
            "providers": [{"provider_id": p_id, "name": name, "org_type": org} for p_id, name, org in providers],
            "contacts": contact_list,
        }

    # ------------------------------------------------------------------ timeline and reports
    def timeline(self, patient: PatientContext, *, limit: int, offset: int) -> dict:
        self.authorize_record_access(patient, action="portal.timeline.read")
        base = select(PatientRecordIndex).where(PatientRecordIndex.patient_id == patient.patient_id, PatientRecordIndex.is_current == True)  # noqa: E712
        total = self.db.scalar(select(func.count()).select_from(base.subquery()))
        rows = self.db.scalars(base.order_by(PatientRecordIndex.released_at.desc(), PatientRecordIndex.id).offset(offset).limit(limit)).all()
        names = dict(self.db.execute(select(Provider.id, Provider.name)).all())
        items = [
            {
                "entry_id": r.id, "resource_type": r.resource_type, "resource_id": r.resource_id, "category": r.category,
                "title": r.title, "released_at": r.released_at, "service_event_id": r.service_event_id,
                "source_provider_id": r.source_provider_id, "source_provider_name": names.get(r.source_provider_id),
            }
            for r in rows
        ]
        return {"total": int(total or 0), "limit": limit, "offset": offset, "items": items}

    def reports(self, patient: PatientContext) -> list[dict]:
        self.authorize_record_access(patient, action="portal.reports.list")
        rows = self.db.execute(
            select(DiagnosticReport, PatientRecordIndex.released_at)
            .join(PatientRecordIndex, PatientRecordIndex.diagnostic_report_id == DiagnosticReport.id)
            .where(PatientRecordIndex.patient_id == patient.patient_id, PatientRecordIndex.is_current == True)  # noqa: E712
            .order_by(PatientRecordIndex.released_at.desc())
        ).all()
        return [
            {"id": r.id, "provider_id": r.provider_id, "report_type": r.report_type, "title": r.title,
             "released_at": released_at, "revision_no": r.released_revision_no, "amended": r.status == "amended"}
            for r, released_at in rows
        ]

    def report(self, patient: PatientContext, report_id: UUID) -> dict:
        report = self.db.get(DiagnosticReport, report_id)
        if report is None or report.patient_id != patient.patient_id or report.released_revision_no is None:
            # Other patients' reports and unreleased drafts look exactly like unknown ids.
            self.engine.require(
                patient.actor, report.patient_id if report else patient.patient_id,
                ResourceRef(category=REPORT, owner_provider_id=report.provider_id if report else self._first_provider(patient.patient_id),
                            resource_type="diagnostic_report", resource_id=report_id, released=False),
                "patient_access", action="portal.report.read",
            )
            raise _not_found("REPORT_NOT_FOUND")
        self.authorize_record_access(patient, owner_provider_id=report.provider_id, resource_id=report.id, action="portal.report.read")
        revision = self.db.scalar(
            select(ReportRevision).where(ReportRevision.diagnostic_report_id == report.id, ReportRevision.revision_no == report.released_revision_no)
        )
        documents = self.db.scalars(
            select(MedicalDocument).where(MedicalDocument.diagnostic_report_id == report.id, MedicalDocument.release_status == "released", MedicalDocument.status == "active")
        ).all()
        return {
            "id": report.id, "provider_id": report.provider_id, "report_type": report.report_type, "title": report.title,
            "revision_no": revision.revision_no, "released_at": revision.released_at, "amended": report.status == "amended",
            "change_reason": revision.change_reason, "content": json.loads(revision.content_json),
            "documents": [{"id": d.id, "document_type": d.document_type, "mime_type": d.mime_type, "size_bytes": d.size_bytes} for d in documents],
        }

    def service_event(self, patient: PatientContext, event_id: UUID) -> dict:
        event = self.db.get(ServiceEvent, event_id)
        entries = []
        if event is not None and event.patient_id == patient.patient_id:
            entries = self.db.scalars(
                select(PatientRecordIndex).where(PatientRecordIndex.service_event_id == event.id, PatientRecordIndex.is_current == True)  # noqa: E712
            ).all()
        if event is None or event.patient_id != patient.patient_id or not entries:
            raise _not_found("SERVICE_EVENT_NOT_FOUND")
        self.authorize_record_access(patient, owner_provider_id=event.provider_id, resource_id=event.id, action="portal.service_event.read")
        return {
            "id": event.id, "provider_id": event.provider_id, "event_type": event.event_type, "title": event.title,
            "occurred_at": event.occurred_at, "status": event.status,
            "records": [{"resource_type": e.resource_type, "resource_id": e.resource_id, "title": e.title, "released_at": e.released_at} for e in entries],
        }

    def note(self, patient: PatientContext, note_id: UUID) -> dict:
        """A clinician-released consultation note (P0.5 release to the portal; audit D-04)."""
        note = self.db.get(ClinicalNote, note_id)
        visible = (
            note is not None and note.patient_id == patient.patient_id and note.status == "signed"
            and note.release_status == "released" and note.patient_releasable
        )
        self.engine.require(
            patient.actor, patient.patient_id,
            ResourceRef(category=NOTE, owner_provider_id=note.provider_id if note else self._first_provider(patient.patient_id),
                        resource_type="clinical_note", resource_id=note_id, released=visible),
            "patient_access", action="portal.note.read",
        )
        if not visible:
            raise _not_found("NOTE_NOT_FOUND")
        return {
            "id": note.id, "provider_id": note.provider_id, "note_type": note.note_type, "title": note.title,
            "signed_at": note.signed_at, "released_at": note.released_at, "note_text": note.note_text,
        }

    def document_for_download(self, patient: PatientContext, report_id: UUID, document_id: UUID) -> MedicalDocument:
        self.report(patient, report_id)
        document = self.db.get(MedicalDocument, document_id)
        if document is None or document.diagnostic_report_id != report_id or document.patient_id != patient.patient_id:
            raise _not_found("DOCUMENT_NOT_FOUND")
        return document

    # ------------------------------------------------------------------ notifications
    def notifications(self, patient: PatientContext, *, limit: int) -> list[dict]:
        _require_identity(patient)
        jobs = self.db.scalars(
            select(NotificationJob).where(NotificationJob.patient_id == patient.patient_id, NotificationJob.channel == "in_app")
            .order_by(NotificationJob.created_at.desc()).limit(limit)
        ).all()
        result = []
        for job in jobs:
            template = self.db.scalar(
                select(NotificationTemplate).where(
                    NotificationTemplate.code == job.template_code, NotificationTemplate.channel == "in_app", NotificationTemplate.locale == job.locale
                )
            )
            result.append({"id": job.id, "title": template.title_text if template else None, "body": template.body_text if template else "",
                           "created_at": job.created_at, "read_at": job.read_at})
        return result

    def mark_read(self, patient: PatientContext, notification_id: UUID) -> None:
        from app.models._common import utcnow

        _require_identity(patient)
        job = self.db.get(NotificationJob, notification_id)
        if job is None or job.patient_id != patient.patient_id or job.channel != "in_app":
            raise _not_found("NOTIFICATION_NOT_FOUND")
        if job.read_at is None:
            job.read_at = utcnow()
            self.db.commit()

    def preferences(self, patient_id: UUID) -> list[PatientNotificationPreference]:
        return list(self.db.scalars(select(PatientNotificationPreference).where(PatientNotificationPreference.patient_id == patient_id)))

    def set_preferences(self, patient: PatientContext, changes: list) -> list[PatientNotificationPreference]:
        from uuid import uuid4

        existing = {p.channel: p for p in self.preferences(patient.patient_id)}
        for change in changes:
            row = existing.get(change.channel)
            if row is None:
                row = PatientNotificationPreference(id=uuid4(), patient_id=patient.patient_id, channel=change.channel)
                self.db.add(row)
                existing[change.channel] = row
            row.opt_in = change.opt_in
            row.locale = change.locale
        self.db.commit()
        return self.preferences(patient.patient_id)
