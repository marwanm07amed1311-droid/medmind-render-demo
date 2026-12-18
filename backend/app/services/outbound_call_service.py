"""Outbound call jobs: consent-gated enqueue, gateway claim and status events.

This service queues and tracks calls; it never dials. The Voice Gateway /
Asterisk side claims queued jobs (POST /outbound-calls/claim), places the call
and reports progress (POST /outbound-calls/events).

Safety rules enforced here:
  * a call needs a granted ``outbound_voice_call`` consent for the exact
    provider + patient, the patient must not have turned voice calls off, and
    the call must not fall in the patient's quiet hours;
  * consent is checked again when the gateway claims the job, so a revoked
    consent stops calls that were queued earlier;
  * every query is scoped by provider_id; another provider's call or patient
    looks exactly like an unknown one (404);
  * status events are de-duplicated by (provider_id, event_id) and a terminal
    call is never changed again.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, time, timedelta, timezone
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import HTTPException, status
from sqlalchemy.exc import IntegrityError

from app.models import (
    OutboundCall,
    OutboundCallAttempt,
    OutboundCallEvent,
    PatientCommunicationPreference,
    PatientConsent,
)
from app.models.outbound_call import TERMINAL_CALL_STATUSES
from app.repositories.outbound_call_repository import (
    CONSENT_TYPE_VOICE,
    OutboundCallRepository,
)
from app.schemas.outbound_call import (
    ClaimedCallOut,
    CommunicationPreferenceUpsert,
    ConsentUpsert,
    OutboundCallAttemptOut,
    OutboundCallCreate,
    OutboundCallEventIn,
    OutboundCallEventOut,
    OutboundCallOut,
)

logger = logging.getLogger("uvicorn.error")

AuditHook = Callable[[str | None], None]

_ACTIVE_CALL_STATUSES = frozenset({"dialing", "ringing", "in_progress"})
_FAILURE_EVENTS = frozenset({"failed", "no_answer", "busy"})


def _error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(
        status_code=status_code,
        detail={"code": code, "message": message},
    )


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def in_quiet_hours(
    preference: PatientCommunicationPreference | None,
    when: datetime,
    provider_timezone: str,
) -> bool:
    """True if ``when`` falls inside the patient's quiet window (local time at the provider)."""
    if (
        preference is None
        or preference.quiet_hours_start is None
        or preference.quiet_hours_end is None
    ):
        return False

    try:
        zone = ZoneInfo(provider_timezone)
    except (ZoneInfoNotFoundError, ValueError):
        zone = timezone.utc

    local: time = when.astimezone(zone).time().replace(tzinfo=None)
    start, end = preference.quiet_hours_start, preference.quiet_hours_end

    if start == end:
        return False
    if start < end:
        return start <= local < end
    # Window crosses midnight, e.g. 22:00-07:00.
    return local >= start or local < end


def apply_call_event(
    call: OutboundCall,
    attempt: OutboundCallAttempt,
    event: OutboundCallEventIn,
    *,
    now: datetime,
    retry_minutes: int,
) -> bool:
    """Apply one status event to the call and its attempt. Returns False if ignored.

    Pure state transition (no database access) so it can be tested alone.
    """
    if call.status in TERMINAL_CALL_STATUSES:
        return False
    if attempt.status in {"completed", "failed", "no_answer", "busy"}:
        return False
    if call.status not in _ACTIVE_CALL_STATUSES:
        return False
    # An older attempt's late event must not touch the current attempt.
    if event.attempt_number != call.attempt_count:
        return False

    if event.external_call_id:
        call.external_call_id = event.external_call_id

    if event.event_type == "ringing":
        if attempt.status != "dialing":
            return False
        attempt.status = "ringing"
        call.status = "ringing"

    elif event.event_type == "answered":
        attempt.status = "answered"
        call.status = "in_progress"

    elif event.event_type == "completed":
        attempt.status = "completed"
        attempt.ended_at = event.occurred_at
        attempt.duration_seconds = event.duration_seconds
        call.status = "completed"
        call.outcome = "answered"
        call.completed_at = now

    elif event.event_type in _FAILURE_EVENTS:
        attempt.status = event.event_type
        attempt.ended_at = event.occurred_at
        attempt.duration_seconds = event.duration_seconds
        attempt.error_code = event.error_code
        call.last_error_code = event.error_code or event.event_type

        if call.attempt_count < call.max_attempts:
            # Retry later; the gateway claims it again.
            call.status = "queued"
            call.scheduled_for = now + timedelta(minutes=retry_minutes)
        else:
            call.status = event.event_type
            call.outcome = event.event_type
            call.completed_at = now

    else:  # pragma: no cover - the schema only allows the types above
        return False

    call.updated_at = now
    return True


