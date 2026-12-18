"""POST /staff/appointments, and its cancel and reschedule routes.

The real routers, services and repositories run over a private in-memory SQLite
database, so constraints, rollbacks and the idempotency table are real. The
repositories are written in T-SQL, so only its syntax is translated at the cursor:
`dbo.`, lock hints and TOP. sp_getapplock has no equivalent and always succeeds here.

Row locking and concurrency are therefore NOT tested here. They need SQL Server.

Two kinds of test run here. Most use `build_client`, a bare FastAPI app with the tenant
and staff dependencies replaced. The `real` fixture instead uses the production
application object, with only the database session replaced: its handlers, middleware,
tenant lookup, token check and membership check are the real ones.
"""

import hashlib
import logging
import re
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, inspect, select, text
from sqlalchemy.exc import OperationalError

from app.api import dependencies as deps
from app.api.routers import appointments, staff_appointments
from app.core.api_baseline import REQUEST_ID_HEADER
from app.core.config import Settings, get_settings
from app.db.session import get_db_session
from app.models import IdempotencyRequest, PatientProviderProfile, StaffAuditLog
from app.models.appointment import Appointment, AppointmentStatusHistory
from app.models.auth import ProviderMembership, UserAccount
from app.models.branch import Branch
from app.models.doctor import Doctor, DoctorBranch, DoctorService
from app.models.patient_branch_profile import PatientBranchProfile
from app.models.scheduling import DoctorAvailabilitySlot
from app.models.service import Service
from app.models.specialty import Specialty
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.catalog_repository import CatalogRepository
from app.security import security_events
from app.security.security_events import (
    CREDENTIALS_INVALID,
    CREDENTIALS_MISSING,
    CROSS_TENANT_ACCESS_ATTEMPT,
    ROLE_NOT_PERMITTED,
    SECURITY_LOGGER_NAME,
    STAFF_ACCOUNT_UNAVAILABLE,
    STAFF_MEMBERSHIP_INACTIVE,
    STAFF_MEMBERSHIP_NOT_MATCHED,
    TENANT_MEMBERSHIP_MISMATCH,
)
from app.security.staff_route_auth import get_authorized_provider, get_authorized_staff
from app.security.tokens import create_access_token
from app.services.appointment_service import AppointmentService
from app.services.catalog_service import CatalogService
from app.services.idempotency_service import IdempotencyService
from app.services.staff_audit_service import StaffAuditService
from tests.weekly_sqlite import (
    MCP_TOKEN,
    add_patient,
    add_provider,
    build_client,
    make_engine,
    make_session_factory,
    set_service_env,
    staff_context,
)

ROOT = "/api/v1/staff/appointments"
KEY = "staff-key-0001"
NATIONAL_ID = "29001011234567"
DENIED_ROLES = ["doctor", "lab_staff"]
WRITERS = ["receptionist", "provider_admin"]
UUID_TEXT = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
ROUTE_NAMES = ["create", "cancel", "reschedule"]
ROUTE_SUCCESS = {"create": 201, "cancel": 200, "reschedule": 200}
ROUTE_METHODS = {"create": "create_confirmed_booking", "cancel": "cancel_booking", "reschedule": "reschedule_booking"}
ROUTE_HISTORY = {
    "create": "insert_status_history",
    "cancel": "insert_cancellation_history",
    "reschedule": "insert_reschedule_history",
}
TENANT = {"X-Tenant-ID": "clinic-001"}
JWT_SECRET = "j" * 48  # the value set_service_env also sets
INVALID_SESSION = {"detail": {"code": "INVALID_STAFF_SESSION", "message": "The staff session is no longer valid."}}
MEMBERSHIP_INACTIVE = {"detail": {"code": "STAFF_MEMBERSHIP_INACTIVE", "message": "This staff membership is not active."}}
PERMISSION_DENIED = {
    "detail": {"code": "STAFF_PERMISSION_DENIED", "message": "This staff role is not allowed to perform this operation."}
}
INTERNAL_ERROR_BODY = {"code": "INTERNAL_ERROR", "message": "An unexpected error occurred."}
DATABASE_ERROR_BODY = {"detail": {"code": "DATABASE_ERROR", "message": "The database operation could not be completed."}}
FORCED_FAILURE = "fake-Server=db01;Pwd=fake-pass SELECT national_id_hash FROM patients C:\\internal\\app\\module.py"
LEAK_FRAGMENTS = (
    "db01", "fake-pass", "SELECT", "national_id_hash", "patients", "C:\\", "module.py",
    "Traceback", "RuntimeError", "OperationalError", "sqlalchemy", "Login failed",
)


def _translate(conn, cursor, statement, parameters, context, executemany):
    """T-SQL syntax to SQLite. Nothing else about the statement changes."""
    if "sp_getapplock" in statement:
        return "SELECT 0", ()

    statement = statement.replace("dbo.", "")
    statement = re.sub(r"WITH\s*\(\s*(?:UPDLOCK|HOLDLOCK)[^)]*\)", "", statement)
    if re.search(r"SELECT\s+TOP\s+1\b", statement):
        statement = re.sub(r"SELECT\s+TOP\s+1\b", "SELECT", statement).rstrip().rstrip(";") + " LIMIT 1"
    # The history table's id is NEWID() on SQL Server, a default SQLite doesn't have.
    if "INSERT INTO appointment_status_history" in statement:
        statement = re.sub(r"\(\s*provider_id,", "(id, provider_id,", statement, count=1)
        statement = re.sub(r"VALUES\s*\(", "VALUES (lower(hex(randomblob(16))), ", statement, count=1)

    if not executemany and isinstance(parameters, tuple):
        parameters = tuple(_bind(value) for value in parameters)
    return statement, parameters


def _bind(value):
    if isinstance(value, (date, time)):
        return value.isoformat()
    # SQL Server compares uniqueidentifiers by value. On SQLite the ORM stores
    # them without hyphens, so a raw statement's text form has to match that.
    if isinstance(value, str) and UUID_TEXT.fullmatch(value):
        return value.replace("-", "")
    return value


def _as_stored(value):
    """An id bound as text by a raw statement, as this harness stores it."""
    return str(value).replace("-", "")


