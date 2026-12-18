"""OD-7-C and S0-02: records what booking does today for each consent state, and proves Stage 0 changed none.

These tests describe current behaviour. They don't approve it: whether each state may book is an open
owner and legal decision. SIMULATED, over in-memory rows. Real rows were not queried.
"""

from pathlib import Path

import pytest
from fastapi import HTTPException

from app.schemas.appointment import AppointmentCreateRequest, StaffBookingCreate
from tests.st01.booking_fakes import NATIONAL_ID, service_for

from .support import scene  # noqa: F401

SERVICE_SOURCE = Path(__file__).resolve().parents[2] / "app" / "services" / "appointment_service.py"
# None stands for a state the code can't establish, and for "no dedicated consent record", which doesn't exist yet.
ACTIVE_STATES = ["granted", "pending", "withdrawn", None]


def _ai(scene):
    return service_for(scene.world).create_confirmed_booking(
        provider_id=scene.provider.id, provider_timezone=scene.provider.timezone,
        data=AppointmentCreateRequest(national_id=NATIONAL_ID, slot_id=scene.slot.id, service_id=scene.service.id, channel="voice"),
    )


def _staff(scene):
    return service_for(scene.world).create_confirmed_booking(
        provider_id=scene.provider.id, provider_timezone=scene.provider.timezone,
        data=StaffBookingCreate(patient_id=scene.patient.id, slot_id=scene.slot.id, service_id=scene.service.id, created_by_reference="mock"),
    )


def _registered(scene, consent_status, *, active=True):
    scene.world.add_provider_profile(scene.patient, scene.provider, active=active)
    scene.world.add_branch_profile(scene.patient, scene.provider, scene.branch)
    profile = scene.world.provider_profiles[(scene.patient.id, scene.provider.id)]
    profile.consent_status = consent_status
    return profile


@pytest.mark.parametrize("book", [_ai, _staff], ids=["ai", "staff"])
@pytest.mark.parametrize("consent_status", ACTIVE_STATES, ids=["granted", "pending", "withdrawn", "unestablished"])
def test_s0_p01_stage0_adds_no_blanket_rule_for_any_consent_state(scene, book, consent_status):
    profile = _registered(scene, consent_status)

    assert book(scene).status == "confirmed"
    assert scene.world.session.commits == 1
    # Nothing was approved, withdrawn or backfilled along the way.
    assert profile.consent_status == consent_status
    assert profile.consent_timestamp is None


@pytest.mark.parametrize("book", [_ai, _staff], ids=["ai", "staff"])
def test_s0_p02_an_inactive_profile_is_refused_whatever_its_consent(scene, book):
    profile = _registered(scene, "granted", active=False)

    with pytest.raises(HTTPException) as refused:
        book(scene)

    assert refused.value.detail["code"] == "PROVIDER_PROFILE_INACTIVE"
    assert profile.is_active is False


def test_s0_p03_no_new_pending_profile_can_come_from_the_ai_route(scene):
    with pytest.raises(HTTPException):
        _ai(scene)

    assert scene.world.provider_profiles == {}


def test_s0_p04_the_service_still_reads_no_consent_state():
    # Static marker for the Stage 1 gap: its only use is the staff first-visit write. Stage 1 replaces this.
    source = SERVICE_SOURCE.read_text(encoding="utf-8")

    assert source.count("consent_status") == 1
    assert 'consent_status="granted"' in source
