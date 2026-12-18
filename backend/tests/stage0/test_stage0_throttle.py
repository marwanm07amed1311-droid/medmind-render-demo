"""S0-04: one person has one throttle identity, whichever digit form was typed.

Since Stage 0.1 only the staff first-visit check uses this key: the AI identity routes read nothing.
SIMULATED for storage. The normalization, key derivation and throttle object are real.
"""

from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core.patient_identity import identity_throttle_key, normalize_national_id
from app.schemas.appointment import StaffBookingCreate
from tests.st01.booking_fakes import NATIONAL_ID, audit_service_for, consent_block, service_for, staff_context_for

from .support import PROTECTOR, scene  # noqa: F401

WRONG_PHONE = "01111111111"
_ARABIC = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
_PERSIAN = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
ARABIC_ID = NATIONAL_ID.translate(_ARABIC)
PERSIAN_ID = NATIONAL_ID.translate(_PERSIAN)
MIXED_ID = NATIONAL_ID[:7] + NATIONAL_ID[7:].translate(_ARABIC)
FORMS = {"western": NATIONAL_ID, "arabic-indic": ARABIC_ID, "persian": PERSIAN_ID, "mixed": MIXED_ID}
INVALID = {
    "letter": "2900101123456x",
    "short": "290010112345",
    "fullwidth": "２９００１０１１２３４５６７",
    "devanagari": "२९००१०११२३४५६७",
    "symbol": "2900101123456-",
}


def test_s0_t01_every_accepted_form_normalizes_to_one_value():
    assert {normalize_national_id(form) for form in FORMS.values()} == {NATIONAL_ID}


def test_s0_t02_every_accepted_form_has_one_throttle_key():
    provider_id = uuid4()

    assert len({identity_throttle_key(provider_id, form) for form in FORMS.values()}) == 1


def test_s0_t03_the_key_is_scoped_to_the_provider():
    assert identity_throttle_key(uuid4(), NATIONAL_ID) != identity_throttle_key(uuid4(), NATIONAL_ID)


@pytest.mark.parametrize("form", FORMS.values(), ids=FORMS.keys())
def test_s0_t04_the_key_never_holds_the_id(form):
    key = identity_throttle_key(uuid4(), form)

    assert NATIONAL_ID not in key and form not in key


@pytest.mark.parametrize("value", INVALID.values(), ids=INVALID.keys())
def test_s0_t05_malformed_input_gets_no_key(value):
    with pytest.raises(ValueError):
        identity_throttle_key(uuid4(), value)


def _first_visit(scene, block):
    staff = staff_context_for(scene.provider)
    service = service_for(scene.world)
    service.identity_protector = PROTECTOR  # the real normalization, which the shared fake doesn't do
    return service.create_confirmed_booking(
        provider_id=scene.provider.id, provider_timezone=scene.provider.timezone,
        data=StaffBookingCreate(patient_id=scene.patient.id, slot_id=scene.slot.id, service_id=scene.service.id, created_by_reference="mock", first_visit_registration=block),
        registration_audit=audit_service_for(scene.world).first_visit_registration_hook(staff=staff),
        identity_throttle=scene.world.throttle,
    )


def test_s0_t11_first_visit_cannot_be_bypassed_by_another_form(scene):
    forms = [NATIONAL_ID, ARABIC_ID, PERSIAN_ID]
    for form in forms:
        with pytest.raises(HTTPException) as refused:
            _first_visit(scene, consent_block(national_id=form, phone=WRONG_PHONE))
        assert refused.value.status_code == 404

    with pytest.raises(HTTPException) as throttled:
        _first_visit(scene, consent_block(national_id=MIXED_ID))

    assert throttled.value.status_code == 429
    assert scene.world.writes == []