def _national_id_hash(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _add_catalog(session, provider, *, days=7):
    """One branch, doctor and service, with three future slots."""
    specialty = Specialty(id=uuid4(), provider_id=provider.id, code="derm", name_ar="جلدية", name_en="Dermatology")
    branch = Branch(id=uuid4(), provider_id=provider.id, code="MAIN", name_ar="الرئيسي", name_en="Main", mrn_code="MAI")
    doctor = Doctor(
        id=uuid4(), provider_id=provider.id, specialty_id=specialty.id,
        full_name_ar="طبيب", full_name_en="Doctor", verification_status="verified", is_active=True,
    )
    service = Service(
        id=uuid4(), provider_id=provider.id, code="consult", name_ar="كشف", name_en="Consultation", duration_minutes=30,
    )
    session.add_all([specialty, branch, doctor, service])
    session.flush()
    session.add_all([
        DoctorBranch(id=uuid4(), provider_id=provider.id, doctor_id=doctor.id, branch_id=branch.id, is_active=True),
        DoctorService(id=uuid4(), provider_id=provider.id, doctor_id=doctor.id, service_id=service.id, is_active=True),
    ])
    slots = [
        DoctorAvailabilitySlot(
            id=uuid4(), provider_id=provider.id, doctor_id=doctor.id, branch_id=branch.id,
            slot_date=date.today() + timedelta(days=days), start_time=time(9 + hour), end_time=time(10 + hour),
            status="available",
        )
        for hour in range(3)
    ]
    session.add_all(slots)
    session.commit()
    return SimpleNamespace(branch=branch, doctor=doctor, service=service, slots=slots)


def _add_branch_profile(session, provider, catalog, patient, number=1):
    session.add(
        PatientBranchProfile(
            id=uuid4(), provider_id=provider.id, branch_id=catalog.branch.id, patient_id=patient.id,
            medical_record_number=f"MAI-2026-{number:03d}", is_active=True,
        )
    )
    session.commit()


@pytest.fixture
def world(monkeypatch):
    engine = make_engine()
    event.listen(engine, "before_cursor_execute", _translate, retval=True)
    engine, factory = make_session_factory(engine)

    with engine.begin() as connection:
        # SQLite drops the production index's filter, so restore it.
        connection.execute(text("DROP INDEX UX_appointments_active_slot"))
        connection.execute(
            text("CREATE UNIQUE INDEX UX_appointments_active_slot ON appointments (slot_id) WHERE status<>'cancelled'")
        )

    # A raw SQLite SELECT returns text, where SQL Server returns dates and times.
    original_lock_slot = AppointmentRepository.lock_slot

    def typed_lock_slot(self, **kwargs):
        row = original_lock_slot(self, **kwargs)
        if row:
            row["slot_date"] = date.fromisoformat(str(row["slot_date"]))
            row["start_time"] = time.fromisoformat(str(row["start_time"]))
            row["end_time"] = time.fromisoformat(str(row["end_time"]))
        return row

    monkeypatch.setattr(AppointmentRepository, "lock_slot", typed_lock_slot)
    monkeypatch.setattr(
        deps, "get_patient_identity_protector",
        lambda: SimpleNamespace(hash_national_id=_national_id_hash),
    )

    with factory() as session:
        clinic = add_provider(session, tenant_key="clinic-001")
        other = add_provider(session, tenant_key="clinic-002")
        catalog = _add_catalog(session, clinic)
        other_catalog = _add_catalog(session, other)
        patient = add_patient(session, clinic, phone="01000000001", national_id_hash=_national_id_hash(NATIONAL_ID))
        other_patient = add_patient(session, other, phone="01000000002")
        second_patient = add_patient(session, clinic, phone="01000000003")
        _add_branch_profile(session, clinic, catalog, patient)
        _add_branch_profile(session, clinic, catalog, second_patient, number=2)
        _add_branch_profile(session, other, other_catalog, other_patient)

    yield SimpleNamespace(
        engine=engine, factory=factory, clinic=clinic, other=other, catalog=catalog, other_catalog=other_catalog,
        patient=patient, other_patient=other_patient, second_patient=second_patient,
    )
    engine.dispose()


@pytest.fixture(autouse=True)
def _settings_do_not_leak():
    """set_service_env caches settings built from a test's environment, which outlives that test."""
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def real(world, monkeypatch):
    """The production application, over this test's SQLite database and nothing else replaced.

    `client` is not used as a context manager, so the application lifespan does not run. It
    raises server exceptions, so a failure that no handler answers fails the test.
    """
    import app.main as backend_main

    monkeypatch.setenv("JWT_SECRET_KEY", JWT_SECRET)
    monkeypatch.setattr(Settings, "model_config", {**Settings.model_config, "env_file": None})
    get_settings.cache_clear()

    overrides = backend_main.app.dependency_overrides
    assert overrides == {}, "another test left overrides on the production application"

    def _session():
        session = world.factory()
        try:
            yield session
        finally:
            session.close()

    overrides[get_db_session] = _session
    yield SimpleNamespace(client=TestClient(backend_main.app))
    overrides.clear()


def _add_staff(world, provider, role="receptionist"):
    """A real account, membership and signed token, checked by the real dependencies."""
    with world.factory() as session:
        user = UserAccount(id=uuid4(), email=f"{uuid4().hex}@staff.invalid", password_hash="not-a-password-hash", is_active=True)
        session.add(user)
        session.flush()
        membership = ProviderMembership(
            id=uuid4(), user_id=user.id, provider_id=provider.id, role=role, is_active=True,
            doctor_id=world.catalog.doctor.id if role == "doctor" else None,
        )
        session.add(membership)
        session.commit()
    token = create_access_token(user_id=user.id, membership_id=membership.id, provider_id=provider.id)
    return SimpleNamespace(user=user, membership=membership, token=token)


def _auth(token, *, tenant=TENANT, key=KEY):
    headers = {**tenant, "Authorization": f"Bearer {token}"}
    return {**headers, "Idempotency-Key": key} if key else headers


def _route_call(world, route, reference):
    """A request valid for this route, so only the check under test can refuse it."""
    if route == "create":
        return ROOT, _body(world, slot=1)
    if route == "cancel":
        return f"{ROOT}/{reference}/cancel", {}
    return f"{ROOT}/{reference}/reschedule", {"new_slot_id": str(world.catalog.slots[1].id)}


def _snapshot(world):
    """Every value of every row a write can touch, so an in-place change shows as well as a new row."""
    models = (Appointment, AppointmentStatusHistory, StaffAuditLog, IdempotencyRequest, DoctorAvailabilitySlot, PatientBranchProfile)
    with world.factory() as session:
        return {
            model.__tablename__: sorted(
                sorted((column.key, str(getattr(row, column.key))) for column in inspect(model).column_attrs)
                for row in session.scalars(select(model))
            )
            for model in models
        }


def _fields(response):
    """(field, code) for each failure in the production application's validation body."""
    assert response.json()["code"] == "VALIDATION_ERROR"
    return {(item["field"], item["code"]) for item in response.json()["fields"]}


def _failed_locations(response):
    """Where a bare FastAPI app's validation failure says the problem is."""
    return {tuple(error["loc"]) for error in response.json()["detail"]}


def _assert_no_internal_detail(response_text):
    for fragment in LEAK_FRAGMENTS:
        assert fragment not in response_text, fragment


def _assert_the_same_request_succeeds(client, route, path, body, token):
    """The control: with a valid token this exact request works, so the token was the reason."""
    response = client.post(path, json=body, headers=_auth(token))
    assert response.status_code == ROUTE_SUCCESS[route], response.text


def _client(world, role="receptionist", *, provider=None, staff=None, raise_errors=True):
    provider = provider or world.clinic
    staff = staff or staff_context(provider, role)
    client = build_client(world.factory, (staff_appointments.router,), provider=provider, staff=staff)
    # These routes have their own dependency chain. The role check in it stays real.
    client.app.dependency_overrides[get_authorized_provider] = lambda: provider
    client.app.dependency_overrides[get_authorized_staff] = lambda: staff
    client.staff = staff
    if not raise_errors:
        staff_client = TestClient(client.app, raise_server_exceptions=False)
        staff_client.staff = staff
        return staff_client
    return client


def _body(world, slot=0, **overrides):
    return {
        "patient_id": str(world.patient.id),
        "slot_id": str(world.catalog.slots[slot].id),
        "service_id": str(world.catalog.service.id),
        **overrides,
    }


def _headers(key=KEY):
    return {"Idempotency-Key": key}


def _create(world, client=None, *, slot=0, key="seed-key-0001"):
    client = client or _client(world)
    response = client.post(ROOT, json=_body(world, slot), headers=_headers(key))
    assert response.status_code == 201, response.text
    return response.json()["appointment_reference"]


def _state(world):
    with world.factory() as session:
        return SimpleNamespace(
            appointments=session.scalars(select(Appointment)).all(),
            history=session.scalars(select(AppointmentStatusHistory)).all(),
            audit=session.scalars(select(StaffAuditLog)).all(),
            receipts=session.scalars(select(IdempotencyRequest)).all(),
            slots={slot.id: slot.status for slot in session.scalars(select(DoctorAvailabilitySlot))},
        )


def _counts(world):
    state = _state(world)
    booked = sum(status == "booked" for status in state.slots.values())
    return len(state.appointments), len(state.history), len(state.audit), len(state.receipts), booked


# ============================================================ criteria 1, 2, 6, 7: the three writes


@pytest.mark.parametrize("role", WRITERS)
def test_staff_can_create_an_appointment(world, role):
    client = _client(world, role)

    response = client.post(ROOT, json=_body(world, notes="walk_in: front desk"), headers=_headers())

    assert response.status_code == 201
    body = response.json()
    assert body["channel"] == "staff"
    assert body["status"] == "confirmed"
    assert body["notes"] == "walk_in: front desk"
    assert body["branch_medical_record_number"] == "MAI-2026-001"

    state = _state(world)
    (appointment,) = state.appointments
    assert appointment.channel == "staff"
    assert appointment.provider_id == world.clinic.id
    assert appointment.patient_id == world.patient.id
    assert appointment.created_by_type == "staff"
    assert appointment.created_by_reference == _as_stored(client.staff.user_id)

    (history,) = state.history
    assert (history.event_type, history.changed_by) == ("created", "staff")
    assert history.actor_reference == _as_stored(client.staff.user_id)

    (audit,) = state.audit
    assert audit.action == "appointment.create"
    assert audit.outcome == "success"
    assert audit.resource_type == "appointment"
    assert audit.resource_id == _as_stored(appointment.id)
    assert audit.patient_id == world.patient.id
    assert audit.user_id == client.staff.user_id
    assert audit.membership_id == client.staff.membership_id
    assert audit.provider_id == world.clinic.id

    assert state.slots[world.catalog.slots[0].id] == "booked"
    assert state.receipts[0].status == "completed"


@pytest.mark.parametrize("role", WRITERS)
def test_staff_can_cancel_an_appointment(world, role):
    client = _client(world, role)
    reference = _create(world, client)

    response = client.post(f"{ROOT}/{reference}/cancel", json={"reason": "patient called"}, headers=_headers())

    assert response.status_code == 200
    body = response.json()
    assert (body["previous_status"], body["status"], body["slot_status"]) == ("confirmed", "cancelled", "available")
    assert body["cancellation_reason"] == "patient called"

    state = _state(world)
    assert state.appointments[0].status == "cancelled"
    history = next(row for row in state.history if row.event_type == "cancelled")
    assert history.changed_by == "staff"
    assert history.actor_reference == _as_stored(client.staff.user_id)
    assert history.reason == "patient called"
    audit = next(row for row in state.audit if row.action == "appointment.cancel")
    assert audit.outcome == "success"
    assert audit.user_id == client.staff.user_id
    assert audit.patient_id == world.patient.id
    assert audit.resource_id == _as_stored(state.appointments[0].id)
    assert state.slots[world.catalog.slots[0].id] == "available"


@pytest.mark.parametrize("role", WRITERS)
def test_staff_can_reschedule_an_appointment(world, role):
    client = _client(world, role)
    reference = _create(world, client)
    new_slot = world.catalog.slots[1]

    response = client.post(
        f"{ROOT}/{reference}/reschedule", json={"new_slot_id": str(new_slot.id), "reason": "moved"}, headers=_headers(),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["new_slot_id"] == str(new_slot.id)
    assert (body["old_slot_status"], body["new_slot_status"]) == ("available", "booked")
    assert body["reschedule_count"] == 1

    state = _state(world)
    (appointment,) = state.appointments
    assert appointment.slot_id == new_slot.id
    assert appointment.channel == "staff"
    history = next(row for row in state.history if row.event_type == "rescheduled")
    assert history.changed_by == "staff"
    assert history.actor_reference == _as_stored(client.staff.user_id)
    assert (history.old_slot_id, history.new_slot_id) == (world.catalog.slots[0].id, new_slot.id)
    audit = next(row for row in state.audit if row.action == "appointment.reschedule")
    assert audit.outcome == "success"
    assert audit.patient_id == world.patient.id
    assert audit.resource_id == _as_stored(appointment.id)
    assert state.slots[world.catalog.slots[0].id] == "available"
    assert state.slots[new_slot.id] == "booked"


def test_a_cancelled_slot_can_be_booked_again(world):
    client = _client(world)
    reference = _create(world, client)
    client.post(f"{ROOT}/{reference}/cancel", json={}, headers=_headers("cancel-key-1"))

    response = client.post(
        ROOT, json=_body(world, patient_id=str(world.second_patient.id)), headers=_headers("rebook-key-1"),
    )

    assert response.status_code == 201


# ============================================================ authentication, on the production application


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_the_route_needs_a_staff_token(world, real, route):
    staff = _add_staff(world, world.clinic)
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)

    response = real.client.post(path, json=body, headers={**TENANT, **_headers()})

    assert response.status_code == 401
    assert response.json() == {"detail": {"code": "STAFF_AUTH_REQUIRED", "message": "A valid staff access token is required."}}
    assert response.headers["WWW-Authenticate"] == "Bearer"
    assert _snapshot(world) == before
    _assert_the_same_request_succeeds(real.client, route, path, body, staff.token)


def _invalid_tokens(staff, provider):
    now = datetime.now(timezone.utc)
    claims = {
        "sub": str(staff.user.id), "membership_id": str(staff.membership.id), "provider_id": str(provider.id),
        "token_type": "access", "jti": str(uuid4()), "iat": now, "exp": now + timedelta(minutes=5),
    }
    return {
        "not a token": "not-a-real-token",
        "wrong signature": jwt.encode(claims, "w" * 48, algorithm="HS256"),
        "unsigned": jwt.encode(claims, "", algorithm="none"),
        "expired": jwt.encode({**claims, "iat": now - timedelta(hours=1), "exp": now - timedelta(minutes=1)}, JWT_SECRET, algorithm="HS256"),
        "not an access token": jwt.encode({**claims, "token_type": "refresh"}, JWT_SECRET, algorithm="HS256"),
        "missing a claim": jwt.encode({k: v for k, v in claims.items() if k != "membership_id"}, JWT_SECRET, algorithm="HS256"),
    }


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_an_invalid_token_is_refused(world, real, route):
    staff = _add_staff(world, world.clinic)
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)

    for kind, token in _invalid_tokens(staff, world.clinic).items():
        response = real.client.post(path, json=body, headers=_auth(token))

        assert response.status_code == 401, kind
        assert response.json() == {
            "detail": {"code": "INVALID_ACCESS_TOKEN", "message": "The staff access token is invalid or expired."}
        }, kind
        assert response.headers["WWW-Authenticate"] == "Bearer", kind

    assert _snapshot(world) == before
    _assert_the_same_request_succeeds(real.client, route, path, body, staff.token)


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_a_booking_service_token_is_not_a_staff_token(world, real, monkeypatch, route):
    set_service_env(monkeypatch, "clinic-001")
    staff = _add_staff(world, world.clinic)
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)

    in_its_own_header = real.client.post(path, json=body, headers={**TENANT, **_headers(), "X-MedMind-Service-Token": MCP_TOKEN})
    as_a_bearer_token = real.client.post(path, json=body, headers=_auth(MCP_TOKEN))

    assert in_its_own_header.status_code == as_a_bearer_token.status_code == 401
    assert in_its_own_header.json()["detail"]["code"] == "STAFF_AUTH_REQUIRED"
    assert as_a_bearer_token.json()["detail"]["code"] == "INVALID_ACCESS_TOKEN"
    assert _snapshot(world) == before
    _assert_the_same_request_succeeds(real.client, route, path, body, staff.token)


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_a_token_for_another_tenant_is_refused(world, real, route):
    insider = _add_staff(world, world.clinic)
    outsider = _add_staff(world, world.other, "provider_admin")
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)

    response = real.client.post(path, json=body, headers=_auth(outsider.token))

    assert response.status_code == 403
    assert response.json() == {"detail": {"code": "STAFF_TENANT_MISMATCH", "message": "The access token does not belong to this provider."}}
    assert _snapshot(world) == before
    _assert_the_same_request_succeeds(real.client, route, path, body, insider.token)


