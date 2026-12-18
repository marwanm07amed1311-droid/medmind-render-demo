"""HTTP contracts of the AI-facing booking and patient routes (API coverage audit, package 2).

Owner decision Q4: these routes hand off to the Front Desk, so a successful response is no longer
part of their contract. What remains to check: request validation, the Idempotency-Key header, tenant
resolution, and that no service is reached. Authentication has its own tests. Services are fakes that
fail if touched; no database, network or AI. All tokens, IDs and names are fake.
"""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import dependencies as deps
from app.api.routers import appointments, patients
from app.core.config import get_settings
from app.security.service_auth import SERVICE_TOKEN_HEADER

MCP_TOKEN = "mcp-server-test-token-0123456789abcdef0123"
NATIONAL_ID = "29001011234567"  # synthetic
REFERENCE = "APT-260828-ABC123"
HANDOFF = "FRONT_DESK_HANDOFF_REQUIRED"

PROVIDER_A = SimpleNamespace(id=uuid4(), tenant_key="clinic-001", timezone="Africa/Cairo", org_type="clinic")
PROVIDER_B = SimpleNamespace(id=uuid4(), tenant_key="clinic-002", timezone="Asia/Riyadh", org_type="clinic")


class FakeCatalog:
    def get_provider(self, tenant_key):
        return {"clinic-001": PROVIDER_A, "clinic-002": PROVIDER_B}.get(tenant_key)


class Untouchable:
    def __getattr__(self, name):
        raise AssertionError(f"The route reached the service: {name}")


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("MEDMIND_SERVICE_CREDENTIALS", f"mcp_server={MCP_TOKEN}@clinic-001,clinic-002")
    monkeypatch.setenv("BOOKING_SERVICE_AUTH_MODE", "enforce")
    get_settings.cache_clear()

    app = FastAPI()
    for router in (appointments.router, patients.router):
        app.include_router(router, prefix="/api/v1")
    app.dependency_overrides[deps.get_catalog_service] = lambda: FakeCatalog()
    app.dependency_overrides[deps.get_appointment_service] = lambda: Untouchable()
    app.dependency_overrides[deps.get_patient_service] = lambda: Untouchable()
    app.dependency_overrides[deps.get_staff_audit_service] = lambda: Untouchable()
    client = TestClient(app)

    def call(method, path, body=None, *, tenant="clinic-001", key=None):
        headers = {"X-Tenant-ID": tenant, SERVICE_TOKEN_HEADER: MCP_TOKEN}
        if key is not None:
            headers["Idempotency-Key"] = key
        return client.request(method, path, headers=headers, json=body)

    yield SimpleNamespace(call=call)
    get_settings.cache_clear()


CREATE = ("POST", "/api/v1/appointments")
CANCEL = ("POST", f"/api/v1/appointments/{REFERENCE}/cancel")
RESCHEDULE = ("POST", f"/api/v1/appointments/{REFERENCE}/reschedule")
CONFIRM = ("POST", f"/api/v1/appointments/{REFERENCE}/confirm")
LOOKUP = ("POST", "/api/v1/appointments/lookup")
SEARCH = ("POST", "/api/v1/appointments/search-by-national-id")
RESOLVE = ("POST", "/api/v1/patients/resolve")


def _create_body(**overrides):
    return {"national_id": NATIONAL_ID, "slot_id": str(uuid4()), "service_id": str(uuid4()), "channel": "voice", **overrides}


VALID = {
    CREATE: _create_body,
    CANCEL: lambda **o: {"national_id": NATIONAL_ID, **o},
    RESCHEDULE: lambda **o: {"national_id": NATIONAL_ID, "new_slot_id": str(uuid4()), **o},
    CONFIRM: lambda **o: {"national_id": NATIONAL_ID, **o},
    LOOKUP: lambda **o: {"national_id": NATIONAL_ID, "appointment_reference": REFERENCE, **o},
    SEARCH: lambda **o: {"national_id": NATIONAL_ID, **o},
    RESOLVE: lambda **o: {"national_id": NATIONAL_ID, "patient_name": "Test Patient", "phone": "+20100000000", "channel": "voice", **o},
}
ALL_ROUTES = list(VALID)


