"""OD-7: a first booking can create the provider profile and branch MRN, under R1 to R4.

SIMULATED: the real AppointmentService and PatientService code runs over in-memory fakes, with no
database. This says nothing about real transactions, rollback, locks or uniqueness constraints.
"""

import dataclasses
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas.appointment import AppointmentCreateRequest, StaffBookingCreate
from app.services.patient_service import PatientService

from .booking_fakes import (
    NATIONAL_ID,
    PHONE,
    FakeBookingWorld,
    RecordingIdempotency,
    audit_service_for,
    consent_block,
    national_id_hash,
    service_for,
    staff_context_for,
)
from .conftest import st01
from .data_factory import DataFactory
from .evidence import DIRECT, NOT_RUN, SIMULATED

STAGE = "OD-7 approved behaviour"
NOT_AUTHORIZED = "NOT RUN — DATABASE EXECUTION NOT AUTHORIZED: needs real SQL Server transactions, locks and unique indexes"
SCENE = "scene: patient with no provider profile"


@pytest.fixture
def scene(request):
    factory = DataFactory(owner=request.node.nodeid)
    provider = factory.provider(factory.tenant())
    branch = factory.branch(provider)
    doctor = factory.doctor(provider)
    service = factory.service(provider)
    world = FakeBookingWorld(provider, doctor, service)
    patient = dataclasses.replace(factory.patient(), phone=PHONE, national_id_hash=national_id_hash(NATIONAL_ID))
    world.add_patient(patient)
    slot = factory.slot(provider, branch, doctor)
    world.add_slot(slot)
    return SimpleNamespace(world=world, factory=factory, provider=provider, branch=branch, doctor=doctor, service=service, patient=patient, slot=slot)


def _book(scene, *, registration=None, slot=None, patient=None, provider=None, service=None, key=None, idempotency=None):
    provider = provider or scene.provider
    staff = staff_context_for(provider)
    return (service or service_for(scene.world, idempotency=idempotency)).create_confirmed_booking(
        provider_id=provider.id,
        provider_timezone=provider.timezone,
        data=StaffBookingCreate(
            patient_id=(patient or scene.patient).id, slot_id=(slot or scene.slot).id, service_id=scene.service.id,
            created_by_reference="mock-staff", first_visit_registration=registration,
        ),
        idempotency_key=key,
        registration_audit=audit_service_for(scene.world).first_visit_registration_hook(staff=staff),
        identity_throttle=scene.world.throttle,
    )


def _refused(scene, **kwargs):
    with pytest.raises(HTTPException) as refused:
        _book(scene, **kwargs)
    return refused.value


def _assert_nothing_written(scene):
    assert scene.world.writes == []
    assert scene.world.session.commits == 0
    assert scene.world.provider_profiles == {}


@st01("OD7-01", STAGE, SCENE, SIMULATED, "First booking with verified identity and consent creates the provider profile and branch MRN")
def test_od7_01_first_booking_creates_profile_and_mrn(scene):
    response = _book(scene, registration=consent_block())

    profile = scene.world.provider_profiles[(scene.patient.id, scene.provider.id)]
    assert profile.consent_status == "granted"
    assert profile.consent_timestamp is not None
    assert profile.medical_record_number is None  # R2: the MRN is on the branch profile
    assert (scene.provider.id, scene.branch.id, scene.patient.id) in scene.world.branch_profiles
    assert response.branch_medical_record_number.startswith("MOK-")
    assert scene.world.session.commits == 1


@st01("OD7-02", STAGE, "scene: patient with both profiles", SIMULATED, "An existing active profile and MRN are reused, with no block needed and no creation")
def test_od7_02_existing_profile_and_mrn_are_reused(scene):
    scene.world.add_provider_profile(scene.patient, scene.provider)
    scene.world.add_branch_profile(scene.patient, scene.provider, scene.branch, mrn="MOK-2099-900")

    response = _book(scene)

    assert response.branch_medical_record_number == "MOK-2099-900"
    assert "create_provider_profile" not in scene.world.writes
    assert "create_branch_profile" not in scene.world.writes


@st01("OD7-03", STAGE, SCENE, SIMULATED, "A repeated first-booking request creates no second profile or MRN")
def test_od7_03_second_booking_reuses_everything(scene):
    second = scene.factory.slot(scene.provider, scene.branch, scene.doctor)
    scene.world.add_slot(second)

    first = _book(scene, registration=consent_block()).branch_medical_record_number
    again = _book(scene, registration=consent_block(), slot=second).branch_medical_record_number

    assert first == again
    assert scene.world.writes.count("create_provider_profile") == 1
    assert scene.world.writes.count("create_branch_profile") == 1
    assert len(scene.world.audit_rows) == 1


