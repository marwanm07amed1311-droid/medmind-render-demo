"""Q4 and Q12: every AI-facing patient route hands off, before reading any patient record.

SIMULATED. The real routes, the real service-token check and real tenant resolution run over fakes,
with no database. The services are fakes that fail the test if anything touches them, which is what
shows no patient record is read. A live MCP server or model wasn't used.
"""

import logging
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import dependencies as deps
from app.api.routers import appointments, diagnostics, patient_access, patients
from app.core.config import get_settings
from app.schemas.appointment import AppointmentConfirmResponse
from app.security.booking_auth import require_booking_service, require_booking_service_credential, require_confirm_credentials
from app.security.service_auth import ServiceContext, require_trusted_service
from app.security.tokens import create_access_token
from app.services.ai_chat_session_registry import AIChatSessionRegistry
from app.services.appointment_service import AppointmentService
from app.services.staff_access_service import StaffAccessService
from tests.stage0.support import HANDOFF, OTHER_NATIONAL_ID, TENANT, api, scene, use_booking_world  # noqa: F401
from tests.st01.booking_fakes import NATIONAL_ID, PHONE

REFERENCE = "APT-260828-ABC123"
BACKEND = Path(__file__).resolve().parents[2]
_ARABIC = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def _create(**extra):
    return {"national_id": NATIONAL_ID, "slot_id": str(uuid4()), "service_id": str(uuid4()), "channel": "voice", **extra}


AI_PATIENT_ROUTES = {
    "booking": ("POST", "/api/v1/appointments", _create),
    "cancel": ("POST", f"/api/v1/appointments/{REFERENCE}/cancel", lambda **e: {"national_id": NATIONAL_ID, **e}),
    "reschedule": ("POST", f"/api/v1/appointments/{REFERENCE}/reschedule", lambda **e: {"national_id": NATIONAL_ID, "new_slot_id": str(uuid4()), **e}),
    "confirm": ("POST", f"/api/v1/appointments/{REFERENCE}/confirm", lambda **e: {"national_id": NATIONAL_ID, **e}),
    "search": ("POST", "/api/v1/appointments/search-by-national-id", lambda **e: {"national_id": NATIONAL_ID, **e}),
    "appointment-lookup": ("POST", "/api/v1/appointments/lookup", lambda **e: {"national_id": NATIONAL_ID, "appointment_reference": REFERENCE, **e}),
    "resolve": ("POST", "/api/v1/patients/resolve", lambda **e: {"national_id": NATIONAL_ID, "patient_name": "Mock Patient", "phone": PHONE, "channel": "voice", **e}),
    "patients-alias": ("POST", "/api/v1/patients", lambda **e: {"national_id": NATIONAL_ID, "patient_name": "Mock Patient", "phone": PHONE, "channel": "voice", **e}),
    "patient-lookup": ("POST", "/api/v1/patients/lookup", lambda **e: {"national_id": NATIONAL_ID, **e}),
    "identity-verify": ("POST", "/api/v1/patient-identity/verify", lambda **e: {"national_id": NATIONAL_ID, "phone": PHONE, **e}),
}
IDS = list(AI_PATIENT_ROUTES)
GENERIC = {
    "required": True, "reason_category": "patient_verification_required", "next_actor": "front_desk", "booking_created": False,
    "slot_consumed_or_held": False, "registration_created": False, "consent_recorded": False,
}


class Untouchable:
    """Any use of the service fails the test: the route must not reach it."""

    def __getattr__(self, name):
        raise AssertionError(f"The route reached the service: {name}")


@pytest.fixture
def ai(api):
    api.app.dependency_overrides[deps.get_appointment_service] = lambda: Untouchable()
    api.app.dependency_overrides[deps.get_patient_service] = lambda: Untouchable()
    api.app.dependency_overrides[deps.get_staff_audit_service] = lambda: Untouchable()
    return api


def _send(ai, name, *, token=..., **extra):
    method, path, body = AI_PATIENT_ROUTES[name]
    kwargs = {} if token is ... else {"token": token}
    return ai.call(method, path, body(**extra), **kwargs)


@pytest.mark.parametrize("name", IDS)
def test_s01_every_ai_patient_route_hands_off_and_reads_nothing(ai, name):
    response = _send(ai, name)

    assert response.status_code == 409, response.text
    detail = response.json()["detail"]
    assert detail["code"] == HANDOFF
    assert detail["handoff"] == GENERIC


