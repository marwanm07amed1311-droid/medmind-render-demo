"""OD-8: rescheduling to another branch requires an active registration there (R5 to R7).

SIMULATED: the real AppointmentService code runs over in-memory fakes, with no database. FakeSession
doesn't roll anything back, so "preserved" here means no write was attempted. Real rollback, locks
and concurrency need SQL Server.
"""

import dataclasses
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.schemas.appointment import AppointmentRescheduleRequest, StaffBookingReschedule

from .booking_fakes import NATIONAL_ID, PHONE, FakeBookingWorld, national_id_hash, service_for
from .conftest import st01
from .data_factory import DataFactory
from .evidence import NOT_RUN, SIMULATED

STAGE = "OD-8 approved behaviour"
NOT_AUTHORIZED = "NOT RUN — DATABASE EXECUTION NOT AUTHORIZED: needs real SQL Server locks and transactions"
CODE = "PATIENT_NOT_REGISTERED_AT_BRANCH"
SCENE = "scene: appointment at home branch; target slot at destination branch"


@pytest.fixture
def scene(request):
    factory = DataFactory(owner=request.node.nodeid)
    provider = factory.provider(factory.tenant())
    home = factory.branch(provider)
    destination = factory.branch(provider, mrn_code="DST")
    doctor = factory.doctor(provider)
    service = factory.service(provider)
    world = FakeBookingWorld(provider, doctor, service)
    patient = dataclasses.replace(factory.patient(), phone=PHONE, national_id_hash=national_id_hash(NATIONAL_ID))
    world.add_patient(patient)
    world.add_provider_profile(patient, provider)
    world.add_branch_profile(patient, provider, home)
    current = factory.slot(provider, home, doctor)
    target = factory.slot(provider, destination, doctor)
    same_branch = factory.slot(provider, home, doctor)
    for slot in (current, target, same_branch):
        world.add_slot(slot)
    appointment = factory.appointment(provider, patient, current, service)
    world.add_appointment(appointment)
    return SimpleNamespace(world=world, factory=factory, provider=provider, home=home, destination=destination, doctor=doctor, service=service, patient=patient, current=current, target=target, same_branch=same_branch, appointment=appointment)


def _move(scene, *, target=None, provider=None, ai=False, reference=None):
    provider = provider or scene.provider
    data = (
        AppointmentRescheduleRequest(national_id=NATIONAL_ID, new_slot_id=(target or scene.target).id)
        if ai
        else StaffBookingReschedule(new_slot_id=(target or scene.target).id, actor_reference="mock-staff")
    )
    return service_for(scene.world).reschedule_booking(
        provider_id=provider.id,
        provider_timezone=provider.timezone,
        appointment_reference=reference or scene.appointment.reference,
        data=data,
    )


def _refused(scene, **kwargs):
    with pytest.raises(HTTPException) as refused:
        _move(scene, **kwargs)
    return refused.value


def _assert_preserved(scene):
    row = scene.world.appointments[scene.appointment.reference]
    assert row["slot_id"] == scene.current.id
    assert row["branch_id"] == scene.home.id
    assert row["reschedule_count"] == 0
    assert scene.current.id in scene.world.booked
    assert scene.target.id not in scene.world.booked
    assert scene.world.writes == []
    assert scene.world.session.commits == 0


@st01("OD8-01", STAGE, SCENE + "; registered", SIMULATED, "Registered and active at the destination: the move succeeds")
def test_od8_01_registered_destination_succeeds(scene):
    scene.world.add_branch_profile(scene.patient, scene.provider, scene.destination, mrn="DST-2099-001")

    response = _move(scene)

    assert response.new_slot_id == scene.target.id
    assert response.branch_id == scene.destination.id
    assert scene.world.session.commits == 1