@pytest.mark.skip(reason=NOT_AUTHORIZED)
@st01("OD7-04", STAGE, "SQL Server fixture, not built", NOT_RUN, "Concurrent bookings create no duplicate profile or MRN, on the real database")
def test_od7_04_concurrent_bookings_create_no_duplicates():
    raise AssertionError("Must run only on an approved SQL Server instance")


@st01("OD7-05", STAGE, SCENE + ", slot taken", SIMULATED, "A booking that fails its checks creates no profile, MRN or consent row, and doesn't commit")
def test_od7_05_failed_booking_creates_nothing(scene):
    scene.world.booked.add(scene.slot.id)

    refused = _refused(scene, registration=consent_block())

    assert refused.detail["code"] == "SLOT_UNAVAILABLE"
    _assert_nothing_written(scene)
    assert scene.world.session.rollbacks >= 1


@pytest.mark.skip(reason=NOT_AUTHORIZED)
@st01("OD7-06", STAGE, "SQL Server fixture, not built", NOT_RUN, "A failure after the profile is written leaves none behind, by real rollback")
def test_od7_06_failed_booking_rolls_back_the_profile():
    raise AssertionError("Must run only on an approved SQL Server instance")


@st01("OD7-07", STAGE, SCENE + " at tenant A", SIMULATED, "A profile created at tenant A implies nothing at tenant B, whose booking still needs its own proof")
def test_od7_07_tenant_isolation(scene):
    other = scene.factory.provider(scene.factory.tenant())
    other_branch = scene.factory.branch(other)
    other_slot = scene.factory.slot(other, other_branch, scene.doctor)
    scene.world.add_slot(other_slot)

    _book(scene, registration=consent_block())
    refused = _refused(scene, provider=other, slot=other_slot)

    assert (scene.patient.id, other.id) not in scene.world.provider_profiles
    assert refused.status_code == 404
    assert refused.detail["code"] == "PATIENT_NOT_FOUND_FOR_PROVIDER"


@st01("OD7-08", STAGE, "scene: inactive patient", SIMULATED, "An inactive patient is refused, even with a correct block, identically to an unknown one")
def test_od7_08_inactive_patient_is_refused(scene):
    inactive = dataclasses.replace(scene.patient, is_active=False)
    scene.world.add_patient(inactive)

    refused = _refused(scene, registration=consent_block())

    assert refused.status_code == 404
    assert refused.detail["code"] == "PATIENT_NOT_FOUND_FOR_PROVIDER"
    _assert_nothing_written(scene)


@st01("OD7-09", STAGE, "scene: unknown patient ID", SIMULATED, "A patient ID that doesn't exist is 404, with or without a block")
@pytest.mark.parametrize("with_block", [False, True], ids=["bare", "with-block"])
def test_od7_09_unknown_patient_is_refused(scene, with_block):
    refused = _refused(scene, patient=scene.factory.patient(), registration=consent_block() if with_block else None)

    assert refused.detail["code"] == "PATIENT_NOT_FOUND_FOR_PROVIDER"
    _assert_nothing_written(scene)


@st01("OD7-10", STAGE, "scene: inactive provider profile", SIMULATED, "R3: an inactive profile is refused clearly, with no new profile, no MRN and no reactivation")
@pytest.mark.parametrize("with_block", [False, True], ids=["bare", "with-block"])
def test_od7_10_inactive_profile_is_refused(scene, with_block):
    scene.world.add_provider_profile(scene.patient, scene.provider, active=False)

    refused = _refused(scene, registration=consent_block() if with_block else None)

    assert refused.status_code == 409
    assert refused.detail["code"] == "PROVIDER_PROFILE_INACTIVE"
    assert "reactivation" in refused.detail["message"]
    assert scene.world.provider_profiles[(scene.patient.id, scene.provider.id)].is_active is False
    assert scene.world.writes == []


@st01("OD7-11", STAGE, SCENE, SIMULATED, "R1: a bare patient_id can't reach a patient with no profile here, and looks the same as an unknown one")
def test_od7_11_bare_patient_id_is_not_enough(scene):
    known = _refused(scene)
    unknown = _refused(scene, patient=scene.factory.patient())

    assert known.status_code == unknown.status_code == 404
    assert known.detail == unknown.detail
    _assert_nothing_written(scene)


