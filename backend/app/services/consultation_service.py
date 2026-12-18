"""P0.5 longitudinal EHR writes and the consultation -> SOAP pipeline (gap analysis 4.4, 4.5, 5.6).

SOAP workflow:
 1. a doctor opens a consultation on their own encounter;
 2. a speaker-labelled transcript is ingested (append-only versions);
 3. an AI-assisted draft is generated; every statement links to transcript
    segment ids (evidence) and is validated: no statement without evidence,
    no evidence outside this consultation's transcript;
 4. the draft goes to review; the doctor accepts (-> a DRAFT clinical note of
    origin ai_assisted with version 1) or rejects;
 5. the note is reviewed and signed only by the authorized human clinician
    through the existing sign endpoint; AI identities can never sign.
"""

from __future__ import annotations

import json
import re
from datetime import timedelta
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models._common import utcnow
from app.models.clinical_depth import (
    ClinicalAIAuditEvent,
    ClinicalExtraction,
    ClinicalNoteReview,
    ClinicalNoteVersion,
    ConsultationSession,
    ConsultationTranscript,
    Diagnosis,
    EncounterParticipant,
    MedicalHistoryEntry,
    MedicationOrder,
    SoapNoteDraft,
    TranscriptSegment,
    TreatmentPlan,
    VitalSign,
)
from app.models.clinical_note import ClinicalNote
from app.models.compliance import DataRetentionPolicy
from app.models.ehr_encounter import EHREncounter
from app.models.patient_record import PatientRecordIndex, RecordReleaseEvent, ServiceEvent
from app.security.authorization import HISTORY, NOTE, Actor, AuthorizationEngine, ResourceRef
from app.security.staff_context import StaffContext
from app.services.audit_writer import write_audit
from app.services.outbox import add_outbox_event

GENERATOR_NAME = "medmind-extractive-soap"
GENERATOR_VERSION = "1.0"


def _error(http: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=http, detail={"code": code, "message": message})


def _audit(db: Session, staff: StaffContext, **kwargs) -> None:
    write_audit(db, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id, outcome="success", **kwargs)


# ====================================================================== SOAP draft generation


_OBJECTIVE = re.compile(r"\b(bp|blood pressure|pulse|heart rate|temperature|temp|spo2|saturation|exam|examination|auscultation|weight)\b|ضغط|نبض|حرارة|فحص|وزن", re.I)
_ASSESSMENT = re.compile(r"\b(diagnos\w*|likely|impression|assessment|consistent with|suspect\w*)\b|تشخيص|غالبا|اشتباه", re.I)
_PLAN = re.compile(r"\b(prescrib\w*|plan|follow[- ]?up|recommend\w*|start|continue|refer\w*|order\w*|test)\b|علاج|خطة|متابعة|تحليل|روشتة", re.I)


class ExtractiveSoapGenerator:
    """Deterministic, evidence-linked SOAP drafting: every statement IS a transcript segment.

    It never invents content; an LLM-based generator (Aya's clinical-note agent
    contract) can replace it behind the same interface, and its output passes the
    same evidence validation before a human sees it.
    """

    name, version = GENERATOR_NAME, GENERATOR_VERSION

    def generate(self, segments: list[TranscriptSegment]) -> list[dict]:
        statements = []
        for segment in segments:
            text = segment.segment_text.strip()
            if not text:
                continue
            if segment.speaker in ("patient", "companion"):
                section = "subjective"
            elif _ASSESSMENT.search(text):
                section = "assessment"
            elif _PLAN.search(text):
                section = "plan"
            elif _OBJECTIVE.search(text):
                section = "objective"
            else:
                section = "subjective"
            statements.append({"section": section, "text": text, "segment_ids": [str(segment.id)]})
        return statements


