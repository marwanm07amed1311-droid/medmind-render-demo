"""In-memory stand-ins for the booking repositories, so the REAL AppointmentService code can run.

SIMULATED. Nothing here connects to anything. These fakes prove what the service's own logic does.
They prove nothing about SQL, locks, constraints or transactions. FakeSession counts commits and
rollbacks and doesn't perform them, so a fake row written before a rollback stays. The IntegrityError
raised for a duplicate profile imitates a constraint that the model declares. It isn't that constraint.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4, uuid5

from sqlalchemy.exc import IntegrityError

from app.security.login_throttle import LoginThrottle
from app.services.appointment_service import AppointmentService
from app.services.idempotency_service import IdempotencyResult
from app.services.patient_branch_profile_service import PatientBranchProfileService
from app.services.staff_audit_service import StaffAuditService

from .data_factory import NAMESPACE

# Test-only values, in the formats the code checks. Not a person's details.
NATIONAL_ID = "29001011234567"
PHONE = "01000000000"


def national_id_hash(national_id: str) -> str:
    return hashlib.sha256(f"mock:{national_id}".encode()).hexdigest()


def consent_block(*, national_id: str = NATIONAL_ID, phone: str = PHONE, source: str = "staff") -> dict:
    return {
        "national_id": national_id,
        "phone": phone,
        "consent_granted": True,
        "consent_source": source,
        "consent_obtained_at": (datetime.now(timezone.utc) - timedelta(minutes=5)).isoformat(),
    }


class FakeProtector:
    @staticmethod
    def hash_national_id(national_id: str) -> str:
        if not (len(national_id) == 14 and national_id.isdigit()):
            raise ValueError("National ID must contain exactly 14 digits.")
        return national_id_hash(national_id)


class FakeSession:
    def __init__(self) -> None:
        self.commits = 0
        self.rollbacks = 0

    def commit(self) -> None:
        self.commits += 1

    def rollback(self) -> None:
        self.rollbacks += 1


class FakeBookingWorld:
    """Rows for one test. Slots are 'available' unless listed in `booked`."""

    def __init__(self, provider, doctor, service) -> None:
        self.provider, self.doctor, self.service = provider, doctor, service
        self.patients: dict[UUID, object] = {}
        self.provider_profiles: dict[tuple[UUID, UUID], SimpleNamespace] = {}
        self.branch_profiles: dict[tuple[UUID, UUID, UUID], dict] = {}
        self.slots: dict[UUID, object] = {}
        self.booked: set[UUID] = set()
        self.appointments: dict[str, dict] = {}
        self.inactive_branches: set[UUID] = set()
        self.writes: list[str] = []
        self.audit_rows: list = []
        self.sequences: dict[UUID, int] = {}
        self.session = FakeSession()
        # Deterministic interleaving: each runs once, just before the named step.
        self.before_provider_profile_read: list = []
        self.before_create_provider_profile: list = []
        self.before_mark_slot_booked: list = []
        self.throttle = LoginThrottle(max_failures=3, window_seconds=600)

    def add_patient(self, patient) -> None:
        self.patients[patient.id] = patient

    def add_provider_profile(self, patient, provider, *, active=True) -> None:
        self.provider_profiles[(patient.id, provider.id)] = SimpleNamespace(is_active=active, medical_record_number=None, consent_status="pending", consent_timestamp=None)

    def add_branch_profile(self, patient, provider, branch, *, mrn="MOK-2099-900", active=True) -> None:
        self.branch_profiles[(provider.id, branch.id, patient.id)] = {"id": uuid5(NAMESPACE, f"bp:{patient.id}:{branch.id}"), "medical_record_number": mrn, "is_active": active}

    def add_slot(self, slot, *, booked=False) -> None:
        self.slots[slot.id] = slot
        if booked:
            self.booked.add(slot.id)

    def add_appointment(self, appointment) -> None:
        slot = self.slots[appointment.slot_id]
        self.appointments[appointment.reference] = {
            "id": appointment.id, "appointment_reference": appointment.reference, "provider_id": appointment.provider_id,
            "patient_id": appointment.patient_id, "slot_id": appointment.slot_id, "doctor_id": appointment.doctor_id,
            "branch_id": appointment.branch_id, "service_id": appointment.service_id, "status": "confirmed",
            "scheduled_date": slot.slot_date, "start_time": slot.start_time, "end_time": slot.end_time, "reschedule_count": 0,
        }
        self.booked.add(appointment.slot_id)


def _run_hook(hooks: list) -> None:
    if hooks:
        hooks.pop(0)()


class FakeAppointmentRepository:
    def __init__(self, world: FakeBookingWorld) -> None:
        self.world = world
        self.session = world.session
        self._new: dict[UUID, dict] = {}

    def lock_slot(self, *, provider_id, slot_id):
        slot = self.world.slots.get(slot_id)
        if slot is None or slot.provider_id != provider_id:
            return None
        return {
            "id": slot.id, "provider_id": slot.provider_id, "doctor_id": slot.doctor_id, "branch_id": slot.branch_id,
            "slot_date": slot.slot_date, "start_time": slot.start_time, "end_time": slot.end_time,
            "status": "booked" if slot.id in self.world.booked else "available",
        }

    def doctor_branch_is_valid(self, *, provider_id, doctor_id, branch_id):
        return branch_id not in self.world.inactive_branches

    def doctor_service_is_valid(self, **_):
        return True

    def insert_appointment(self, **values):
        self.world.writes.append("insert_appointment")
        self._new[values["appointment_id"]] = values

    def mark_slot_booked(self, *, provider_id, slot_id):
        _run_hook(self.world.before_mark_slot_booked)
        if slot_id in self.world.booked:
            return False
        self.world.writes.append("mark_slot_booked")
        self.world.booked.add(slot_id)
        return True

    def release_slot(self, *, provider_id, slot_id):
        self.world.writes.append("release_slot")
        self.world.booked.discard(slot_id)
        return True

    def insert_status_history(self, **_):
        self.world.writes.append("insert_status_history")

    def get_appointment_by_id(self, appointment_id):
        values = self._new[appointment_id]
        return {
            "appointment_reference": values["appointment_reference"], "scheduled_date": values["scheduled_date"],
            "start_time": values["start_time"], "end_time": values["end_time"], "channel": values["channel"],
            "status": "confirmed", "notes": values["notes"], "confirmed_at": datetime(2099, 1, 1, tzinfo=timezone.utc), "reschedule_count": 0,
        }

    def lock_appointment_by_reference(self, *, provider_id, appointment_reference):
        row = self.world.appointments.get(appointment_reference)
        return row if row is not None and row["provider_id"] == provider_id else None

    def update_appointment_for_reschedule(self, **values):
        self.world.writes.append("update_appointment_for_reschedule")
        row = next(item for item in self.world.appointments.values() if item["id"] == values["appointment_id"])
        row.update(slot_id=values["new_slot_id"], branch_id=values["branch_id"], doctor_id=values["doctor_id"], reschedule_count=row["reschedule_count"] + 1)
        return True

    def insert_reschedule_history(self, **_):
        self.world.writes.append("insert_reschedule_history")

    def get_reschedule_result(self, *, provider_id, appointment_id, old_slot_id):
        row = next(item for item in self.world.appointments.values() if item["id"] == appointment_id)
        slot = self.world.slots[row["slot_id"]]
        return {
            "appointment_reference": row["appointment_reference"], "status": row["status"], "new_slot_id": row["slot_id"],
            "doctor_id": row["doctor_id"], "branch_id": row["branch_id"], "service_id": row["service_id"],
            "scheduled_date": slot.slot_date, "start_time": slot.start_time, "end_time": slot.end_time,
            "old_slot_status": "available", "new_slot_status": "booked", "reschedule_count": row["reschedule_count"],
            "updated_at": datetime(2099, 1, 1, tzinfo=timezone.utc),
        }


class FakePatientRepository:
    def __init__(self, world: FakeBookingWorld) -> None:
        self.world = world

    def get_active_by_id(self, patient_id):
        patient = self.world.patients.get(patient_id)
        return patient if patient is not None and patient.is_active else None

    def get_active_by_national_id_hash(self, value):
        return next((p for p in self.world.patients.values() if p.national_id_hash == value and p.is_active), None)

    def get_provider_profile(self, *, patient_id, provider_id):
        _run_hook(self.world.before_provider_profile_read)
        return self.world.provider_profiles.get((patient_id, provider_id))

    def create_provider_profile(self, *, patient_id, provider_id, preferred_channel, consent_status="pending", consent_timestamp=None):
        _run_hook(self.world.before_create_provider_profile)
        if (patient_id, provider_id) in self.world.provider_profiles:
            # Imitates UQ_patient_provider_profiles_patient_provider. Not that constraint.
            raise IntegrityError("simulated duplicate", {}, Exception("simulated"))
        self.world.writes.append("create_provider_profile")
        profile = SimpleNamespace(is_active=True, medical_record_number=None, preferred_channel=preferred_channel, consent_status=consent_status, consent_timestamp=consent_timestamp)
        self.world.provider_profiles[(patient_id, provider_id)] = profile
        return profile


class FakeBranchProfileRepository:
    def __init__(self, world: FakeBookingWorld) -> None:
        self.world = world

    def get_existing_profile(self, *, provider_id, branch_id, patient_id):
        return self.world.branch_profiles.get((provider_id, branch_id, patient_id))

    def get_branch_code(self, **_):
        return "MOK"

    def next_number(self, *, provider_id, branch_id, year):
        self.world.sequences[branch_id] = self.world.sequences.get(branch_id, 0) + 1
        return self.world.sequences[branch_id]

    def create_profile(self, *, provider_id, branch_id, patient_id, medical_record_number):
        self.world.writes.append("create_branch_profile")
        identifier = uuid5(NAMESPACE, f"bp:{patient_id}:{branch_id}")
        self.world.branch_profiles[(provider_id, branch_id, patient_id)] = {"id": identifier, "medical_record_number": medical_record_number, "is_active": True}
        return identifier


class FakeAuditRepository:
    def __init__(self, world: FakeBookingWorld) -> None:
        self.world = world
        self.session = world.session

    def add(self, row):
        self.world.writes.append("audit")
        self.world.audit_rows.append(row)
        return row


class RecordingIdempotency:
    """Records what would be hashed. Doesn't exercise IdempotencyService or sp_getapplock."""

    def __init__(self) -> None:
        self.payloads: list[dict] = []

    def begin(self, session, *, tenant_id, operation, idempotency_key, payload):
        self.payloads.append(payload)
        return IdempotencyResult(record=None, cached_response=None, is_replay=False)


def service_for(world: FakeBookingWorld, *, idempotency=None) -> AppointmentService:
    return AppointmentService(
        repository=FakeAppointmentRepository(world),
        patient_repository=FakePatientRepository(world),
        identity_protector=FakeProtector(),
        branch_profile_service=PatientBranchProfileService(FakeBranchProfileRepository(world)),
        idempotency_service=idempotency,  # with no key sent, the service never calls it
    )


def audit_service_for(world: FakeBookingWorld) -> StaffAuditService:
    return StaffAuditService(FakeAuditRepository(world))


def staff_context_for(provider, *, role="receptionist"):
    from app.security.staff_context import StaffContext

    return StaffContext(user_id=uuid4(), membership_id=uuid4(), provider_id=provider.id, role=role, doctor_id=None)