def test_s01_one_identical_answer_on_all_routes(ai):
    bodies = {name: _send(ai, name).json() for name in IDS}

    assert len({str(body) for body in bodies.values()}) == 1


@pytest.mark.parametrize("name", IDS)
def test_s01_the_answer_holds_no_patient_data(ai, name):
    text = _send(ai, name).text

    assert NATIONAL_ID not in text
    assert PHONE not in text
    assert REFERENCE not in text


@pytest.mark.parametrize("name", IDS)
@pytest.mark.parametrize(
    "claim",
    [
        {"identity_verified": True},
        {"patient_verified": True, "verification_method": "otp"},
        {"caller_id": PHONE},
        {"phone": PHONE, "phone_verified": True},
        {"consent_granted": True},
        {"created_by_type": "patient"},
        {"changed_by": "patient"},
    ],
    ids=["identity-flag", "verification-method", "caller-id", "phone-proof", "consent-flag", "as-patient", "changed-by-patient"],
)
def test_s01_caller_supplied_claims_cannot_bypass(ai, name, claim):
    response = _send(ai, name, **claim)

    # 422 is a validation refusal for a field a route restricts. Neither answer reaches a record.
    assert response.status_code in {409, 422}, response.text
    if response.status_code == 409:
        assert response.json()["detail"]["code"] == HANDOFF


@pytest.mark.parametrize("name", ["booking", "patient-lookup", "resolve", "search"])
@pytest.mark.parametrize("channel", ["voice", "whatsapp", "web", "mobile"])
def test_s01_no_channel_is_exempt(ai, name, channel):
    assert _send(ai, name, channel=channel).json()["detail"]["code"] == HANDOFF


@pytest.mark.parametrize("name", IDS)
@pytest.mark.parametrize("token", [None, "w" * 40], ids=["no-token", "wrong-token"])
def test_s01_a_service_token_is_still_required(ai, name, token):
    assert _send(ai, name, token=token).status_code == 401


@pytest.mark.parametrize("name, field", [("booking", "created_by_type"), ("cancel", "changed_by"), ("reschedule", "changed_by"), ("confirm", "changed_by")])
def test_s01_a_service_token_cannot_claim_to_be_staff(ai, name, field):
    response = _send(ai, name, **{field: "staff"})

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "SERVICE_CANNOT_ACT_AS_STAFF"


def test_s01_national_id_and_phone_together_prove_nothing(ai):
    # The pair the Stage 0 code accepted. The records aren't even read now.
    assert _send(ai, "resolve").json()["detail"]["code"] == HANDOFF
    assert _send(ai, "identity-verify").json()["detail"]["code"] == HANDOFF


def test_s01_eligible_patient_with_both_profiles_still_hands_off(api, scene):
    scene.world.add_provider_profile(scene.patient, scene.provider)
    scene.world.add_branch_profile(scene.patient, scene.provider, scene.branch)
    use_booking_world(api, scene.world)

    response = api.call("POST", "/api/v1/appointments", _create(slot_id=str(scene.slot.id), service_id=str(scene.service.id)))

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == HANDOFF
    assert scene.world.writes == []
    assert scene.world.session.commits == 0
    assert scene.slot.id not in scene.world.booked


def test_s02_missing_branch_gives_the_same_answer_on_the_route(api, scene):
    # Provider profile only, with no branch profile: nothing distinguishes this case.
    scene.world.add_provider_profile(scene.patient, scene.provider)
    use_booking_world(api, scene.world)

    response = api.call("POST", "/api/v1/appointments", _create(slot_id=str(scene.slot.id), service_id=str(scene.service.id)))

    assert response.json()["detail"]["handoff"] == GENERIC
    assert scene.world.branch_profiles == {}
    assert scene.world.sequences == {}
    assert scene.world.writes == []


def test_s02_inactive_branch_registration_is_not_revealed_to_ai(api, scene):
    scene.world.add_provider_profile(scene.patient, scene.provider)
    scene.world.add_branch_profile(scene.patient, scene.provider, scene.branch, active=False)
    use_booking_world(api, scene.world)

    response = api.call("POST", "/api/v1/appointments", _create(slot_id=str(scene.slot.id), service_id=str(scene.service.id)))

    assert response.json()["detail"]["handoff"] == GENERIC
    assert "INACTIVE" not in response.text
    profile = scene.world.branch_profiles[(scene.provider.id, scene.branch.id, scene.patient.id)]
    assert profile["is_active"] is False