@pytest.mark.parametrize(
    "route, code",
    [("create", "PATIENT_NOT_FOUND_FOR_PROVIDER"), ("cancel", "APPOINTMENT_NOT_FOUND"), ("reschedule", "APPOINTMENT_NOT_FOUND")],
)
def test_a_real_token_cannot_reach_another_tenants_records(world, real, route, code):
    outsider = _add_staff(world, world.other, "provider_admin")
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)

    response = real.client.post(path, json=body, headers=_auth(outsider.token, tenant={"X-Tenant-ID": "clinic-002"}))

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == code
    assert _snapshot(world) == before


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_a_valid_token_stops_working_with_its_account_or_membership(world, real, route):
    inactive_user = _add_staff(world, world.clinic)
    inactive_membership = _add_staff(world, world.clinic)
    other_tenant = _add_staff(world, world.other)
    with world.factory() as session:
        session.get(UserAccount, inactive_user.user.id).is_active = False
        session.get(ProviderMembership, inactive_membership.membership.id).is_active = False
        session.commit()
    # Signed correctly and naming this tenant, but the membership belongs to another one.
    wrong_membership = create_access_token(
        user_id=other_tenant.user.id, membership_id=other_tenant.membership.id, provider_id=world.clinic.id,
    )
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)

    for token in (inactive_user.token, wrong_membership):
        response = real.client.post(path, json=body, headers=_auth(token))

        assert response.status_code == 401
        assert response.json()["detail"]["code"] == "INVALID_STAFF_SESSION"

    response = real.client.post(path, json=body, headers=_auth(inactive_membership.token))

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "STAFF_MEMBERSHIP_INACTIVE"
    assert _snapshot(world) == before


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_a_role_change_applies_to_a_token_already_issued(world, real, route):
    staff = _add_staff(world, world.clinic)
    path, body = _route_call(world, route, _create(world))

    def set_role(role, doctor_id):
        with world.factory() as session:
            membership = session.get(ProviderMembership, staff.membership.id)
            membership.role, membership.doctor_id = role, doctor_id
            session.commit()

    set_role("doctor", world.catalog.doctor.id)
    before = _snapshot(world)

    response = real.client.post(path, json=body, headers=_auth(staff.token))

    assert response.status_code == 403
    assert response.json() == PERMISSION_DENIED
    assert _snapshot(world) == before

    set_role("receptionist", None)
    _assert_the_same_request_succeeds(real.client, route, path, body, staff.token)


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_only_an_authenticated_caller_is_told_the_tenant_header_is_missing(world, real, route):
    staff = _add_staff(world, world.clinic)
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)

    response = real.client.post(path, json=body, headers={"Authorization": f"Bearer {staff.token}", **_headers()})

    assert response.status_code == 422
    assert ("header.X-Tenant-ID", "missing") in _fields(response)
    assert _snapshot(world) == before


# Framework behaviour, not a requirement: FastAPI parses JSON before it runs any dependency.
# It depends on no tenant, which is the rule the owner approved.
@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_malformed_json_is_refused_before_the_token_and_role_checks(world, real, spies, caplog, route):
    doctor = _add_staff(world, world.clinic, "doctor")
    path, _ = _route_call(world, route, _create(world))
    before = _snapshot(world)
    spies.clear()
    content = {"content": b"{not json", "headers": {"Content-Type": "application/json", **TENANT, **_headers()}}

    no_token = real.client.post(path, **content)
    unknown_tenant = real.client.post(
        path, content=content["content"], headers={**content["headers"], "X-Tenant-ID": "no-such-clinic"},
    )
    denied_role = real.client.post(
        path, content=content["content"], headers={**content["headers"], "Authorization": f"Bearer {doctor.token}"},
    )

    for response in (no_token, unknown_tenant, denied_role):
        assert response.status_code == 422
        assert {code for _, code in _fields(response)} == {"json_invalid"}
    assert no_token.json() == unknown_tenant.json()
    assert spies == Counter()
    assert _security_events(caplog) == []
    assert _snapshot(world) == before


# ============================================================ authentication before the tenant lookup


@pytest.fixture
def spies(world, monkeypatch):
    """Counts each call that would show work went past a refusal, and every SQL statement."""
    calls = Counter()

    def spy(owner, name):
        original = getattr(owner, name)

        def counted(*args, **kwargs):
            calls[name] += 1
            return original(*args, **kwargs)

        monkeypatch.setattr(owner, name, counted)

    spy(CatalogService, "get_provider")
    spy(CatalogRepository, "get_provider_by_tenant_key")
    spy(IdempotencyService, "begin")
    spy(StaffAuditService, "stage")
    for method in ROUTE_METHODS.values():
        spy(AppointmentService, method)

    def count_statement(*args):
        calls["sql_statement"] += 1

    event.listen(world.engine, "before_cursor_execute", count_statement)
    yield calls
    event.remove(world.engine, "before_cursor_execute", count_statement)


def _security_events(caplog):
    return [record.security_event for record in caplog.records if record.name == SECURITY_LOGGER_NAME]


