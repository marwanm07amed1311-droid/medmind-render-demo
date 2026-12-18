"""Doctor time off and one-off custom hours (blueprint: doctor_time_off, POST /time-off).

Backed by the existing ``doctor_schedule_exceptions`` table. Slot generation honours these rows
(see ``WorkingHoursService.generate_slots``): an ``unavailable`` date produces no slots and any
still-free slot on that date is blocked; a ``custom_hours`` date replaces the weekly hours.
Booked or held slots are never touched, so an existing appointment is not silently cancelled.
"""

from __future__ import annotations

from datetime import date, time
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.scheduling import DoctorAvailabilitySlot, DoctorScheduleException
from app.repositories.working_hours_repository import WorkingHoursRepository
from app.security.staff_context import StaffContext
from app.services.audit_writer import write_audit


def _error(http: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=http, detail={"code": code, "message": message})


class TimeOffService:
    def __init__(self, session: Session) -> None:
        self.db = session
        self.repo = WorkingHoursRepository(session)

    def create(
        self, *, staff: StaffContext, doctor_id: UUID, branch_id: UUID, exception_date: date,
        exception_type: str, start_time: time | None, end_time: time | None, reason: str | None,
    ) -> DoctorScheduleException:
        # The provider comes from the token, never from client input.
        if not self.repo.doctor_exists(staff.provider_id, doctor_id):
            raise _error(status.HTTP_404_NOT_FOUND, "DOCTOR_NOT_FOUND", "No active doctor with this id at this provider.")
        if not self.repo.branch_exists(staff.provider_id, branch_id):
            raise _error(status.HTTP_404_NOT_FOUND, "BRANCH_NOT_FOUND", "No active branch with this id at this provider.")
        if not self.repo.doctor_works_at_branch(staff.provider_id, doctor_id, branch_id):
            raise _error(status.HTTP_422_UNPROCESSABLE_ENTITY, "DOCTOR_NOT_AT_BRANCH", "The doctor is not assigned to this branch.")
        row = DoctorScheduleException(
            id=uuid4(), provider_id=staff.provider_id, doctor_id=doctor_id, branch_id=branch_id, exception_date=exception_date,
            exception_type=exception_type, start_time=start_time, end_time=end_time, reason=reason, is_active=True,
        )
        self.db.add(row)
        try:
            self.db.flush()
        except IntegrityError as exc:
            self.db.rollback()
            raise _error(status.HTTP_409_CONFLICT, "TIME_OFF_EXISTS", "An exception already exists for this doctor, branch and date.") from exc
        blocked = 0
        if exception_type == "unavailable":
            result = self.db.execute(
                update(DoctorAvailabilitySlot)
                .where(
                    DoctorAvailabilitySlot.provider_id == staff.provider_id,
                    DoctorAvailabilitySlot.doctor_id == doctor_id,
                    DoctorAvailabilitySlot.branch_id == branch_id,
                    DoctorAvailabilitySlot.slot_date == exception_date,
                    DoctorAvailabilitySlot.status == "available",
                )
                .values(status="blocked")
            )
            blocked = int(result.rowcount or 0)
        write_audit(
            self.db, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id,
            action="time_off.create", resource_type="doctor_schedule_exception", resource_id=row.id, outcome="success",
            reason_code=exception_type,
        )
        self.db.commit()
        row.blocked_slots = blocked  # response convenience only; not persisted
        return row

    def list(self, *, provider_id: UUID, doctor_id: UUID | None, date_from: date | None, date_to: date | None) -> list[DoctorScheduleException]:
        query = select(DoctorScheduleException).where(
            DoctorScheduleException.provider_id == provider_id, DoctorScheduleException.is_active == True  # noqa: E712
        )
        if doctor_id:
            query = query.where(DoctorScheduleException.doctor_id == doctor_id)
        if date_from:
            query = query.where(DoctorScheduleException.exception_date >= date_from)
        if date_to:
            query = query.where(DoctorScheduleException.exception_date <= date_to)
        return list(self.db.scalars(query.order_by(DoctorScheduleException.exception_date)).all())

    def cancel(self, *, staff: StaffContext, exception_id: UUID) -> None:
        row = self.db.get(DoctorScheduleException, exception_id)
        if row is None or row.provider_id != staff.provider_id or not row.is_active:
            raise _error(status.HTTP_404_NOT_FOUND, "TIME_OFF_NOT_FOUND", "No such time-off entry.")
        row.is_active = False
        # Slots blocked by this entry are NOT reopened automatically: regenerate slots to recreate them.
        write_audit(
            self.db, provider_id=staff.provider_id, user_id=staff.user_id, membership_id=staff.membership_id,
            action="time_off.cancel", resource_type="doctor_schedule_exception", resource_id=row.id, outcome="success",
        )
        self.db.commit()

    def active_map(self, *, provider_id: UUID, date_from: date, date_to: date) -> dict[tuple, DoctorScheduleException]:
        rows = self.db.scalars(
            select(DoctorScheduleException).where(
                DoctorScheduleException.provider_id == provider_id, DoctorScheduleException.is_active == True,  # noqa: E712
                DoctorScheduleException.exception_date >= date_from, DoctorScheduleException.exception_date <= date_to,
            )
        )
        return {(r.doctor_id, r.branch_id, r.exception_date): r for r in rows}