def test_s01_the_handoff_counts_for_analytics_with_no_patient_data(api):
    # What the real service would record. It's a counter row, not a patient or booking change.
    class CountingService(AppointmentService):
        def __init__(self):
            self.attempts = []

        def record_booking_attempt(self, **values):
            self.attempts.append(values)

    service = CountingService()
    api.app.dependency_overrides[deps.get_appointment_service] = lambda: service

    response = api.call("POST", "/api/v1/appointments", _create())

    assert response.status_code == 409
    (attempt,) = service.attempts
    assert set(attempt) == {"provider_id", "channel", "outcome", "error_code"}
    assert (attempt["outcome"], attempt["error_code"]) == ("failed", HANDOFF)


# ---------------------------------------------------------------- lookup paths (S03)


@pytest.mark.parametrize("national_id", [NATIONAL_ID, OTHER_NATIONAL_ID, NATIONAL_ID.translate(_ARABIC)], ids=["known", "unknown", "arabic-digits"])
@pytest.mark.parametrize("name", ["patient-lookup", "resolve", "identity-verify", "search", "appointment-lookup"])
def test_s03_lookup_answers_alike_for_any_national_id(ai, name, national_id):
    ai.records.add(SimpleNamespace(id=uuid4(), national_id_hash="x", is_active=True), ai.provider.id)
    method, path, body = AI_PATIENT_ROUTES[name]
    payload = {**body(), "national_id": national_id}

    response = ai.call(method, path, payload)

    assert response.status_code == 409
    assert response.json()["detail"]["handoff"] == GENERIC
    assert national_id not in response.text


def test_s03_a_malformed_id_shows_only_that_it_is_malformed(ai):
    response = ai.call("POST", "/api/v1/patients/lookup", {"national_id": "123"})

    assert response.status_code == 422
    assert "123" not in str(response.json().get("detail", [{}])[0].get("msg", ""))


def test_s03_no_raw_id_in_logs_or_output(ai, caplog, capsys):
    caplog.set_level(logging.DEBUG)

    for name in IDS:
        _send(ai, name)

    captured = capsys.readouterr()
    for text in (caplog.text, captured.out, captured.err):
        assert NATIONAL_ID not in text
        assert PHONE not in text


# ---------------------------------------------------------------- completeness


def _guarded_paths(router):
    wanted = {require_booking_service, require_booking_service_credential, require_confirm_credentials}

    def calls(dependant):
        for item in dependant.dependencies:
            yield item.call
            yield from calls(item)

    return {route.path for route in router.routes if wanted & set(calls(route.dependant))}


def test_s01_the_service_credential_guards_only_the_listed_routes():
    # A new route using this credential fails here until someone classifies it.
    assert _guarded_paths(appointments.router) == {
        "/appointments", "/appointments/{appointment_reference}/cancel", "/appointments/{appointment_reference}/confirm",
        "/appointments/{appointment_reference}/reschedule", "/appointments/search-by-national-id", "/appointments/lookup",
    }
    assert _guarded_paths(patients.router) == {"/patients", "/patients/resolve", "/patients/lookup", "/patients/{patient_id}/profile"}
    assert _guarded_paths(patient_access.identity_router) == {"/patient-identity/verify"}


def test_s01_no_other_router_uses_the_service_credential():
    users = {
        path.name
        for path in (BACKEND / "app" / "api" / "routers").glob("*.py")
        if "require_booking_service" in path.read_text(encoding="utf-8") or "require_confirm_credentials" in path.read_text(encoding="utf-8")
    }

    assert users == {"appointments.py", "patients.py", "patient_access.py"}


# ---------------------------------------------------------------- staff are unchanged


