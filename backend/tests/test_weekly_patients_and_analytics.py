"""Patient directory, identity check, patient-scoped appointment list and
booking-success analytics. Real routers/services over the SQLite copy."""

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi import HTTPException
from sqlalchemy import select

from app.api import dependencies as deps
from app.api.routers import appointments, ops, patient_access, patients
from app.core.patient_identity import PatientIdentityProtector
from app.models import BookingAttempt, Patient, PatientProviderProfile, StaffAuditLog
from app.repositories.patient_repository import PatientRepository
from app.schemas.appointment import AppointmentCreateResponse
from app.services.appointment_service import AppointmentService
from app.services.patient_service import PatientService
from tests.weekly_sqlite import (
    add_provider,
    build_client,
    make_session_factory,
    set_service_env,
    staff_context,
    MCP_TOKEN,
)

PROTECTOR = PatientIdentityProtector(hash_key="h" * 40, encryption_key=Fernet.generate_key().decode())
NID_A, NID_B = "29001011234567", "29501011234568"


def add_real_patient(session, provider, national_id, *, phone, name, name_en=None):
    protected = PROTECTOR.protect(national_id)
    patient = Patient(
        id=uuid4(), phone=phone, preferred_language="ar", is_active=True,
        patient_code=f"2026{uuid4().int % 10**5:05d}", national_id_hash=protected.hash_value,
        national_id_encrypted=protected.encrypted_value, national_id_last4=protected.last4,
        full_name_ar=name, full_name_en=name_en,
    )
    session.add(patient)
    session.flush()
    session.add(
        PatientProviderProfile(
            id=uuid4(), patient_id=patient.id, provider_id=provider.id, preferred_channel="voice",
            consent_status="granted", consent_timestamp=datetime.now(timezone.utc), is_active=True,
        )
    )
    session.commit()
    return patient


@pytest.fixture()
def world(monkeypatch):
    engine, factory = make_session_factory()
    set_service_env(monkeypatch, "clinic-001")
    patient_access._verify_throttle = None  # fresh throttle per test

    with factory() as session:
        clinic = add_provider(session, tenant_key="clinic-001")
        lab = add_provider(session, tenant_key="lab-001", org_type="diagnostic_lab")
        ahmed = add_real_patient(session, clinic, NID_A, phone="01012345678", name="أحمد علي", name_en="Ahmed Ali")
        mona = add_real_patient(session, clinic, NID_B, phone="01123456789", name="منى حسن")
        lab_only = add_real_patient(session, lab, "30001011234569", phone="01234567890", name="مريض المعمل")
        clinic_ns = SimpleNamespace(id=clinic.id, tenant_key="clinic-001", timezone="Africa/Cairo")
        lab_ns = SimpleNamespace(id=lab.id, tenant_key="lab-001", timezone="Africa/Cairo")

    routers = (patient_access.directory_router, patient_access.identity_router, ops.router, patients.router)
    client = build_client(factory, routers, provider=clinic_ns, staff=staff_context(clinic_ns))
    client.app.dependency_overrides[deps.get_patient_service] = lambda: PatientService(
        repository=PatientRepository(factory()), identity_protector=PROTECTOR
    )
    return SimpleNamespace(
        factory=factory, client=client, clinic=clinic_ns, lab=lab_ns, ahmed=ahmed, mona=mona, lab_only=lab_only,
        routers=routers,
    )


# --------------------------------------------------------------- GET /patients


def test_directory_lists_only_this_providers_patients(world):
    # WP-0 §2 / NC-3 (owner decision 2026-11-13): no listing without a search term.
    assert world.client.get("/api/v1/patients").status_code == 422
    assert world.client.get("/api/v1/patients", params={"q": "  "}).status_code == 422

    response = world.client.get("/api/v1/patients", params={"q": "مريض"})
    assert response.status_code == 200
    assert response.json() == []  # the lab's patient is not visible to the clinic
    response = world.client.get("/api/v1/patients", params={"q": "Ali"})
    assert {p["display_name"] for p in response.json()} == {"أحمد علي"}
    assert all(p["masked_national_id"] and "national_id" not in p for p in response.json())


def test_directory_search_by_name_phone_and_code(world):
    by_name = world.client.get("/api/v1/patients", params={"q": "Ahmed"}).json()
    by_phone = world.client.get("/api/v1/patients", params={"q": "01123456789"}).json()
    by_code = world.client.get("/api/v1/patients", params={"q": world.mona.patient_code}).json()

    assert [p["display_name"] for p in by_name] == ["أحمد علي"]
    assert [p["display_name"] for p in by_phone] == ["منى حسن"]
    assert [p["patient_id"] for p in by_code] == [str(world.mona.id)]


