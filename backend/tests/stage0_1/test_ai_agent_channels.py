"""Q4 in the agent, MCP and voice gateway: the same rule on every AI channel.

SIMULATED. The real workflows run with fake tools, so no live model or MCP server was used. medmind.service
isn't imported here, because its imports couldn't be shown safe. Its dispatcher's own source is extracted
and run. The voice gateway is checked by reading its source, not by running it.
"""

import ast
import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from medmind.core.tools import READ_TOOL_NAMES
from medmind.state.models import SessionState
from medmind.understanding.types import NLUEntities, NLUResult
from medmind.workflows import front_desk
from medmind.workflows.booking import BookingWorkflow
from medmind.workflows.cancel import CancelWorkflow
from medmind.workflows.reschedule import RescheduleWorkflow

BACKEND = Path(__file__).resolve().parents[2]
NATIONAL_ID = "29901010000001"  # test-only
PATIENT_TOOLS = {"lookup_patient", "resolve_patient", "update_patient_profile", "create_booking", "cancel_booking", "reschedule_booking", "lookup_booking", "search_patient_bookings"}


class NoTools:
    def __init__(self):
        self.calls = []

    async def call(self, name, **kwargs):
        self.calls.append(name)
        raise AssertionError(f"Unexpected tool call: {name}")


def _nlu(*, intent="unknown", operation_type=None, confirmation="unknown", **entities):
    return NLUResult(intent=intent, operation_type=operation_type, confirmation=confirmation, confidence=1.0, entities=NLUEntities(**entities))


def _state(*, language="en", operation_type=None, stage="new", **fields):
    return SessionState(session_id="stage01", tenant_id="clinic-001", language=language, channel="voice", operation_type=operation_type, stage=stage, **fields)


def _run(workflow, state, nlu):
    return asyncio.run(workflow.handle(state=state, nlu=nlu))


def _assert_handed_off(result, state):
    assert result.response_type == "front_desk_handoff"
    assert result.data["handoff"]["next_actor"] == "front_desk"
    assert result.data["handoff"]["booking_created"] is False
    assert state.national_id is None
    assert state.patient_id is None
    assert state.appointment_reference is None
    assert state.pending_action is None
    assert state.slot_id is None
    assert state.operation_type is None
    assert state.stage == "new"
    lowered = result.reply.lower()
    assert "front desk" in lowered
    for claim in ("confirmed", "cancelled", "rescheduled", "registered", "they'll", "can register"):
        assert claim not in lowered


@pytest.mark.parametrize(
    "workflow_class, intent, stage",
    [
        (CancelWorkflow, "cancel_appointment", "new"),
        (CancelWorkflow, "provide_national_id", "awaiting_cancel_national_id"),
        (CancelWorkflow, "confirm_action", "awaiting_cancel_confirmation"),
        (RescheduleWorkflow, "reschedule_appointment", "new"),
        (RescheduleWorkflow, "provide_national_id", "awaiting_reschedule_national_id"),
        (RescheduleWorkflow, "confirm_action", "awaiting_reschedule_confirmation"),
    ],
    ids=["cancel-start", "cancel-with-id", "cancel-confirm", "reschedule-start", "reschedule-with-id", "reschedule-confirm"],
)
def test_s01_cancel_and_reschedule_hand_off_with_no_tool_call(workflow_class, intent, stage):
    tools = NoTools()
    state = _state(operation_type=intent if intent.endswith("appointment") else None, stage=stage, national_id=NATIONAL_ID, patient_id="patient-1")

    result = _run(workflow_class(tools=tools), state, _nlu(intent=intent, national_id=NATIONAL_ID))

    _assert_handed_off(result, state)
    assert tools.calls == []


def test_s01_booking_with_a_national_id_hands_off_with_no_lookup():
    tools = NoTools()
    state = _state(operation_type="book_appointment", stage="awaiting_national_id")

    result = _run(BookingWorkflow(tools=tools), state, _nlu(intent="provide_national_id", national_id=NATIONAL_ID))

    _assert_handed_off(result, state)
    assert tools.calls == []
    assert NATIONAL_ID not in result.reply


def test_s01_booking_stops_after_the_public_steps_without_asking_for_an_id():
    tools = NoTools()
    state = _state(operation_type="book_appointment", stage="awaiting_service", service_id="service-1", service_name="Visit", slot_id="slot-1")

    result = BookingWorkflow(tools=tools)._continue_after_service_selection(state=state)

    _assert_handed_off(result, state)
    assert "national" not in result.reply.lower()
    assert tools.calls == []


def test_s01_a_remembered_patient_does_not_skip_the_handoff():
    state = _state(operation_type="book_appointment", stage="awaiting_service", patient_id="patient-1", national_id=NATIONAL_ID, slot_id="slot-1")

    result = BookingWorkflow(tools=NoTools())._continue_after_service_selection(state=state)

    _assert_handed_off(result, state)


