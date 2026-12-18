"""OD-8-A: an inactive destination registration has its own answer, distinct from a missing one.

SIMULATED. Real AppointmentService code over in-memory rows. "Unchanged" means no write was attempted.
Real rollback isn't shown here.
"""

import pytest
from fastapi import HTTPException

from app.schemas.appointment import AppointmentRescheduleRequest, StaffBookingReschedule
from tests.st01.booking_fakes import NATIONAL_ID, service_for

from .support import scene  # noqa: F401

MISSING = "PATIENT_NOT_REGISTERED_AT_BRANCH"
INACTIVE = "PATIENT_BRANCH_REGISTRATION_INACTIVE"


@pytest.fixture
def moved(scene):
    scene.world.add_provider_profile(scene.patient, scene.provider)
    scene.world.add_branch_profile(scene.patient, scene.provider, scene.branch)
    scene.target = scene.factory.slot(scene.provider, scene.destination, scene.doctor)
    scene.world.add_slot(scene.target)
    scene.appointment = scene.factory.appointment(scene.provider, scene.patient, scene.slot, scene.service)
    scene.world.add_appointment(scene.appointment)
    return scene


def _refused(scene, *, ai=False):
    data = (
        AppointmentRescheduleRequest(national_id=NATIONAL_ID, new_slot_id=scene.target.id)
        if ai
        else StaffBookingReschedule(new_slot_id=scene.target.id, actor_reference="mock-staff")
    )
    with pytest.raises(HTTPException) as refused:
        service_for(scene.world).reschedule_booking(
            provider_id=scene.provider.id, provider_timezone=scene.provider.timezone,
            appointment_reference=scene.appointment.reference, data=data,
        )
    return refused.value


def _assert_unchanged(scene):
    row = scene.world.appointments[scene.appointment.reference]
    assert row["slot_id"] == scene.slot.id
    assert row["branch_id"] == scene.branch.id
    assert row["reschedule_count"] == 0
    assert scene.slot.id in scene.world.booked
    assert scene.target.id not in scene.world.booked
    assert scene.world.writes == []
    assert scene.world.session.commits == 0


@pytest.mark.parametrize("ai", [False, True], ids=["staff", "ai"])
def test_s0_i01_missing_keeps_its_code(moved, ai):
    refused = _refused(moved, ai=ai)

    assert refused.status_code == 409
    assert refused.detail["code"] == MISSING
    _assert_unchanged(moved)


@pytest.mark.parametrize("ai", [False, True], ids=["staff", "ai"])
def test_s0_i02_inactive_has_its_own_code(moved, ai):
    moved.world.add_branch_profile(moved.patient, moved.provider, moved.destination, active=False)

    refused = _refused(moved, ai=ai)

    assert refused.status_code == 409
    assert refused.detail["code"] == INACTIVE
    assert set(refused.detail) == {"code", "message"}
    _assert_unchanged(moved)


def test_s0_i03_no_registration_or_reactivation_happens(moved):
    moved.world.add_branch_profile(moved.patient, moved.provider, moved.destination, active=False)

    _refused(moved)

    profile = moved.world.branch_profiles[(moved.provider.id, moved.destination.id, moved.patient.id)]
    assert profile["is_active"] is False
    assert moved.world.sequences == {}


def test_s0_i04_a_refused_move_creates_nothing_when_missing(moved):
    _refused(moved)

    assert (moved.provider.id, moved.destination.id, moved.patient.id) not in moved.world.branch_profiles
    assert moved.world.sequences == {}


def test_s0_i05_the_answers_hold_no_patient_detail(moved):
    missing = _refused(moved)
    moved.world.add_branch_profile(moved.patient, moved.provider, moved.destination, active=False)
    inactive = _refused(moved)

    for refused in (missing, inactive):
        text = str(refused.detail)
        for value in (NATIONAL_ID, moved.patient.full_name_en, moved.patient.patient_code, str(moved.patient.id), str(moved.destination.id)):
            assert value not in text


def test_s0_i06_another_tenants_destination_is_still_not_found(moved):
    other = moved.factory.provider(moved.factory.tenant())
    other_branch = moved.factory.branch(other)
    moved.target = moved.factory.slot(other, other_branch, moved.doctor)
    moved.world.add_slot(moved.target)

    refused = _refused(moved)

    assert refused.status_code == 404
    assert refused.detail["code"] == "NEW_SLOT_NOT_FOUND"
    assert moved.world.writes == []