@st01("OD7-12", STAGE, SCENE, SIMULATED, "R1: wrong phone, wrong ID, or another patient's ID all answer like an unknown patient, and write nothing")
@pytest.mark.parametrize(
    "block",
    [
        {"phone": "01111111111"},
        {"phone": "not-a-phone"},
        {"national_id": "29001019999999"},
    ],
    ids=["wrong-phone", "malformed-phone", "wrong-national-id"],
)
def test_od7_12_failed_identity_is_refused(scene, block):
    refused = _refused(scene, registration=consent_block(**block))

    assert refused.status_code == 404
    assert refused.detail["code"] == "PATIENT_NOT_FOUND_FOR_PROVIDER"
    _assert_nothing_written(scene)


@st01("OD7-13", STAGE, SCENE, SIMULATED, "R1: another patient's correct ID and phone can't enrol this patient_id")
def test_od7_13_another_patients_details_are_refused(scene):
    other = dataclasses.replace(scene.factory.patient(), phone="01222222222", national_id_hash=national_id_hash("29001018888888"))
    scene.world.add_patient(other)

    refused = _refused(scene, registration=consent_block(national_id="29001018888888", phone="01222222222"))

    assert refused.status_code == 404
    _assert_nothing_written(scene)


@st01("OD7-14", STAGE, SCENE, SIMULATED, "A malformed national ID is refused on format, and nothing is written")
def test_od7_14_malformed_national_id(scene):
    refused = _refused(scene, registration=consent_block(national_id="12345678901abc"))

    assert refused.status_code == 422
    assert refused.detail["code"] == "INVALID_NATIONAL_ID"
    _assert_nothing_written(scene)


