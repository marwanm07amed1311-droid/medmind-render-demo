"""S0-01 and S0-06 in the agent: hands off clearly, and never says a booking was made.

The tool-result tests cover a session already past the point where the agent now stops, and show the
backend's refusal is recognized. SIMULATED. The real BookingWorkflow with fake MCP tools. The real MCP transport and a live model were
not used, so the exact form a backend error takes through them isn't shown. Both forms are tested.
"""

import asyncio

import httpx
import pytest

from mcp_server.backend_client import BackendClient
from medmind.state.models import SessionState
from medmind.understanding.types import NLUEntities, NLUResult
from medmind.workflows.booking import BookingWorkflow

HANDOFF_TEXT = "Error executing tool: FRONT_DESK_HANDOFF_REQUIRED: This request must be completed at the front desk. (HTTP 409)"
NATIONAL_ID = "29901010000001"  # test-only
PHONE = "01023456789"  # test-only


class FakeTools:
    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    async def call(self, name, **kwargs):
        self.calls.append(name)
        answer = self.answers.get(name)
        if answer is None:
            raise AssertionError(f"Unexpected tool call: {name}")
        if isinstance(answer, Exception):
            raise answer
        return answer


def _nlu(*, intent="unknown", confirmation="unknown", **entities):
    return NLUResult(intent=intent, confirmation=confirmation, confidence=1.0, entities=NLUEntities(**entities))


def _state(*, channel="voice", language="en", stage="awaiting_national_id", **fields):
    values = dict(
        session_id="stage0-test", tenant_id="clinic-001", language=language, channel=channel, operation_type="book_appointment",
        stage=stage, specialty_id="spec-1", specialty_name="Skin", doctor_id="doctor-1", doctor_name="Dr Mock",
        service_id="service-1", service_name="Visit", slot_id="slot-1", slot_date="2099-08-27", slot_time="19:30",
    )
    values.update(fields)
    return SessionState(**values)


def _run(workflow, state, nlu):
    return asyncio.run(workflow.handle(state=state, nlu=nlu))


def _assert_handed_off(result, state, tools):
    assert result.response_type == "front_desk_handoff"
    assert "they'll" not in result.reply.lower()
    assert result.data["handoff"]["next_actor"] == "front_desk"
    assert result.data["handoff"]["booking_created"] is False
    assert state.appointment_reference is None
    assert state.awaiting_confirmation is False
    assert state.pending_action is None
    assert state.patient_id is None
    assert state.national_id is None
    assert state.slot_id is None
    assert state.stage == "new"
    lowered = result.reply.lower()
    assert "front desk" in lowered
    assert "confirmed" not in lowered


@pytest.mark.parametrize("channel", ["voice", "whatsapp", "web"])
def test_s0_a01_a_national_id_hands_off_at_once_with_no_lookup(channel):
    tools = FakeTools({})
    state = _state(channel=channel)

    result = _run(BookingWorkflow(tools=tools), state, _nlu(intent="provide_national_id", national_id=NATIONAL_ID))

    _assert_handed_off(result, state, tools)
    assert tools.calls == []
    assert "name" not in result.reply.lower()
    assert "registered" not in result.reply.lower()


def test_s0_a02_arabic_handoff_has_a_clear_message():
    tools = FakeTools({})
    state = _state(language="ar")

    result = _run(BookingWorkflow(tools=tools), state, _nlu(intent="provide_national_id", national_id=NATIONAL_ID))

    assert result.response_type == "front_desk_handoff"
    assert "موظف الاستقبال" in result.reply
    assert "اتأكد" not in result.reply


@pytest.mark.parametrize(
    "answer",
    [RuntimeError(HANDOFF_TEXT), HANDOFF_TEXT, [{"type": "text", "text": HANDOFF_TEXT}]],
    ids=["exception", "text", "text-block"],
)
def test_s0_a03_resolve_handoff_is_recognized_in_every_form(answer):
    tools = FakeTools({"resolve_patient": answer})
    state = _state(stage="awaiting_phone_confirmation", national_id=NATIONAL_ID, patient_name="Mock Patient", phone=PHONE)

    result = _run(BookingWorkflow(tools=tools), state, _nlu(intent="confirm_action", confirmation="yes"))

    _assert_handed_off(result, state, tools)
    assert "create_booking" not in tools.calls


@pytest.mark.parametrize("answer", [RuntimeError(HANDOFF_TEXT), HANDOFF_TEXT], ids=["exception", "text"])
def test_s0_a04_create_booking_handoff_is_not_reported_as_a_booking(answer):
    tools = FakeTools({"create_booking": answer})
    state = _state(
        stage="awaiting_confirmation", national_id=NATIONAL_ID, patient_id="patient-1", patient_name="M***", phone="*********89",
        phone_confirmed=True, awaiting_confirmation=True, pending_action="create_booking",
    )

    result = _run(BookingWorkflow(tools=tools), state, _nlu(intent="confirm_action", confirmation="yes"))

    _assert_handed_off(result, state, tools)
    assert result.response_type != "booking_created"


def test_s0_a05_profile_change_handoff_stops_before_booking():
    tools = FakeTools({"update_patient_profile": RuntimeError(HANDOFF_TEXT), "create_booking": {"appointment_reference": "APT-MUST-NOT"}})
    state = _state(
        stage="awaiting_confirmation", national_id=NATIONAL_ID, patient_id="patient-1", patient_name="M***", phone="01111111111",
        phone_confirmed=True, awaiting_confirmation=True, pending_action="create_booking",
        pending_patient_profile_updates={"phone": "01111111111"},
    )

    result = _run(BookingWorkflow(tools=tools), state, _nlu(intent="confirm_action", confirmation="yes"))

    assert result.response_type == "front_desk_handoff"
    assert "create_booking" not in tools.calls
    assert state.appointment_reference is None


def test_s0_a06_other_backend_failures_are_not_turned_into_handoffs():
    tools = FakeTools({"resolve_patient": RuntimeError("Backend timed out")})
    state = _state(stage="awaiting_phone_confirmation", national_id=NATIONAL_ID, patient_name="Mock Patient", phone=PHONE)

    with pytest.raises(RuntimeError, match="Backend timed out"):
        _run(BookingWorkflow(tools=tools), state, _nlu(intent="confirm_action", confirmation="yes"))


def test_s0_a09_the_mcp_client_keeps_the_code_in_its_error():
    detail = {"code": "FRONT_DESK_HANDOFF_REQUIRED", "message": "fake", "handoff": {"required": True}}

    with pytest.raises(RuntimeError) as raised:
        BackendClient._raise_backend_error(httpx.Response(409, json={"detail": detail}))

    assert "FRONT_DESK_HANDOFF_REQUIRED" in str(raised.value)
    assert "HTTP 409" in str(raised.value)