def _without_request_id(response):
    return {name: value for name, value in response.headers.items() if name.lower() != REQUEST_ID_HEADER.lower()}


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_an_unauthenticated_request_never_reaches_the_tenant_lookup(world, real, spies, caplog, route):
    staff = _add_staff(world, world.clinic)
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)
    cases = [("missing", {}, "STAFF_AUTH_REQUIRED", CREDENTIALS_MISSING)] + [
        (kind, {"Authorization": f"Bearer {token}"}, "INVALID_ACCESS_TOKEN", CREDENTIALS_INVALID)
        for kind, token in _invalid_tokens(staff, world.clinic).items()
    ]
    spies.clear()

    for kind, credential, code, event_code in cases:
        answers = []
        for tenant in ({"X-Tenant-ID": "clinic-001"}, {"X-Tenant-ID": "no-such-clinic"}, {}):
            caplog.clear()
            answers.append(real.client.post(path, json=body, headers={**tenant, **credential, **_headers()}))

            (event_row,) = _security_events(caplog)
            assert event_row["event_code"] == event_code, kind
            assert event_row["event_type"] == "authentication_failed", kind
            assert event_row["actor_user_id"] is None and event_row["actor_tenant_id"] is None, kind
            assert event_row["requested_tenant_id"] is None, kind

        existing, unknown, no_header = answers
        assert existing.status_code == unknown.status_code == no_header.status_code == 401, kind
        assert existing.json()["detail"]["code"] == code, kind
        assert existing.content == unknown.content == no_header.content, kind
        assert _without_request_id(existing) == _without_request_id(unknown) == _without_request_id(no_header), kind

    assert spies == Counter()
    assert _snapshot(world) == before

    # The control: the spies do see these calls when a request gets through.
    _assert_the_same_request_succeeds(real.client, route, path, body, staff.token)
    assert spies["get_provider"] == 1
    assert spies[ROUTE_METHODS[route]] == 1
    assert spies["sql_statement"] > 0


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_an_invalid_body_or_key_does_not_outrank_the_missing_token(world, real, spies, route):
    path, _ = _route_call(world, route, _create(world))
    spies.clear()

    response = real.client.post(path, json={"unexpected": 1}, headers={"X-Tenant-ID": "x" * 101})

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "STAFF_AUTH_REQUIRED"
    assert spies == Counter()


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_a_tenant_denial_answers_the_same_for_an_unknown_tenant(world, real, spies, caplog, route):
    caplog.set_level(logging.DEBUG)
    outsider = _add_staff(world, world.other, "provider_admin")
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)
    raw_tenant = "raw-untrusted-tenant-value"
    spies.clear()

    caplog.clear()
    existing = real.client.post(path, json=body, headers=_auth(outsider.token))
    (cross_tenant,) = _security_events(caplog)
    caplog.clear()
    unknown = real.client.post(path, json=body, headers=_auth(outsider.token, tenant={"X-Tenant-ID": raw_tenant}))
    (unresolved,) = _security_events(caplog)

    assert existing.status_code == unknown.status_code == 403
    assert existing.content == unknown.content
    assert existing.json()["detail"]["code"] == "STAFF_TENANT_MISMATCH"

    for event_row in (cross_tenant, unresolved):
        assert event_row["event_type"] == "tenant_access_denied"
        assert event_row["actor_user_id"] == str(outsider.user.id)
        assert event_row["actor_tenant_id"] == str(world.other.id)
        assert event_row["http_status"] == 403

    assert cross_tenant["event_code"] == CROSS_TENANT_ACCESS_ATTEMPT
    assert cross_tenant["requested_tenant_id"] == str(world.clinic.id)
    assert unresolved["event_code"] == TENANT_MEMBERSHIP_MISMATCH
    assert unresolved["requested_tenant_id"] is None
    assert raw_tenant not in caplog.text

    assert spies["get_provider"] == 2  # looked up only after the token was verified
    assert spies[ROUTE_METHODS[route]] == spies["begin"] == spies["stage"] == 0
    assert _snapshot(world) == before


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_a_refused_role_emits_one_event(world, real, spies, caplog, route):
    doctor = _add_staff(world, world.clinic, "doctor")
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)
    spies.clear()

    response = real.client.post(path, json=body, headers=_auth(doctor.token))

    assert response.status_code == 403
    assert response.json() == PERMISSION_DENIED
    (event_row,) = _security_events(caplog)
    assert event_row["event_code"] == ROLE_NOT_PERMITTED
    assert event_row["event_type"] == "authorization_denied"
    assert event_row["actor_role"] == "doctor"
    assert event_row["actor_user_id"] == str(doctor.user.id)
    assert event_row["actor_membership_id"] == str(doctor.membership.id)
    assert spies[ROUTE_METHODS[route]] == spies["begin"] == spies["stage"] == 0
    assert _snapshot(world) == before


# ============================================================ owner decisions: inactive account 401, inactive membership 403


def _set_active(world, staff, *, account=True, membership=True):
    with world.factory() as session:
        session.get(UserAccount, staff.user.id).is_active = account
        session.get(ProviderMembership, staff.membership.id).is_active = membership
        session.commit()


def _assert_refused_with_one_event(response, caplog, staff, world, *, event_code, event_type, reason_code, status_code):
    assert response.status_code == status_code
    (event_row,) = _security_events(caplog)
    assert event_row["event_code"] == event_code
    assert event_row["event_type"] == event_type
    assert event_row["reason_code"] == reason_code
    assert event_row["http_status"] == status_code
    assert event_row["outcome"] == "denied"
    assert event_row["severity"] == "WARNING"
    assert event_row["actor_user_id"] == str(staff.user.id)
    assert event_row["actor_membership_id"] == str(staff.membership.id)
    assert event_row["actor_tenant_id"] == str(world.clinic.id)
    assert event_row["requested_tenant_id"] is None


def _assert_reached_nothing(spies):
    for name in (*ROUTE_METHODS.values(), "begin", "stage"):
        assert spies[name] == 0, name


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_an_inactive_account_gets_the_approved_401(world, real, spies, caplog, route):
    staff = _add_staff(world, world.clinic)
    _set_active(world, staff, account=False)
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)
    spies.clear()

    response = real.client.post(path, json=body, headers=_auth(staff.token))

    assert response.json() == INVALID_SESSION
    assert response.headers["WWW-Authenticate"] == "Bearer"
    _assert_refused_with_one_event(
        response, caplog, staff, world, event_code="STAFF_ACCOUNT_UNAVAILABLE", event_type="authentication_failed",
        reason_code="account_missing_or_inactive", status_code=401,
    )
    _assert_reached_nothing(spies)
    assert _snapshot(world) == before

    _set_active(world, staff)
    _assert_the_same_request_succeeds(real.client, route, path, body, staff.token)


def _delete_account(world, staff):
    with world.factory() as session:
        session.delete(session.get(ProviderMembership, staff.membership.id))
        session.flush()
        session.delete(session.get(UserAccount, staff.user.id))
        session.commit()


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_a_missing_account_gets_the_same_401_and_event_as_an_inactive_one(world, real, spies, caplog, route):
    missing = _add_staff(world, world.clinic)
    inactive = _add_staff(world, world.clinic)
    _delete_account(world, missing)
    _set_active(world, inactive, account=False)
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)
    spies.clear()

    caplog.clear()
    missing_response = real.client.post(path, json=body, headers=_auth(missing.token))
    _assert_refused_with_one_event(
        missing_response, caplog, missing, world, event_code="STAFF_ACCOUNT_UNAVAILABLE", event_type="authentication_failed",
        reason_code="account_missing_or_inactive", status_code=401,
    )
    caplog.clear()
    inactive_response = real.client.post(path, json=body, headers=_auth(inactive.token))
    _assert_refused_with_one_event(
        inactive_response, caplog, inactive, world, event_code="STAFF_ACCOUNT_UNAVAILABLE", event_type="authentication_failed",
        reason_code="account_missing_or_inactive", status_code=401,
    )

    assert missing_response.json() == inactive_response.json() == INVALID_SESSION
    assert missing_response.headers["WWW-Authenticate"] == inactive_response.headers["WWW-Authenticate"] == "Bearer"
    _assert_reached_nothing(spies)
    assert _snapshot(world) == before


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_a_logger_failure_does_not_change_an_unavailable_account_refusal(world, real, spies, caplog, route):
    missing = _add_staff(world, world.clinic)
    inactive = _add_staff(world, world.clinic)
    _delete_account(world, missing)
    _set_active(world, inactive, account=False)
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)
    spies.clear()
    security_logger = logging.getLogger(SECURITY_LOGGER_NAME)
    broken = _BrokenHandler()
    security_logger.addHandler(broken)
    try:
        responses = [real.client.post(path, json=body, headers=_auth(staff.token)) for staff in (missing, inactive)]
    finally:
        security_logger.removeHandler(broken)

    for response in responses:
        assert response.status_code == 401
        assert response.json() == INVALID_SESSION
    failures = [record.getMessage() for record in caplog.records if "security_event_log_failed" in record.getMessage()]
    assert failures == [f"security_event_log_failed event_code={STAFF_ACCOUNT_UNAVAILABLE} error_type=OSError"] * 2
    assert "fake-secret-handler-detail" not in caplog.text
    _assert_reached_nothing(spies)
    assert _snapshot(world) == before


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_an_inactive_membership_gets_the_approved_403(world, real, spies, caplog, route):
    staff = _add_staff(world, world.clinic)
    _set_active(world, staff, membership=False)
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)
    spies.clear()

    response = real.client.post(path, json=body, headers=_auth(staff.token))

    assert response.json() == MEMBERSHIP_INACTIVE
    assert "WWW-Authenticate" not in response.headers
    _assert_refused_with_one_event(
        response, caplog, staff, world, event_code="STAFF_MEMBERSHIP_INACTIVE", event_type="authorization_denied",
        reason_code="membership_not_active", status_code=403,
    )
    _assert_reached_nothing(spies)
    assert _snapshot(world) == before

    _set_active(world, staff)
    _assert_the_same_request_succeeds(real.client, route, path, body, staff.token)


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_an_inactive_account_outranks_an_inactive_membership(world, real, caplog, route):
    staff = _add_staff(world, world.clinic)
    _set_active(world, staff, account=False, membership=False)
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)

    response = real.client.post(path, json=body, headers=_auth(staff.token))

    assert response.json() == INVALID_SESSION
    _assert_refused_with_one_event(
        response, caplog, staff, world, event_code="STAFF_ACCOUNT_UNAVAILABLE", event_type="authentication_failed",
        reason_code="account_missing_or_inactive", status_code=401,
    )
    assert _snapshot(world) == before


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_only_the_tokens_own_inactive_membership_gets_the_403(world, real, spies, caplog, route):
    # Each token is correctly signed. Only someone else's or no membership is named, so this
    # stays the existing 401: the 403 must not reveal that a membership exists elsewhere.
    staff = _add_staff(world, world.clinic)
    same_tenant_other_user = _add_staff(world, world.clinic)
    other_tenant_same_user = _add_staff(world, world.other)
    _set_active(world, same_tenant_other_user, membership=False)
    _set_active(world, other_tenant_same_user, membership=False)
    with world.factory() as session:
        session.get(ProviderMembership, other_tenant_same_user.membership.id).user_id = staff.user.id
        session.commit()
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)
    spies.clear()
    named = {
        "another user's membership": same_tenant_other_user.membership.id,
        "the same user's membership at another tenant": other_tenant_same_user.membership.id,
        "no such membership": uuid4(),
    }

    for kind, membership_id in named.items():
        token = create_access_token(user_id=staff.user.id, membership_id=membership_id, provider_id=world.clinic.id)
        caplog.clear()

        response = real.client.post(path, json=body, headers=_auth(token))

        assert response.status_code == 401, kind
        assert response.json() == INVALID_SESSION, kind
        (event_row,) = _security_events(caplog)
        assert event_row["event_code"] == STAFF_MEMBERSHIP_NOT_MATCHED, kind
        assert event_row["reason_code"] == "membership_not_matched", kind
        assert event_row["http_status"] == 401, kind

    _assert_reached_nothing(spies)
    assert _snapshot(world) == before