def _code(response):
    return response.json()["detail"]["code"]


@pytest.mark.parametrize("route", ALL_ROUTES)
@pytest.mark.parametrize("tenant", ["clinic-001", "clinic-002"])
def test_a_valid_request_hands_off_and_echoes_nothing(api, route, tenant):
    response = api.call(*route, VALID[route](), tenant=tenant)

    assert response.status_code == 409
    assert _code(response) == HANDOFF
    assert NATIONAL_ID not in response.text


@pytest.mark.parametrize("route", [CREATE, CANCEL, RESCHEDULE])
@pytest.mark.parametrize("key", ["short", "x" * 129])
def test_idempotency_key_length_is_validated(api, route, key):
    assert api.call(*route, VALID[route](), key=key).status_code == 422


@pytest.mark.parametrize("route", [CREATE, CANCEL, RESCHEDULE])
@pytest.mark.parametrize("key", ["k" * 8, "k" * 128])
def test_idempotency_key_length_bounds_are_inclusive(api, route, key):
    assert api.call(*route, VALID[route](), key=key).status_code == 409


@pytest.mark.parametrize("route", [CONFIRM, LOOKUP, SEARCH, RESOLVE])
def test_routes_without_idempotency_ignore_the_header(api, route):
    assert api.call(*route, VALID[route](), key="short").status_code == 409


@pytest.mark.parametrize("route", ALL_ROUTES)
@pytest.mark.parametrize("national_id", [None, "", "2900101123456", "290010112345678"])
def test_every_route_requires_a_14_character_national_id(api, route, national_id):
    body = VALID[route]()
    if national_id is None:
        body.pop("national_id")
    else:
        body["national_id"] = national_id

    assert api.call(*route, body).status_code == 422


@pytest.mark.parametrize(
    "route, overrides",
    [
        (CREATE, {"slot_id": "not-a-uuid"}),
        (CREATE, {"service_id": None}),
        (CREATE, {"channel": "sms"}),
        (CREATE, {"notes": "x" * 2001}),
        (CREATE, {"created_by_type": "doctor"}),
        (CREATE, {"created_by_reference": "x" * 101}),
        (CANCEL, {"reason": "x" * 501}),
        (CANCEL, {"changed_by": "robot"}),
        (CANCEL, {"actor_reference": "x" * 101}),
        (RESCHEDULE, {"new_slot_id": "not-a-uuid"}),
        (RESCHEDULE, {"new_slot_id": None}),
        (RESCHEDULE, {"reason": "x" * 501}),
        (CONFIRM, {"changed_by": "robot"}),
        (LOOKUP, {"appointment_reference": "APT1"}),
        (LOOKUP, {"appointment_reference": "A" * 41}),
        (SEARCH, {"limit": 0}),
        (SEARCH, {"limit": 101}),
        (RESOLVE, {"patient_name": "X"}),
        (RESOLVE, {"phone": "1234567"}),
        (RESOLVE, {"channel": "sms"}),
        (RESOLVE, {"preferred_language": "fr"}),
    ],
)
def test_invalid_fields_are_rejected(api, route, overrides):
    body = VALID[route]()
    for key, value in overrides.items():
        if value is None:
            body.pop(key, None)
        else:
            body[key] = value

    assert api.call(*route, body).status_code == 422


@pytest.mark.parametrize("route", ALL_ROUTES)
def test_a_malformed_json_body_is_422(api, route):
    assert api.call(*route, None).status_code == 422


@pytest.mark.parametrize("route", ALL_ROUTES)
def test_an_unknown_tenant_is_404_before_anything_else(api, route):
    # The token is valid and checked first; then the tenant lookup finds nothing.
    response = api.call(*route, VALID[route](), tenant="no-such-clinic")

    assert response.status_code == 404
    assert _code(response) == "PROVIDER_NOT_FOUND"
