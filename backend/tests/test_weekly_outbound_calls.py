"""Outbound calls: consent gate, idempotency, claim, status events, retries.

Real services and routers over an in-memory SQLite copy of the ORM models
(tests/weekly_sqlite.py). No SQL Server, no network, no phone call is placed.
"""

from datetime import datetime, time, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.api.routers import outbound_calls, patient_consents
from app.models import (
    OutboundCall,
    OutboundCallAttempt,
    OutboundCallEvent,
    PatientCommunicationPreference,
    StaffAuditLog,
)
from app.schemas.outbound_call import OutboundCallEventIn
from app.services.outbound_call_service import apply_call_event, in_quiet_hours
from tests.weekly_sqlite import (
    add_patient,
    add_provider,
    build_client,
    gateway_headers,
    make_session_factory,
    set_service_env,
    staff_context,
    MCP_TOKEN,
)

ROUTERS = (outbound_calls.router, patient_consents.router)


@pytest.fixture()
def world(monkeypatch):
    engine, factory = make_session_factory()
    set_service_env(monkeypatch, "clinic-001")

    with factory() as session:
        provider = add_provider(session, tenant_key="clinic-001")
        other = add_provider(session, tenant_key="clinic-002")
        patient = add_patient(session, provider)
        stranger = add_patient(session, other)  # a patient of ANOTHER provider
        provider = SimpleNamespace(id=provider.id, tenant_key="clinic-001", timezone="Africa/Cairo")
        other = SimpleNamespace(id=other.id, tenant_key="clinic-002", timezone="Africa/Cairo")

    admin = staff_context(SimpleNamespace(id=provider.id))
    client = build_client(factory, ROUTERS, provider=provider, staff=admin)
    return SimpleNamespace(
        factory=factory, provider=provider, other=other, patient=patient, stranger=stranger,
        admin=admin, client=client,
    )


def grant(world, patient_id=None, status="granted"):
    response = world.client.put(
        f"/api/v1/staff/patients/{patient_id or world.patient.id}/call-consent",
        json={"status": status},
    )
    assert response.status_code == 200, response.text
    return response.json()


def create_call(world, **overrides):
    body = {"patient_id": str(world.patient.id), "purpose": "test", **overrides}
    headers = overrides.pop("headers", None) or {}
    return world.client.post("/api/v1/outbound-calls", json=body, headers=headers)


# ------------------------------------------------------------------ pure logic


def _pref(start, end):
    return PatientCommunicationPreference(quiet_hours_start=start, quiet_hours_end=end)


def test_quiet_hours_same_day_window():
    when = datetime(2026, 10, 30, 10, 0, tzinfo=timezone.utc)  # 12:00 in Cairo (UTC+2, after DST end)
    assert in_quiet_hours(_pref(time(11, 0), time(13, 0)), when, "Africa/Cairo")
    assert not in_quiet_hours(_pref(time(13, 0), time(15, 0)), when, "Africa/Cairo")


def test_quiet_hours_window_crossing_midnight():
    pref = _pref(time(22, 0), time(7, 0))
    assert in_quiet_hours(pref, datetime(2026, 10, 30, 21, 30, tzinfo=timezone.utc), "Africa/Cairo")  # 23:30
    assert in_quiet_hours(pref, datetime(2026, 10, 30, 3, 0, tzinfo=timezone.utc), "Africa/Cairo")  # 05:00
    assert not in_quiet_hours(pref, datetime(2026, 10, 30, 12, 0, tzinfo=timezone.utc), "Africa/Cairo")  # 14:00


def test_no_preference_or_empty_window_never_blocks():
    when = datetime(2026, 10, 30, 12, 0, tzinfo=timezone.utc)
    assert not in_quiet_hours(None, when, "Africa/Cairo")
    assert not in_quiet_hours(_pref(None, None), when, "Africa/Cairo")
    assert not in_quiet_hours(_pref(time(9, 0), time(9, 0)), when, "Africa/Cairo")


def _event(kind, attempt=1, **extra):
    return OutboundCallEventIn(
        event_id=f"evt-{uuid4().hex[:12]}", call_id=uuid4(), attempt_number=attempt,
        event_type=kind, occurred_at=datetime.now(timezone.utc), **extra,
    )


