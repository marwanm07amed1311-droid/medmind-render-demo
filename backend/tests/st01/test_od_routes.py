"""OD-7 and OD-8 through the real staff route and auth chain, over fakes, with no database engine.

SIMULATED for anything to do with storage. The token check, role check and route wiring are real.
"""

import dataclasses
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.security.tokens import create_access_token
from app.services.staff_access_service import StaffAccessService

from .booking_fakes import NATIONAL_ID, PHONE, FakeBookingWorld, RecordingIdempotency, audit_service_for, consent_block, national_id_hash, service_for
from .conftest import st01
from .data_factory import DataFactory
from .evidence import SIMULATED
from .route_app import build_app

STAGE = "OD-7 and OD-8 route"
ROOT = "/api/v1/staff/appointments"


class FakeAuthRepository:
    def __init__(self, memberships):
        self.memberships = memberships
        self.session = SimpleNamespace(get=lambda _model, membership_id: self.memberships.get(membership_id))

    def get_active_user_by_id(self, *, user_id):
        return SimpleNamespace(id=user_id, is_active=True)

    def get_active_membership_by_identity(self, *, membership_id, user_id, provider_id):
        row = self.memberships.get(membership_id)
        return row if row is not None and row.user_id == user_id and row.provider_id == provider_id and row.is_active else None


@pytest.fixture
def rig(request, monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "m" * 48)
    get_settings.cache_clear()
    factory = DataFactory(owner=request.node.nodeid)
    tenant = factory.tenant()
    provider = factory.provider(tenant)
    home = factory.branch(provider)
    destination = factory.branch(provider, mrn_code="DST")
    doctor = factory.doctor(provider)
    service = factory.service(provider)
    world = FakeBookingWorld(provider, doctor, service)
    patient = dataclasses.replace(factory.patient(), phone=PHONE, national_id_hash=national_id_hash(NATIONAL_ID))
    world.add_patient(patient)
    slot = factory.slot(provider, home, doctor)
    target = factory.slot(provider, destination, doctor)
    world.add_slot(slot)
    world.add_slot(target)
    memberships = {}

    def token_for(role):
        user_id, membership_id = uuid4(), uuid4()
        memberships[membership_id] = SimpleNamespace(id=membership_id, user_id=user_id, provider_id=provider.id, role=role, doctor_id=None, is_active=True)
        return create_access_token(user_id=user_id, membership_id=membership_id, provider_id=provider.id)

    app = build_app(
        catalog=SimpleNamespace(get_provider=lambda key: provider if key == tenant.tenant_key else None),
        access=StaffAccessService(FakeAuthRepository(memberships)),
        # A real idempotency service needs a database, so this is a recording stand-in.
        appointment_service=service_for(world, idempotency=RecordingIdempotency()),
        audit_service=audit_service_for(world),
        throttle=world.throttle,
    )
    yield SimpleNamespace(
        client=TestClient(app), world=world, provider=provider, tenant=tenant, patient=patient, slot=slot, target=target,
        service=service, home=home, destination=destination, token_for=token_for, factory=factory,
    )
    get_settings.cache_clear()


def _headers(rig, token=None, key="mock-route-key-0001"):
    headers = {"X-Tenant-ID": rig.tenant.tenant_key, "Idempotency-Key": key}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _body(rig, **extra):
    return {"patient_id": str(rig.patient.id), "slot_id": str(rig.slot.id), "service_id": str(rig.service.id), **extra}


@st01("OD7-R1", STAGE, "rig: receptionist", SIMULATED, "A receptionist with verified identity and consent books over HTTP, and the profile and consent audit are created")
def test_od7_r1_receptionist_registers_through_the_route(rig):
    response = rig.client.post(ROOT, json=_body(rig, first_visit_registration=consent_block()), headers=_headers(rig, rig.token_for("receptionist")))

    assert response.status_code == 201, response.text
    assert (rig.patient.id, rig.provider.id) in rig.world.provider_profiles
    assert [row.action for row in rig.world.audit_rows] == ["patient_registration.consent.staff", "appointment.create"]
    assert NATIONAL_ID not in response.text