@st01("OD8-02", STAGE, SCENE + "; not registered", SIMULATED, "R6: an unregistered destination answers exactly PATIENT_NOT_REGISTERED_AT_BRANCH, with no patient details")
def test_od8_02_unregistered_destination_is_refused(scene):
    refused = _refused(scene)

    assert refused.status_code == 409
    assert refused.detail["code"] == CODE
    assert set(refused.detail) == {"code", "message"}
    assert scene.patient.full_name_en not in refused.detail["message"]
    assert scene.patient.patient_code not in refused.detail["message"]


@st01("OD8-03", STAGE, SCENE + "; not registered", SIMULATED, "R5: a refused move creates no branch profile and issues no MRN")
def test_od8_03_no_automatic_profile_or_mrn(scene):
    _refused(scene)

    assert "create_branch_profile" not in scene.world.writes
    assert (scene.provider.id, scene.destination.id, scene.patient.id) not in scene.world.branch_profiles
    assert scene.world.sequences == {}


@st01("OD8-04", STAGE, SCENE, SIMULATED, "Refused first, then succeeds once the patient is registered")
def test_od8_04_succeeds_after_registration(scene):
    assert _refused(scene).detail["code"] == CODE

    scene.world.add_branch_profile(scene.patient, scene.provider, scene.destination, mrn="DST-2099-002")

    assert _move(scene).reschedule_count == 1


@st01("OD8-05", STAGE, SCENE + "; not registered", SIMULATED, "On refusal, no write is attempted: the appointment and slots stay as they were")
def test_od8_05_refusal_preserves_the_appointment(scene):
    _refused(scene)

    _assert_preserved(scene)
    assert scene.world.session.rollbacks >= 1


@st01("OD8-06", STAGE, "scene: target slot at the same branch, with no branch profile on record", SIMULATED, "A move inside the branch isn't cross-branch, so it needs no registration check")
def test_od8_06_same_branch_is_unaffected(scene):
    del scene.world.branch_profiles[(scene.provider.id, scene.home.id, scene.patient.id)]

    assert _move(scene, target=scene.same_branch).branch_id == scene.home.id


@pytest.mark.skip(reason=NOT_AUTHORIZED)
@st01("OD8-07", STAGE, "SQL Server fixture, not built", NOT_RUN, "Concurrent reschedules stay consistent, on the real database")
def test_od8_07_concurrent_reschedules_stay_consistent():
    raise AssertionError("Must run only on an approved SQL Server instance")


@pytest.mark.skip(reason=NOT_AUTHORIZED)
@st01("OD8-08", STAGE, "SQL Server fixture, not built", NOT_RUN, "A refused reschedule leaves the original intact, by real transaction")
def test_od8_08_refusal_is_transactional():
    raise AssertionError("Must run only on an approved SQL Server instance")


@st01("OD8-09", STAGE, SCENE + "; inactive at destination", SIMULATED, "OD-8-A: an inactive destination profile is refused, with its own code")
def test_od8_09_inactive_destination_profile(scene):
    scene.world.add_branch_profile(scene.patient, scene.provider, scene.destination, active=False)

    assert _refused(scene).detail["code"] == "PATIENT_BRANCH_REGISTRATION_INACTIVE"
    _assert_preserved(scene)


@st01("OD8-10", STAGE, "scene: target slot at another tenant", SIMULATED, "A destination in another tenant is not found, so nothing about it is revealed")
def test_od8_10_other_tenants_destination(scene):
    other = scene.factory.provider(scene.factory.tenant())
    other_branch = scene.factory.branch(other)
    other_slot = scene.factory.slot(other, other_branch, scene.doctor)
    scene.world.add_slot(other_slot)

    refused = _refused(scene, target=other_slot)

    assert refused.status_code == 404
    assert refused.detail["code"] == "NEW_SLOT_NOT_FOUND"
    assert scene.world.writes == []


@st01("OD8-11", STAGE, "scene: appointment at another tenant", SIMULATED, "An appointment in another tenant is not found")
def test_od8_11_other_tenants_appointment(scene):
    other = scene.factory.provider(scene.factory.tenant())

    refused = _refused(scene, provider=other)

    assert refused.status_code == 404
    assert refused.detail["code"] == "APPOINTMENT_NOT_FOUND"
    _assert_preserved(scene)