def test_directory_phone_matches_exactly_never_by_substring(world):
    # WP-0 §2 / NC-4: a partial phone number finds nobody.
    assert world.client.get("/api/v1/patients", params={"q": "0112345"}).json() == []
    assert world.client.get("/api/v1/patients", params={"q": "23456789"}).json() == []
    # Arabic-Indic digits are normalized before the exact comparison.
    arabic = "٠١١٢٣٤٥٦٧٨٩"
    assert [p["display_name"] for p in world.client.get("/api/v1/patients", params={"q": arabic}).json()] == ["منى حسن"]


def test_directory_wildcards_are_literal(world):
    assert world.client.get("/api/v1/patients", params={"q": "%%"}).json() == []
    assert world.client.get("/api/v1/patients", params={"q": "__"}).json() == []


def test_directory_pagination_and_validation(world):
    page = world.client.get("/api/v1/patients", params={"q": "ي", "limit": 1, "offset": 1})
    assert page.status_code == 422  # a one-character term is below the minimum length
    page = world.client.get("/api/v1/patients", params={"q": "Al", "limit": 1, "offset": 0}).json()
    assert len(page) == 1
    for params in ({"limit": 0}, {"limit": 101}, {"offset": -1}, {"q": "a"}):
        assert world.client.get("/api/v1/patients", params=params).status_code == 422


@pytest.mark.parametrize("role", ["doctor", "lab_staff"])
def test_directory_is_closed_to_clinical_roles(world, role):
    client = build_client(world.factory, world.routers, provider=world.clinic, staff=staff_context(world.clinic, role))

    assert client.get("/api/v1/patients").status_code == 403


def test_directory_without_a_token_is_401(world):
    client = build_client(world.factory, world.routers, provider=world.clinic, staff=None)

    assert client.get("/api/v1/patients").status_code == 401


def test_directory_read_is_audited(world):
    world.client.get("/api/v1/patients", params={"q": "Ahmed"})

    with world.factory() as session:
        assert session.scalars(select(StaffAuditLog).where(StaffAuditLog.action == "patient.list")).one()


# --------------------------------------------------- POST /patient-identity/verify


SERVICE_HEADERS = {"X-MedMind-Service-Token": MCP_TOKEN}


def verify(world, national_id=NID_A, phone="01012345678", headers=None):
    return world.client.post(
        "/api/v1/patient-identity/verify", json={"national_id": national_id, "phone": phone},
        headers=SERVICE_HEADERS if headers is None else headers,
    )


def test_matching_national_id_and_phone_is_verified(world):
    response = verify(world)

    assert response.status_code == 200
    assert response.json() == {"verified": True, "patient_id": str(world.ahmed.id)}


def test_phone_format_differences_do_not_matter(world):
    assert verify(world, phone="+20 101 234 5678").json()["verified"] is True


@pytest.mark.parametrize("national_id,phone", [
    (NID_A, "01099999999"),  # right id, wrong phone
    (NID_B, "01012345678"),  # someone else's phone
    ("29901011234560", "01012345678"),  # unknown id
    (NID_A, "not-a-phone"),
])
def test_any_mismatch_is_verified_false_without_a_patient_id(world, national_id, phone):
    response = verify(world, national_id, phone)

    assert response.status_code == 200
    assert response.json() == {"verified": False, "patient_id": None}


def test_a_patient_of_another_provider_is_not_verified_here(world):
    assert verify(world, "30001011234569", "01234567890").json()["verified"] is False


def test_repeated_wrong_guesses_are_throttled_per_patient(world):
    for _ in range(5):
        assert verify(world, phone="01000000000").json()["verified"] is False

    blocked = verify(world, phone="01012345678")  # even the right phone is refused while throttled

    assert blocked.status_code == 429
    assert blocked.json()["detail"]["code"] == "IDENTITY_VERIFY_THROTTLED"
    assert int(blocked.headers["Retry-After"]) >= 1
    # Another patient is unaffected.
    assert verify(world, NID_B, "01123456789").json()["verified"] is True


def test_success_clears_the_failure_count(world):
    for _ in range(4):
        verify(world, phone="01000000000")
    assert verify(world).json()["verified"] is True
    for _ in range(4):
        assert verify(world, phone="01000000000").status_code == 200