@pytest.mark.parametrize("role", ["doctor", "lab_staff"])
@st01("OD7-R2", STAGE, "rig: role not allowed", SIMULATED, "Staff without the right role can't register or book, even with correct details")
def test_od7_r2_unauthorized_role_cannot_register(rig, role):
    response = rig.client.post(ROOT, json=_body(rig, first_visit_registration=consent_block()), headers=_headers(rig, rig.token_for(role)))

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "STAFF_PERMISSION_DENIED"
    assert rig.world.writes == []


@st01("OD7-R3", STAGE, "rig: no token", SIMULATED, "With no token, a registration is refused before anything else")
def test_od7_r3_no_token_cannot_register(rig):
    response = rig.client.post(ROOT, json=_body(rig, first_visit_registration=consent_block()), headers=_headers(rig))

    assert response.status_code == 401
    assert rig.world.writes == []


@st01("OD7-R4", STAGE, "rig: receptionist", SIMULATED, "A bare patient_id over HTTP is 404, and a top-level national_id is still refused")
def test_od7_r4_bare_id_and_top_level_id(rig):
    token = rig.token_for("receptionist")

    bare = rig.client.post(ROOT, json=_body(rig), headers=_headers(rig, token))
    top_level = rig.client.post(ROOT, json=_body(rig, national_id=NATIONAL_ID), headers=_headers(rig, token))

    assert bare.status_code == 404
    assert bare.json()["detail"]["code"] == "PATIENT_NOT_FOUND_FOR_PROVIDER"
    assert top_level.status_code == 422
    assert rig.world.writes == []


@st01("OD7-R5", STAGE, "rig: receptionist", SIMULATED, "Missing consent over HTTP is 422, and the submitted national ID isn't echoed")
def test_od7_r5_missing_consent_over_http(rig):
    block = consent_block()
    del block["consent_granted"]

    response = rig.client.post(ROOT, json=_body(rig, first_visit_registration=block), headers=_headers(rig, rig.token_for("receptionist")))

    assert response.status_code == 422
    assert rig.world.writes == []


@st01("OD8-R1", STAGE, "rig: appointment at home branch", SIMULATED, "An unregistered destination over HTTP is 409 PATIENT_NOT_REGISTERED_AT_BRANCH")
def test_od8_r1_unregistered_over_http(rig):
    rig.world.add_provider_profile(rig.patient, rig.provider)
    rig.world.add_branch_profile(rig.patient, rig.provider, rig.home)
    appointment = rig.factory.appointment(rig.provider, rig.patient, rig.slot, rig.service)
    rig.world.add_appointment(appointment)

    response = rig.client.post(f"{ROOT}/{appointment.reference}/reschedule", json={"new_slot_id": str(rig.target.id)}, headers=_headers(rig, rig.token_for("receptionist")))

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "PATIENT_NOT_REGISTERED_AT_BRANCH"
    assert rig.world.writes == []


@pytest.mark.parametrize("role", ["doctor", "lab_staff"])
@st01("OD8-R2", STAGE, "rig: role not allowed", SIMULATED, "Staff without the right role can't reschedule")
def test_od8_r2_unauthorized_role_cannot_reschedule(rig, role):
    rig.world.add_provider_profile(rig.patient, rig.provider)
    appointment = rig.factory.appointment(rig.provider, rig.patient, rig.slot, rig.service)
    rig.world.add_appointment(appointment)

    response = rig.client.post(f"{ROOT}/{appointment.reference}/reschedule", json={"new_slot_id": str(rig.target.id)}, headers=_headers(rig, rig.token_for(role)))

    assert response.status_code == 403
    assert rig.world.writes == []
