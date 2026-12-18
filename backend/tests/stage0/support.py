"""Shared fakes for Stage 0. SIMULATED: real service and route code over in-memory data, with no database."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import dependencies as deps
from app.api.routers import appointments, patient_access, patients
from app.core.config import get_settings
from app.core.patient_identity import PatientIdentityProtector
from app.security.login_throttle import LoginThrottle
from app.security.service_auth import SERVICE_TOKEN_HEADER
from app.services.patient_service import PatientService
from tests.st01.booking_fakes import NATIONAL_ID, PHONE, FakeBookingWorld, national_id_hash, service_for
from tests.st01.data_factory import DataFactory

SERVICE_TOKEN = "stage0-test-only-service-token-0123456789"
TENANT = "clinic-stage0"
HANDOFF = "FRONT_DESK_HANDOFF_REQUIRED"
OTHER_NATIONAL_ID = "29001019999999"  # test-only

PROTECTOR = PatientIdentityProtector(
    hash_key="stage0-test-only-hash-key-" + "x" * 32,
    encryption_key=Fernet.generate_key().decode(),
)


def record_patient(national_id=NATIONAL_ID, *, phone=PHONE, active=True):
    return SimpleNamespace(
        id=uuid4(), patient_code="2099001", masked_national_id="**********" + national_id[-4:],
        national_id_hash=PROTECTOR.hash_national_id(national_id), full_name_ar="مريض تجريبي", full_name_en="Mock Patient",
        phone=phone, email="mock@example.invalid", preferred_language="ar", is_active=active,
    )


class RecordingSession:
    def __init__(self):
        self.commits = 0

    def commit(self):
        self.commits += 1

    def rollback(self):
        pass

    def flush(self):
        self.commits += 0

    def refresh(self, _instance):
        pass


class PatientRecords:
    """Only the reads resolution and lookup may use. Any write attempt fails the test."""

    def __init__(self):
        self.session = RecordingSession()
        self.patients = []
        self.profiles = {}

    def add(self, patient, provider_id=None, *, active=True, consent_status="pending"):
        self.patients.append(patient)
        if provider_id is not None:
            self.profiles[(patient.id, provider_id)] = SimpleNamespace(id=uuid4(), is_active=active, consent_status=consent_status)
        return patient

    def get_active_by_national_id_hash(self, value):
        return next((p for p in self.patients if p.national_id_hash == value and p.is_active), None)

    def get_active_by_id(self, patient_id):
        return next((p for p in self.patients if p.id == patient_id and p.is_active), None)

    def get_provider_profile(self, *, patient_id, provider_id):
        return self.profiles.get((patient_id, provider_id))

    def __getattr__(self, name):
        raise AssertionError(f"Unexpected repository call: {name}")


def patient_service(records=None):
    return PatientService(records or PatientRecords(), PROTECTOR)


def throttle():
    return LoginThrottle(max_failures=3, window_seconds=600)


@pytest.fixture
def scene(request):
    factory = DataFactory(owner=request.node.nodeid)
    tenant = factory.tenant()
    provider = factory.provider(tenant)
    branch = factory.branch(provider)
    destination = factory.branch(provider, mrn_code="DST")
    doctor = factory.doctor(provider)
    service = factory.service(provider)
    world = FakeBookingWorld(provider, doctor, service)
    patient = dataclasses.replace(factory.patient(), phone=PHONE, national_id_hash=national_id_hash(NATIONAL_ID))
    world.add_patient(patient)
    slot = factory.slot(provider, branch, doctor)
    world.add_slot(slot)
    return SimpleNamespace(
        world=world, factory=factory, provider=provider, branch=branch, destination=destination, doctor=doctor,
        service=service, patient=patient, slot=slot,
    )


@pytest.fixture
def api(monkeypatch):
    """The real service-token check, tenant check and routes. Services are supplied by each test."""
    monkeypatch.setenv("MEDMIND_SERVICE_CREDENTIALS", f"mcp_server={SERVICE_TOKEN}@{TENANT}")
    monkeypatch.setenv("BOOKING_SERVICE_AUTH_MODE", "enforce")
    get_settings.cache_clear()
    provider = SimpleNamespace(id=uuid4(), tenant_key=TENANT, timezone="Africa/Cairo", org_type="clinic")
    records = PatientRecords()
    limiter = throttle()
    app = FastAPI()
    for router in (appointments.router, patients.router, patient_access.identity_router):
        app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[deps.get_catalog_service] = lambda: SimpleNamespace(
        get_provider=lambda key: provider if key == TENANT else None
    )
    app.dependency_overrides[deps.get_patient_service] = lambda: patient_service(records)
    app.dependency_overrides[patient_access.get_identity_verify_throttle] = lambda: limiter
    client = TestClient(app)

    def call(method, path, body, *, token=SERVICE_TOKEN):
        headers = {"X-Tenant-ID": TENANT}
        if token:
            headers[SERVICE_TOKEN_HEADER] = token
        return client.request(method, path, headers=headers, json=body)

    yield SimpleNamespace(call=call, app=app, provider=provider, records=records, throttle=limiter)
    get_settings.cache_clear()


def use_booking_world(api, world):
    """Answers the AI booking routes from a booking world, as that world's own provider."""
    provider = SimpleNamespace(id=world.provider.id, tenant_key=TENANT, timezone=world.provider.timezone, org_type="clinic")
    api.app.dependency_overrides[deps.get_catalog_service] = lambda: SimpleNamespace(
        get_provider=lambda key: provider if key == TENANT else None
    )
    api.app.dependency_overrides[deps.get_appointment_service] = lambda: service_for(world)
    api.app.dependency_overrides[deps.get_staff_audit_service] = lambda: object()


def assert_no_side_effects(scene, *, slot=None):
    assert scene.world.writes == []
    assert scene.world.session.commits == 0
    assert scene.world.audit_rows == []
    assert scene.world.sequences == {}
    assert (slot or scene.slot).id not in scene.world.booked