@st01("OD8-12", STAGE, SCENE + "; slot taken", SIMULATED, "Registered with no available slot: normal availability answer. Unregistered: the registration answer comes first")
def test_od8_12_no_available_slot(scene):
    scene.world.booked.add(scene.target.id)

    assert _refused(scene).detail["code"] == CODE

    scene.world.add_branch_profile(scene.patient, scene.provider, scene.destination)

    assert _refused(scene).detail["code"] == "NEW_SLOT_UNAVAILABLE"
    assert scene.world.writes == []


@st01("OD8-13", STAGE, SCENE + "; registered", SIMULATED, "Repeating a completed move is refused as the same slot, and changes nothing more")
def test_od8_13_repeated_reschedule(scene):
    scene.world.add_branch_profile(scene.patient, scene.provider, scene.destination)
    _move(scene)
    writes = list(scene.world.writes)

    assert _refused(scene).detail["code"] == "SAME_SLOT"
    assert scene.world.writes == writes
    assert scene.world.appointments[scene.appointment.reference]["reschedule_count"] == 1


@st01("OD8-14", STAGE, SCENE + "; registered", SIMULATED, "If the slot is taken after the checks, the move is refused and not committed. Deterministic order; the fake can't undo the release")
def test_od8_14_interleaved_booking_of_the_target(scene):
    scene.world.add_branch_profile(scene.patient, scene.provider, scene.destination)
    scene.world.before_mark_slot_booked.append(lambda: scene.world.booked.add(scene.target.id))

    refused = _refused(scene)

    assert refused.detail["code"] == "NEW_SLOT_UNAVAILABLE"
    assert scene.world.session.commits == 0
    assert scene.world.session.rollbacks >= 1


@st01("OD8-15", STAGE, SCENE + "; not registered", SIMULATED, "R7: the AI request gets the same refusal from the same service code as staff")
def test_od8_15_ai_and_staff_get_the_same_rule(scene):
    staff = _refused(scene)
    ai = _refused(scene, ai=True)

    assert ai.status_code == staff.status_code
    assert ai.detail == staff.detail
    _assert_preserved(scene)


@st01("OD8-16", STAGE, SCENE + "; registered; inactive branch", SIMULATED, "An inactive destination branch is refused by the existing doctor and branch rule")
def test_od8_16_inactive_destination_branch(scene):
    scene.world.add_branch_profile(scene.patient, scene.provider, scene.destination)
    scene.world.inactive_branches.add(scene.destination.id)

    assert _refused(scene).detail["code"] == "DOCTOR_BRANCH_MISMATCH"
    _assert_preserved(scene)


@st01("OD8-17", STAGE, SCENE + "; registered, AI", SIMULATED, "R7: the AI request also succeeds once the patient is registered")
def test_od8_17_ai_registered_destination_succeeds(scene):
    scene.world.add_branch_profile(scene.patient, scene.provider, scene.destination)

    assert _move(scene, ai=True).branch_id == scene.destination.id


@pytest.mark.parametrize("ai", [False, True], ids=["staff", "ai"])
@st01("OD8-18", STAGE, SCENE + "; provider profile inactive", SIMULATED, "R3 and R7: both channels refuse a reschedule when the provider profile is inactive, and nothing is reactivated")
def test_od8_18_inactive_provider_profile_is_refused(scene, ai):
    scene.world.add_branch_profile(scene.patient, scene.provider, scene.destination)
    scene.world.add_provider_profile(scene.patient, scene.provider, active=False)

    refused = _refused(scene, ai=ai)

    assert refused.status_code == 409
    assert refused.detail["code"] == "PROVIDER_PROFILE_INACTIVE"
    assert scene.world.provider_profiles[(scene.patient.id, scene.provider.id)].is_active is False
    _assert_preserved(scene)
