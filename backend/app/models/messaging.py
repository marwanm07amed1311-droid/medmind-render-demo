"""P0.4 events and notifications (gap analysis 4.7) and P1 background jobs (4.8).

Transactional outbox -> publisher -> inbox (idempotent consumer) ->
notification jobs (deduplicated) -> delivery with retries and dead letter.
Payloads carry identifiers only, never clinical values or contact details.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Index,
    Integer,
    String,
    Unicode,
    UnicodeText,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.mssql import UNIQUEIDENTIFIER
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models._common import created_at, ts, updated_at, uuid_fk, uuid_pk

NOTIFICATION_CHANNELS = ("in_app", "push", "sms", "whatsapp", "email")
_CHANNELS_SQL = "('in_app','push','sms','whatsapp','email')"


class OutboxEvent(Base):
    __tablename__ = "outbox_events"
    __table_args__ = (
        CheckConstraint("publish_attempts >= 0", name="CK_outbox_events_attempts"),
        Index("IX_outbox_events_unpublished", "published_at", "occurred_at"),
        Index("IX_outbox_events_aggregate", "aggregate_type", "aggregate_id"),
    )

    id: Mapped[UUID] = uuid_pk()
    event_type: Mapped[str] = mapped_column(String(60))
    aggregate_type: Mapped[str] = mapped_column(String(40))
    aggregate_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    provider_id: Mapped[UUID] = uuid_fk("providers.id", name="FK_outbox_events_provider")
    patient_id: Mapped[UUID | None] = uuid_fk("patients.id", name="FK_outbox_events_patient", nullable=True)
    # Identifiers only (no PHI): {"diagnostic_report_id": ..., "revision_no": ...}.
    payload_json: Mapped[str] = mapped_column(UnicodeText)
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    occurred_at: Mapped[datetime] = created_at()
    published_at: Mapped[datetime | None] = ts()
    publish_attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    last_error_code: Mapped[str | None] = mapped_column(String(60))


class InboxEvent(Base):
    """Idempotent consumption: a consumer processes an event id once."""

    __tablename__ = "inbox_events"
    __table_args__ = (UniqueConstraint("consumer_name", "event_id", name="UQ_inbox_events_consumer_event"),)

    id: Mapped[UUID] = uuid_pk()
    consumer_name: Mapped[str] = mapped_column(String(60))
    event_id: Mapped[UUID] = mapped_column(UNIQUEIDENTIFIER)
    event_type: Mapped[str] = mapped_column(String(60))
    processed_at: Mapped[datetime] = created_at()


class NotificationTemplate(Base):
    """Neutral message bodies. No placeholders for values, names or links are allowed."""

    __tablename__ = "notification_templates"
    __table_args__ = (
        CheckConstraint(f"channel IN {_CHANNELS_SQL}", name="CK_notification_templates_channel"),
        CheckConstraint("locale IN ('ar','en')", name="CK_notification_templates_locale"),
        CheckConstraint(
            "body_text NOT LIKE '%{%' AND body_text NOT LIKE '%http%'", name="CK_notification_templates_neutral"
        ),
        UniqueConstraint("code", "channel", "locale", name="UQ_notification_templates_code_channel_locale"),
    )

    id: Mapped[UUID] = uuid_pk()
    code: Mapped[str] = mapped_column(String(60))
    event_type: Mapped[str] = mapped_column(String(60))
    channel: Mapped[str] = mapped_column(String(20))
    locale: Mapped[str] = mapped_column(String(5))
    title_text: Mapped[str | None] = mapped_column(Unicode(120))
    body_text: Mapped[str] = mapped_column(Unicode(500))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("1"), default=True)
    created_at: Mapped[datetime] = created_at()


class PatientNotificationPreference(Base):
    """Patient-level per-channel opt-in and locale (separate from the per-provider voice-call preferences)."""

    __tablename__ = "patient_notification_preferences"
    __table_args__ = (
        CheckConstraint(f"channel IN {_CHANNELS_SQL}", name="CK_patient_notification_preferences_channel"),
        CheckConstraint("locale IN ('ar','en')", name="CK_patient_notification_preferences_locale"),
        UniqueConstraint("patient_id", "channel", name="UQ_patient_notification_preferences_channel"),
    )

    id: Mapped[UUID] = uuid_pk()
    patient_id: Mapped[UUID] = uuid_fk("patients.id", name="FK_patient_notification_preferences_patient")
    channel: Mapped[str] = mapped_column(String(20))
    opt_in: Mapped[bool] = mapped_column(Boolean, server_default=text("0"), default=False)
    locale: Mapped[str] = mapped_column(String(5), server_default=text("'ar'"), default="ar")
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class NotificationJob(Base):
    __tablename__ = "notification_jobs"
    __table_args__ = (
        CheckConstraint(f"channel IN {_CHANNELS_SQL}", name="CK_notification_jobs_channel"),
        CheckConstraint(
            "status IN ('pending','sending','sent','retry','dead_letter','cancelled')",
            name="CK_notification_jobs_status",
        ),
        CheckConstraint("attempts >= 0 AND attempts <= max_attempts", name="CK_notification_jobs_attempts"),
        CheckConstraint(
            "channel = 'in_app' OR destination_contact_id IS NOT NULL OR channel = 'push'",
            name="CK_notification_jobs_destination",
        ),
        UniqueConstraint("dedupe_key", name="UQ_notification_jobs_dedupe_key"),
        Index("IX_notification_jobs_due", "status", "next_attempt_at"),
        Index("IX_notification_jobs_patient_inbox", "patient_id", "channel", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk()
    event_id: Mapped[UUID] = uuid_fk("outbox_events.id", name="FK_notification_jobs_event")
    patient_id: Mapped[UUID] = uuid_fk("patients.id", name="FK_notification_jobs_patient")
    provider_id: Mapped[UUID] = uuid_fk("providers.id", name="FK_notification_jobs_provider")
    channel: Mapped[str] = mapped_column(String(20))
    template_code: Mapped[str] = mapped_column(String(60))
    locale: Mapped[str] = mapped_column(String(5))
    destination_contact_id: Mapped[UUID | None] = uuid_fk(
        "patient_contacts.id", name="FK_notification_jobs_contact", nullable=True
    )
    # SHA-256 of event | patient | channel | template.
    dedupe_key: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"), default="pending")
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    max_attempts: Mapped[int] = mapped_column(Integer, server_default=text("5"), default=5)
    next_attempt_at: Mapped[datetime] = created_at()
    provider_message_id: Mapped[str | None] = mapped_column(String(120))
    last_error_code: Mapped[str | None] = mapped_column(String(60))
    sent_at: Mapped[datetime | None] = ts()
    read_at: Mapped[datetime | None] = ts()
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()


class NotificationDeliveryLog(Base):
    __tablename__ = "notification_delivery_logs"
    __table_args__ = (
        CheckConstraint(
            "outcome IN ('sent','failed','delivered','undeliverable','dead_letter')",
            name="CK_notification_delivery_logs_outcome",
        ),
        UniqueConstraint("job_id", "attempt_no", "outcome", name="UQ_notification_delivery_logs_attempt"),
    )

    id: Mapped[UUID] = uuid_pk()
    job_id: Mapped[UUID] = uuid_fk("notification_jobs.id", name="FK_notification_delivery_logs_job")
    attempt_no: Mapped[int] = mapped_column(Integer)
    outcome: Mapped[str] = mapped_column(String(20))
    error_code: Mapped[str | None] = mapped_column(String(60))
    provider_message_id: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = created_at()


class WebhookReceipt(Base):
    """Inbound webhook: signature verified, replay-protected by (source, external_event_id)."""

    __tablename__ = "webhook_receipts"
    __table_args__ = (
        CheckConstraint("status IN ('accepted','rejected','processed','failed')", name="CK_webhook_receipts_status"),
        UniqueConstraint("source", "external_event_id", name="UQ_webhook_receipts_external_event"),
    )

    id: Mapped[UUID] = uuid_pk()
    source: Mapped[str] = mapped_column(String(40))
    external_event_id: Mapped[str] = mapped_column(String(120))
    event_type: Mapped[str] = mapped_column(String(60))
    signature_verified: Mapped[bool] = mapped_column(Boolean)
    payload_sha256: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20))
    error_code: Mapped[str | None] = mapped_column(String(60))
    received_at: Mapped[datetime] = created_at()
    processed_at: Mapped[datetime | None] = ts()


class BackgroundJob(Base):
    __tablename__ = "background_jobs"
    __table_args__ = (
        CheckConstraint(
            "state IN ('queued','running','succeeded','failed','dead_letter')", name="CK_background_jobs_state"
        ),
        CheckConstraint("retry_count >= 0", name="CK_background_jobs_retry_count"),
        Index("IX_background_jobs_due", "state", "run_after"),
        Index(
            "UX_background_jobs_dedupe",
            "dedupe_key",
            unique=True,
            mssql_where=text("dedupe_key IS NOT NULL"),
            sqlite_where=text("dedupe_key IS NOT NULL"),
        ),
    )

    id: Mapped[UUID] = uuid_pk()
    job_type: Mapped[str] = mapped_column(String(60))
    state: Mapped[str] = mapped_column(String(20), server_default=text("'queued'"), default="queued")
    retry_count: Mapped[int] = mapped_column(Integer, server_default=text("0"), default=0)
    max_retries: Mapped[int] = mapped_column(Integer, server_default=text("5"), default=5)
    run_after: Mapped[datetime] = created_at()
    dedupe_key: Mapped[str | None] = mapped_column(String(120))
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    payload_json: Mapped[str | None] = mapped_column(UnicodeText)
    locked_by: Mapped[str | None] = mapped_column(String(80))
    started_at: Mapped[datetime | None] = ts()
    finished_at: Mapped[datetime | None] = ts()
    last_error_code: Mapped[str | None] = mapped_column(String(60))
    created_at: Mapped[datetime] = created_at()
    updated_at: Mapped[datetime] = updated_at()