def test_verify_checks_the_caller_before_anything_else(world):
    assert verify(world, headers={}).status_code == 401  # no token, by default
    assert verify(world, headers={"X-MedMind-Service-Token": "x" * 40}).status_code == 401
    refused = verify(world, headers={"X-MedMind-Service-Token": "v" * 40})
    assert refused.status_code == 401  # unknown token

    from tests.weekly_sqlite import GATEWAY_TOKEN

    # A gateway token is valid elsewhere but not on this booking-service route.
    assert verify(world, headers={"X-MedMind-Service-Token": GATEWAY_TOKEN}).status_code == 403
    assert verify(world, headers={"X-MedMind-Service-Token": MCP_TOKEN}).status_code == 200


def test_invalid_verify_payload_is_422(world):
    assert world.client.post("/api/v1/patient-identity/verify", json={"national_id": "123", "phone": "01012345678"}, headers=SERVICE_HEADERS).status_code == 422
    assert world.client.post("/api/v1/patient-identity/verify", json={"national_id": NID_A}, headers=SERVICE_HEADERS).status_code == 422


def test_post_patients_is_the_same_route_as_resolve():
    paths = {(m, r.path) for r in patients.router.routes for m in r.methods}
    assert ("POST", "/patients") in paths and ("POST", "/patients/resolve") in paths
    handlers = {r.path: r.endpoint for r in patients.router.routes if "POST" in r.methods}
    assert handlers["/patients"] is handlers["/patients/resolve"]


# ------------------------------------------------- booking attempts and analytics


def _service_with_session(session):
    service = AppointmentService.__new__(AppointmentService)
    service.repository = SimpleNamespace(session=session)
    return service


def test_record_booking_attempt_stores_a_phi_free_row(world):
    with world.factory() as session:
        _service_with_session(session).record_booking_attempt(
            provider_id=world.clinic.id, channel="voice", outcome="failed", error_code="SLOT_NOT_AVAILABLE"
        )
        row = session.scalars(select(BookingAttempt)).one()

    assert (row.provider_id, row.channel, row.outcome, row.error_code) == (
        world.clinic.id, "voice", "failed", "SLOT_NOT_AVAILABLE",
    )
    assert {c.name for c in BookingAttempt.__table__.columns} == {
        "id", "provider_id", "channel", "outcome", "error_code", "appointment_id", "created_at",
    }


def test_a_failure_to_record_never_breaks_the_caller():
    class Broken:
        rolled_back = False

        def add(self, row):
            raise RuntimeError("database is down")

        def commit(self):
            pass

        def rollback(self):
            Broken.rolled_back = True

    _service_with_session(Broken()).record_booking_attempt(provider_id=uuid4(), channel="web", outcome="success")

    assert Broken.rolled_back


def _booking_response():
    return AppointmentCreateResponse(
        appointment_reference="APT-1", patient_code="202600001", patient_name="x",
        branch_medical_record_number="MAN-1", scheduled_date=date(2026, 11, 2),
        start_time="09:00:00", end_time="09:30:00", channel="voice", status="confirmed", reschedule_count=0,
    )


def _booking_client(world, outcome):
    class Service(AppointmentService):
        def __init__(self, session):
            self.repository = SimpleNamespace(session=session)

        def create_confirmed_booking(self, **kwargs):
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

    client = build_client(world.factory, (appointments.router,), provider=world.clinic, staff=staff_context(world.clinic))
    client.app.dependency_overrides[deps.get_appointment_service] = lambda: Service(world.factory())
    client.headers.update(SERVICE_HEADERS)
    return client


BOOKING_BODY = {
    "national_id": NID_A, "slot_id": str(uuid4()), "service_id": str(uuid4()), "channel": "voice",
    "created_by_type": "ai_agent",
}


def test_create_appointment_counts_successes_and_failures(world):
    ok = _booking_client(world, _booking_response())
    ok.post("/api/v1/appointments", json=BOOKING_BODY)
    ok.post("/api/v1/appointments", json=BOOKING_BODY)

    conflict = _booking_client(world, HTTPException(409, detail={"code": "SLOT_NOT_AVAILABLE", "message": "taken"}))
    failed = conflict.post("/api/v1/appointments", json=BOOKING_BODY)

    crash = _booking_client(world, RuntimeError("boom"))
    with pytest.raises(RuntimeError):
        crash.post("/api/v1/appointments", json=BOOKING_BODY)

    assert failed.status_code == 409 and failed.json()["detail"]["code"] == "SLOT_NOT_AVAILABLE"
    with world.factory() as session:
        rows = session.scalars(select(BookingAttempt).order_by(BookingAttempt.created_at)).all()
    assert sorted((r.outcome, r.error_code) for r in rows) == [
        ("failed", "INTERNAL_ERROR"), ("failed", "SLOT_NOT_AVAILABLE"), ("success", None), ("success", None),
    ]
    assert {r.provider_id for r in rows} == {world.clinic.id} and {r.channel for r in rows} == {"voice"}