@st01("OD7-15", STAGE, "schema only", SIMULATED, "R4: a block without explicit consent, a source and a real time is refused before the service runs")
@pytest.mark.parametrize(
    "change",
    [
        {"consent_granted": None},
        {"consent_granted": False},
        {"consent_source": None},
        {"consent_source": "import"},
        {"consent_source": "patient_voice"},
        {"consent_source": "patient_app"},
        {"consent_source": "booking_request"},
        {"consent_obtained_at": None},
        {"consent_obtained_at": "2020-01-01T10:00:00"},
        {"consent_obtained_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()},
    ],
    ids=["no-consent", "consent-false", "no-source", "import-source", "voice-source", "app-source", "invented-source", "no-time", "naive-time", "future-time"],
)
def test_od7_15_missing_consent_is_refused(change):
    block = {**consent_block(), **change}
    block = {key: value for key, value in block.items() if value is not None}

    with pytest.raises(ValidationError):
        StaffBookingCreate(patient_id=uuid4(), slot_id=uuid4(), service_id=uuid4(), created_by_reference="mock", first_visit_registration=block)


@st01("OD7-16", STAGE, SCENE + ", two branches", SIMULATED, "R2: different branches get independent MRNs for one patient")
def test_od7_16_branches_get_independent_mrns(scene):
    other_branch = scene.factory.branch(scene.provider, mrn_code="DST")
    other_slot = scene.factory.slot(scene.provider, other_branch, scene.doctor)
    scene.world.add_slot(other_slot)

    first = _book(scene, registration=consent_block())
    second = _book(scene, slot=other_slot)

    assert (scene.provider.id, scene.branch.id, scene.patient.id) in scene.world.branch_profiles
    assert (scene.provider.id, other_branch.id, scene.patient.id) in scene.world.branch_profiles
    assert scene.world.branch_profiles[(scene.provider.id, scene.branch.id, scene.patient.id)]["id"] != scene.world.branch_profiles[(scene.provider.id, other_branch.id, scene.patient.id)]["id"]
    assert first.branch_medical_record_number and second.branch_medical_record_number
    assert scene.world.writes.count("create_provider_profile") == 1


@st01("OD7-17", STAGE, SCENE, SIMULATED, "If another booking registers the patient between the first check and creation, its profile is reused")
def test_od7_17_interleaved_registration_is_reused(scene):
    # Deterministic: the 2nd read of the profile is the re-check just before creation.
    def other_booking_commits():
        scene.world.add_provider_profile(scene.patient, scene.provider)

    scene.world.before_provider_profile_read.extend([lambda: None, other_booking_commits])

    _book(scene, registration=consent_block())

    assert "create_provider_profile" not in scene.world.writes
    assert scene.world.audit_rows == []


@st01("OD7-18", STAGE, SCENE, SIMULATED, "If another booking wins the race at creation, this one gets a clear conflict, not BOOKING_CONFLICT, and creates nothing")
def test_od7_18_duplicate_at_creation_is_a_clear_conflict(scene):
    scene.world.before_create_provider_profile.append(lambda: scene.world.add_provider_profile(scene.patient, scene.provider))

    refused = _refused(scene, registration=consent_block())

    assert refused.status_code == 409
    assert refused.detail["code"] == "PROFILE_CREATE_CONFLICT"
    assert "create_provider_profile" not in scene.world.writes
    assert scene.world.session.rollbacks >= 1


@st01("OD7-19", STAGE, SCENE, SIMULATED, "Repeated identity failures are throttled, and a right answer doesn't get through once throttled")
def test_od7_19_identity_guessing_is_throttled(scene):
    for _ in range(3):
        assert _refused(scene, registration=consent_block(phone="01111111111")).status_code == 404

    throttled = _refused(scene, registration=consent_block())

    assert throttled.status_code == 429
    assert throttled.detail["code"] == "IDENTITY_VERIFY_THROTTLED"
    _assert_nothing_written(scene)


@st01("OD7-20", STAGE, SCENE, SIMULATED, "R4: consent source, actor, patient, tenant and branch are in one audit row, with no ID or phone in it")
def test_od7_20_consent_is_traceable(scene):
    _book(scene, registration=consent_block())

    (row,) = scene.world.audit_rows
    branch_profile = scene.world.branch_profiles[(scene.provider.id, scene.branch.id, scene.patient.id)]
    assert row.action == "patient_registration.consent.staff"
    assert row.outcome == "success"
    assert row.provider_id == scene.provider.id
    assert row.patient_id == scene.patient.id
    assert row.resource_type == "patient_branch_profile"
    assert row.resource_id == str(branch_profile["id"])
    assert row.user_id is not None and row.membership_id is not None
    text = " ".join(str(value) for value in (row.action, row.resource_type, row.resource_id))
    assert NATIONAL_ID not in text and PHONE not in text


@st01("OD7-21", STAGE, SCENE, SIMULATED, "The raw national ID and phone never reach the idempotency payload")
def test_od7_21_identity_stays_out_of_idempotency(scene):
    idempotency = RecordingIdempotency()

    _book(scene, registration=consent_block(), key="mock-key-0001", idempotency=idempotency)

    (payload,) = idempotency.payloads
    assert "first_visit_registration" not in payload
    assert NATIONAL_ID not in str(payload) and PHONE not in str(payload)


@st01("OD7-22", STAGE, SCENE, SIMULATED, "OD-7-A: the AI route, with a correct national ID, hands off to the Front Desk and creates nothing")
def test_od7_22_ai_booking_cannot_register(scene):
    with pytest.raises(HTTPException) as refused:
        service_for(scene.world).create_confirmed_booking(
            provider_id=scene.provider.id,
            provider_timezone=scene.provider.timezone,
            data=AppointmentCreateRequest(national_id=NATIONAL_ID, slot_id=scene.slot.id, service_id=scene.service.id, channel="voice"),
        )

    assert refused.value.status_code == 409
    assert refused.value.detail["code"] == "FRONT_DESK_HANDOFF_REQUIRED"
    _assert_nothing_written(scene)


@st01("OD7-23", STAGE, "scene: inactive provider profile", SIMULATED, "R3 and R7: the AI route gets the same inactive-profile answer as staff")
def test_od7_23_ai_gets_the_same_inactive_answer(scene):
    scene.world.add_provider_profile(scene.patient, scene.provider, active=False)

    with pytest.raises(HTTPException) as refused:
        service_for(scene.world).create_confirmed_booking(
            provider_id=scene.provider.id,
            provider_timezone=scene.provider.timezone,
            data=AppointmentCreateRequest(national_id=NATIONAL_ID, slot_id=scene.slot.id, service_id=scene.service.id, channel="voice"),
        )

    assert refused.value.status_code == 409
    assert refused.value.detail["code"] == "PROVIDER_PROFILE_INACTIVE"


@st01("OD7-24", STAGE, SCENE, SIMULATED, "R1 and R7: a registration block without its audit hook and throttle fails closed")
def test_od7_24_registration_needs_its_audit(scene):
    with pytest.raises(RuntimeError):
        service_for(scene.world).create_confirmed_booking(
            provider_id=scene.provider.id,
            provider_timezone=scene.provider.timezone,
            data=StaffBookingCreate(patient_id=scene.patient.id, slot_id=scene.slot.id, service_id=scene.service.id, created_by_reference="mock", first_visit_registration=consent_block()),
        )

    _assert_nothing_written(scene)


@st01("OD7-25", STAGE, "source object", DIRECT, "OD-7-B and Q4: the service has no resolve operation left that could register anyone")
def test_od7_25_resolve_cannot_register_an_existing_patient():
    assert not hasattr(PatientService, "resolve_for_booking")