def test_other_staff_routes_keep_their_existing_refusals(world, real, caplog):
    # A route on the shared dependencies: the owner's new answers apply to the three routes only.
    path = "/api/v1/staff/patients/lookup"
    inactive_account = _add_staff(world, world.clinic)
    inactive_membership = _add_staff(world, world.clinic)
    outsider = _add_staff(world, world.other)
    _set_active(world, inactive_account, account=False)
    _set_active(world, inactive_membership, membership=False)
    expected = [
        (inactive_account.token, TENANT, 401, "INVALID_STAFF_SESSION"),
        (inactive_membership.token, TENANT, 401, "INVALID_STAFF_SESSION"),
        (outsider.token, TENANT, 403, "STAFF_TENANT_MISMATCH"),
        (outsider.token, {"X-Tenant-ID": "no-such-clinic"}, 404, "PROVIDER_NOT_FOUND"),
    ]

    for token, tenant, status_code, code in expected:
        response = real.client.post(path, json={}, headers=_auth(token, tenant=tenant, key=None))

        assert response.status_code == status_code, code
        assert response.json()["detail"]["code"] == code

    assert _security_events(caplog) == []


# ============================================================ the security event logger

EVENT_FIELDS = {
    "event_type", "event_code", "severity", "outcome", "reason_code", "http_status", "http_method", "route_template",
    "request_id", "timestamp", "actor_user_id", "actor_membership_id", "actor_tenant_id", "actor_role", "requested_tenant_id",
}
ROUTE_TEMPLATES = {
    "create": "/staff/appointments",
    "cancel": "/staff/appointments/{appointment_reference}/cancel",
    "reschedule": "/staff/appointments/{appointment_reference}/reschedule",
}


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_security_events_hold_no_sensitive_values(world, real, caplog, route):
    caplog.set_level(logging.DEBUG)
    doctor = _add_staff(world, world.clinic, "doctor")
    outsider = _add_staff(world, world.other, "provider_admin")
    inactive = _add_staff(world, world.clinic)
    inactive_membership = _add_staff(world, world.clinic)
    missing = _add_staff(world, world.clinic)
    _delete_account(world, missing)
    with world.factory() as session:
        session.get(UserAccount, inactive.user.id).is_active = False
        session.get(ProviderMembership, inactive_membership.membership.id).is_active = False
        session.commit()
    reference = _create(world)
    path, body = _route_call(world, route, reference)
    body = {**body, ("notes" if route == "create" else "reason"): "fake-medical-note-text"}
    forged = "forged-token-value-0123456789"
    raw_tenant = "raw-untrusted-tenant-value"
    caplog.clear()
    requests = [
        ({**TENANT, **_headers()}, CREDENTIALS_MISSING),
        (_auth(forged), CREDENTIALS_INVALID),
        (_auth(inactive.token), STAFF_ACCOUNT_UNAVAILABLE),
        (_auth(missing.token), STAFF_ACCOUNT_UNAVAILABLE),
        (_auth(inactive_membership.token), STAFF_MEMBERSHIP_INACTIVE),
        (_auth(doctor.token), ROLE_NOT_PERMITTED),
        (_auth(outsider.token), CROSS_TENANT_ACCESS_ATTEMPT),
        (_auth(outsider.token, tenant={"X-Tenant-ID": raw_tenant}), TENANT_MEMBERSHIP_MISMATCH),
    ]

    for headers, _ in requests:
        real.client.post(path, json=body, headers=headers)

    events = _security_events(caplog)
    assert [row["event_code"] for row in events] == [code for _, code in requests]
    for row in events:
        assert set(row) == EVENT_FIELDS
        assert row["outcome"] == "denied"
        assert row["http_method"] == "POST"
        assert row["route_template"].endswith(ROUTE_TEMPLATES[route])
        assert datetime.fromisoformat(row["timestamp"]).tzinfo is not None

    # Every application log line, formatted and structured. httpx2 is the test client's own log of its URL.
    logged = "\n".join(
        f"{record.getMessage()} {getattr(record, 'security_event', '')}" for record in caplog.records if record.name != "httpx2"
    )
    assert "security_event {" in logged
    for value in (
        doctor.token, outsider.token, inactive.token, missing.token, inactive_membership.token, forged, raw_tenant, JWT_SECRET, "Bearer", "Authorization",
        NATIONAL_ID, _national_id_hash(NATIONAL_ID), str(world.patient.id), "01000000001", "fake-medical-note-text",
        reference, str(world.catalog.service.id), str(world.catalog.slots[1].id),
    ):
        assert value not in logged, value


def test_a_security_event_carries_the_request_id(world, real, caplog):
    sent = real.client.post(ROOT, json=_body(world), headers={**TENANT, **_headers(), REQUEST_ID_HEADER: "req-security-1"})
    generated = real.client.post(ROOT, json=_body(world), headers={**TENANT, **_headers()})

    first, second = _security_events(caplog)

    assert sent.headers[REQUEST_ID_HEADER] == first["request_id"] == "req-security-1"
    assert generated.headers[REQUEST_ID_HEADER] == second["request_id"]
    assert re.fullmatch(r"[0-9a-f]{32}", second["request_id"])


class _BrokenHandler(logging.Handler):
    def emit(self, record):
        raise OSError("fake-secret-handler-detail")

    def handleError(self, record):  # noqa: N802
        raise OSError("fake-secret-handler-detail")


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_a_logger_failure_does_not_change_a_refusal(world, real, spies, caplog, monkeypatch, route):
    doctor = _add_staff(world, world.clinic, "doctor")
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)
    spies.clear()
    security_logger = logging.getLogger(SECURITY_LOGGER_NAME)
    broken = _BrokenHandler()
    security_logger.addHandler(broken)
    try:
        no_token = real.client.post(path, json=body, headers={**TENANT, **_headers()})
        denied_role = real.client.post(path, json=body, headers=_auth(doctor.token))

        # The internal record of the failure, which holds the exception's type and not its message.
        failures = [record.getMessage() for record in caplog.records if record.name == "uvicorn.error" and "security_event_log_failed" in record.getMessage()]
        assert failures == [
            f"security_event_log_failed event_code={CREDENTIALS_MISSING} error_type=OSError",
            f"security_event_log_failed event_code={ROLE_NOT_PERMITTED} error_type=OSError",
        ]
        assert "fake-secret-handler-detail" not in caplog.text

        # Even when the record of the failure fails too.
        def fail(*args, **kwargs):
            raise OSError("fake-secret-handler-detail")

        monkeypatch.setattr(security_events.failure_logger, "error", fail)
        both_broken = real.client.post(path, json=body, headers={**TENANT, **_headers()})
    finally:
        security_logger.removeHandler(broken)

    assert no_token.status_code == both_broken.status_code == 401
    assert denied_role.status_code == 403
    assert denied_role.json() == PERMISSION_DENIED
    assert spies[ROUTE_METHODS[route]] == spies["begin"] == spies["stage"] == 0
    assert _snapshot(world) == before


@pytest.mark.parametrize("role", WRITERS)
@pytest.mark.parametrize("route, action", [("create", "appointment.create"), ("cancel", "appointment.cancel"), ("reschedule", "appointment.reschedule")])
def test_an_allowed_write_is_audited_and_is_not_a_security_event(world, real, caplog, route, action, role):
    staff = _add_staff(world, world.clinic, role)
    path, body = _route_call(world, route, _create(world))
    audit_rows_before = len(_state(world).audit)

    response = real.client.post(path, json=body, headers=_auth(staff.token))

    assert response.status_code == ROUTE_SUCCESS[route]
    assert _security_events(caplog) == []
    state = _state(world)
    assert len(state.audit) == audit_rows_before + 1
    audit = next(row for row in state.audit if row.action == action and row.user_id == staff.user.id)
    assert audit.outcome == "success"
    assert audit.membership_id == staff.membership.id
    assert audit.provider_id == world.clinic.id


def test_the_security_logger_sits_under_the_application_logger():
    # So its lines reach the handlers uvicorn gives uvicorn.error, with no new configuration.
    assert logging.getLogger(SECURITY_LOGGER_NAME).parent is logging.getLogger("uvicorn.error")


