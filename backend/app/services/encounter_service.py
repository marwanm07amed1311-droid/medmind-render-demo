"""Encounters (blueprint: POST /encounters, GET /encounters/{id}).

Conservative by design: only a doctor can open an encounter, and only for one of their own
non-cancelled appointments at their own provider. A walk-in encounter without an appointment
would let a doctor create their own "care relationship" with any patient of the provider, which
is exactly the open policy question NC-1 (WP-0 section 9); it is therefore NOT offered until the
owner decides (recorded as OD-CN-25).
"""

from __future__ import annotations

from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models._common import utcnow
from app.models.appointment import Appointment
from app.models.ehr_encounter import EHREncounter
from app.models.provider import Provider
from app.security.authorization import HISTORY, Actor, AuthorizationEngine, ResourceRef
from app.security.staff_context import StaffContext
from app.services.audit_writer import write_audit
from app.services.clinical_order_service import provider_fully_active


def _error(http: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=http, detail={"code": code, "message": message})


class EncounterService:
    def __init__(self, session: Session) -> None:
        self.db = session
        self.engine = AuthorizationEngine(session)

    def create(self, *, staff: StaffContext, patient_id: UUID, appointment_id: UUID, encounter_type: str) -> EHREncounter:
        if staff.role != "doctor" or staff.doctor_id is None:
            raise _error(status.HTTP_403_FORBIDDEN, "STAFF_PERMISSION_DENIED", "Only doctors can open an encounter.")
        if not provider_fully_active(self.db.get(Provider, staff.provider_id)):
            raise _error(status.HTTP_403_FORBIDDEN, "PROVIDER_NOT_ACTIVE", "This provider cannot open encounters now.")
        appointment = self.db.scalar(
            select(Appointment).where(
                Appointment.id == appointment_id, Appointment.provider_id == staff.provider_id,
                Appointment.patient_id == patient_id, Appointment.doctor_id == staff.doctor_id,
            )
        )
        # One answer for unknown, someone else's and cancelled appointments (no existence leak).
        if appointment is None or appointment.status not in ("pending", "confirmed", "completed"):
            raise _error(status.HTTP_404_NOT_FOUND, "APPOINTMENT_NOT_FOUND", "No usable appointment of yours with this id for this patient.")
        if self.db.scalar(select(EHREncounter.id).where(EHREncounter.provider_id == staff.provider_id, EHREncounter.appointment_id == appointment.id)):
            raise _error(status.HTTP_409_CONFLICT, "ENCOUNTER_EXISTS", "An encounter is already open for this appointment.")
        encounter = EHREncounter(
            id=uuid4(), patient_id=patient_id, provider_id=staff.provider_id, doctor_id=staff.doctor_id,
            branch_id=appointment.branch_id, appointment_id=appointment.id, encounter_type=encounter_type,
            status="in_progress", started_at=utcnow(),
        )
        self.db.add(encounter)
        try:
            self.db.flush()
        except IntegrityError as exc:
            self.db.rollback()
            raise _error(status.HTTP_409_CONFLICT, "ENCOUNTER_CONFLICT", "The encounter could not be created.") from exc
        write_audit(
            self.db, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id,
            action="encounter.create", resource_type="encounter", resource_id=encounter.id, outcome="success",
            patient_id=patient_id, purpose="treatment",
        )
        self.db.commit()
        return encounter

    def get(self, *, staff: StaffContext, encounter_id: UUID) -> EHREncounter:
        encounter = self.db.get(EHREncounter, encounter_id)
        if encounter is None or encounter.provider_id != staff.provider_id:
            raise _error(status.HTTP_404_NOT_FOUND, "ENCOUNTER_NOT_FOUND", "No such encounter.")
        self.engine.require(
            Actor.from_staff(staff), encounter.patient_id,
            ResourceRef(category=HISTORY, owner_provider_id=staff.provider_id, resource_type="encounter", resource_id=encounter.id),
            "treatment", action="encounter.read",
        )
        return encounter