class OutboundCallService:
    def __init__(
        self,
        repository: OutboundCallRepository,
        *,
        default_max_attempts: int = 3,
        retry_minutes: int = 30,
    ) -> None:
        self.repository = repository
        self.default_max_attempts = default_max_attempts
        self.retry_minutes = retry_minutes

    # ------------------------------------------------------------------ helpers

    def _patient_or_404(self, provider_id: UUID, patient_id: UUID):
        patient = self.repository.get_active_patient(
            provider_id=provider_id, patient_id=patient_id
        )
        if patient is None:
            raise _error(
                status.HTTP_404_NOT_FOUND,
                "PATIENT_NOT_FOUND",
                "The patient was not found for this provider.",
            )
        return patient

    def _check_contact_allowed(
        self,
        *,
        provider_id: UUID,
        provider_timezone: str,
        patient_id: UUID,
        when: datetime,
    ) -> PatientConsent:
        """Consent + contact preference + quiet hours; raises 403/409 with a stable code."""
        consent = self.repository.get_consent(provider_id=provider_id, patient_id=patient_id)
        if consent is None or consent.status != "granted":
            raise _error(
                status.HTTP_403_FORBIDDEN,
                "CONSENT_REQUIRED",
                "The patient has not granted consent to automated calls.",
            )

        preference = self.repository.get_preference(provider_id=provider_id, patient_id=patient_id)
        if preference is not None and not preference.allow_voice_calls:
            raise _error(
                status.HTTP_403_FORBIDDEN,
                "CONTACT_PREFERENCE_BLOCKED",
                "The patient does not accept automated voice calls.",
            )

        if in_quiet_hours(preference, when, provider_timezone):
            raise _error(
                status.HTTP_409_CONFLICT,
                "QUIET_HOURS",
                "The requested time is inside the patient's quiet hours.",
            )

        return consent

    def _to_out(self, call: OutboundCall) -> OutboundCallOut:
        attempts = self.repository.list_attempts(provider_id=call.provider_id, call_id=call.id)
        fields = {
            name: getattr(call, name)
            for name in OutboundCallOut.model_fields
            if name != "attempts"
        }
        return OutboundCallOut(
            **fields,
            attempts=[OutboundCallAttemptOut.model_validate(a) for a in attempts],
        )

    # ------------------------------------------------------------------- create

    def create_call(
        self,
        *,
        provider_id: UUID,
        provider_timezone: str,
        requested_by_user_id: UUID,
        data: OutboundCallCreate,
        idempotency_key: str | None = None,
        audit: AuditHook | None = None,
    ) -> tuple[OutboundCallOut, bool]:
        """Queue one call. Returns (call, created); created is False for an idempotent replay."""
        session = self.repository.session
        try:
            if idempotency_key:
                existing = self.repository.find_by_idempotency_key(
                    provider_id=provider_id, key=idempotency_key
                )
                if existing is not None:
                    return self._replay(existing, data), False

            patient = self._patient_or_404(provider_id, data.patient_id)

            if data.appointment_id is not None:
                appointment = self.repository.get_appointment(
                    provider_id=provider_id, appointment_id=data.appointment_id
                )
                if appointment is None or appointment.patient_id != patient.id:
                    raise _error(
                        status.HTTP_404_NOT_FOUND,
                        "APPOINTMENT_NOT_FOUND",
                        "The appointment was not found for this patient.",
                    )

            now = _utcnow()
            scheduled_for = data.scheduled_for or now

            consent = self._check_contact_allowed(
                provider_id=provider_id,
                provider_timezone=provider_timezone,
                patient_id=patient.id,
                when=scheduled_for,
            )

            call = OutboundCall(
                id=uuid4(),
                provider_id=provider_id,
                patient_id=patient.id,
                appointment_id=data.appointment_id,
                consent_id=consent.id,
                purpose=data.purpose,
                status="queued",
                recipient_phone=patient.phone,
                preferred_language=patient.preferred_language,
                scheduled_for=scheduled_for,
                attempt_count=0,
                max_attempts=data.max_attempts or self.default_max_attempts,
                idempotency_key=idempotency_key,
                requested_by_user_id=requested_by_user_id,
                created_at=now,
                updated_at=now,
            )
            self.repository.add_call(call)

            if audit is not None:
                audit(str(call.id))

            session.commit()
            return self._to_out(call), True

        except HTTPException:
            session.rollback()
            raise
        except IntegrityError as exc:
            session.rollback()
            # A concurrent request with the same Idempotency-Key won the insert.
            if idempotency_key:
                existing = self.repository.find_by_idempotency_key(
                    provider_id=provider_id, key=idempotency_key
                )
                if existing is not None:
                    return self._replay(existing, data), False
            raise _error(
                status.HTTP_409_CONFLICT,
                "OUTBOUND_CALL_CONFLICT",
                "The call could not be created because of a conflicting request.",
            ) from exc
        except Exception:
            session.rollback()
            raise

    def _replay(self, existing: OutboundCall, data: OutboundCallCreate) -> OutboundCallOut:
        same = (
            existing.patient_id == data.patient_id
            and existing.appointment_id == data.appointment_id
            and existing.purpose == data.purpose
        )
        if not same:
            raise _error(
                status.HTTP_409_CONFLICT,
                "IDEMPOTENCY_CONFLICT",
                "The Idempotency-Key was already used with different call data.",
            )
        return self._to_out(existing)

    # --------------------------------------------------------------- read/cancel

    def get_call(self, *, provider_id: UUID, call_id: UUID) -> OutboundCallOut:
        call = self.repository.get_call(provider_id=provider_id, call_id=call_id)
        if call is None:
            raise self._call_not_found()
        return self._to_out(call)

    @staticmethod
    def _call_not_found() -> HTTPException:
        return _error(
            status.HTTP_404_NOT_FOUND,
            "OUTBOUND_CALL_NOT_FOUND",
            "The outbound call was not found.",
        )

    def cancel_call(
        self,
        *,
        provider_id: UUID,
        call_id: UUID,
        audit: AuditHook | None = None,
    ) -> OutboundCallOut:
        session = self.repository.session
        try:
            call = self.repository.get_call(provider_id=provider_id, call_id=call_id)
            if call is None:
                raise self._call_not_found()

            if call.status == "cancelled":
                # Cancelling twice is harmless.
                return self._to_out(call)

            now = _utcnow()
            changed = self.repository.transition_status(
                provider_id=provider_id,
                call_id=call_id,
                from_status="queued",
                values={
                    "status": "cancelled",
                    "outcome": "cancelled",
                    "completed_at": now,
                    "updated_at": now,
                },
            )
            if not changed:
                raise _error(
                    status.HTTP_409_CONFLICT,
                    "CALL_NOT_CANCELLABLE",
                    "Only a queued call can be cancelled.",
                )

            if audit is not None:
                audit(str(call_id))

            session.commit()
            session.refresh(call)
            return self._to_out(call)
        except HTTPException:
            session.rollback()
            raise
        except Exception:
            session.rollback()
            raise

    # -------------------------------------------------------------------- claim

    def claim_calls(
        self,
        *,
        provider_id: UUID,
        provider_timezone: str,
        service_name: str,
        limit: int,
    ) -> list[ClaimedCallOut]:
        """Hand due, still-consented calls to the gateway (queued -> dialing)."""
        session = self.repository.session
        claimed: list[ClaimedCallOut] = []
        try:
            now = _utcnow()
            for call in self.repository.list_due_calls(
                provider_id=provider_id, now=now, limit=limit
            ):
                try:
                    self._check_contact_allowed(
                        provider_id=provider_id,
                        provider_timezone=provider_timezone,
                        patient_id=call.patient_id,
                        when=now,
                    )
                except HTTPException as blocked:
                    code = blocked.detail["code"]
                    if code == "QUIET_HOURS":
                        continue  # stays queued for later
                    # Consent revoked / calls turned off after the job was queued.
                    self.repository.transition_status(
                        provider_id=provider_id,
                        call_id=call.id,
                        from_status="queued",
                        values={
                            "status": "cancelled",
                            "outcome": "cancelled",
                            "last_error_code": code,
                            "completed_at": now,
                            "updated_at": now,
                        },
                    )
                    continue

                attempt_number = call.attempt_count + 1
                won = self.repository.transition_status(
                    provider_id=provider_id,
                    call_id=call.id,
                    from_status="queued",
                    values={
                        "status": "dialing",
                        "attempt_count": OutboundCall.attempt_count + 1,
                        "claimed_by_service": service_name,
                        "updated_at": now,
                    },
                )
                if not won:
                    continue  # another worker claimed it first

                self.repository.add_attempt(
                    OutboundCallAttempt(
                        id=uuid4(),
                        provider_id=provider_id,
                        call_id=call.id,
                        attempt_number=attempt_number,
                        status="dialing",
                        started_at=now,
                    )
                )
                claimed.append(
                    ClaimedCallOut(
                        call_id=call.id,
                        attempt_number=attempt_number,
                        recipient_phone=call.recipient_phone,
                        preferred_language=call.preferred_language,
                        purpose=call.purpose,
                        appointment_id=call.appointment_id,
                    )
                )

            session.commit()
            return claimed
        except Exception:
            session.rollback()
            raise

    # ------------------------------------------------------------------- events

    def record_event(
        self,
        *,
        provider_id: UUID,
        service_name: str,
        event: OutboundCallEventIn,
    ) -> OutboundCallEventOut:
        session = self.repository.session
        try:
            call = self.repository.get_call(provider_id=provider_id, call_id=event.call_id)
            if call is None:
                raise self._call_not_found()

            event_row = self.repository.add_event_once(
                OutboundCallEvent(
                    id=uuid4(),
                    provider_id=provider_id,
                    call_id=call.id,
                    event_id=event.event_id,
                    event_type=event.event_type,
                    attempt_number=event.attempt_number,
                    source_service=service_name,
                    occurred_at=event.occurred_at,
                    applied=False,
                )
            )
            if event_row is None:
                # Retried delivery: acknowledge without changing anything.
                session.rollback()
                return OutboundCallEventOut(
                    duplicate=True, applied=False, call_status=call.status
                )

            attempt = self.repository.get_attempt(
                provider_id=provider_id,
                call_id=call.id,
                attempt_number=event.attempt_number,
            )
            if attempt is None:
                raise _error(
                    status.HTTP_409_CONFLICT,
                    "ATTEMPT_NOT_FOUND",
                    "No such dial attempt exists for this call.",
                )

            applied = apply_call_event(
                call,
                attempt,
                event,
                now=_utcnow(),
                retry_minutes=self.retry_minutes,
            )
            event_row.applied = applied
            session.flush()

            session.commit()
            return OutboundCallEventOut(
                duplicate=False, applied=applied, call_status=call.status
            )
        except HTTPException:
            session.rollback()
            raise
        except Exception:
            session.rollback()
            raise

    # ------------------------------------------------------------------ consent

    def set_consent(
        self,
        *,
        provider_id: UUID,
        patient_id: UUID,
        data: ConsentUpsert,
        recorded_by_user_id: UUID,
        audit: AuditHook | None = None,
    ) -> PatientConsent:
        session = self.repository.session
        try:
            self._patient_or_404(provider_id, patient_id)
            now = _utcnow()

            consent = self.repository.get_consent(provider_id=provider_id, patient_id=patient_id)
            if consent is None:
                consent = PatientConsent(
                    id=uuid4(),
                    provider_id=provider_id,
                    patient_id=patient_id,
                    consent_type=CONSENT_TYPE_VOICE,
                    created_at=now,
                )
            consent.status = data.status
            consent.source = data.source
            consent.recorded_by_user_id = recorded_by_user_id
            consent.updated_at = now
            if data.status == "granted":
                consent.granted_at = now
                consent.revoked_at = None
            else:
                consent.revoked_at = now
            self.repository.add(consent)

            if audit is not None:
                audit(str(consent.id))

            session.commit()
            return consent
        except HTTPException:
            session.rollback()
            raise
        except Exception:
            session.rollback()
            raise

    def get_consent(self, *, provider_id: UUID, patient_id: UUID) -> PatientConsent:
        self._patient_or_404(provider_id, patient_id)
        consent = self.repository.get_consent(provider_id=provider_id, patient_id=patient_id)
        if consent is None:
            raise _error(
                status.HTTP_404_NOT_FOUND,
                "CONSENT_NOT_FOUND",
                "No consent has been recorded for this patient.",
            )
        return consent

    def set_preference(
        self,
        *,
        provider_id: UUID,
        patient_id: UUID,
        data: CommunicationPreferenceUpsert,
        updated_by_user_id: UUID,
        audit: AuditHook | None = None,
    ) -> PatientCommunicationPreference:
        session = self.repository.session
        try:
            self._patient_or_404(provider_id, patient_id)
            now = _utcnow()
            preference = self.repository.get_preference(
                provider_id=provider_id, patient_id=patient_id
            )
            if preference is None:
                preference = PatientCommunicationPreference(
                    id=uuid4(),
                    provider_id=provider_id,
                    patient_id=patient_id,
                    created_at=now,
                )
            preference.allow_voice_calls = data.allow_voice_calls
            preference.quiet_hours_start = data.quiet_hours_start
            preference.quiet_hours_end = data.quiet_hours_end
            preference.updated_by_user_id = updated_by_user_id
            preference.updated_at = now
            self.repository.add(preference)

            if audit is not None:
                audit(str(preference.id))

            session.commit()
            return preference
        except HTTPException:
            session.rollback()
            raise
        except Exception:
            session.rollback()
            raise

    def get_preference(
        self, *, provider_id: UUID, patient_id: UUID
    ) -> PatientCommunicationPreference | None:
        self._patient_or_404(provider_id, patient_id)
        return self.repository.get_preference(provider_id=provider_id, patient_id=patient_id)