def seed_attempts(world, provider, rows, days_ago=0):
    created = datetime.now(timezone.utc) - timedelta(days=days_ago)
    with world.factory() as session:
        for channel, outcome, code in rows:
            session.add(BookingAttempt(id=uuid4(), provider_id=provider.id, channel=channel, outcome=outcome,
                                       error_code=code, created_at=created))
        session.commit()


def window(days_back=1, days_forward=1):
    today = datetime.now(timezone.utc).date()
    return {"date_from": str(today - timedelta(days=days_back)), "date_to": str(today + timedelta(days=days_forward))}


def test_booking_success_rate_by_channel_and_top_errors(world):
    seed_attempts(world, world.clinic, [
        ("voice", "success", None), ("voice", "success", None), ("voice", "failed", "SLOT_NOT_AVAILABLE"),
        ("web", "success", None), ("web", "failed", "SLOT_NOT_AVAILABLE"), ("web", "failed", "PATIENT_NOT_FOUND"),
    ])
    seed_attempts(world, world.lab, [("voice", "failed", "OTHER_TENANT")] * 7)  # must not leak in

    response = world.client.get("/api/v1/analytics/booking-success", params=window())

    assert response.status_code == 200
    body = response.json()
    assert (body["attempts"], body["successes"], body["failures"], body["success_rate"]) == (6, 3, 3, 0.5)
    assert body["by_channel"] == [
        {"channel": "voice", "attempts": 3, "successes": 2},
        {"channel": "web", "attempts": 3, "successes": 1},
    ]
    assert body["top_errors"][0] == {"error_code": "SLOT_NOT_AVAILABLE", "count": 2}
    assert "OTHER_TENANT" not in response.text


def test_booking_success_respects_the_date_range(world):
    seed_attempts(world, world.clinic, [("voice", "success", None)], days_ago=10)

    recent = world.client.get("/api/v1/analytics/booking-success", params=window()).json()
    old = world.client.get("/api/v1/analytics/booking-success", params=window(days_back=12, days_forward=-8)).json()

    assert recent["attempts"] == 0 and recent["success_rate"] is None
    assert old["attempts"] == 1 and old["success_rate"] == 1.0


@pytest.mark.parametrize("params", [
    {"date_from": "2026-10-30", "date_to": "2026-10-01"},
    {"date_from": "2020-01-01", "date_to": "2026-10-30"},
    {"date_from": "2026-10-01"},
])
def test_booking_success_rejects_bad_ranges(world, params):
    assert world.client.get("/api/v1/analytics/booking-success", params=params).status_code == 422


@pytest.mark.parametrize("role", ["receptionist", "doctor", "lab_staff"])
def test_booking_success_is_admin_only(world, role):
    client = build_client(world.factory, world.routers, provider=world.clinic, staff=staff_context(world.clinic, role))

    assert client.get("/api/v1/analytics/booking-success", params=window()).status_code == 403
    assert build_client(world.factory, world.routers, provider=world.clinic, staff=None).get(
        "/api/v1/analytics/booking-success", params=window()
    ).status_code == 401


# ----------------------------------------------------- GET /appointments?patient_id


def test_list_appointments_by_patient_id_is_the_staff_read(world):
    class Service(AppointmentService):
        def __init__(self):
            self.calls = []

        def list_patient_bookings_for_staff(self, *, staff, patient_id, include_cancelled, limit):
            self.calls.append((staff.provider_id, staff.role, patient_id, include_cancelled, limit))
            return {"patient_id": patient_id, "count": 0, "appointments": []}

    service = Service()
    client = build_client(world.factory, (appointments.router,), provider=world.clinic, staff=staff_context(world.clinic, "receptionist"))
    client.app.dependency_overrides[deps.get_appointment_service] = lambda: service

    response = client.get("/api/v1/appointments", params={"patient_id": str(world.ahmed.id), "limit": 5})

    assert response.status_code == 200 and response.json()["count"] == 0
    assert service.calls == [(world.clinic.id, "receptionist", world.ahmed.id, False, 5)]
    assert client.get("/api/v1/appointments").status_code == 422  # patient_id is required
    assert client.get("/api/v1/appointments", params={"patient_id": "nope"}).status_code == 422


def test_list_appointments_by_patient_id_needs_a_staff_token(world):
    client = build_client(world.factory, (appointments.router,), provider=world.clinic, staff=None)

    assert client.get("/api/v1/appointments", params={"patient_id": str(world.ahmed.id)}).status_code == 401