def test_s01_arabic_message_is_clear_and_claims_nothing():
    state = _state(language="ar")

    result = front_desk.front_desk_handoff_result(state)

    assert "موظف الاستقبال" in result.reply
    assert "متعملش" in result.reply
    assert "اتأكد" not in result.reply


def test_s01_the_handoff_workflow_answers_alike_for_any_request():
    answers = {
        _run(front_desk.FrontDeskHandoffWorkflow(), _state(), _nlu(intent=intent)).reply
        for intent in ("search_appointments", "lookup_appointment")
    }

    assert len(answers) == 1


def test_s01_the_gate_is_a_constant_nothing_can_set_from_outside():
    source = (BACKEND / "agent" / "medmind" / "workflows" / "front_desk.py").read_text(encoding="utf-8")

    assert "AI_PATIENT_IDENTITY_MECHANISM_APPROVED = False" in source
    assert front_desk.ai_patient_identity_approved() is False
    for forbidden in ("os.environ", "getenv", "settings", "state.identity", "nlu."):
        assert forbidden not in source


def test_s01_the_read_agent_is_given_no_patient_tool():
    assert not READ_TOOL_NAMES & PATIENT_TOOLS


# ---------------------------------------------------------------- the dispatcher's own source


def _select_workflow_from_source():
    source = (BACKEND / "agent" / "medmind" / "service.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    function = next(node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "_select_workflow")
    constant = next(
        node for node in tree.body
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == "PATIENT_READ_REQUESTS"
    )
    function.returns = None
    for argument in function.args.args + function.args.kwonlyargs:
        argument.annotation = None
    module = ast.Module(body=[constant, function], type_ignores=[])
    namespace = {}
    exec(compile(module, "service.py:_select_workflow", "exec"), namespace)
    return namespace["_select_workflow"]


def _dispatcher():
    return SimpleNamespace(booking_workflow="booking", cancel_workflow="cancel", reschedule_workflow="reschedule", front_desk_workflow="front-desk")


@pytest.mark.parametrize("intent", ["search_appointments", "lookup_appointment"])
def test_s01_patient_reads_go_to_the_handoff_not_the_read_agent(intent):
    select = _select_workflow_from_source()
    state = SimpleNamespace(awaiting_confirmation=False, stage="booking_completed", operation_type=None)

    assert select(_dispatcher(), state=state, nlu=SimpleNamespace(operation_type=None, intent=intent)) == "front-desk"
    assert select(_dispatcher(), state=state, nlu=SimpleNamespace(operation_type=intent, intent="unknown")) == "front-desk"


@pytest.mark.parametrize("intent", ["ask_available_slots", "ask_working_hours", "ask_doctor", "ask_service", "ask_provider", "greeting", "help"])
def test_s05_public_questions_still_go_to_the_read_path(intent):
    select = _select_workflow_from_source()
    state = SimpleNamespace(awaiting_confirmation=False, stage="new", operation_type=None)

    assert select(_dispatcher(), state=state, nlu=SimpleNamespace(operation_type=None, intent=intent)) is None


def test_s05_patient_reads_are_not_treated_as_side_questions():
    tree = ast.parse((BACKEND / "agent" / "medmind" / "service.py").read_text(encoding="utf-8"))
    values = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) in {"INFORMATIONAL_INTENTS", "INFORMATIONAL_CAPABILITIES"}:
            values[node.targets[0].id] = {item.value for item in ast.walk(node.value) if isinstance(item, ast.Constant)}

    assert "search_appointments" not in values["INFORMATIONAL_INTENTS"]
    assert "appointment.search" not in values["INFORMATIONAL_CAPABILITIES"]


# ---------------------------------------------------------------- voice gateway, by reading its source


def test_s01_voice_gateway_has_no_path_of_its_own_to_patient_data():
    paths = [path for path in (BACKEND / "voice_gateway").rglob("*.py") if "tests" not in path.parts]
    assert paths

    text = "\n".join(path.read_text(encoding="utf-8") for path in paths)

    for forbidden in ("/patients", "/patient-identity", "/appointments", "lookup_patient", "resolve_patient", "update_patient_profile", "create_booking", "cancel_booking", "reschedule_booking", "search_patient_bookings", "lookup_booking"):
        assert forbidden not in text, forbidden


def test_s01_voice_post_call_only_follows_a_real_booking_answer():
    text = (BACKEND / "voice_gateway" / "main.py").read_text(encoding="utf-8")

    assert '"booking_created"' in text
    assert (BACKEND / "agent" / "medmind" / "workflows" / "booking.py").read_text(encoding="utf-8").count('"booking_created"') == 1