def validate_statements(statements: list[dict], segment_ids: set[str]) -> list[str]:
    errors = []
    for index, statement in enumerate(statements):
        if statement.get("section") not in ("subjective", "objective", "assessment", "plan"):
            errors.append(f"statement {index}: unknown section")
        if not str(statement.get("text", "")).strip():
            errors.append(f"statement {index}: empty text")
        evidence = statement.get("segment_ids") or []
        if not evidence:
            errors.append(f"statement {index}: no transcript evidence")
        if any(sid not in segment_ids for sid in evidence):
            errors.append(f"statement {index}: evidence outside this transcript")
    return errors


# ====================================================================== service


class ClinicalDepthService:
    def __init__(self, session: Session) -> None:
        self.db = session
        self.engine = AuthorizationEngine(session)

    # ------------------------------------------------------------------ guards
    def _require_doctor(self, staff: StaffContext) -> None:
        if staff.role != "doctor" or staff.doctor_id is None:
            raise _error(status.HTTP_403_FORBIDDEN, "STAFF_PERMISSION_DENIED", "Only doctors can record this.")

    def _encounter(self, staff: StaffContext, patient_id: UUID, encounter_id: UUID) -> EHREncounter:
        encounter = self.db.get(EHREncounter, encounter_id)
        if encounter is None or encounter.provider_id != staff.provider_id or encounter.patient_id != patient_id:
            raise _error(status.HTTP_404_NOT_FOUND, "ENCOUNTER_NOT_FOUND", "No visit with this id exists for this patient.")
        return encounter

    def _authorize(self, staff: StaffContext, patient_id: UUID, *, category: str = HISTORY, action: str) -> None:
        self.engine.require(Actor.from_staff(staff), patient_id, ResourceRef(category=category, owner_provider_id=staff.provider_id, resource_type="patient"), "treatment", action=action)

    # ------------------------------------------------------------------ longitudinal EHR
    MODELS = {
        "vitals": VitalSign,
        "diagnoses": Diagnosis,
        "medication-orders": MedicationOrder,
        "treatment-plans": TreatmentPlan,
        "history-entries": MedicalHistoryEntry,
    }

    def create_entry(self, *, staff: StaffContext, kind: str, patient_id: UUID, data: dict):
        self._require_doctor(staff)
        self._authorize(staff, patient_id, action=f"ehr.{kind}.create")
        model = self.MODELS[kind]
        fields = dict(data)
        encounter_id = fields.get("encounter_id") or fields.get("source_encounter_id")
        if encounter_id is not None:
            self._encounter(staff, patient_id, encounter_id)
        if kind == "vitals":
            fields.setdefault("recorded_at", utcnow())
            fields["recorded_by_user_id"] = staff.user_id
        elif kind == "diagnoses":
            fields["clinician_doctor_id"] = staff.doctor_id
        elif kind == "medication-orders":
            fields["prescriber_doctor_id"] = staff.doctor_id
            fields["status"] = "draft"
        elif kind == "treatment-plans":
            fields["author_doctor_id"] = staff.doctor_id
        elif kind == "history-entries":
            fields["recorded_by_user_id"] = staff.user_id
        row = model(id=uuid4(), provider_id=staff.provider_id, patient_id=patient_id, **fields)
        self.db.add(row)
        self.db.flush()
        _audit(self.db, staff, action=f"ehr.{kind}.create", resource_type=model.__tablename__, resource_id=row.id, patient_id=patient_id, purpose="treatment")
        self.db.commit()
        return row

    def list_entries(self, *, staff: StaffContext, kind: str, patient_id: UUID, owner_provider_id: UUID | None = None):
        owner = owner_provider_id or staff.provider_id
        decision = self.engine.require(Actor.from_staff(staff), patient_id, ResourceRef(category=HISTORY, owner_provider_id=owner, resource_type=kind), "treatment", action=f"ehr.{kind}.list")
        if owner == staff.provider_id and decision.basis != "break_glass":
            _audit(self.db, staff, action=f"ehr.{kind}.list", resource_type=kind, patient_id=patient_id, purpose="treatment", access_basis=decision.basis, commit=True)
        model = self.MODELS[kind]
        return list(self.db.scalars(select(model).where(model.provider_id == owner, model.patient_id == patient_id).order_by(model.created_at.desc()).limit(200)))

    def change_medication_order(self, *, staff: StaffContext, order_id: UUID, action: str, reason: str | None):
        self._require_doctor(staff)
        order = self.db.get(MedicationOrder, order_id)
        if order is None or order.provider_id != staff.provider_id:
            raise _error(status.HTTP_404_NOT_FOUND, "ORDER_NOT_FOUND", "No such medication order.")
        self._authorize(staff, order.patient_id, action=f"medication_order.{action}")
        if order.status != "draft" and not (action == "cancel" and order.status == "finalized"):
            raise _error(status.HTTP_409_CONFLICT, "ORDER_STATE", "This order cannot change any more.")
        if action == "finalize":
            if order.prescriber_doctor_id != staff.doctor_id:
                raise _error(status.HTTP_403_FORBIDDEN, "NOT_THE_PRESCRIBER", "Only the prescriber can finalize this order.")
            order.status, order.finalized_at = "finalized", utcnow()
        else:
            order.status, order.cancelled_reason = "cancelled", reason
        _audit(self.db, staff, action=f"medication_order.{action}", resource_type="medication_order", resource_id=order.id, patient_id=order.patient_id)
        self.db.commit()
        return order

    def add_participant(self, *, staff: StaffContext, encounter_id: UUID, membership_id: UUID, role: str) -> EncounterParticipant:
        self._require_doctor(staff)
        encounter = self.db.get(EHREncounter, encounter_id)
        if encounter is None or encounter.provider_id != staff.provider_id or encounter.doctor_id != staff.doctor_id:
            raise _error(status.HTTP_404_NOT_FOUND, "ENCOUNTER_NOT_FOUND", "No such visit of yours.")
        from app.models.auth import ProviderMembership

        member = self.db.get(ProviderMembership, membership_id)
        if member is None or member.provider_id != staff.provider_id or not member.is_active:
            raise _error(status.HTTP_404_NOT_FOUND, "MEMBERSHIP_NOT_FOUND", "No such staff member.")
        row = EncounterParticipant(
            id=uuid4(), encounter_id=encounter.id, provider_id=encounter.provider_id, patient_id=encounter.patient_id,
            membership_id=member.id, user_id=member.user_id, participant_role=role, period_start=utcnow(),
        )
        self.db.add(row)
        _audit(self.db, staff, action="encounter.participant.add", resource_type="encounter_participant", resource_id=row.id, patient_id=encounter.patient_id)
        self.db.commit()
        return row

    # ------------------------------------------------------------------ consultations
    def _consultation(self, staff: StaffContext, consultation_id: UUID) -> ConsultationSession:
        row = self.db.get(ConsultationSession, consultation_id)
        if row is None or row.provider_id != staff.provider_id or row.doctor_id != staff.doctor_id:
            raise _error(status.HTTP_404_NOT_FOUND, "CONSULTATION_NOT_FOUND", "No such consultation.")
        return row

    def open_consultation(self, *, staff: StaffContext, patient_id: UUID, encounter_id: UUID) -> ConsultationSession:
        self._require_doctor(staff)
        encounter = self._encounter(staff, patient_id, encounter_id)
        if encounter.doctor_id != staff.doctor_id:
            raise _error(status.HTTP_403_FORBIDDEN, "NOT_THE_TREATING_DOCTOR", "Only the visit's doctor can open its consultation.")
        self._authorize(staff, patient_id, category=NOTE, action="consultation.open")
        row = ConsultationSession(id=uuid4(), provider_id=staff.provider_id, patient_id=patient_id, encounter_id=encounter.id,
                                  doctor_id=staff.doctor_id, status="open", started_at=utcnow())
        self.db.add(row)
        _audit(self.db, staff, action="consultation.open", resource_type="consultation_session", resource_id=row.id, patient_id=patient_id)
        self.db.commit()
        return row

    def ingest_transcript(self, *, staff: StaffContext, consultation_id: UUID, source: str, language: str, segments: list) -> ConsultationTranscript:
        consultation = self._consultation(staff, consultation_id)
        if consultation.status == "closed":
            raise _error(status.HTTP_409_CONFLICT, "CONSULTATION_CLOSED", "This consultation is closed.")
        version = (self.db.scalar(select(func.max(ConsultationTranscript.version_no)).where(ConsultationTranscript.consultation_id == consultation.id)) or 0) + 1
        transcript = ConsultationTranscript(
            id=uuid4(), consultation_id=consultation.id, provider_id=consultation.provider_id, patient_id=consultation.patient_id,
            version_no=version, source=source, language=language, retention_until=self._retention_date(), created_by_user_id=staff.user_id,
        )
        self.db.add(transcript)
        self.db.flush()
        for index, segment in enumerate(segments):
            self.db.add(TranscriptSegment(
                id=uuid4(), transcript_id=transcript.id, consultation_id=consultation.id, sequence_no=index,
                speaker=segment.speaker, start_ms=segment.start_ms, end_ms=segment.end_ms, segment_text=segment.text,
            ))
        consultation.status = "transcribed"
        _audit(self.db, staff, action="consultation.transcript", resource_type="consultation_transcript", resource_id=transcript.id, patient_id=consultation.patient_id)
        self.db.commit()
        return transcript

    def _retention_date(self):
        policy = self.db.scalar(select(DataRetentionPolicy).where(
            DataRetentionPolicy.data_class == "consultation_transcript", DataRetentionPolicy.legal_review_status == "approved"
        ).order_by(DataRetentionPolicy.version.desc()))
        return (utcnow() + timedelta(days=policy.retention_days)).date() if policy else None

    def generate_soap(self, *, staff: StaffContext, consultation_id: UUID, generator=None) -> SoapNoteDraft:
        consultation = self._consultation(staff, consultation_id)
        transcript = self.db.scalar(
            select(ConsultationTranscript).where(ConsultationTranscript.consultation_id == consultation.id).order_by(ConsultationTranscript.version_no.desc())
        )
        if transcript is None:
            raise _error(status.HTTP_409_CONFLICT, "NO_TRANSCRIPT", "Ingest a transcript first.")
        segments = list(self.db.scalars(select(TranscriptSegment).where(TranscriptSegment.transcript_id == transcript.id).order_by(TranscriptSegment.sequence_no)))
        generator = generator or ExtractiveSoapGenerator()
        statements = generator.generate(segments)
        errors = validate_statements(statements, {str(s.id) for s in segments})
        extraction = ClinicalExtraction(
            id=uuid4(), consultation_id=consultation.id, transcript_id=transcript.id, model_name=generator.name,
            model_version=generator.version, statements_json=json.dumps(statements, ensure_ascii=False),
            validation_state="invalid" if errors else "valid", validation_errors_json=json.dumps(errors) if errors else None,
            created_by_service="clinical_note_agent",
        )
        self.db.add(extraction)
        self.db.add(ClinicalAIAuditEvent(
            id=uuid4(), provider_id=consultation.provider_id, service_name="clinical_note_agent", model_name=generator.name,
            model_version=generator.version, operation="generate_soap", decision="failed" if errors else "allowed",
            consultation_id=consultation.id, reason_code="EVIDENCE_VALIDATION_FAILED" if errors else None,
        ))
        if errors:
            self.db.commit()
            raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "SOAP_VALIDATION_FAILED", "The generated draft failed evidence validation.")
        self.db.flush()
        sections = {name: "\n".join(s["text"] for s in statements if s["section"] == name) or "Not discussed." for name in ("subjective", "objective", "assessment", "plan")}
        draft = SoapNoteDraft(id=uuid4(), consultation_id=consultation.id, extraction_id=extraction.id, provider_id=consultation.provider_id,
                              patient_id=consultation.patient_id, status="draft", **sections)
        self.db.add(draft)
        consultation.status = "draft_generated"
        _audit(self.db, staff, action="consultation.generate_soap", resource_type="soap_note_draft", resource_id=draft.id, patient_id=consultation.patient_id)
        self.db.commit()
        return draft

    def _draft(self, staff: StaffContext, draft_id: UUID) -> tuple[SoapNoteDraft, ConsultationSession]:
        draft = self.db.get(SoapNoteDraft, draft_id)
        if draft is None or draft.provider_id != staff.provider_id:
            raise _error(status.HTTP_404_NOT_FOUND, "DRAFT_NOT_FOUND", "No such SOAP draft.")
        return draft, self._consultation(staff, draft.consultation_id)

    def submit_draft(self, *, staff: StaffContext, draft_id: UUID) -> SoapNoteDraft:
        draft, _ = self._draft(staff, draft_id)
        if draft.status != "draft":
            raise _error(status.HTTP_409_CONFLICT, "DRAFT_STATE", "Only a draft can be submitted for review.")
        draft.status = "under_review"
        self.db.commit()
        return draft

    def decide_draft(self, *, staff: StaffContext, draft_id: UUID, accept: bool, comment: str | None, edits: dict | None) -> SoapNoteDraft:
        self._require_doctor(staff)
        draft, consultation = self._draft(staff, draft_id)
        if draft.status != "under_review":
            raise _error(status.HTTP_409_CONFLICT, "DRAFT_STATE", "This draft is not under review.")
        now = utcnow()
        draft.reviewed_by_user_id, draft.reviewed_at, draft.review_comment = staff.user_id, now, comment
        if not accept:
            draft.status = "rejected"
            _audit(self.db, staff, action="soap_draft.reject", resource_type="soap_note_draft", resource_id=draft.id, patient_id=draft.patient_id)
            self.db.commit()
            return draft
        for section, text in (edits or {}).items():
            if section in ("subjective", "objective", "assessment", "plan") and text:
                setattr(draft, section, text)
        text = f"S: {draft.subjective}\nO: {draft.objective}\nA: {draft.assessment}\nP: {draft.plan}"
        note = ClinicalNote(
            id=uuid4(), provider_id=draft.provider_id, patient_id=draft.patient_id, encounter_id=consultation.encounter_id,
            doctor_id=staff.doctor_id, note_type="soap", title="Consultation note", note_text=text, status="draft",
            origin="ai_assisted", created_at=now, updated_at=now,
        )
        self.db.add(note)
        self.db.flush()
        import hashlib

        self.db.add(ClinicalNoteVersion(id=uuid4(), clinical_note_id=note.id, version_no=1, note_text=text,
                                        content_sha256=hashlib.sha256(text.encode()).hexdigest(), author_type="ai_draft", author_user_id=staff.user_id))
        draft.status, draft.clinical_note_id = "accepted", note.id
        consultation.status, consultation.ended_at = "closed", now
        _audit(self.db, staff, action="soap_draft.accept", resource_type="clinical_note", resource_id=note.id, patient_id=draft.patient_id)
        self.db.commit()
        return draft

    # ------------------------------------------------------------------ notes: review and release
    def _own_note(self, staff: StaffContext, note_id: UUID) -> ClinicalNote:
        note = self.db.get(ClinicalNote, note_id)
        if note is None or note.provider_id != staff.provider_id:
            raise _error(status.HTTP_404_NOT_FOUND, "NOTE_NOT_FOUND", "No such clinical note.")
        self._authorize(staff, note.patient_id, category=NOTE, action="clinical_note.review")
        return note

    def review_note(self, *, staff: StaffContext, note_id: UUID, action: str, comment: str | None, note_text: str | None) -> ClinicalNote:
        self._require_doctor(staff)
        note = self._own_note(staff, note_id)
        if note.status == "signed":
            raise _error(status.HTTP_409_CONFLICT, "NOTE_ALREADY_SIGNED", "A signed note cannot be reviewed; add an addendum.")
        if note.doctor_id != staff.doctor_id:
            raise _error(status.HTTP_403_FORBIDDEN, "NOTE_NOT_ALLOWED", "Only the note's author can review it before signing.")
        if note_text and note_text != note.note_text:
            import hashlib

            latest = self.db.scalar(select(func.max(ClinicalNoteVersion.version_no)).where(ClinicalNoteVersion.clinical_note_id == note.id)) or 0
            note.note_text = note_text
            self.db.add(ClinicalNoteVersion(id=uuid4(), clinical_note_id=note.id, version_no=latest + 1, note_text=note_text,
                                            content_sha256=hashlib.sha256(note_text.encode()).hexdigest(), author_type="clinician", author_user_id=staff.user_id))
        if action == "reviewed":
            note.status, note.reviewed_at, note.reviewed_by_user_id = "reviewed", utcnow(), staff.user_id
        else:
            note.status = "draft"
        note.updated_at = utcnow()
        self.db.add(ClinicalNoteReview(id=uuid4(), clinical_note_id=note.id, reviewer_user_id=staff.user_id, action=action, comment=comment))
        _audit(self.db, staff, action=f"clinical_note.{action}", resource_type="clinical_note", resource_id=note.id, patient_id=note.patient_id)
        self.db.commit()
        return note

    def release_note(self, *, staff: StaffContext, note_id: UUID, release: bool) -> ClinicalNote:
        """Clinician-approved publication of a signed note to the patient portal (one transaction)."""
        self._require_doctor(staff)
        note = self._own_note(staff, note_id)
        if note.status != "signed":
            raise _error(status.HTTP_409_CONFLICT, "NOTE_NOT_SIGNED", "Only a signed note can be released to the patient.")
        if note.doctor_id != staff.doctor_id:
            raise _error(status.HTTP_403_FORBIDDEN, "NOTE_NOT_ALLOWED", "Only the signing clinician can release this note.")
        if note.release_status == "released":
            raise _error(status.HTTP_409_CONFLICT, "ALREADY_RELEASED", "This note is already released.")
        now = utcnow()
        try:
            self.db.add(ClinicalNoteReview(id=uuid4(), clinical_note_id=note.id, reviewer_user_id=staff.user_id,
                                           action="released" if release else "release_withheld"))
            if not release:
                note.release_status = "withheld"
                _audit(self.db, staff, action="clinical_note.release_withheld", resource_type="clinical_note", resource_id=note.id, patient_id=note.patient_id)
                self.db.commit()
                return note
            note.patient_releasable, note.release_status, note.released_at, note.released_by_user_id = True, "released", now, staff.user_id
            event = ServiceEvent(id=uuid4(), provider_id=note.provider_id, patient_id=note.patient_id, event_type="consultation",
                                 encounter_id=note.encounter_id, title="Consultation", status="completed", occurred_at=now)
            self.db.add(event)
            self.db.flush()
            release_row = RecordReleaseEvent(id=uuid4(), provider_id=note.provider_id, patient_id=note.patient_id, resource_type="clinical_note",
                                             clinical_note_id=note.id, revision_no=1, release_kind="initial", service_event_id=event.id,
                                             released_by_user_id=staff.user_id, released_at=now)
            self.db.add(release_row)
            self.db.flush()
            self.db.add(PatientRecordIndex(id=uuid4(), patient_id=note.patient_id, source_provider_id=note.provider_id, resource_type="clinical_note",
                                           resource_id=note.id, clinical_note_id=note.id, release_id=release_row.id, service_event_id=event.id,
                                           category="consultation", title=note.title or "Consultation note", released_at=now, is_current=True))
            add_outbox_event(self.db, event_type="service.released", aggregate_type="clinical_note", aggregate_id=note.id,
                             provider_id=note.provider_id, patient_id=note.patient_id,
                             payload={"clinical_note_id": note.id, "release_id": release_row.id, "service_event_id": event.id})
            _audit(self.db, staff, action="clinical_note.release", resource_type="clinical_note", resource_id=note.id, patient_id=note.patient_id)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return note
