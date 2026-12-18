"""Database access for outbound calls, consent and preferences.

Every query takes provider_id: a row of another provider is simply not found.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (
    Appointment,
    OutboundCall,
    OutboundCallAttempt,
    OutboundCallEvent,
    Patient,
    PatientCommunicationPreference,
    PatientConsent,
    PatientProviderProfile,
)

CONSENT_TYPE_VOICE = "outbound_voice_call"


class OutboundCallRepository:
    def __init__(self, session: Session) -> None:
        self.session = session

    # ---------------------------------------------------------------- lookups

    def get_active_patient(self, *, provider_id: UUID, patient_id: UUID) -> Patient | None:
        """The patient, only if active and registered with this provider."""
        statement = (
            select(Patient)
            .join(PatientProviderProfile, PatientProviderProfile.patient_id == Patient.id)
            .where(
                Patient.id == patient_id,
                Patient.is_active == 1,
                PatientProviderProfile.provider_id == provider_id,
                PatientProviderProfile.is_active == 1,
            )
        )
        return self.session.scalar(statement)

    def get_appointment(self, *, provider_id: UUID, appointment_id: UUID) -> Appointment | None:
        statement = select(Appointment).where(
            Appointment.id == appointment_id,
            Appointment.provider_id == provider_id,
        )
        return self.session.scalar(statement)

    def get_consent(self, *, provider_id: UUID, patient_id: UUID) -> PatientConsent | None:
        statement = select(PatientConsent).where(
            PatientConsent.provider_id == provider_id,
            PatientConsent.patient_id == patient_id,
            PatientConsent.consent_type == CONSENT_TYPE_VOICE,
        )
        return self.session.scalar(statement)

    def get_preference(
        self, *, provider_id: UUID, patient_id: UUID
    ) -> PatientCommunicationPreference | None:
        statement = select(PatientCommunicationPreference).where(
            PatientCommunicationPreference.provider_id == provider_id,
            PatientCommunicationPreference.patient_id == patient_id,
        )
        return self.session.scalar(statement)

    # ------------------------------------------------------------------ calls

    def find_by_idempotency_key(self, *, provider_id: UUID, key: str) -> OutboundCall | None:
        statement = select(OutboundCall).where(
            OutboundCall.provider_id == provider_id,
            OutboundCall.idempotency_key == key,
        )
        return self.session.scalar(statement)

    def add_call(self, call: OutboundCall) -> OutboundCall:
        self.session.add(call)
        self.session.flush()
        return call

    def get_call(self, *, provider_id: UUID, call_id: UUID) -> OutboundCall | None:
        statement = select(OutboundCall).where(
            OutboundCall.id == call_id,
            OutboundCall.provider_id == provider_id,
        )
        return self.session.scalar(statement)

    def list_attempts(self, *, provider_id: UUID, call_id: UUID) -> list[OutboundCallAttempt]:
        statement = (
            select(OutboundCallAttempt)
            .where(
                OutboundCallAttempt.provider_id == provider_id,
                OutboundCallAttempt.call_id == call_id,
            )
            .order_by(OutboundCallAttempt.attempt_number)
        )
        return list(self.session.scalars(statement).all())

    def get_attempt(
        self, *, provider_id: UUID, call_id: UUID, attempt_number: int
    ) -> OutboundCallAttempt | None:
        statement = select(OutboundCallAttempt).where(
            OutboundCallAttempt.provider_id == provider_id,
            OutboundCallAttempt.call_id == call_id,
            OutboundCallAttempt.attempt_number == attempt_number,
        )
        return self.session.scalar(statement)

    def list_due_calls(self, *, provider_id: UUID, now: datetime, limit: int) -> list[OutboundCall]:
        statement = (
            select(OutboundCall)
            .where(
                OutboundCall.provider_id == provider_id,
                OutboundCall.status == "queued",
                OutboundCall.scheduled_for <= now,
            )
            .order_by(OutboundCall.scheduled_for)
            .limit(limit)
        )
        return list(self.session.scalars(statement).all())

    def transition_status(
        self,
        *,
        provider_id: UUID,
        call_id: UUID,
        from_status: str,
        values: dict,
    ) -> bool:
        """Conditional UPDATE: succeeds for exactly one of several racing callers."""
        result = self.session.execute(
            update(OutboundCall)
            .where(
                OutboundCall.id == call_id,
                OutboundCall.provider_id == provider_id,
                OutboundCall.status == from_status,
            )
            .values(**values)
        )
        return result.rowcount == 1

    def add_attempt(self, attempt: OutboundCallAttempt) -> OutboundCallAttempt:
        self.session.add(attempt)
        self.session.flush()
        return attempt

    def add_event_once(self, event: OutboundCallEvent) -> OutboundCallEvent | None:
        """Insert the event; None if (provider_id, event_id) was already stored."""
        try:
            with self.session.begin_nested():
                self.session.add(event)
                self.session.flush()
        except IntegrityError:
            return None
        return event

    # ----------------------------------------------------------------- consent

    def add(self, row):
        self.session.add(row)
        self.session.flush()
        return row
