"""S04: only authorized staff may change global patient name and phone.

No existing policy says which staff may, so the write path fails closed and no path changes them.
The two skipped tests hold the place for the staff behaviour, which needs an owner decision.

The source checks read files as text. They don't import anything or run a migration.
"""

import ast
from pathlib import Path
from uuid import uuid4

import pytest

from app.models.staff_audit_log import StaffAuditLog
from app.security.staff_context import StaffContext
from app.services.patient_service import PatientService
from app.services.staff_audit_service import StaffAuditService
from tests.stage0.support import HANDOFF, api, record_patient  # noqa: F401
from tests.st01.booking_fakes import NATIONAL_ID, PHONE

BACKEND = Path(__file__).resolve().parents[2]
PROTECTED_FIELDS = {"phone", "full_name_ar", "full_name_en"}
BLOCKED = "BLOCKED: no existing policy grants any staff role this permission. Needs an owner decision."
NEW_PHONE = "01111111111"


def _patch(api, patient_id, **body):
    return api.call("PATCH", f"/api/v1/patients/{patient_id}/profile", {"national_id": NATIONAL_ID, "language": "ar", "channel": "voice", **body})


@pytest.mark.parametrize("change", [{"phone": NEW_PHONE}, {"patient_name": "New Name"}, {"phone": NEW_PHONE, "patient_name": "New Name"}, {"phone": PHONE}], ids=["phone", "name", "both", "same-value"])
def test_s04_ai_cannot_update_global_name_or_phone(api, change):
    patient = api.records.add(record_patient(), api.provider.id)

    response = _patch(api, patient.id, **change)

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == HANDOFF
    assert response.json()["detail"]["handoff"]["reason_category"] == "patient_data_change"
    assert patient.phone == PHONE
    assert api.records.session.commits == 0
    assert NEW_PHONE not in response.text


def test_s04_the_answer_is_the_same_for_a_patient_of_another_tenant_or_nobody(api):
    other = api.records.add(record_patient(), uuid4())

    known = _patch(api, other.id, phone=NEW_PHONE)
    unknown = _patch(api, uuid4(), phone=NEW_PHONE)

    assert known.status_code == unknown.status_code == 409
    assert known.json() == unknown.json()
    assert other.phone == PHONE


def test_s04_no_token_no_change(api):
    patient = api.records.add(record_patient(), api.provider.id)
    response = api.call("PATCH", f"/api/v1/patients/{patient.id}/profile", {"national_id": NATIONAL_ID, "phone": NEW_PHONE, "language": "ar", "channel": "voice"}, token=None)

    assert response.status_code == 401
    assert patient.phone == PHONE


def test_s04_the_service_no_longer_has_the_write_or_the_proof_logic():
    for name in ("update_profile", "resolve_for_booking", "verify_identity"):
        assert not hasattr(PatientService, name), name


def _application_sources():
    for folder in ("app", "agent/medmind", "mcp_server", "voice_gateway"):
        yield from (path for path in (BACKEND / folder).rglob("*.py") if "tests" not in path.parts)


def test_s04_nothing_in_the_backend_assigns_those_fields():
    # Only app/ can reach the database. The agent has fields of these names in its conversation state.
    found = []
    for path in (BACKEND / "app").rglob("*.py"):
        # utf-8-sig: a few source files start with a byte-order mark.
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8-sig"))):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, (ast.AugAssign, ast.AnnAssign)) else []
            for target in targets:
                if isinstance(target, ast.Attribute) and target.attr in PROTECTED_FIELDS:
                    found.append(f"{path.name}:{node.lineno}")

    assert found == []


def test_s04_no_sql_updates_the_patients_table():
    pattern = "update dbo.patients"
    assert not [path.name for path in _application_sources() if pattern in " ".join(path.read_text(encoding="utf-8").lower().split())]


def test_s04_the_mcp_tool_and_agent_only_reach_the_refusing_route():
    tool = (BACKEND / "mcp_server" / "tools" / "patients.py").read_text(encoding="utf-8")

    assert "/api/v1/patients/" in tool
    assert "UPDATE" not in tool


def test_s04_the_existing_audit_mechanism_can_represent_the_event_without_values():
    # What a future staff route would record. No schema change is needed for it.
    rows = []
    repository = type("Repo", (), {"session": None, "add": lambda self, row: rows.append(row)})()
    provider_id, patient_id = uuid4(), uuid4()
    staff = StaffContext(user_id=uuid4(), membership_id=uuid4(), provider_id=provider_id, role="receptionist", doctor_id=None)

    StaffAuditService(repository).patient_write_hook(
        staff=staff, action="patient_profile.update.phone", resource_type="patient", patient_id=patient_id,
    )(str(patient_id))

    (row,) = rows
    assert isinstance(row, StaffAuditLog)
    assert (row.provider_id, row.patient_id, row.user_id, row.outcome) == (provider_id, patient_id, staff.user_id, "success")
    assert PHONE not in str((row.action, row.resource_type, row.resource_id))


@pytest.mark.skip(reason=BLOCKED)
def test_s04_authorized_staff_can_update_where_policy_allows():
    raise AssertionError("Write this once the owner names the roles.")


@pytest.mark.skip(reason=BLOCKED)
def test_s04_an_authorized_update_writes_an_audit_event():
    raise AssertionError("Write this once the owner names the roles.")
