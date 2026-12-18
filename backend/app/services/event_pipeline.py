"""Outbox publisher, idempotent consumers and notification delivery (gap analysis 5.7).

publish_batch   reads unpublished outbox rows (SQL Server: UPDLOCK, READPAST so
                several workers never take the same row), hands each to every
                registered consumer, then marks it published.
consumer        records (consumer_name, event_id) in inbox_events in the SAME
                transaction as its effect; a duplicate delivery hits
                UQ_inbox_events_consumer_event and is ignored (harmless).
notifications   one job per (event, patient, channel, template), deduplicated by
                UQ_notification_jobs_dedupe_key. External channels only to a
                verified destination, with the patient's opt-in, and never when
                report_notification consent was revoked. Text is a neutral
                template: no values, diagnoses, identifiers or links.
dispatch_due    sends due jobs, exponential backoff, dead letter after the
                maximum attempts or a permanent failure. Nothing here can change
                a released report.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.integrations.notification_channels import ChannelGateway, ChannelUnavailable, DeliveryFailed
from app.models._common import as_utc, utcnow
from app.models.identity import PatientContact
from app.models.messaging import (
    InboxEvent,
    NotificationDeliveryLog,
    NotificationJob,
    NotificationTemplate,
    OutboxEvent,
    PatientNotificationPreference,
)
from app.models.patient_consent import PatientConsent
from app.security.field_protection import get_field_protector

logger = logging.getLogger("uvicorn.error")

EVENT_TEMPLATES = {
    "lab.report.released": "lab_report_ready",
    "radiology.report.released": "radiology_report_ready",
    "report.amended": "report_amended",
    "service.released": "medical_record_released",
}
CHANNEL_CONTACT = {"sms": "phone", "whatsapp": "phone", "email": "email"}
# Push is not dispatched: there is no device-token registry yet, so a push job would have no
# destination (audit D-17). The preference is still stored for when a registry exists.
EXTERNAL_CHANNELS = ("sms", "whatsapp", "email")


def dedupe_key(event_id: UUID, patient_id: UUID, channel: str, template: str) -> str:
    return hashlib.sha256(f"{event_id}|{patient_id}|{channel}|{template}".encode()).hexdigest()


# ====================================================================== consumers


class NotificationConsumer:
    name = "notifications"

    def __init__(self, gateway: ChannelGateway, settings: Settings | None = None) -> None:
        self.gateway = gateway
        self.settings = settings or get_settings()

    def handle(self, session: Session, event: OutboxEvent) -> int:
        template = EVENT_TEMPLATES.get(event.event_type)
        if template is None or event.patient_id is None:
            return 0
        prefs = {
            p.channel: p
            for p in session.scalars(select(PatientNotificationPreference).where(PatientNotificationPreference.patient_id == event.patient_id))
        }
        locale = next((p.locale for p in prefs.values()), "ar")
        consent = session.scalar(
            select(PatientConsent).where(
                PatientConsent.provider_id == event.provider_id,
                PatientConsent.patient_id == event.patient_id,
                PatientConsent.consent_type == "report_notification",
            )
        )
        external_allowed = consent is None or consent.status == "granted"
        created = 0
        for channel in ("in_app", *EXTERNAL_CHANNELS):
            contact_id = None
            if channel != "in_app":
                pref = prefs.get(channel)
                if not external_allowed or pref is None or not pref.opt_in or not self.gateway.available(channel):
                    continue
                if channel in CHANNEL_CONTACT:
                    contact = session.scalar(
                        select(PatientContact).where(
                            PatientContact.patient_id == event.patient_id,
                            PatientContact.contact_type == CHANNEL_CONTACT[channel],
                            PatientContact.is_verified == True,  # noqa: E712
                            PatientContact.is_active == True,  # noqa: E712
                        ).order_by(PatientContact.is_preferred.desc())
                    )
                    if contact is None:
                        continue  # never an unverified destination
                    contact_id = contact.id
            if self._template(session, template, channel, locale) is None:
                continue
            job = NotificationJob(
                id=uuid4(), event_id=event.id, patient_id=event.patient_id, provider_id=event.provider_id, channel=channel,
                template_code=template, locale=locale, destination_contact_id=contact_id,
                dedupe_key=dedupe_key(event.id, event.patient_id, channel, template),
                status="sent" if channel == "in_app" else "pending", attempts=0,
                max_attempts=self.settings.notification_max_attempts, next_attempt_at=utcnow(),
                sent_at=utcnow() if channel == "in_app" else None,
            )
            try:
                with session.begin_nested():
                    session.add(job)
                    session.flush()
                created += 1
            except IntegrityError:
                logger.info("notification_job_deduplicated channel=%s", channel)
        return created

    @staticmethod
    def _template(session: Session, code: str, channel: str, locale: str) -> NotificationTemplate | None:
        return session.scalar(
            select(NotificationTemplate).where(
                NotificationTemplate.code == code, NotificationTemplate.channel == channel,
                NotificationTemplate.locale == locale, NotificationTemplate.is_active == True,  # noqa: E712
            )
        )


# ====================================================================== publisher


def consume(session: Session, consumer, event: OutboxEvent) -> bool:
    """Run one consumer for one event exactly once. Returns False for a duplicate delivery."""
    try:
        with session.begin_nested():
            session.add(InboxEvent(id=uuid4(), consumer_name=consumer.name, event_id=event.id, event_type=event.event_type))
            session.flush()
    except IntegrityError:
        return False
    consumer.handle(session, event)
    return True


def publish_batch(session_factory: Callable[[], Session], consumers: list, *, limit: int = 50) -> dict:
    stats = {"published": 0, "duplicates": 0, "failed": 0}
    with session_factory() as session:
        statement = select(OutboxEvent.id).where(OutboxEvent.published_at.is_(None)).order_by(OutboxEvent.occurred_at).limit(limit)
        if session.get_bind().dialect.name == "mssql":
            statement = statement.with_hint(OutboxEvent, "WITH (UPDLOCK, READPAST, ROWLOCK)")
        ids = list(session.scalars(statement))
    for event_id in ids:
        with session_factory() as session:
            event = session.get(OutboxEvent, event_id)
            if event is None or event.published_at is not None:
                continue
            try:
                for consumer in consumers:
                    if not consume(session, consumer, event):
                        stats["duplicates"] += 1
                event.published_at = utcnow()
                event.publish_attempts += 1
                session.commit()
                stats["published"] += 1
            except Exception as exc:  # the event stays unpublished and is retried
                session.rollback()
                stats["failed"] += 1
                event = session.get(OutboxEvent, event_id)
                event.publish_attempts += 1
                event.last_error_code = type(exc).__name__[:60]
                session.commit()
    return stats


# ====================================================================== dispatcher


def _render(session: Session, job: NotificationJob) -> str:
    template = NotificationConsumer._template(session, job.template_code, job.channel, job.locale)
    if template is None:
        raise DeliveryFailed("TEMPLATE_MISSING", permanent=True)
    return template.body_text


def claim_notification_job(session: Session, job_id: UUID) -> bool:
    """Atomic claim (audit D-13): one conditional UPDATE, committed at once. Only the worker whose
    UPDATE changed the row may send; a read-then-write let two workers both see "pending"."""
    claimed = session.execute(
        update(NotificationJob)
        .where(NotificationJob.id == job_id, NotificationJob.status.in_(("pending", "retry")))
        .values(status="sending", attempts=NotificationJob.attempts + 1, updated_at=utcnow())
        .execution_options(synchronize_session=False)
    ).rowcount
    session.commit()
    return claimed == 1


def dispatch_due(session_factory: Callable[[], Session], gateway: ChannelGateway, *, limit: int = 50, settings: Settings | None = None) -> dict:
    settings = settings or get_settings()
    stats = {"sent": 0, "retry": 0, "dead_letter": 0}
    now = utcnow()
    with session_factory() as session:
        statement = (
            select(NotificationJob.id)
            .where(NotificationJob.status.in_(("pending", "retry")), NotificationJob.channel != "in_app")
            .order_by(NotificationJob.next_attempt_at)
            .limit(limit)
        )
        if session.get_bind().dialect.name == "mssql":
            statement = statement.with_hint(NotificationJob, "WITH (UPDLOCK, READPAST, ROWLOCK)")
        candidates = [
            job_id for job_id in session.scalars(statement)
            if as_utc(session.get(NotificationJob, job_id).next_attempt_at) <= now
        ]
    for job_id in candidates:
        with session_factory() as session:
            if not claim_notification_job(session, job_id):
                continue
            job = session.get(NotificationJob, job_id, populate_existing=True)
            try:
                text = _render(session, job)
                destination = ""
                if job.destination_contact_id is not None:
                    contact = session.get(PatientContact, job.destination_contact_id)
                    if contact is None or not contact.is_verified or not contact.is_active:
                        raise DeliveryFailed("DESTINATION_NOT_VERIFIED", permanent=True)
                    destination = get_field_protector(settings).decrypt(contact.value_encrypted)
                message_id = gateway.send(channel=job.channel, destination=destination, text=text, idempotency_key=job.dedupe_key)
                job.status = "sent"
                job.sent_at = utcnow()
                job.provider_message_id = message_id
                session.add(NotificationDeliveryLog(id=uuid4(), job_id=job.id, attempt_no=job.attempts, outcome="sent", provider_message_id=message_id))
                stats["sent"] += 1
            except (DeliveryFailed, ChannelUnavailable) as exc:
                code = exc.code if isinstance(exc, DeliveryFailed) else "CHANNEL_UNAVAILABLE"
                permanent = isinstance(exc, DeliveryFailed) and exc.permanent
                job.last_error_code = code[:60]
                session.add(NotificationDeliveryLog(id=uuid4(), job_id=job.id, attempt_no=job.attempts, outcome="failed", error_code=code[:60]))
                if permanent or job.attempts >= job.max_attempts:
                    job.status = "dead_letter"
                    session.add(NotificationDeliveryLog(id=uuid4(), job_id=job.id, attempt_no=job.attempts, outcome="dead_letter", error_code=code[:60]))
                    stats["dead_letter"] += 1
                else:
                    job.status = "retry"
                    job.next_attempt_at = utcnow() + timedelta(seconds=settings.notification_backoff_seconds * 2 ** (job.attempts - 1))
                    stats["retry"] += 1
            session.commit()
    return stats


def reclaim_stale_sending(session_factory: Callable[[], Session], *, older_than_seconds: int, limit: int = 200) -> int:
    """Jobs left in "sending" by a crashed worker go back to "retry" (audit D-15).

    Delivery is at-least-once: the gateway receives the job's dedupe key as its idempotency key,
    so a provider that honours it does not deliver twice.
    """
    cutoff = utcnow() - timedelta(seconds=older_than_seconds)
    reclaimed = 0
    with session_factory() as session:
        stale = [
            job.id for job in session.scalars(
                select(NotificationJob).where(NotificationJob.status == "sending").order_by(NotificationJob.updated_at).limit(limit)
            )
            if as_utc(job.updated_at) < cutoff
        ]
        for job_id in stale:
            reclaimed += session.execute(
                update(NotificationJob)
                .where(NotificationJob.id == job_id, NotificationJob.status == "sending")
                .values(status="retry", next_attempt_at=utcnow(), last_error_code="STALE_SENDING_RECLAIMED", updated_at=utcnow())
                .execution_options(synchronize_session=False)
            ).rowcount
        session.commit()
    return reclaimed


def requeue_dead_letter(session: Session, job_id: UUID) -> NotificationJob | None:
    job = session.get(NotificationJob, job_id)
    if job is None or job.status != "dead_letter":
        return None
    job.status = "retry"
    job.max_attempts = job.attempts + 1
    job.next_attempt_at = utcnow()
    return job


def payload(event: OutboxEvent) -> dict:
    return json.loads(event.payload_json)
