from datetime import date, datetime
from typing import Any
from uuid import UUID

from datetime import time, timedelta, timezone

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import Appointment, BookingAttempt, StaffAuditLog


class OpsRepository:
    """Provider-scoped analytics and audit reads (aggregates and IDs only, no PHI)."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def appointment_counts(
        self,
        *,
        provider_id: UUID,
        date_from: date,
        date_to: date,
    ) -> list[dict[str, Any]]:
        statement = (
            select(
                Appointment.status,
                Appointment.channel,
                func.count().label("count"),
            )
            .where(
                Appointment.provider_id == provider_id,
                Appointment.scheduled_date >= date_from,
                Appointment.scheduled_date <= date_to,
            )
            .group_by(
                Appointment.status,
                Appointment.channel,
            )
            .order_by(
                Appointment.status,
                Appointment.channel,
            )
        )

        return [
            dict(row)
            for row in self.session.execute(statement).mappings().all()
        ]

    def list_audit_events(
        self,
        *,
        provider_id: UUID,
        created_from: datetime | None,
        created_to: datetime | None,
        action: str | None,
        user_id: UUID | None,
        limit: int,
    ) -> list[StaffAuditLog]:
        statement = select(StaffAuditLog).where(
            StaffAuditLog.provider_id == provider_id,
        )

        if created_from:
            statement = statement.where(
                StaffAuditLog.created_at >= created_from,
            )

        if created_to:
            statement = statement.where(
                StaffAuditLog.created_at < created_to,
            )

        if action:
            statement = statement.where(
                StaffAuditLog.action == action,
            )

        if user_id:
            statement = statement.where(
                StaffAuditLog.user_id == user_id,
            )

        statement = statement.order_by(
            StaffAuditLog.created_at.desc(),
        ).limit(limit)

        return list(self.session.scalars(statement).all())

    def booking_attempt_stats(
        self,
        *,
        provider_id: UUID,
        date_from: date,
        date_to: date,
    ) -> dict[str, Any]:
        """Booking attempts per channel and the most common failure codes.

        The range is whole UTC days: date_from 00:00 up to the end of date_to.
        """
        start = datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        end = datetime.combine(date_to + timedelta(days=1), time.min, tzinfo=timezone.utc)

        in_range = (
            BookingAttempt.provider_id == provider_id,
            BookingAttempt.created_at >= start,
            BookingAttempt.created_at < end,
        )

        channel_rows = self.session.execute(
            select(
                func.coalesce(BookingAttempt.channel, "unknown").label("channel"),
                func.count().label("attempts"),
                func.sum(case((BookingAttempt.outcome == "success", 1), else_=0)).label("successes"),
            )
            .where(*in_range)
            .group_by(func.coalesce(BookingAttempt.channel, "unknown"))
            .order_by(func.coalesce(BookingAttempt.channel, "unknown"))
        ).mappings().all()

        error_rows = self.session.execute(
            select(
                BookingAttempt.error_code.label("error_code"),
                func.count().label("count"),
            )
            .where(*in_range, BookingAttempt.outcome == "failed", BookingAttempt.error_code.is_not(None))
            .group_by(BookingAttempt.error_code)
            .order_by(func.count().desc(), BookingAttempt.error_code)
            .limit(5)
        ).mappings().all()

        return {
            "channels": [
                {
                    "channel": row["channel"],
                    "attempts": int(row["attempts"]),
                    "successes": int(row["successes"] or 0),
                }
                for row in channel_rows
            ],
            "errors": [
                {"error_code": row["error_code"], "count": int(row["count"])}
                for row in error_rows
            ],
        }
