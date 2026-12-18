"""S0-01, S0-02, S0-03: the AI booking path hands off instead of registering or confirming.

Since Stage 0.1 the HTTP route hands off before reaching the service (Q4). The service-level tests here
show the second layer: what the service does on its own, including the Q12 branch rule.

SIMULATED. Real AppointmentService and route code over in-memory fakes. "Nothing written" means no write
was attempted. Real rollback and locks are not shown here.
"""

import dataclasses
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas.appointment import (
    AppointmentCreateRequest,
    AppointmentRescheduleRequest,
    StaffAppointmentCreateRequest,
    StaffBookingCreate,
)
from tests.st01.booking_fakes import NATIONAL_ID, PHONE, service_for

from .support import HANDOFF, OTHER_NATIONAL_ID, api, assert_no_side_effects, scene, use_booking_world  # noqa: F401

CREATE = "/api/v1/appointments"


def _ai_book(scene, *, national_id=NATIONAL_ID, channel="voice"):
    return service_for(scene.world).create_confirmed_booking(
        provider_id=scene.provider.id,
        provider_timezone=scene.provider.timezone,
        data=AppointmentCreateRequest(national_id=national_id, slot_id=scene.slot.id, service_id=scene.service.id, channel=channel),
    )


def _handoff(scene, **kwargs):
    with pytest.raises(HTTPException) as refused:
        _ai_book(scene, **kwargs)
    return refused.value


def _body(scene, **extra):
    return {"national_id": NATIONAL_ID, "slot_id": str(scene.slot.id), "service_id": str(scene.service.id), "channel": "voice", **extra}


def test_s0_h01_new_patient_hands_off_and_nothing_happens(scene):
    refused = _handoff(scene, national_id=OTHER_NATIONAL_ID)

    assert refused.status_code == 409
    assert refused.detail["code"] == HANDOFF
    assert refused.detail["handoff"] == {
        "required": True, "reason_category": "patient_verification_required", "next_actor": "front_desk", "booking_created": False,
        "slot_consumed_or_held": False, "registration_created": False, "consent_recorded": False,
    }
    assert_no_side_effects(scene)
    assert scene.world.provider_profiles == {}
    assert scene.world.branch_profiles == {}


def test_s0_h02_patient_registered_elsewhere_gets_the_identical_answer(scene):
    other = scene.factory.provider(scene.factory.tenant())
    scene.world.add_provider_profile(scene.patient, other)

    elsewhere = _handoff(scene)
    unknown = _handoff(scene, national_id=OTHER_NATIONAL_ID)

    assert elsewhere.status_code == unknown.status_code
    assert elsewhere.detail == unknown.detail
    assert_no_side_effects(scene)
    assert (scene.patient.id, scene.provider.id) not in scene.world.provider_profiles


def test_s0_h03_globally_inactive_patient_gets_the_identical_answer(scene):
    scene.world.add_patient(dataclasses.replace(scene.patient, is_active=False))

    assert _handoff(scene).detail == _handoff(scene, national_id=OTHER_NATIONAL_ID).detail
    assert_no_side_effects(scene)


def test_s0_h04_missing_branch_registration_is_not_created_on_the_ai_route(scene):
    scene.world.add_provider_profile(scene.patient, scene.provider)

    refused = _handoff(scene)

    assert refused.detail["code"] == HANDOFF
    assert scene.world.branch_profiles == {}
    assert_no_side_effects(scene)
    assert scene.world.session.rollbacks >= 1


def test_s0_h05_no_consent_is_fabricated(scene):
    scene.world.add_provider_profile(scene.patient, scene.provider)

    _handoff(scene)

    profile = scene.world.provider_profiles[(scene.patient.id, scene.provider.id)]
    assert profile.consent_status == "pending"
    assert profile.consent_timestamp is None
    assert scene.world.audit_rows == []


def test_s0_h06_handoff_discloses_no_patient_or_tenant_detail(scene):
    other = scene.factory.provider(scene.factory.tenant())
    scene.world.add_provider_profile(scene.patient, other)

    text = str(_handoff(scene).detail)

    for value in (NATIONAL_ID, PHONE, scene.patient.full_name_en, scene.patient.patient_code, str(scene.patient.id), str(other.id), other.tenant_key):
        assert value not in text


def test_s0_h07_repeating_changes_nothing(scene):
    for _ in range(3):
        assert _handoff(scene, national_id=OTHER_NATIONAL_ID).detail["code"] == HANDOFF

    assert_no_side_effects(scene)


@pytest.mark.parametrize("channel", ["voice", "whatsapp", "web", "mobile"])
def test_s0_h08_the_channel_field_changes_nothing(scene, channel):
    assert _handoff(scene, national_id=OTHER_NATIONAL_ID, channel=channel).detail["code"] == HANDOFF
    assert_no_side_effects(scene)