def _live_call(attempts_used=1, max_attempts=3, status="dialing"):
    call = SimpleNamespace(
        status=status, attempt_count=attempts_used, max_attempts=max_attempts, outcome=None,
        last_error_code=None, scheduled_for=None, completed_at=None, updated_at=None, external_call_id=None,
    )
    attempt = SimpleNamespace(status="dialing", ended_at=None, duration_seconds=None, error_code=None)
    return call, attempt


def test_event_state_machine_happy_path():
    call, attempt = _live_call()
    now = datetime.now(timezone.utc)

    assert apply_call_event(call, attempt, _event("ringing"), now=now, retry_minutes=30)
    assert (call.status, attempt.status) == ("ringing", "ringing")

    assert apply_call_event(call, attempt, _event("answered"), now=now, retry_minutes=30)
    assert call.status == "in_progress"

    assert apply_call_event(call, attempt, _event("completed", duration_seconds=42), now=now, retry_minutes=30)
    assert (call.status, call.outcome, attempt.duration_seconds) == ("completed", "answered", 42)
    assert call.completed_at == now


def test_failure_with_attempts_left_requeues_with_backoff():
    call, attempt = _live_call(attempts_used=1, max_attempts=3)
    now = datetime(2026, 10, 30, 9, 0, tzinfo=timezone.utc)

    assert apply_call_event(call, attempt, _event("no_answer"), now=now, retry_minutes=30)

    assert call.status == "queued"
    assert call.scheduled_for == now + timedelta(minutes=30)
    assert call.completed_at is None
    assert attempt.status == "no_answer"


def test_failure_on_the_last_attempt_is_terminal():
    call, attempt = _live_call(attempts_used=3, max_attempts=3)

    assert apply_call_event(call, attempt, _event("busy", attempt=3), now=datetime.now(timezone.utc), retry_minutes=30)

    assert (call.status, call.outcome) == ("busy", "busy")
    assert call.completed_at is not None


@pytest.mark.parametrize("terminal", ["completed", "failed", "no_answer", "busy", "cancelled"])
def test_a_finished_call_is_never_changed_again(terminal):
    call, attempt = _live_call(status=terminal)

    assert not apply_call_event(call, attempt, _event("answered"), now=datetime.now(timezone.utc), retry_minutes=30)
    assert call.status == terminal


def test_a_late_event_for_an_older_attempt_is_ignored():
    call, attempt = _live_call(attempts_used=2)

    assert not apply_call_event(call, attempt, _event("failed", attempt=1), now=datetime.now(timezone.utc), retry_minutes=30)
    assert call.status == "dialing"


# ---------------------------------------------------------- consent and creation


def test_call_without_consent_is_refused_and_nothing_is_stored(world):
    response = create_call(world)

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "CONSENT_REQUIRED"
    with world.factory() as session:
        assert session.query(OutboundCall).count() == 0


def test_revoked_consent_is_refused(world):
    grant(world)
    grant(world, status="revoked")

    response = create_call(world)

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "CONSENT_REQUIRED"


def test_voice_calls_turned_off_by_the_patient_are_refused(world):
    grant(world)
    world.client.put(
        f"/api/v1/staff/patients/{world.patient.id}/communication-preferences",
        json={"allow_voice_calls": False},
    )

    response = create_call(world)

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "CONTACT_PREFERENCE_BLOCKED"


def test_a_call_inside_quiet_hours_is_refused(world):
    grant(world)
    world.client.put(
        f"/api/v1/staff/patients/{world.patient.id}/communication-preferences",
        json={"allow_voice_calls": True, "quiet_hours_start": "00:00:00", "quiet_hours_end": "23:59:59"},
    )

    response = create_call(world)

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "QUIET_HOURS"


def test_consented_call_is_queued_and_returned_without_phone(world):
    grant(world)

    response = create_call(world)

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "queued"
    assert body["patient_id"] == str(world.patient.id)
    assert body["attempt_count"] == 0 and body["attempts"] == []
    assert "phone" not in response.text and world.patient.phone not in response.text


def test_creating_a_call_is_audited_with_the_patient(world):
    grant(world)
    call_id = create_call(world).json()["id"]

    with world.factory() as session:
        row = session.query(StaffAuditLog).filter_by(action="outbound_call.create").one()

    assert row.resource_id == call_id
    assert row.patient_id == world.patient.id
    assert row.user_id == world.admin.user_id


