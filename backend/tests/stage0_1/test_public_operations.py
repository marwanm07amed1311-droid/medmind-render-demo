"""Public catalog and availability stay available, and can't be used to learn about a patient.

SIMULATED. Real routes and real workflow code over fakes. The catalog data here is invented.
"""

from datetime import date, time
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import dependencies as deps
from app.api.routers import catalog
from app.schemas.catalog import DoctorOut, SlotOut
from medmind.state.models import SessionState
from medmind.understanding.types import NLUEntities, NLUResult
from medmind.workflows.booking import BookingWorkflow
from tests.st01.booking_fakes import NATIONAL_ID

import asyncio

PROVIDER_ID = uuid4()
SENSITIVE = ("patient", "national", "phone", "mrn", "medical_record", "appointment")


class FakeCatalog:
    def __init__(self):
        self.calls = []

    def get_available_slots(self, *args, **kwargs):
        self.calls.append(("slots", args, kwargs))
        return [SimpleNamespace(
            id=uuid4(), provider_id=PROVIDER_ID, doctor_id=None, branch_id=uuid4(), slot_date=date(2099, 1, 5),
            start_time=time(9), end_time=time(9, 30), status="available",
        )]

    def get_branches(self, *_args):
        return []


@pytest.fixture
def client():
    fake = FakeCatalog()
    app = FastAPI()
    app.include_router(catalog.router, prefix="/api/v1")
    app.dependency_overrides[deps.get_current_provider] = lambda: SimpleNamespace(id=PROVIDER_ID, tenant_key="clinic-001", timezone="Africa/Cairo")
    app.dependency_overrides[deps.get_catalog_service] = lambda: fake
    return SimpleNamespace(http=TestClient(app), fake=fake)


def test_public_availability_search_still_works(client):
    response = client.http.get("/api/v1/slots", params={"slot_date": "2099-01-05"})

    assert response.status_code == 200, response.text
    assert len(response.json()) == 1
    assert client.fake.calls


@pytest.mark.parametrize("schema", [SlotOut, DoctorOut])
def test_public_answers_have_no_patient_field(schema):
    # A public doctor setting: whether the doctor takes new patients. It says nothing about any patient.
    fields = set(schema.model_fields) - {"accepting_new_patients"}

    assert not {field for field in fields for word in SENSITIVE if word in field}


def test_a_national_id_on_a_public_search_changes_nothing(client):
    plain = client.http.get("/api/v1/slots", params={"slot_date": "2099-01-05"})
    with_id = client.http.get("/api/v1/slots", params={"slot_date": "2099-01-05", "national_id": NATIONAL_ID})

    assert plain.status_code == with_id.status_code == 200
    assert set(plain.json()[0]) == set(with_id.json()[0])
    assert NATIONAL_ID not in with_id.text
    for call in client.fake.calls:
        assert NATIONAL_ID not in str(call)


def test_agent_public_steps_still_run_without_any_patient_tool():
    class CatalogTools:
        def __init__(self):
            self.calls = []

        async def call(self, name, **kwargs):
            self.calls.append(name)
            assert name in {"list_specialties", "list_doctors", "list_services", "list_available_slots", "get_working_hours", "get_provider_info"}
            return []

    tools = CatalogTools()
    state = SessionState(session_id="stage01", tenant_id="clinic-001", language="en", channel="web")
    nlu = NLUResult(intent="book_appointment", operation_type="book_appointment", confirmation="unknown", confidence=1.0, entities=NLUEntities())

    result = asyncio.run(BookingWorkflow(tools=tools).handle(state=state, nlu=nlu, user_message="I want to book"))

    assert result.response_type != "front_desk_handoff"
    assert state.stage == "awaiting_specialty"
