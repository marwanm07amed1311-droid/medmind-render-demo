"""P0.0: NC-6 / CD-1 Option B — one service-layer code, legacy wire code kept on POST /staff/appointments."""

from __future__ import annotations

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.services.patient_branch_profile_service import (
    INACTIVE_REGISTRATION_CODE,
    LEGACY_INACTIVE_PROFILE_CODE,
    LEGACY_INACTIVE_PROFILE_MESSAGE,
    PatientBranchProfileService,
)


class InactiveRepository:
    def get_existing_profile(self, **_):
        return {"id": uuid4(), "is_active": False, "medical_record_number": "MRN"}


@pytest.mark.parametrize("call", ["resolve", "require_active_registration"])
def test_both_service_paths_raise_the_canonical_code(call):
    service = PatientBranchProfileService(InactiveRepository())
    kwargs = {"provider_id": uuid4(), "branch_id": uuid4(), "patient_id": uuid4()}
    if call == "resolve":
        kwargs["year"] = 2026
    with pytest.raises(HTTPException) as exc:
        getattr(service, call)(**kwargs)
    assert exc.value.status_code == 409 and exc.value.detail["code"] == INACTIVE_REGISTRATION_CODE


def test_the_staff_create_route_keeps_the_legacy_wire_code(monkeypatch):
    from app.api.routers import staff_appointments

    class Service:
        def create_confirmed_booking(self, **_):
            raise HTTPException(status_code=409, detail={"code": INACTIVE_REGISTRATION_CODE, "message": "x"})

    audit = SimpleNamespace(appointment_write_hook=lambda **_: None, first_visit_registration_hook=lambda **_: None)
    data = SimpleNamespace(model_dump=lambda: {})
    monkeypatch.setattr(staff_appointments, "StaffBookingCreate", lambda **kw: kw)
    with pytest.raises(HTTPException) as exc:
        staff_appointments.create_staff_appointment(
            data=data, provider=SimpleNamespace(id=uuid4(), timezone="Africa/Cairo"),
            staff=SimpleNamespace(user_id=uuid4()), service=Service(), audit=audit, identity_throttle=None, idempotency_key="k" * 16,
        )
    assert exc.value.status_code == 409
    assert exc.value.detail == {"code": LEGACY_INACTIVE_PROFILE_CODE, "message": LEGACY_INACTIVE_PROFILE_MESSAGE}