def test_s05_staff_can_still_confirm_with_their_own_token(monkeypatch):
    monkeypatch.setenv("JWT_SECRET_KEY", "m" * 48)
    monkeypatch.setenv("MEDMIND_SERVICE_CREDENTIALS", f"mcp_server={'s' * 40}@{TENANT}")
    get_settings.cache_clear()
    provider = SimpleNamespace(id=uuid4(), tenant_key=TENANT, timezone="Africa/Cairo")
    user_id, membership_id = uuid4(), uuid4()
    membership = SimpleNamespace(id=membership_id, user_id=user_id, provider_id=provider.id, role="receptionist", doctor_id=None, is_active=True)

    class Repository:
        session = SimpleNamespace(get=lambda _model, _id: membership)

        def get_active_user_by_id(self, *, user_id):
            return SimpleNamespace(id=user_id, is_active=True)

        def get_active_membership_by_identity(self, **_):
            return membership

    calls = []

    class Service:
        def confirm_booking(self, **kwargs):
            calls.append(kwargs)
            return AppointmentConfirmResponse(appointment_reference=REFERENCE, previous_status="pending", status="confirmed", confirmed_at="2099-01-01T00:00:00+00:00")

    app = FastAPI()
    app.include_router(appointments.router, prefix="/api/v1")
    app.dependency_overrides[deps.get_catalog_service] = lambda: SimpleNamespace(get_provider=lambda _key: provider)
    app.dependency_overrides[deps.get_staff_access_service] = lambda: StaffAccessService(Repository())
    app.dependency_overrides[deps.get_appointment_service] = Service
    app.dependency_overrides[deps.get_staff_audit_service] = lambda: SimpleNamespace(write_hook=lambda **_: (lambda *_a: None))
    token = create_access_token(user_id=user_id, membership_id=membership_id, provider_id=provider.id)

    response = TestClient(app).post(
        f"/api/v1/appointments/{REFERENCE}/confirm", json={"national_id": NATIONAL_ID},
        headers={"X-Tenant-ID": TENANT, "Authorization": f"Bearer {token}"},
    )

    get_settings.cache_clear()
    assert response.status_code == 200, response.text
    assert calls and calls[0]["data"].changed_by == "staff"


# ---------------------------------------------------------------- diagnostic attachments


class FakeStore:
    max_upload_bytes = 1024

    def __init__(self):
        self.calls = []

    def store(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            attachment_id="a" * 32, content_type="image/jpeg", size_bytes=4, session_id=kwargs["session_id"],
            original_filename="xray.jpg", provider_id=kwargs["provider_id"], patient_id=None, encounter_id=None,
            expires_at="2099-01-01T00:00:00+00:00", created_at="2099-01-01T00:00:00+00:00", sha256="0" * 64,
        )


class FakeBinding:
    def __init__(self):
        self.calls = []

    def resolve(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(patient_id=None, encounter_id=None)


@pytest.fixture
def uploads():
    provider_id, store, binding = uuid4(), FakeStore(), FakeBinding()
    app = FastAPI()
    app.include_router(diagnostics.router, prefix="/api/v1")
    app.dependency_overrides[deps.get_current_provider] = lambda: SimpleNamespace(id=provider_id, tenant_key=TENANT)
    app.dependency_overrides[deps.get_diagnostic_attachment_service] = lambda: store
    app.dependency_overrides[deps.get_diagnostic_attachment_binding_service] = lambda: binding
    app.dependency_overrides[require_trusted_service] = lambda: ServiceContext(name="test_gateway", allowed_tenants=frozenset({TENANT}))
    sessions = AIChatSessionRegistry(idle_timeout_seconds=3600)
    app.state.ai_chat_session_registry = sessions
    session_id = sessions.create(provider_id=provider_id, service_name="test_gateway", channel="web").session_id
    client = TestClient(app)

    def send(**form):
        data = {"session_id": form.pop("session_id", session_id), **{key: str(value) for key, value in form.items()}}
        return client.post("/api/v1/diagnostics/attachments", data=data, files={"file": ("xray.jpg", b"fake", "image/jpeg")})

    return SimpleNamespace(send=send, store=store, binding=binding)


@pytest.mark.parametrize(
    "form",
    [
        {"patient_id": uuid4(), "national_id": NATIONAL_ID},
        {"patient_id": uuid4(), "national_id": OTHER_NATIONAL_ID},
        {"patient_id": uuid4()},
        {"national_id": NATIONAL_ID},
        {"patient_id": uuid4(), "encounter_id": uuid4(), "national_id": NATIONAL_ID},
        {"encounter_id": uuid4()},
    ],
    ids=["matching-pair", "other-id", "no-id", "id-alone", "with-encounter", "encounter-alone"],
)
def test_s01_gateway_upload_cannot_bind_to_a_patient(uploads, form):
    response = uploads.send(**form)

    assert response.status_code == 409
    assert response.json()["detail"]["handoff"] == GENERIC
    assert uploads.store.calls == []
    assert uploads.binding.calls == []
    assert NATIONAL_ID not in response.text


def test_s01_an_unknown_session_is_refused_first(uploads):
    assert uploads.send(session_id="no-such-session", patient_id=uuid4()).status_code == 404
    assert uploads.store.calls == []


def test_s05_an_unbound_upload_still_reaches_storage(uploads):
    uploads.send()

    assert len(uploads.store.calls) == 1
    assert uploads.store.calls[0]["patient_id"] is None