def test_a_patient_of_another_provider_looks_unknown(world):
    grant(world)

    response = world.client.post(
        "/api/v1/outbound-calls", json={"patient_id": str(world.stranger.id), "purpose": "test"}
    )

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "PATIENT_NOT_FOUND"


def test_consent_for_another_providers_patient_is_404_too(world):
    response = world.client.put(
        f"/api/v1/staff/patients/{world.stranger.id}/call-consent", json={"status": "granted"}
    )
    assert response.status_code == 404


def test_unknown_appointment_is_404(world):
    grant(world)

    response = create_call(world, appointment_id=str(uuid4()))

    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "APPOINTMENT_NOT_FOUND"


def test_idempotency_key_replays_the_same_call(world):
    grant(world)
    headers = {"Idempotency-Key": "key-12345678"}

    first = world.client.post("/api/v1/outbound-calls", json={"patient_id": str(world.patient.id), "purpose": "test"}, headers=headers)
    again = world.client.post("/api/v1/outbound-calls", json={"patient_id": str(world.patient.id), "purpose": "test"}, headers=headers)

    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json()["id"] == again.json()["id"]
    with world.factory() as session:
        assert session.query(OutboundCall).count() == 1


def test_idempotency_key_with_different_data_is_409(world):
    grant(world)
    headers = {"Idempotency-Key": "key-12345678"}
    world.client.post("/api/v1/outbound-calls", json={"patient_id": str(world.patient.id), "purpose": "test"}, headers=headers)

    response = world.client.post(
        "/api/v1/outbound-calls", json={"patient_id": str(world.patient.id), "purpose": "follow_up"}, headers=headers
    )

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "IDEMPOTENCY_CONFLICT"


def test_naive_scheduled_time_is_rejected(world):
    grant(world)

    response = create_call(world, scheduled_for="2026-11-01T10:00:00")

    assert response.status_code == 422


# ------------------------------------------------------------------ read / cancel


def test_get_returns_the_call_and_is_provider_scoped(world, monkeypatch):
    grant(world)
    call_id = create_call(world).json()["id"]

    assert world.client.get(f"/api/v1/outbound-calls/{call_id}").json()["id"] == call_id

    # The same call asked through ANOTHER provider's tenant is not found.
    other_client = build_client(world.factory, ROUTERS, provider=world.other, staff=staff_context(world.other))
    denied = other_client.get(f"/api/v1/outbound-calls/{call_id}")
    assert denied.status_code == 404
    assert denied.json()["detail"]["code"] == "OUTBOUND_CALL_NOT_FOUND"
    assert other_client.post(f"/api/v1/outbound-calls/{call_id}/cancel").status_code == 404


def test_cancel_a_queued_call_then_it_cannot_be_claimed(world):
    grant(world)
    call_id = create_call(world).json()["id"]

    cancelled = world.client.post(f"/api/v1/outbound-calls/{call_id}/cancel")
    claim = world.client.post("/api/v1/outbound-calls/claim", json={"limit": 5}, headers=gateway_headers())

    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"
    assert claim.json() == {"calls": []}
    assert world.client.post(f"/api/v1/outbound-calls/{call_id}/cancel").status_code == 200  # harmless twice


# ------------------------------------------------------------------ roles and auth


@pytest.mark.parametrize("role", ["doctor", "lab_staff"])
def test_clinical_roles_cannot_create_read_or_cancel_calls(world, role):
    client = build_client(world.factory, ROUTERS, provider=world.provider, staff=staff_context(world.provider, role))

    for method, path, body in [
        ("post", "/api/v1/outbound-calls", {"patient_id": str(world.patient.id), "purpose": "test"}),
        ("get", f"/api/v1/outbound-calls/{uuid4()}", None),
        ("post", f"/api/v1/outbound-calls/{uuid4()}/cancel", None),
        ("put", f"/api/v1/staff/patients/{world.patient.id}/call-consent", {"status": "granted"}),
    ]:
        response = getattr(client, method)(path, **({"json": body} if body else {}))
        assert response.status_code == 403, path
        assert response.json()["detail"]["code"] == "STAFF_PERMISSION_DENIED"


def test_staff_routes_without_a_token_are_401(world):
    client = build_client(world.factory, ROUTERS, provider=world.provider, staff=None)

    response = client.post("/api/v1/outbound-calls", json={"patient_id": str(world.patient.id), "purpose": "test"})

    assert response.status_code == 401


