"""Patient emergency contacts (gap analysis 4.2), patient self-service only.

- The patient manages their own emergency contacts through the portal; identity_verified only
  (same gate as consent and sharing management).
- Phones are stored encrypted, with a masked display copy (field_protection). Responses never
  carry the full number.
- Staff access is NOT provided: who may read a patient's emergency contacts, and when, is a
  phone-visibility / emergency-access policy question (WP-0 §9, NC-5; OD-CN-21).
- At most MAX_CONTACTS per patient (engineering limit against abuse, not a clinical rule).
"""

from __future__ import annotations

from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.identity import PatientEmergencyContact
from app.models.patient_provider_profile import PatientProviderProfile
from app.security.field_protection import get_field_protector, mask_contact, normalize_contact
from app.security.patient_auth import PatientContext
from app.services.audit_writer import write_audit

MAX_CONTACTS = 5


def _error(code: int, key: str, message: str) -> HTTPException:
    return HTTPException(status_code=code, detail={"code": key, "message": message})


class EmergencyContactService:
    def __init__(self, session: Session) -> None:
        self.db = session

    @staticmethod
    def _require_identity(patient: PatientContext) -> None:
        if patient.identity_state != "identity_verified":
            raise _error(status.HTTP_403_FORBIDDEN, "IDENTITY_NOT_VERIFIED", "Verify your identity before managing emergency contacts.")

    def _audit(self, patient: PatientContext, action: str, contact_id: UUID) -> None:
        provider_id = self.db.scalar(
            select(PatientProviderProfile.provider_id)
            .where(PatientProviderProfile.patient_id == patient.patient_id)
            .order_by(PatientProviderProfile.created_at)
        )
        if provider_id is not None:  # audit rows are per provider chain
            write_audit(
                self.db, provider_id=provider_id, action=action, resource_type="patient_emergency_contact",
                resource_id=contact_id, outcome="success", actor_type="patient",
                patient_account_id=patient.patient_account_id, patient_id=patient.patient_id,
            )

    def list(self, patient: PatientContext) -> list[PatientEmergencyContact]:
        self._require_identity(patient)
        return list(self.db.scalars(
            select(PatientEmergencyContact)
            .where(PatientEmergencyContact.patient_id == patient.patient_id)
            .order_by(PatientEmergencyContact.created_at)
        ))

    def add(self, patient: PatientContext, *, full_name: str, relationship: str | None, phone: str) -> PatientEmergencyContact:
        self._require_identity(patient)
        try:
            normalized = normalize_contact("phone", phone)
        except ValueError as exc:
            raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "INVALID_PHONE", "The phone number is not valid.") from exc
        count = self.db.scalar(select(func.count()).select_from(PatientEmergencyContact).where(PatientEmergencyContact.patient_id == patient.patient_id))
        if count >= MAX_CONTACTS:
            raise _error(status.HTTP_409_CONFLICT, "EMERGENCY_CONTACT_LIMIT", f"At most {MAX_CONTACTS} emergency contacts.")
        contact = PatientEmergencyContact(
            id=uuid4(), patient_id=patient.patient_id, full_name=full_name.strip(), relationship=(relationship or None),
            phone_encrypted=get_field_protector().encrypt(normalized), phone_masked=mask_contact("phone", normalized),
        )
        self.db.add(contact)
        self.db.flush()
        self._audit(patient, "patient.emergency_contact.add", contact.id)
        self.db.commit()
        return contact

    def remove(self, patient: PatientContext, contact_id: UUID) -> None:
        self._require_identity(patient)
        contact = self.db.get(PatientEmergencyContact, contact_id)
        if contact is None or contact.patient_id != patient.patient_id:  # same answer for another patient's id
            raise _error(status.HTTP_404_NOT_FOUND, "EMERGENCY_CONTACT_NOT_FOUND", "Emergency contact not found.")
        self.db.delete(contact)
        self._audit(patient, "patient.emergency_contact.remove", contact_id)
        self.db.commit()
