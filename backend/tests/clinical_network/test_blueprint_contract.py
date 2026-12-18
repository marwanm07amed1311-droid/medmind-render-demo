"""Blueprint-contract additions (encounters, lab orders, time off, consents, path aliases).

OFFLINE EVIDENCE ONLY (in-memory SQLite): proves application logic and authorization, not SQL Server behaviour.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models.appointment import Appointment
from app.models.clinical_orders import ServiceRequest
from app.models.doctor import DoctorBranch
from app.models.scheduling import DoctorAvailabilitySlot
from tests.clinical_network.world import World


@pytest.fixture()
def bp(monkeypatch, tmp_path):
    from app.api.clinical_network import clinical_network_routers
    from app.api.routers import admin_providers, admin_working_hours, auth, patient_access, provider_relationships, staff_ehr

    w = World(
        monkeypatch, tmp_path,
        routers=[auth.router, staff_ehr.router, patient_access.directory_router, admin_providers.router,
                 provider_relationships.router, admin_working_hours.router, *clinical_network_routers()],
    )
    w.h1, w.l1, w.h2 = w.org("hosp-1", "hospital"), w.org("lab-1", "diagnostic_lab"), w.org("hosp-2", "hospital")
    w.root = w.staff(w.h1, "root", "provider_admin", email="root@medmind.test")
    w.admin, w.desk = w.staff(w.h1, "admin", "provider_admin"), w.staff(w.h1, "desk", "receptionist")
    w.dr_a, w.dr_b = w.staff(w.h1, "a", "doctor"), w.staff(w.h1, "b", "doctor")
    w.l1_admin, w.tech = w.staff(w.l1, "admin", "provider_admin"), w.staff(w.l1, "tech", "lab_staff")
    w.h2_admin, w.h2_dr = w.staff(w.h2, "admin", "provider_admin"), w.staff(w.h2, "dr", "doctor")
    w.p1 = w.patient(w.h1, phone="01011112222")
    with w.factory() as s:
        for staff in (w.dr_a, w.dr_b):
            s.add(DoctorBranch(id=uuid4(), provider_id=w.h1.id, doctor_id=staff.doctor_id, branch_id=w.h1.branch_id, is_primary=True, is_active=True))
        s.commit()
    return w


_slot_counter = iter(range(1, 1000))


def make_appointment(w, patient, doctor, *, status="confirmed"):
    n = next(_slot_counter)
    with w.factory() as s:
        slot = DoctorAvailabilitySlot(
            id=uuid4(), provider_id=w.h1.id, doctor_id=doctor.doctor_id, branch_id=w.h1.branch_id,
            slot_date=date.today(), start_time=time(n // 60 % 24, n % 60), end_time=time(n // 60 % 24, n % 60, 30), status="booked",
        )
        s.add(slot)
        s.flush()
        appt = Appointment(
            id=uuid4(), provider_id=w.h1.id, appointment_reference=f"AP-{uuid4().hex[:8]}", patient_id=patient.id,
            patient_name="Test", phone="01011112222", slot_id=slot.id, doctor_id=doctor.doctor_id, branch_id=w.h1.branch_id,
            scheduled_date=slot.slot_date, start_time=slot.start_time, end_time=slot.end_time, status=status,
            confirmed_at=datetime.now(timezone.utc) if status == "confirmed" else None,
            cancelled_at=datetime.now(timezone.utc) if status == "cancelled" else None,
            cancellation_reason="test" if status == "cancelled" else None,
        )
        s.add(appt)
        s.commit()
        return appt.id


# ------------------------------------------------------------------ route contract
def test_every_blueprint_route_is_mounted(bp):
    spec = bp.client.app.openapi()["paths"]
    paths = {(m.upper(), p) for p, ops in spec.items() for m in ops}
    expected = [
        ("POST", "/api/v1/encounters"), ("GET", "/api/v1/encounters/{encounter_id}"), ("POST", "/api/v1/lab-orders"),
        ("POST", "/api/v1/lab-reports/{report_id}/release"), ("GET", "/api/v1/notifications"),
        ("POST", "/api/v1/time-off"), ("POST", "/api/v1/schedules"), ("POST", "/api/v1/users"),
        ("POST", "/api/v1/providers"), ("POST", "/api/v1/providers/{provider_id}/branches"),
        ("GET", "/api/v1/patients/{patient_id}/consents"), ("POST", "/api/v1/patients/{patient_id}/consents"),
        ("GET", "/api/v1/patients/{patient_id}/ehr"), ("GET", "/api/v1/patients/{patient_id}/conditions"),
        ("GET", "/api/v1/patients/{patient_id}/allergies"), ("GET", "/api/v1/patients/{patient_id}/medications"),
        ("GET", "/api/v1/patients/{patient_id}/encounters"), ("POST", "/api/v1/clinical-notes/{note_id}/sign"),
        ("POST", "/api/v1/diagnostics/lab/upload"), ("POST", "/api/v1/diagnostics/radiology/upload"),
    ]
    missing = [e for e in expected if e not in paths]
    assert not missing, missing


def test_me_routes_are_not_shadowed_by_patient_id_routes(bp):
    # "me" must reach the portal route (401 without a patient token), not a UUID validation error (422).
    assert bp.client.get("/api/v1/patients/me/consents").status_code == 401


def test_fhir_is_served_at_root_without_version_prefix(monkeypatch, tmp_path):
    from app.api.clinical_network import root_routers

    World(monkeypatch, tmp_path)  # configures env
    app = FastAPI()
    for r in root_routers():
        app.include_router(r)
    assert TestClient(app).get("/fhir/metadata").status_code == 200


# ------------------------------------------------------------------ encounters
def test_doctor_opens_encounter_from_own_appointment(bp):
    appt = make_appointment(bp, bp.p1, bp.dr_a)
    r = bp.client.post("/api/v1/encounters", json={"patient_id": str(bp.p1.id), "appointment_id": str(appt)}, headers=bp.dr_a.headers)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["status"] == "in_progress" and body["appointment_id"] == str(appt) and body["doctor_id"] == str(bp.dr_a.doctor_id)
    assert bp.client.get(f"/api/v1/encounters/{body['id']}", headers=bp.dr_a.headers).status_code == 200
    again = bp.client.post("/api/v1/encounters", json={"patient_id": str(bp.p1.id), "appointment_id": str(appt)}, headers=bp.dr_a.headers)
    assert again.status_code == 409 and again.json()["detail"]["code"] == "ENCOUNTER_EXISTS"


def test_encounter_refused_for_other_doctor_cancelled_and_non_doctor(bp):
    appt = make_appointment(bp, bp.p1, bp.dr_a)
    body = {"patient_id": str(bp.p1.id), "appointment_id": str(appt)}
    assert bp.client.post("/api/v1/encounters", json=body, headers=bp.dr_b.headers).status_code == 404
    assert bp.client.post("/api/v1/encounters", json=body, headers=bp.desk.headers).status_code == 403
    cancelled = make_appointment(bp, bp.p1, bp.dr_a, status="cancelled")
    r = bp.client.post("/api/v1/encounters", json={"patient_id": str(bp.p1.id), "appointment_id": str(cancelled)}, headers=bp.dr_a.headers)
    assert r.status_code == 404
    wrong_patient = bp.patient(bp.h1, phone="01099998888")
    r = bp.client.post("/api/v1/encounters", json={"patient_id": str(wrong_patient.id), "appointment_id": str(appt)}, headers=bp.dr_a.headers)
    assert r.status_code == 404


def test_encounter_not_readable_across_tenants_or_by_unrelated_doctor(bp):
    appt = make_appointment(bp, bp.p1, bp.dr_a)
    enc = bp.client.post("/api/v1/encounters", json={"patient_id": str(bp.p1.id), "appointment_id": str(appt)}, headers=bp.dr_a.headers).json()["id"]
    assert bp.client.get(f"/api/v1/encounters/{enc}", headers=bp.h2_dr.headers).status_code == 404
    assert bp.client.get(f"/api/v1/encounters/{enc}", headers=bp.dr_b.headers).status_code in (403, 404)


# ------------------------------------------------------------------ lab orders
def _lab_setup(w):
    c = w.client
    for code, cat in (("CBC", "lab_test"), ("CXR", "radiology_exam")):
        assert c.post("/api/v1/service-catalog", json={"code": code, "category": cat, "name_en": code, "name_ar": code}, headers=w.root.headers).status_code == 201
    w.rel = w.relate(w.h1, w.l1)
    ag = c.post("/api/v1/service-agreements", json={"relationship_id": str(w.rel), "service_codes": ["CBC", "CXR"]}, headers=w.admin.headers)
    assert ag.status_code == 201, ag.text
    assert c.post(f"/api/v1/service-agreements/{ag.json()['id']}/status", json={"contract_status": "active"}, headers=w.l1_admin.headers).status_code == 200
    w.enc = w.encounter(w.h1, w.p1, w.dr_a)


def _grant_consent(w):
    r = w.client.post(f"/api/v1/patients/{w.p1.id}/consents", json={"consent_type": "cross_provider_sharing", "status": "granted"}, headers=w.desk.headers)
    assert r.status_code == 200, r.text


def test_post_lab_orders_creates_request_referral_and_lab_order(bp):
    _lab_setup(bp)
    _grant_consent(bp)
    body = {"patient_id": str(bp.p1.id), "encounter_id": str(bp.enc), "performing_provider_id": str(bp.l1.id), "service_code": "CBC", "clinical_question": "Anaemia"}
    r = bp.client.post("/api/v1/lab-orders", json=body, headers=bp.dr_a.headers)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["lab_order_id"] and out["authorization_reference"].startswith("REF-") and out["performing_provider_id"] == str(bp.l1.id)
    # The lab accepts the referral, then sees the order with minimum necessary data only.
    assert bp.client.post(f"/api/v1/referrals/{out['referral_id']}/accept", headers=bp.tech.headers).status_code == 200
    seen = bp.client.get(f"/api/v1/lab-orders/{out['lab_order_id']}", headers=bp.tech.headers)
    assert seen.status_code == 200
    assert "national_id" not in seen.text


def test_lab_order_rules_still_enforced_and_no_orphan_request(bp):
    _lab_setup(bp)
    body = {"patient_id": str(bp.p1.id), "encounter_id": str(bp.enc), "performing_provider_id": str(bp.l1.id), "service_code": "CBC"}
    # No cross-provider consent yet.
    r = bp.client.post("/api/v1/lab-orders", json=body, headers=bp.dr_a.headers)
    assert r.status_code == 409 and r.json()["detail"]["code"] == "CONSENT_REQUIRED"
    with bp.factory() as s:
        statuses = [x.status for x in s.scalars(select(ServiceRequest))]
    assert statuses == ["cancelled"], statuses
    # A radiology code is not a lab order.
    r = bp.client.post("/api/v1/lab-orders", json={**body, "service_code": "CXR"}, headers=bp.dr_a.headers)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "NOT_A_LAB_TEST"
    # Unapproved pairing, non-doctor, other tenant's doctor.
    _grant_consent(bp)
    assert bp.client.post("/api/v1/lab-orders", json={**body, "performing_provider_id": str(bp.h2.id)}, headers=bp.dr_a.headers).status_code in (403, 422)
    assert bp.client.post("/api/v1/lab-orders", json=body, headers=bp.desk.headers).status_code == 403
    assert bp.client.post("/api/v1/lab-orders", json=body, headers=bp.h2_dr.headers).status_code in (403, 404)


# ------------------------------------------------------------------ time off
# Slot generation uses T-SQL ("dbo.") statements that SQLite cannot run, so these tests drive the REAL
# WorkingHoursService and TimeOffService against the real database tables for time off, with the
# T-SQL-only repository calls replaced by an in-memory recorder. SQL Server generation is NOT EXECUTED.
class _RecordingRepo:
    def __init__(self, session, schedules):
        self.session, self._schedules, self.inserted = session, schedules, []

    def list_schedulable(self, **_):
        return self._schedules

    def existing_slot_keys(self, **_):
        return set()

    def insert_slot(self, **kw):
        self.inserted.append(kw)


def target_date() -> date:
    return date.today() + timedelta(days=3)


def _generate(w, *, schedule_end=time(11, 0)):
    from types import SimpleNamespace

    from app.schemas.working_hours import SlotGenerationRequest
    from app.services.working_hours_service import WorkingHoursService

    schedule = SimpleNamespace(
        id=uuid4(), doctor_id=w.dr_a.doctor_id, branch_id=w.h1.branch_id, day_of_week=target_date().weekday(),
        start_time=time(9, 0), end_time=schedule_end, slot_duration_minutes=30,
    )
    with w.factory() as session:
        repo = _RecordingRepo(session, [schedule])
        WorkingHoursService(repo).generate_slots(
            w.h1.id, "Africa/Cairo", SlotGenerationRequest(date_from=target_date(), date_to=target_date(), doctor_id=w.dr_a.doctor_id, branch_id=w.h1.branch_id)
        )
        return repo.inserted


def _post_time_off(w, **extra):
    body = {"doctor_id": str(w.dr_a.doctor_id), "branch_id": str(w.h1.branch_id), "exception_date": target_date().isoformat(), **extra}
    return w.client.post("/api/v1/time-off", json=body, headers=w.admin.headers)


def test_generation_without_time_off_creates_all_slots(bp):
    assert len(_generate(bp)) == 4


def test_time_off_prevents_slot_generation(bp):
    r = _post_time_off(bp, reason="Leave")
    assert r.status_code == 201, r.text
    assert _generate(bp) == []
    assert _post_time_off(bp).status_code == 409


def test_custom_hours_replace_weekly_hours(bp):
    r = _post_time_off(bp, exception_type="custom_hours", start_time="09:00:00", end_time="10:00:00")
    assert r.status_code == 201, r.text
    slots = _generate(bp)
    assert [(x["start_time"], x["end_time"]) for x in slots] == [(time(9, 0), time(9, 30)), (time(9, 30), time(10, 0))]


def test_cancelled_time_off_no_longer_blocks_generation(bp):
    tid = _post_time_off(bp).json()["id"]
    assert bp.client.delete(f"/api/v1/time-off/{tid}", headers=bp.admin.headers).status_code == 204
    assert len(_generate(bp)) == 4


def test_time_off_blocks_free_slots_but_not_booked_ones(bp):
    with bp.factory() as s:
        for i, status in enumerate(("available", "available", "booked", "held")):
            s.add(DoctorAvailabilitySlot(
                id=uuid4(), provider_id=bp.h1.id, doctor_id=bp.dr_a.doctor_id, branch_id=bp.h1.branch_id, slot_date=target_date(),
                start_time=time(9 + i, 0), end_time=time(9 + i, 30), status=status,
                hold_expires_at=datetime.now(timezone.utc) + timedelta(minutes=5) if status == "held" else None,
                hold_reference="h" if status == "held" else None,
            ))
        s.commit()
    r = _post_time_off(bp)
    assert r.status_code == 201 and r.json()["blocked_slots"] == 2
    with bp.factory() as s:
        statuses = sorted(x.status for x in s.scalars(select(DoctorAvailabilitySlot)))
    assert statuses == ["blocked", "blocked", "booked", "held"]


def test_time_off_validation_and_tenant_isolation(bp):
    base = {"doctor_id": str(bp.dr_a.doctor_id), "branch_id": str(bp.h1.branch_id), "exception_date": target_date().isoformat()}
    assert bp.client.post("/api/v1/time-off", json={**base, "exception_type": "custom_hours"}, headers=bp.admin.headers).status_code == 422
    assert bp.client.post("/api/v1/time-off", json={**base, "start_time": "09:00:00"}, headers=bp.admin.headers).status_code == 422
    assert bp.client.post("/api/v1/time-off", json=base, headers=bp.dr_a.headers).status_code == 403
    # Another provider's admin cannot create time off for this provider's doctor.
    assert bp.client.post("/api/v1/time-off", json=base, headers=bp.h2_admin.headers).status_code == 404
    ok = bp.client.post("/api/v1/time-off", json=base, headers=bp.admin.headers)
    assert ok.status_code == 201
    assert len(bp.client.get("/api/v1/time-off", headers=bp.admin.headers).json()) == 1
    assert bp.client.get("/api/v1/time-off", headers=bp.h2_admin.headers).json() == []
    assert bp.client.delete(f"/api/v1/time-off/{ok.json()['id']}", headers=bp.h2_admin.headers).status_code == 404
    assert bp.client.delete(f"/api/v1/time-off/{ok.json()['id']}", headers=bp.admin.headers).status_code == 204


# ------------------------------------------------------------------ consents and EHR aliases
def test_consent_list_and_record_are_provider_scoped(bp):
    assert bp.client.get(f"/api/v1/patients/{bp.p1.id}/consents", headers=bp.desk.headers).json() == []
    _grant_consent(bp)
    rows = bp.client.get(f"/api/v1/patients/{bp.p1.id}/consents", headers=bp.desk.headers).json()
    assert [r["consent_type"] for r in rows] == ["cross_provider_sharing"] and rows[0]["source"] == "staff"
    # A provider with no chart for the patient learns nothing.
    assert bp.client.get(f"/api/v1/patients/{bp.p1.id}/consents", headers=bp.h2_admin.headers).status_code == 404
    assert bp.client.post(f"/api/v1/patients/{bp.p1.id}/consents", json={"consent_type": "bogus", "status": "granted"}, headers=bp.desk.headers).status_code == 422


def test_ehr_views_need_a_doctor_with_care_relationship(bp):
    for part in ("ehr", "conditions", "allergies", "medications", "encounters"):
        assert bp.client.get(f"/api/v1/patients/{bp.p1.id}/{part}", headers=bp.desk.headers).status_code == 403, part
        assert bp.client.get(f"/api/v1/patients/{bp.p1.id}/{part}", headers=bp.dr_b.headers).status_code in (403, 404), part
    bp.encounter(bp.h1, bp.p1, bp.dr_a)
    for part in ("conditions", "allergies", "medications"):
        r = bp.client.get(f"/api/v1/patients/{bp.p1.id}/{part}", headers=bp.dr_a.headers)
        assert r.status_code == 200 and r.json() == [], (part, r.text)
    assert bp.client.get(f"/api/v1/patients/{bp.p1.id}/ehr", headers=bp.dr_a.headers).status_code == 200


def test_sign_by_note_id_is_tenant_scoped_and_rejects_unknown(bp):
    assert bp.client.post(f"/api/v1/clinical-notes/{uuid4()}/sign", headers=bp.dr_a.headers).status_code == 404
    assert bp.client.post(f"/api/v1/clinical-notes/{uuid4()}/sign", headers=bp.desk.headers).status_code == 403


# ------------------------------------------------------------------ agent_execution_logs
def test_agent_execution_log_records_numbers_only(bp):
    from app.models.compliance import AgentExecutionLog
    from app.services.agent_execution_log import record

    with bp.factory() as s:
        row = record(s, agent="clinical_note_agent", request_id="req-1", outcome="success", duration_ms=120, provider_id=bp.h1.id, metrics={"tokens": 512, "tool_calls": 2})
        s.commit()
        assert s.get(AgentExecutionLog, row.id).metrics == '{"tokens": 512, "tool_calls": 2}'
        for bad in ({"note": "patient has diabetes"}, {"ok": True}, {"bad key!": 1}):
            with pytest.raises(ValueError):
                record(s, agent="a", request_id="r2", outcome="success", duration_ms=1, metrics=bad)
        with pytest.raises(ValueError):
            record(s, agent="a", request_id="r3", outcome="weird", duration_ms=1)
        with pytest.raises(Exception):
            record(s, agent="clinical_note_agent", request_id="req-1", outcome="error", duration_ms=1)  # unique per agent+request