@pytest.mark.parametrize("path,body", [
    ("/api/v1/outbound-calls/claim", {"limit": 1}),
    ("/api/v1/outbound-calls/events", None),
])
def test_gateway_routes_need_a_valid_gateway_token(world, path, body):
    body = body or {
        "event_id": "evt-12345678", "call_id": str(uuid4()), "attempt_number": 1,
        "event_type": "ringing", "occurred_at": "2026-10-30T10:00:00+00:00",
    }

    assert world.client.post(path, json=body).status_code == 401
    assert world.client.post(path, json=body, headers=gateway_headers("x" * 40)).status_code == 401
    # The booking-only MCP credential is refused on gateway routes.
    denied = world.client.post(path, json=body, headers=gateway_headers(MCP_TOKEN))
    assert denied.status_code == 403
    assert denied.json()["detail"]["code"] == "SERVICE_NOT_ALLOWED"


def test_gateway_token_not_allowed_for_the_tenant_is_403(world, monkeypatch):
    set_service_env(monkeypatch, "some-other-tenant")

    response = world.client.post("/api/v1/outbound-calls/claim", json={"limit": 1}, headers=gateway_headers())

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "SERVICE_TENANT_NOT_ALLOWED"


# ------------------------------------------------------------- claim and events


def _event_body(call_id, kind, attempt=1, event_id=None, **extra):
    return {
        "event_id": event_id or f"evt-{uuid4().hex[:12]}", "call_id": call_id, "attempt_number": attempt,
        "event_type": kind, "occurred_at": datetime.now(timezone.utc).isoformat(), **extra,
    }


def claim(world, limit=5):
    return world.client.post("/api/v1/outbound-calls/claim", json={"limit": limit}, headers=gateway_headers())


def post_event(world, body):
    return world.client.post("/api/v1/outbound-calls/events", json=body, headers=gateway_headers())


def test_the_gateway_claims_a_due_call_once_and_gets_the_phone(world):
    grant(world)
    call_id = create_call(world).json()["id"]

    first = claim(world)
    second = claim(world)

    calls = first.json()["calls"]
    assert len(calls) == 1
    assert calls[0]["call_id"] == call_id and calls[0]["attempt_number"] == 1
    assert calls[0]["recipient_phone"] == world.patient.phone
    assert second.json() == {"calls": []}  # claimed jobs are not handed out twice

    tracked = world.client.get(f"/api/v1/outbound-calls/{call_id}").json()
    assert tracked["status"] == "dialing" and tracked["attempt_count"] == 1
    assert [a["status"] for a in tracked["attempts"]] == ["dialing"]


def test_a_call_scheduled_in_the_future_is_not_claimed_yet(world):
    grant(world)
    later = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    create_call(world, scheduled_for=later)

    assert claim(world).json() == {"calls": []}


def test_consent_revoked_after_queueing_cancels_the_call_at_claim_time(world):
    grant(world)
    call_id = create_call(world).json()["id"]
    grant(world, status="revoked")

    assert claim(world).json() == {"calls": []}

    tracked = world.client.get(f"/api/v1/outbound-calls/{call_id}").json()
    assert tracked["status"] == "cancelled" and tracked["last_error_code"] == "CONSENT_REQUIRED"


def test_gateway_only_sees_its_own_tenants_calls(world):
    grant(world)
    create_call(world)
    other_client = build_client(world.factory, ROUTERS, provider=world.other, staff=staff_context(world.other))

    # voice_gateway is only allowed for clinic-001, so clinic-002 is refused outright.
    response = other_client.post("/api/v1/outbound-calls/claim", json={"limit": 5}, headers=gateway_headers())

    assert response.status_code == 403


def test_full_call_lifecycle_through_events(world):
    grant(world)
    call_id = create_call(world).json()["id"]
    claim(world)

    assert post_event(world, _event_body(call_id, "ringing")).json()["call_status"] == "ringing"
    assert post_event(world, _event_body(call_id, "answered")).json()["call_status"] == "in_progress"
    done = post_event(world, _event_body(call_id, "completed", duration_seconds=61, external_call_id="ast-1"))

    assert done.status_code == 200
    assert done.json() == {"accepted": True, "duplicate": False, "applied": True, "call_status": "completed"}
    tracked = world.client.get(f"/api/v1/outbound-calls/{call_id}").json()
    assert tracked["status"] == "completed" and tracked["outcome"] == "answered"
    assert tracked["attempts"][0]["duration_seconds"] == 61
    assert tracked["completed_at"] is not None