def test_other_staff_routes_keep_their_tenant_first_order(world, real):
    # This task changes these three routes only. See SECURITY_DESIGN.md: the others are a known gap.
    known = real.client.post("/api/v1/staff/patients/lookup", json={}, headers=TENANT)
    unknown = real.client.post("/api/v1/staff/patients/lookup", json={}, headers={"X-Tenant-ID": "no-such-clinic"})

    assert known.status_code == 401
    assert unknown.status_code == 404
    assert unknown.json()["detail"]["code"] == "PROVIDER_NOT_FOUND"


# ============================================================ criterion 3: other roles


@pytest.mark.parametrize("role", DENIED_ROLES)
def test_other_roles_are_refused_every_write(world, role):
    reference = _create(world)
    before = _snapshot(world)
    client = _client(world, role)
    calls = [
        (ROOT, _body(world, slot=1)),
        (f"{ROOT}/{reference}/cancel", {}),
        (f"{ROOT}/{reference}/reschedule", {"new_slot_id": str(world.catalog.slots[1].id)}),
    ]

    for path, body in calls:
        response = client.post(path, json=body, headers=_headers("denied-key-1"))

        assert response.status_code == 403, path
        assert response.json() == PERMISSION_DENIED, path

    assert _snapshot(world) == before


# The backlog requires "doctor -> 403". It does not say what happens first: this ordering is how
# the routes behave today, because FastAPI runs a route's dependencies before it validates headers.
# Malformed JSON is the exception: see test_malformed_json_is_refused_before_the_token_and_role_checks.
@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_a_doctor_is_refused_before_the_key_or_body_is_validated(world, real, monkeypatch, route):
    doctor = _add_staff(world, world.clinic, "doctor")
    receptionist = _add_staff(world, world.clinic)
    path, valid_body = _route_call(world, route, _create(world))
    before = _snapshot(world)
    calls = []
    monkeypatch.setattr(AppointmentService, ROUTE_METHODS[route], lambda self, **kwargs: calls.append("service"))
    monkeypatch.setattr(IdempotencyService, "begin", lambda self, *args, **kwargs: calls.append("idempotency"))
    no_key = _auth(doctor.token, key=None)
    requests = {
        "no key, no body": {"headers": no_key},
        "no key, empty body": {"headers": no_key, "json": {}},
        "no key, valid body": {"headers": no_key, "json": valid_body},
        "unusable key, unknown field": {"headers": {**no_key, "Idempotency-Key": "short"}, "json": {"unexpected": 1}},
        "valid key, valid body": {"headers": _auth(doctor.token), "json": valid_body},
    }

    for name, request in requests.items():
        response = real.client.post(path, **request)

        assert response.status_code == 403, name
        assert response.json() == PERMISSION_DENIED, name

    assert calls == []
    assert _snapshot(world) == before

    # The control: a role that may write does reach the key check, with this same request.
    allowed = real.client.post(path, json=valid_body, headers=_auth(receptionist.token, key=None))

    assert allowed.status_code == 422
    assert _fields(allowed) == {("header.Idempotency-Key", "missing")}


# ============================================================ criterion 4: tenancy


def test_another_tenants_patient_is_not_found(world):
    response = _client(world).post(
        ROOT, json=_body(world, patient_id=str(world.other_patient.id)), headers=_headers(),
    )

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "PATIENT_NOT_FOUND_FOR_PROVIDER"
    assert _counts(world) == (0, 0, 0, 0, 0)


def test_an_unknown_patient_answers_the_same_as_another_tenants(world):
    client = _client(world)

    unknown = client.post(ROOT, json=_body(world, patient_id=str(uuid4())), headers=_headers())
    foreign = client.post(ROOT, json=_body(world, patient_id=str(world.other_patient.id)), headers=_headers())

    assert unknown.status_code == foreign.status_code == 404
    assert unknown.json() == foreign.json()


def test_another_tenants_slot_is_not_found(world):
    response = _client(world).post(
        ROOT, json=_body(world, slot_id=str(world.other_catalog.slots[0].id)), headers=_headers(),
    )

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "SLOT_NOT_FOUND"
    assert _counts(world) == (0, 0, 0, 0, 0)
    assert _state(world).slots[world.other_catalog.slots[0].id] == "available"


def test_another_tenants_appointment_cannot_be_cancelled(world):
    other_client = _client(world, provider=world.other)
    reference = other_client.post(
        ROOT,
        json={
            "patient_id": str(world.other_patient.id),
            "slot_id": str(world.other_catalog.slots[0].id),
            "service_id": str(world.other_catalog.service.id),
        },
        headers=_headers("other-key-001"),
    ).json()["appointment_reference"]
    before = _snapshot(world)

    response = _client(world).post(f"{ROOT}/{reference}/cancel", json={}, headers=_headers())

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "APPOINTMENT_NOT_FOUND"
    assert _snapshot(world) == before


def test_another_tenants_appointment_cannot_be_rescheduled(world):
    other_client = _client(world, provider=world.other)
    reference = other_client.post(
        ROOT,
        json={
            "patient_id": str(world.other_patient.id),
            "slot_id": str(world.other_catalog.slots[0].id),
            "service_id": str(world.other_catalog.service.id),
        },
        headers=_headers("other-key-001"),
    ).json()["appointment_reference"]
    before = _snapshot(world)

    response = _client(world).post(
        f"{ROOT}/{reference}/reschedule", json={"new_slot_id": str(world.catalog.slots[1].id)}, headers=_headers(),
    )

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "APPOINTMENT_NOT_FOUND"
    assert _snapshot(world) == before


@pytest.mark.parametrize("action", ["cancel", "reschedule"])
def test_an_unknown_reference_answers_the_same_as_another_tenants(world, action):
    body = {} if action == "cancel" else {"new_slot_id": str(world.catalog.slots[1].id)}
    foreign = _client(world, provider=world.other).post(
        ROOT,
        json={
            "patient_id": str(world.other_patient.id),
            "slot_id": str(world.other_catalog.slots[0].id),
            "service_id": str(world.other_catalog.service.id),
        },
        headers=_headers("other-key-001"),
    ).json()["appointment_reference"]
    client = _client(world)

    unknown_response = client.post(f"{ROOT}/APT-NO-SUCH-REF/{action}", json=body, headers=_headers())
    foreign_response = client.post(f"{ROOT}/{foreign}/{action}", json=body, headers=_headers())

    assert unknown_response.status_code == foreign_response.status_code == 404
    assert unknown_response.json() == foreign_response.json()


def test_rescheduling_onto_another_tenants_slot_is_not_found(world):
    client = _client(world)
    reference = _create(world, client)
    before = _counts(world)

    response = client.post(
        f"{ROOT}/{reference}/reschedule", json={"new_slot_id": str(world.other_catalog.slots[0].id)}, headers=_headers(),
    )

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "NEW_SLOT_NOT_FOUND"
    assert _counts(world) == before
    assert _state(world).slots[world.catalog.slots[0].id] == "booked"