def test_s0_h09_other_ai_routes_answer_unknown_and_elsewhere_alike(scene):
    other = scene.factory.provider(scene.factory.tenant())
    scene.world.add_provider_profile(scene.patient, other)

    def reschedule(national_id):
        with pytest.raises(HTTPException) as refused:
            service_for(scene.world).reschedule_booking(
                provider_id=scene.provider.id, provider_timezone=scene.provider.timezone, appointment_reference="APT-NONE",
                data=AppointmentRescheduleRequest(national_id=national_id, new_slot_id=scene.slot.id),
            )
        return refused.value

    elsewhere, unknown = reschedule(NATIONAL_ID), reschedule(OTHER_NATIONAL_ID)

    assert elsewhere.status_code == unknown.status_code == 404
    assert elsewhere.detail == unknown.detail


# ---------------------------------------------------------------- over HTTP


def test_s0_b01_unauthorized_ai_request_cannot_book(api, scene):
    use_booking_world(api, scene.world)
    scene.world.add_provider_profile(scene.patient, scene.provider)

    assert api.call("POST", CREATE, _body(scene), token=None).status_code == 401
    assert api.call("POST", CREATE, _body(scene), token="w" * 40).status_code == 401
    assert_no_side_effects(scene)


def test_s0_b02_handoff_over_http_has_the_full_contract(api, scene):
    use_booking_world(api, scene.world)

    response = api.call("POST", CREATE, _body(scene))

    assert response.status_code == 409
    body = response.json()["detail"]
    assert body["code"] == HANDOFF
    assert body["handoff"]["next_actor"] == "front_desk"
    assert body["handoff"]["booking_created"] is False
    assert NATIONAL_ID not in response.text
    assert_no_side_effects(scene)


@pytest.mark.parametrize(
    "claim",
    [
        {"consent_granted": True},
        {"consent_status": "granted", "consent_source": "patient_voice"},
        {"identity_verified": True, "patient_verified": True},
        {"created_by_type": "patient"},
        {"created_by_type": "system", "created_by_reference": "front-desk"},
        {"first_visit_registration": {"national_id": NATIONAL_ID, "phone": PHONE, "consent_granted": True, "consent_source": "staff", "consent_obtained_at": "2020-01-01T10:00:00+00:00"}},
    ],
    ids=["consent-flag", "consent-status", "verified-flags", "as-patient", "as-system", "staff-block"],
)
def test_s0_b03_caller_supplied_fields_cannot_bypass(api, scene, claim):
    use_booking_world(api, scene.world)

    response = api.call("POST", CREATE, _body(scene, **claim))

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == HANDOFF
    assert_no_side_effects(scene)


def test_s0_b04_a_service_cannot_claim_to_be_staff(api, scene):
    use_booking_world(api, scene.world)

    response = api.call("POST", CREATE, _body(scene, created_by_type="staff"))

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "SERVICE_CANNOT_ACT_AS_STAFF"
    assert_no_side_effects(scene)


def test_s0_b05_service_layer_alone_would_book_an_eligible_patient(scene):
    # The route never gets this far (Q4). Kept so the service's own rule stays visible.
    scene.world.add_provider_profile(scene.patient, scene.provider)
    scene.world.add_branch_profile(scene.patient, scene.provider, scene.branch, mrn="MOK-2099-900")

    response = _ai_book(scene)

    assert response.branch_medical_record_number == "MOK-2099-900"
    assert scene.world.session.commits == 1
    assert "create_branch_profile" not in scene.world.writes
    assert "create_provider_profile" not in scene.world.writes


def test_s0_b06_eligible_existing_patient_hands_off_over_http(api, scene):
    use_booking_world(api, scene.world)
    scene.world.add_provider_profile(scene.patient, scene.provider)
    scene.world.add_branch_profile(scene.patient, scene.provider, scene.branch)

    response = api.call("POST", CREATE, _body(scene))

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == HANDOFF
    assert_no_side_effects(scene)


def test_s0_b07_the_staff_route_is_not_changed_by_the_ai_rule(scene):
    # Q12 applies to the AI path. Staff bookings keep creating the branch profile.
    scene.world.add_provider_profile(scene.patient, scene.provider)

    response = service_for(scene.world).create_confirmed_booking(
        provider_id=scene.provider.id, provider_timezone=scene.provider.timezone,
        data=StaffBookingCreate(patient_id=scene.patient.id, slot_id=scene.slot.id, service_id=scene.service.id, created_by_reference="mock-staff"),
    )

    assert response.branch_medical_record_number.startswith("MOK-")
    assert "create_branch_profile" in scene.world.writes


@pytest.mark.parametrize("source", ["patient_voice", "patient_app", "import", "ai_agent"])
def test_s0_b08_staff_cannot_claim_consent_from_a_channel_with_no_mechanism(source):
    block = {"national_id": NATIONAL_ID, "phone": PHONE, "consent_granted": True, "consent_source": source, "consent_obtained_at": "2020-01-01T10:00:00+00:00"}

    with pytest.raises(ValidationError):
        StaffAppointmentCreateRequest(patient_id=uuid4(), slot_id=uuid4(), service_id=uuid4(), first_visit_registration=block)