def test_the_same_event_id_is_deduplicated(world):
    grant(world)
    call_id = create_call(world).json()["id"]
    claim(world)
    body = _event_body(call_id, "ringing", event_id="evt-same-0001")

    first = post_event(world, body)
    again = post_event(world, body)

    assert first.json()["duplicate"] is False and first.json()["applied"] is True
    assert again.status_code == 200 and again.json()["duplicate"] is True and again.json()["applied"] is False
    with world.factory() as session:
        assert session.query(OutboundCallEvent).count() == 1


def test_failure_requeues_then_second_claim_is_attempt_two(world):
    grant(world)
    call_id = create_call(world, max_attempts=2).json()["id"]
    claim(world)

    failed = post_event(world, _event_body(call_id, "no_answer"))
    assert failed.json()["call_status"] == "queued"

    # The retry is scheduled in the future, so it is not due yet.
    assert claim(world).json() == {"calls": []}

    with world.factory() as session:
        row = session.get(OutboundCall, __import__("uuid").UUID(call_id))
        row.scheduled_for = datetime.now(timezone.utc) - timedelta(minutes=1)
        session.commit()

    second = claim(world).json()["calls"]
    assert second[0]["attempt_number"] == 2

    final = post_event(world, _event_body(call_id, "busy", attempt=2))
    assert final.json()["call_status"] == "busy"  # attempts used up: terminal
    with world.factory() as session:
        assert session.query(OutboundCallAttempt).count() == 2


def test_events_after_the_call_finished_are_accepted_but_not_applied(world):
    grant(world)
    call_id = create_call(world).json()["id"]
    claim(world)
    post_event(world, _event_body(call_id, "completed"))

    late = post_event(world, _event_body(call_id, "failed"))

    assert late.status_code == 200
    assert late.json()["applied"] is False and late.json()["call_status"] == "completed"


def test_event_for_unknown_call_or_attempt(world):
    grant(world)
    call_id = create_call(world).json()["id"]
    claim(world)

    unknown_call = post_event(world, _event_body(str(uuid4()), "ringing"))
    unknown_attempt = post_event(world, _event_body(call_id, "ringing", attempt=2))

    assert unknown_call.status_code == 404
    assert unknown_call.json()["detail"]["code"] == "OUTBOUND_CALL_NOT_FOUND"
    assert unknown_attempt.status_code == 409
    assert unknown_attempt.json()["detail"]["code"] == "ATTEMPT_NOT_FOUND"


def test_event_cannot_touch_another_providers_call(world, monkeypatch):
    grant(world)
    call_id = create_call(world).json()["id"]
    claim(world)
    set_service_env(monkeypatch, "clinic-001", "clinic-002")  # gateway may now act for both
    other_client = build_client(world.factory, ROUTERS, provider=world.other, staff=staff_context(world.other))

    response = other_client.post(
        "/api/v1/outbound-calls/events", json=_event_body(call_id, "completed"), headers=gateway_headers()
    )

    assert response.status_code == 404
    assert world.client.get(f"/api/v1/outbound-calls/{call_id}").json()["status"] == "dialing"


@pytest.mark.parametrize("patch", [
    {"event_id": "short"},
    {"event_type": "exploded"},
    {"occurred_at": "2026-10-30T10:00:00"},  # no UTC offset
    {"attempt_number": 0},
    {"duration_seconds": -1},
])
def test_invalid_event_payload_is_422(world, patch):
    body = {**_event_body(str(uuid4()), "ringing"), **patch}

    assert post_event(world, body).status_code == 422


def test_consent_and_preference_changes_are_audited(world):
    grant(world)
    world.client.put(
        f"/api/v1/staff/patients/{world.patient.id}/communication-preferences", json={"allow_voice_calls": True}
    )
    world.client.get(f"/api/v1/staff/patients/{world.patient.id}/call-consent")

    with world.factory() as session:
        actions = [row.action for row in session.query(StaffAuditLog).order_by(StaffAuditLog.created_at)]

    assert set(actions) >= {"call_consent.granted", "communication_preferences.update", "call_consent.read"}