def test_another_tenants_service_is_refused(world):
    response = _client(world).post(
        ROOT, json=_body(world, service_id=str(world.other_catalog.service.id)), headers=_headers(),
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "DOCTOR_SERVICE_MISMATCH"
    assert _counts(world) == (0, 0, 0, 0, 0)


@pytest.mark.parametrize("deactivate", ["profile", "patient"])
def test_an_inactive_patient_cannot_be_booked_or_rescheduled(world, deactivate):
    client = _client(world)
    reference = _create(world, client)
    before = _counts(world)

    with world.factory() as session:
        if deactivate == "profile":
            profile = session.scalars(
                select(PatientProviderProfile).where(PatientProviderProfile.patient_id == world.patient.id)
            ).one()
            profile.is_active = False
        else:
            session.execute(
                text("UPDATE patients SET is_active = 0 WHERE id = :id"), {"id": str(world.patient.id)}
            )
        session.commit()

    booked = client.post(ROOT, json=_body(world, slot=1), headers=_headers("second-key-1"))
    moved = client.post(
        f"{ROOT}/{reference}/reschedule", json={"new_slot_id": str(world.catalog.slots[1].id)}, headers=_headers(),
    )

    # R3: an inactive profile now has its own answer. An inactive patient stays 404.
    expected = (409, "PROVIDER_PROFILE_INACTIVE") if deactivate == "profile" else (404, "PATIENT_NOT_FOUND_FOR_PROVIDER")
    assert booked.status_code == moved.status_code == expected[0]
    assert booked.json()["detail"]["code"] == moved.json()["detail"]["code"] == expected[1]
    assert _counts(world) == before


# ============================================================ criterion 5: idempotency


@pytest.mark.parametrize(
    "headers", [{}, {"Idempotency-Key": "short"}, {"Idempotency-Key": "x" * 129}, {"Idempotency-Key": " " * 10}],
)
def test_a_usable_idempotency_key_is_required(world, headers):
    client = _client(world)
    reference = _create(world, client)
    before = _counts(world)
    calls = [
        (ROOT, _body(world, slot=1)),
        (f"{ROOT}/{reference}/cancel", {}),
        (f"{ROOT}/{reference}/reschedule", {"new_slot_id": str(world.catalog.slots[1].id)}),
    ]

    for path, body in calls:
        response = client.post(path, json=body, headers=headers)

        assert response.status_code == 422, path
        assert _failed_locations(response) == {("header", "Idempotency-Key")}, path
        assert _counts(world) == before


def test_repeating_a_create_returns_the_same_result_and_writes_nothing(world):
    client = _client(world)

    first = client.post(ROOT, json=_body(world), headers=_headers())
    counts = _counts(world)
    second = client.post(ROOT, json=_body(world), headers=_headers())

    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    assert counts == (1, 1, 1, 1, 1)
    assert _counts(world) == counts


def test_repeating_a_cancel_returns_the_same_result_and_writes_nothing(world):
    client = _client(world)
    reference = _create(world, client)

    first = client.post(f"{ROOT}/{reference}/cancel", json={"reason": "x"}, headers=_headers())
    counts = _counts(world)
    second = client.post(f"{ROOT}/{reference}/cancel", json={"reason": "x"}, headers=_headers())

    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert _counts(world) == counts


def test_repeating_a_reschedule_returns_the_same_result_and_writes_nothing(world):
    client = _client(world)
    reference = _create(world, client)
    body = {"new_slot_id": str(world.catalog.slots[1].id)}

    first = client.post(f"{ROOT}/{reference}/reschedule", json=body, headers=_headers())
    counts = _counts(world)
    second = client.post(f"{ROOT}/{reference}/reschedule", json=body, headers=_headers())

    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert _counts(world) == counts
    assert _state(world).appointments[0].reschedule_count == 1


def _two_requests(world, route, reference):
    """Two requests for this route that differ only in their data."""
    if route == "create":
        return ROOT, _body(world, slot=1), _body(world, slot=2)
    if route == "cancel":
        return f"{ROOT}/{reference}/cancel", {"reason": "first"}, {"reason": "second"}
    path = f"{ROOT}/{reference}/reschedule"
    return path, {"new_slot_id": str(world.catalog.slots[1].id)}, {"new_slot_id": str(world.catalog.slots[2].id)}


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_the_same_key_with_different_data_is_a_conflict(world, route):
    client = _client(world)
    path, first, second = _two_requests(world, route, _create(world, client))
    assert client.post(path, json=first, headers=_headers()).status_code == ROUTE_SUCCESS[route]
    before = _snapshot(world)

    response = client.post(path, json=second, headers=_headers())

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert _snapshot(world) == before


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_another_staff_user_cannot_replay_a_key(world, route):
    client = _client(world)
    path, first, _ = _two_requests(world, route, _create(world, client))
    assert client.post(path, json=first, headers=_headers()).status_code == ROUTE_SUCCESS[route]
    before = _snapshot(world)

    response = _client(world).post(path, json=first, headers=_headers())

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert _snapshot(world) == before


def test_the_same_key_in_another_tenant_is_independent(world):
    _client(world).post(ROOT, json=_body(world), headers=_headers())

    response = _client(world, provider=world.other).post(
        ROOT,
        json={
            "patient_id": str(world.other_patient.id),
            "slot_id": str(world.other_catalog.slots[0].id),
            "service_id": str(world.other_catalog.service.id),
        },
        headers=_headers(),
    )

    assert response.status_code == 201
    assert len(_state(world).appointments) == 2


def test_a_new_key_cannot_book_a_taken_slot(world):
    client = _client(world)
    client.post(ROOT, json=_body(world), headers=_headers())
    counts = _counts(world)

    response = client.post(ROOT, json=_body(world), headers=_headers("another-key-1"))

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "SLOT_UNAVAILABLE"
    assert _counts(world) == counts


def test_a_failed_request_leaves_its_key_usable(world):
    client = _client(world)

    failed = client.post(ROOT, json=_body(world, slot_id=str(uuid4())), headers=_headers())
    retried = client.post(ROOT, json=_body(world), headers=_headers())

    assert failed.status_code == 404
    assert retried.status_code == 201


# ============================================================ criterion 8: no partial writes


def _break_audit(monkeypatch):
    def fail(self, **kwargs):
        raise RuntimeError("forced audit failure")

    monkeypatch.setattr(StaffAuditService, "stage", fail)


def _break_repository(monkeypatch, method):
    def fail(self, **kwargs):
        raise RuntimeError("forced history failure")

    monkeypatch.setattr(AppointmentRepository, method, fail)


def _assert_create_left_nothing(world):
    state = _state(world)
    assert _counts(world) == (0, 0, 0, 0, 0)
    assert state.slots[world.catalog.slots[0].id] == "available"


def test_an_audit_failure_rolls_back_a_create(world, monkeypatch):
    _break_audit(monkeypatch)

    response = _client(world, raise_errors=False).post(ROOT, json=_body(world), headers=_headers())

    assert response.status_code == 500
    _assert_create_left_nothing(world)


def test_a_history_failure_rolls_back_a_create(world, monkeypatch):
    _break_repository(monkeypatch, "insert_status_history")

    response = _client(world, raise_errors=False).post(ROOT, json=_body(world), headers=_headers())

    assert response.status_code == 500
    _assert_create_left_nothing(world)


@pytest.mark.parametrize("failure", ["audit", "history"])
def test_a_failure_rolls_back_a_cancel(world, monkeypatch, failure):
    reference = _create(world)
    before = _counts(world)
    if failure == "audit":
        _break_audit(monkeypatch)
    else:
        _break_repository(monkeypatch, "insert_cancellation_history")

    response = _client(world, raise_errors=False).post(f"{ROOT}/{reference}/cancel", json={}, headers=_headers())

    assert response.status_code == 500
    state = _state(world)
    assert _counts(world) == before
    assert state.appointments[0].status == "confirmed"
    assert state.appointments[0].cancelled_at is None
    assert state.slots[world.catalog.slots[0].id] == "booked"


@pytest.mark.parametrize("failure", ["audit", "history"])
def test_a_failure_rolls_back_a_reschedule(world, monkeypatch, failure):
    reference = _create(world)
    before = _counts(world)
    if failure == "audit":
        _break_audit(monkeypatch)
    else:
        _break_repository(monkeypatch, "insert_reschedule_history")

    response = _client(world, raise_errors=False).post(
        f"{ROOT}/{reference}/reschedule", json={"new_slot_id": str(world.catalog.slots[1].id)}, headers=_headers(),
    )

    assert response.status_code == 500
    state = _state(world)
    assert _counts(world) == before
    assert state.appointments[0].slot_id == world.catalog.slots[0].id
    assert state.appointments[0].reschedule_count == 0
    assert state.slots[world.catalog.slots[0].id] == "booked"
    assert state.slots[world.catalog.slots[1].id] == "available"


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_the_500_holds_no_internal_detail(world, real, monkeypatch, caplog, route):
    caplog.set_level(logging.DEBUG)
    staff = _add_staff(world, world.clinic)
    reference = _create(world)
    path, body = _route_call(world, route, reference)
    before = _snapshot(world)

    def fail(self, **kwargs):
        raise RuntimeError(FORCED_FAILURE)

    monkeypatch.setattr(StaffAuditService, "stage", fail)

    response = real.client.post(path, json=body, headers={**_auth(staff.token), REQUEST_ID_HEADER: "req-appt-500"})

    assert response.status_code == 500
    assert response.json() == INTERNAL_ERROR_BODY
    _assert_no_internal_detail(response.text)
    assert response.headers[REQUEST_ID_HEADER] == "req-appt-500"
    assert "req-appt-500" not in response.text
    assert _snapshot(world) == before

    # The same failure has the same body, and the ID is generated when none is sent.
    again = real.client.post(path, json=body, headers=_auth(staff.token))

    assert again.content == response.content
    assert re.fullmatch(r"[0-9a-f]{32}", again.headers[REQUEST_ID_HEADER])

    server_log = [record.getMessage() for record in caplog.records if record.name == "uvicorn.error"]
    (line, _) = [message for message in server_log if message.startswith("unexpected_exception")]
    assert "request_id=req-appt-500" in line and "error_type=RuntimeError" in line
    assert reference not in line
    _assert_no_internal_detail("\n".join(message.replace("error_type=RuntimeError", "") for message in server_log))


@pytest.mark.parametrize("route", ROUTE_NAMES)
def test_a_database_failure_holds_no_sql_detail(world, real, monkeypatch, route):
    staff = _add_staff(world, world.clinic)
    path, body = _route_call(world, route, _create(world))
    before = _snapshot(world)

    def fail(self, **kwargs):
        raise OperationalError(FORCED_FAILURE, {"national_id_hash": "fake-hash"}, Exception("Login failed Pwd=fake-pass"))

    monkeypatch.setattr(AppointmentRepository, ROUTE_HISTORY[route], fail)

    response = real.client.post(path, json=body, headers={**_auth(staff.token), REQUEST_ID_HEADER: "req-appt-503"})

    assert response.status_code == 503
    assert response.json() == DATABASE_ERROR_BODY
    _assert_no_internal_detail(response.text)
    assert response.headers[REQUEST_ID_HEADER] == "req-appt-503"
    assert _snapshot(world) == before


def test_a_database_constraint_conflict_leaves_nothing_behind(world):
    client = _client(world)
    _create(world, client)
    with world.factory() as session:
        session.execute(
            text("UPDATE doctor_availability_slots SET status = 'available' WHERE id = :id"),
            {"id": str(world.catalog.slots[0].id)},
        )
        session.commit()
    before = _state(world)

    response = client.post(
        ROOT, json=_body(world, patient_id=str(world.second_patient.id)), headers=_headers("conflict-key-1"),
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "BOOKING_CONFLICT"
    after = _state(world)
    assert (len(after.appointments), len(after.history), len(after.audit), len(after.receipts)) == (
        len(before.appointments), len(before.history), len(before.audit), len(before.receipts),
    )


# ============================================================ state and availability rules


@pytest.mark.parametrize(
    "status, code",
    [("completed", "APPOINTMENT_NOT_CANCELLABLE"), ("no_show", "APPOINTMENT_NOT_CANCELLABLE")],
)
def test_a_finished_appointment_cannot_be_cancelled(world, status, code):
    client = _client(world)
    reference = _create(world, client)
    with world.factory() as session:
        session.execute(text("UPDATE appointments SET status = :status"), {"status": status})
        session.commit()
    before = _counts(world)

    response = client.post(f"{ROOT}/{reference}/cancel", json={}, headers=_headers())

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == code
    assert _counts(world) == before


def test_a_cancelled_appointment_cannot_be_cancelled_or_rescheduled(world):
    client = _client(world)
    reference = _create(world, client)
    client.post(f"{ROOT}/{reference}/cancel", json={}, headers=_headers("cancel-key-1"))
    before = _counts(world)

    cancelled = client.post(f"{ROOT}/{reference}/cancel", json={}, headers=_headers("cancel-key-2"))
    moved = client.post(
        f"{ROOT}/{reference}/reschedule", json={"new_slot_id": str(world.catalog.slots[1].id)}, headers=_headers(),
    )

    assert cancelled.json()["detail"]["code"] == "APPOINTMENT_ALREADY_CANCELLED"
    assert moved.json()["detail"]["code"] == "CANCELLED_APPOINTMENT"
    assert cancelled.status_code == moved.status_code == 409
    assert _counts(world) == before


def test_rescheduling_keeps_the_availability_rules(world):
    client = _client(world)
    reference = _create(world, client)
    _create(world, client, slot=1, key="seed-key-0002")
    with world.factory() as session:
        session.execute(
            text("UPDATE doctor_availability_slots SET slot_date = :day WHERE id = :id"),
            {"day": (date.today() - timedelta(days=1)).isoformat(), "id": str(world.catalog.slots[2].id)},
        )
        session.commit()
    before = _counts(world)
    expected = [
        (world.catalog.slots[0].id, 422, "SAME_SLOT"),
        (world.catalog.slots[1].id, 409, "NEW_SLOT_UNAVAILABLE"),
        (world.catalog.slots[2].id, 422, "PAST_NEW_SLOT"),
    ]

    for index, (slot_id, status_code, code) in enumerate(expected):
        response = client.post(
            f"{ROOT}/{reference}/reschedule", json={"new_slot_id": str(slot_id)}, headers=_headers(f"move-key-{index:04}"),
        )

        assert response.status_code == status_code
        assert response.json()["detail"]["code"] == code

    assert _counts(world) == before


def test_a_past_slot_cannot_be_booked(world):
    with world.factory() as session:
        session.execute(
            text("UPDATE doctor_availability_slots SET slot_date = :day WHERE id = :id"),
            {"day": (date.today() - timedelta(days=1)).isoformat(), "id": str(world.catalog.slots[0].id)},
        )
        session.commit()

    response = _client(world).post(ROOT, json=_body(world), headers=_headers())

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "PAST_SLOT"
    assert _counts(world) == (0, 0, 0, 0, 0)


# ============================================================ the actor cannot be claimed


@pytest.mark.parametrize(
    "extra",
    [
        {"channel": "walk_in"},
        {"channel": "voice"},
        {"created_by_type": "patient"},
        {"created_by_reference": "someone-else"},
        {"national_id": NATIONAL_ID},
    ],
)
def test_a_create_refuses_fields_the_client_may_not_set(world, extra):
    response = _client(world).post(ROOT, json=_body(world, **extra), headers=_headers())

    assert response.status_code == 422
    assert _failed_locations(response) == {("body", name) for name in extra}
    assert _counts(world) == (0, 0, 0, 0, 0)


@pytest.mark.parametrize("extra", [{"changed_by": "patient"}, {"actor_reference": "someone-else"}, {"national_id": NATIONAL_ID}])
def test_cancel_and_reschedule_refuse_fields_the_client_may_not_set(world, extra):
    client = _client(world)
    reference = _create(world, client)
    before = _counts(world)

    cancelled = client.post(f"{ROOT}/{reference}/cancel", json=extra, headers=_headers())
    moved = client.post(
        f"{ROOT}/{reference}/reschedule", json={"new_slot_id": str(world.catalog.slots[1].id), **extra}, headers=_headers(),
    )

    assert cancelled.status_code == moved.status_code == 422
    assert _failed_locations(cancelled) == _failed_locations(moved) == {("body", name) for name in extra}
    assert _counts(world) == before


def test_no_response_holds_the_patients_national_id_data(world):
    # A staff request never sends the national ID, so the risk is the stored values coming back.
    client = _client(world)
    created = client.post(ROOT, json=_body(world), headers=_headers())
    reference = created.json()["appointment_reference"]
    moved = client.post(
        f"{ROOT}/{reference}/reschedule", json={"new_slot_id": str(world.catalog.slots[1].id)}, headers=_headers("move-key-001"),
    )
    cancelled = client.post(f"{ROOT}/{reference}/cancel", json={}, headers=_headers("cancel-key-1"))

    for response, status_code in ((created, 201), (moved, 200), (cancelled, 200)):
        assert response.status_code == status_code
        assert "national_id" not in response.text
        assert _national_id_hash(NATIONAL_ID) not in response.text


# ============================================================ criterion 9: AI and MCP booking unchanged


@pytest.fixture
def ai(world, monkeypatch):
    set_service_env(monkeypatch, "clinic-001")
    client = build_client(world.factory, (appointments.router,), provider=world.clinic)
    client.headers.update({"X-MedMind-Service-Token": MCP_TOKEN})
    return client


def _ai_body(world, slot=0):
    return {
        "national_id": NATIONAL_ID,
        "slot_id": str(world.catalog.slots[slot].id),
        "service_id": str(world.catalog.service.id),
        "channel": "voice",
    }


def test_an_ai_booking_is_recorded_as_before_with_no_staff_audit(world, ai):
    response = ai.post("/api/v1/appointments", json=_ai_body(world), headers=_headers())

    assert response.status_code == 201
    state = _state(world)
    assert state.appointments[0].channel == "voice"
    assert state.appointments[0].created_by_type == "ai_agent"
    assert state.history[0].changed_by == "ai_agent"
    assert state.audit == []


def test_an_ai_booking_still_needs_a_national_id(world, ai):
    body = {**_ai_body(world), "patient_id": str(world.patient.id)}
    del body["national_id"]

    response = ai.post("/api/v1/appointments", json=body)

    assert response.status_code == 422
    assert ("body", "national_id") in _failed_locations(response)
    assert _counts(world) == (0, 0, 0, 0, 0)


def test_the_ai_route_still_refuses_a_staff_channel_and_attribution(world, ai):
    channel = ai.post("/api/v1/appointments", json={**_ai_body(world), "channel": "staff"})
    attributed = ai.post("/api/v1/appointments", json={**_ai_body(world), "created_by_type": "staff"})

    assert channel.status_code == 422
    assert _failed_locations(channel) == {("body", "channel")}
    assert attributed.status_code == 403
    assert attributed.json()["detail"]["code"] == "SERVICE_CANNOT_ACT_AS_STAFF"
    assert _counts(world) == (0, 0, 0, 0, 0)


def test_the_ai_idempotency_key_stays_optional_and_replays(world, ai):
    first = ai.post("/api/v1/appointments", json=_ai_body(world), headers=_headers())
    second = ai.post("/api/v1/appointments", json=_ai_body(world), headers=_headers())
    no_key = ai.post("/api/v1/appointments", json=_ai_body(world, slot=1))

    assert first.json() == second.json()
    assert no_key.status_code == 201
    assert len(_state(world).appointments) == 2


def test_the_ai_cancel_and_reschedule_still_prove_the_patient(world, ai, monkeypatch):
    reference = ai.post("/api/v1/appointments", json=_ai_body(world)).json()["appointment_reference"]
    wrong_patient = "29001019999999"
    with world.factory() as session:
        session.execute(
            text("UPDATE patients SET national_id_hash = :value WHERE id = :id"),
            {"value": _national_id_hash(wrong_patient), "id": str(world.second_patient.id)},
        )
        session.commit()
    before = _counts(world)

    cancelled = ai.post(f"/api/v1/appointments/{reference}/cancel", json={"national_id": wrong_patient})
    moved = ai.post(
        f"/api/v1/appointments/{reference}/reschedule",
        json={"national_id": wrong_patient, "new_slot_id": str(world.catalog.slots[1].id)},
    )

    assert cancelled.status_code == moved.status_code == 404
    assert _counts(world) == before

    allowed = ai.post(f"/api/v1/appointments/{reference}/cancel", json={"national_id": NATIONAL_ID})

    assert allowed.status_code == 200
    assert _state(world).audit == []


def test_the_ai_routes_refuse_a_staff_token_only_caller(world, monkeypatch):
    # Set here on purpose: with no credentials configured these routes answer 503 instead.
    set_service_env(monkeypatch, "clinic-001")
    client = build_client(
        world.factory, (appointments.router,), provider=world.clinic, staff=staff_context(world.clinic, "receptionist"),
    )

    response = client.post("/api/v1/appointments", json=_ai_body(world))

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "SERVICE_AUTH_REQUIRED"
    assert _counts(world) == (0, 0, 0, 0, 0)


# ============================================================ the application registers the routes


def test_the_application_serves_the_three_routes():
    import app.main as backend_main

    paths = backend_main.app.openapi()["paths"]

    for path in (
        "/api/v1/staff/appointments",
        "/api/v1/staff/appointments/{appointment_reference}/cancel",
        "/api/v1/staff/appointments/{appointment_reference}/reschedule",
    ):
        operation = paths[path]["post"]
        names = {parameter["name"]: parameter for parameter in operation["parameters"]}

        assert names["Idempotency-Key"]["required"] is True
        assert names["Idempotency-Key"]["in"] == "header"
        assert names["X-Tenant-ID"]["required"] is True
        assert names["X-Tenant-ID"]["in"] == "header"
        assert operation["security"] == [{"HTTPBearer": []}]
