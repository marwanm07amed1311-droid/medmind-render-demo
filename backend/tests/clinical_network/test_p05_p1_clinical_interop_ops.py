"""P0.5 (longitudinal EHR, SOAP) and P1 (webhooks, compliance, operations) on in-memory SQLite."""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from uuid import UUID, uuid4

import pytest
from fastapi import Request  # module level: this file uses postponed annotations
from sqlalchemy import select

from app.models.clinical_depth import ClinicalAIAuditEvent, ClinicalExtraction, ClinicalNoteVersion
from app.models.clinical_note import ClinicalNote
from app.models.messaging import OutboxEvent, WebhookReceipt
from app.models.patient_record import PatientRecordIndex
from app.services.consultation_service import ExtractiveSoapGenerator, validate_statements
from app.services.event_pipeline import NotificationConsumer, publish_batch
from app.services.notification_catalog import seed_templates
from tests.clinical_network.test_acceptance_scenarios import portal_login
from tests.clinical_network.world import World

SEGMENTS = [
    {"speaker": "patient", "start_ms": 0, "end_ms": 3000, "text": "I have had a cough and fever for three days."},
    {"speaker": "clinician", "start_ms": 3000, "end_ms": 6000, "text": "Temperature is 38.5 and the chest exam shows crackles."},
    {"speaker": "clinician", "start_ms": 6000, "end_ms": 9000, "text": "This is likely a community acquired pneumonia."},
    {"speaker": "clinician", "start_ms": 9000, "end_ms": 12000, "text": "Plan: start amoxicillin and follow-up in one week."},
]


@pytest.fixture()
def w(monkeypatch, tmp_path):
    world = World(monkeypatch, tmp_path, INBOUND_WEBHOOK_SECRETS="notifications=" + "w" * 40)
    with world.factory() as session:
        seed_templates(session)
    world.h1 = world.org("hosp-1", "hospital")
    world.root = world.staff(world.h1, "root", "provider_admin", email="root@medmind.test")
    world.admin = world.staff(world.h1, "admin", "provider_admin")
    world.desk = world.h1_desk = world.staff(world.h1, "desk", "receptionist")
    world.dr = world.staff(world.h1, "a", "doctor")
    world.other = world.staff(world.h1, "b", "doctor")
    world.p1 = world.patient(world.h1)
    world.enc = world.encounter(world.h1, world.p1, world.dr)
    return world


# ---------------------------------------------------------------- longitudinal EHR


def test_clinical_entries_are_scoped_to_care_and_encounter(w):
    c = w.client
    vital = c.post(f"/api/v1/staff/patients/{w.p1.id}/vitals", json={"encounter_id": str(w.enc), "observation_type": "temperature", "value": "38.5", "unit": "Cel"}, headers=w.dr.headers)
    assert vital.status_code == 201, vital.text
    med = c.post(f"/api/v1/staff/patients/{w.p1.id}/medication-orders", json={"encounter_id": str(w.enc), "medication_name": "Amoxicillin", "dose": "500 mg"}, headers=w.dr.headers).json()
    assert c.post(f"/api/v1/medication-orders/{med['id']}/decision", json={"action": "finalize"}, headers=w.dr.headers).status_code == 200
    assert c.post(f"/api/v1/staff/patients/{w.p1.id}/diagnoses", json={"encounter_id": str(w.enc), "code": "J18.9", "description": "Pneumonia"}, headers=w.dr.headers).status_code == 201
    assert len(c.get(f"/api/v1/staff/patients/{w.p1.id}/vitals", headers=w.dr.headers).json()) == 1
    # A doctor without the patient in care, a receptionist, and a foreign encounter are refused.
    assert c.get(f"/api/v1/staff/patients/{w.p1.id}/vitals", headers=w.other.headers).status_code == 404
    assert c.post(f"/api/v1/staff/patients/{w.p1.id}/vitals", json={"encounter_id": str(w.enc), "observation_type": "spo2", "value": "97", "unit": "%"}, headers=w.desk.headers).status_code == 403
    p2 = w.patient(w.h1)
    enc2 = w.encounter(w.h1, p2, w.dr)
    assert c.post(f"/api/v1/staff/patients/{w.p1.id}/vitals", json={"encounter_id": str(enc2), "observation_type": "spo2", "value": "97", "unit": "%"}, headers=w.dr.headers).status_code == 404
    # The existing EHR routes are not shadowed by the new ones.
    assert c.get(f"/api/v1/staff/patients/{w.p1.id}/medical-history", headers=w.dr.headers).status_code == 200


def test_encounter_participant_gains_care_relationship(w):
    c = w.client
    assert c.get(f"/api/v1/staff/patients/{w.p1.id}/vitals", headers=w.other.headers).status_code == 404
    added = c.post(f"/api/v1/encounters/{w.enc}/participants", json={"membership_id": str(w.other.membership_id), "participant_role": "consultant"}, headers=w.dr.headers)
    assert added.status_code == 201
    assert c.get(f"/api/v1/staff/patients/{w.p1.id}/vitals", headers=w.other.headers).status_code == 200


# ---------------------------------------------------------------- SOAP pipeline


def test_soap_generator_links_every_statement_to_evidence():
    class Seg:
        def __init__(self, i, s):
            self.id, self.speaker, self.segment_text = uuid4(), s["speaker"], s["text"]

    segments = [Seg(i, s) for i, s in enumerate(SEGMENTS)]
    statements = ExtractiveSoapGenerator().generate(segments)
    assert [s["section"] for s in statements] == ["subjective", "objective", "assessment", "plan"]
    assert validate_statements(statements, {str(s.id) for s in segments}) == []
    assert validate_statements([{"section": "plan", "text": "invented", "segment_ids": []}], set()) == ["statement 0: no transcript evidence"]
    assert validate_statements([{"section": "plan", "text": "x", "segment_ids": [str(uuid4())]}], {str(segments[0].id)}) == ["statement 0: evidence outside this transcript"]


def test_soap_workflow_to_signed_immutable_released_note(w):
    c = w.client
    consult = c.post("/api/v1/consultations", json={"patient_id": str(w.p1.id), "encounter_id": str(w.enc)}, headers=w.dr.headers)
    assert consult.status_code == 201, consult.text
    cid = consult.json()["id"]
    assert c.post("/api/v1/consultations", json={"patient_id": str(w.p1.id), "encounter_id": str(w.enc)}, headers=w.other.headers).status_code == 403
    assert c.post(f"/api/v1/consultations/{cid}/transcript", json={"segments": SEGMENTS}, headers=w.dr.headers).status_code == 201
    draft = c.post(f"/api/v1/consultations/{cid}/generate-soap", headers=w.dr.headers).json()
    assert draft["status"] == "draft" and "pneumonia" in draft["assessment"]
    evidence = c.get(f"/api/v1/soap-drafts/{draft['id']}/evidence", headers=w.dr.headers).json()
    assert evidence["validation_state"] == "valid" and all(s["segment_ids"] for s in evidence["statements"])
    c.post(f"/api/v1/soap-drafts/{draft['id']}/submit", headers=w.dr.headers)
    accepted = c.post(f"/api/v1/soap-drafts/{draft['id']}/decision", json={"accept": True, "edits": {"plan": "Amoxicillin 500 mg three times daily; review in 7 days."}}, headers=w.dr.headers).json()
    note_id = accepted["clinical_note_id"]
    with w.factory() as session:
        note = session.get(ClinicalNote, UUID(note_id))
        assert note.status == "draft" and note.origin == "ai_assisted"  # AI output is never signed by the pipeline
    reviewed = c.post(f"/api/v1/clinical-notes/{note_id}/review", json={"action": "reviewed", "note_text": "S: cough\nO: crackles\nA: pneumonia\nP: amoxicillin"}, headers=w.dr.headers)
    assert reviewed.json()["status"] == "reviewed"
    assert c.post(f"/api/v1/clinical-notes/{note_id}/release", headers=w.dr.headers).json()["detail"]["code"] == "NOTE_NOT_SIGNED"
    signed = c.post(f"/api/v1/staff/patients/{w.p1.id}/clinical-notes/{note_id}/sign", headers=w.dr.headers)
    assert signed.status_code == 200, signed.text
    released = c.post(f"/api/v1/medical-reports/{note_id}/release", headers=w.dr.headers)
    assert released.status_code == 200 and released.json()["release_status"] == "released"
    with w.factory() as session:
        versions = session.scalars(select(ClinicalNoteVersion).where(ClinicalNoteVersion.clinical_note_id == UUID(note_id)).order_by(ClinicalNoteVersion.version_no)).all()
        assert [v.author_type for v in versions] == ["ai_draft", "clinician"]
        audit = session.scalars(select(ClinicalAIAuditEvent)).one()
        assert audit.operation == "generate_soap" and audit.decision == "allowed"
        assert session.scalars(select(ClinicalExtraction)).one().model_name == "medmind-extractive-soap"
        assert session.scalars(select(PatientRecordIndex)).one().resource_type == "clinical_note"
        assert session.scalars(select(OutboxEvent)).one().event_type == "service.released"
        note = session.get(ClinicalNote, UUID(note_id))
        note.note_text = "rewritten after signing"
        from app.models.guards import ImmutableRecordError

        with pytest.raises(ImmutableRecordError):
            session.flush()
    # The patient sees it in the timeline and gets one neutral notification.
    headers = portal_login(w, w.p1)
    timeline = c.get("/api/v1/patients/me/timeline", headers=headers).json()
    assert [i["resource_type"] for i in timeline["items"]] == ["clinical_note"]
    publish_batch(w.factory, [NotificationConsumer(w.gateway)])
    inbox = c.get("/api/v1/patients/me/notifications", headers=headers).json()
    assert inbox[0]["body"] in ("A new medical record is available. Sign in to MedMind to view it.", "يوجد سجل طبي جديد في حسابك. سجّل الدخول إلى ميدمايند لعرضه.")
    assert c.post(f"/api/v1/notifications/{inbox[0]['id']}/read", headers=headers).status_code == 204


# ---------------------------------------------------------------- webhooks


def _signed(body: bytes, secret="w" * 40, ts=None):
    ts = str(int(ts or time.time()))
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return {"X-MedMind-Timestamp": ts, "X-MedMind-Signature": f"sha256={sig}"}


def test_webhooks_need_a_valid_signature_and_are_replay_protected(w):
    body = json.dumps({"event_type": "delivery.status", "message_id": "msg-1", "status": "delivered"}).encode()
    headers = {**_signed(body), "X-MedMind-Event-Id": "evt-1", "Content-Type": "application/json"}
    assert w.client.post("/api/v1/webhooks/notifications", content=body, headers=headers).json() == {"status": "processed"}
    assert w.client.post("/api/v1/webhooks/notifications", content=body, headers=headers).json() == {"status": "duplicate"}
    bad = {**_signed(body, secret="x" * 40), "X-MedMind-Event-Id": "evt-2"}
    assert w.client.post("/api/v1/webhooks/notifications", content=body, headers=bad).status_code == 401
    stale = {**_signed(body, ts=time.time() - 3600), "X-MedMind-Event-Id": "evt-3"}
    assert w.client.post("/api/v1/webhooks/notifications", content=body, headers=stale).status_code == 401
    unknown_source = {**_signed(body), "X-MedMind-Event-Id": "evt-4"}
    assert w.client.post("/api/v1/webhooks/unknown", content=body, headers=unknown_source).status_code == 401
    with w.factory() as session:
        assert [r.external_event_id for r in session.scalars(select(WebhookReceipt))] == ["evt-1"]


# ---------------------------------------------------------------- compliance


def test_retention_policy_cannot_be_enforced_without_legal_approval(w):
    c = w.client
    policy = c.post("/api/v1/compliance/retention-policies", json={"data_class": "notification_delivery_log", "retention_days": 90, "action": "delete"}, headers=w.root.headers).json()
    assert policy["legal_review_status"] == "pending_legal_review" and policy["is_enforced"] is False
    refused = c.post(f"/api/v1/compliance/retention-policies/{policy['id']}/legal-review", json={"outcome": "pending_legal_review", "enforce": True, "note": "awaiting counsel"}, headers=w.root.headers)
    assert refused.status_code == 409
    approved = c.post(f"/api/v1/compliance/retention-policies/{policy['id']}/legal-review", json={"outcome": "approved", "enforce": True, "note": "Legal memo LM-2026-14"}, headers=w.root.headers)
    assert approved.json()["is_enforced"] is True
    assert c.post("/api/v1/compliance/retention/evaluate", headers=w.root.headers).json()["notification_delivery_log"]["eligible"] == 0
    assert c.post("/api/v1/compliance/retention-policies", json={"data_class": "x_y", "retention_days": 1, "action": "delete"}, headers=w.admin.headers).status_code == 403


def test_data_subject_requests_and_export(w):
    headers = portal_login(w, w.p1)
    c = w.client
    correction = c.post("/api/v1/patients/me/data-requests", json={"request_type": "correction", "provider_id": str(w.h1.id), "details": "Wrong birth date"}, headers=headers)
    assert correction.status_code == 201 and correction.json()["due_by"]
    assert c.post("/api/v1/patients/me/data-requests", json={"request_type": "correction"}, headers=headers).status_code == 422
    queue = c.get("/api/v1/compliance/data-requests", headers=w.admin.headers).json()
    assert [q["request_type"] for q in queue] == ["correction"]
    done = c.post(f"/api/v1/compliance/data-requests/{queue[0]['id']}/status", json={"status": "completed", "note": "Corrected at front desk"}, headers=w.admin.headers)
    assert done.json()["status"] == "completed"
    export = c.get("/api/v1/patients/me/export", headers=headers).json()
    assert export["format"] == "medmind-export-v1" and w.p1.national_id not in json.dumps(export)


def test_integration_credentials_hold_references_never_secrets(w):
    c = w.client
    system = c.post("/api/v1/integrations/external-systems", json={"code": "LIS1", "system_type": "lis", "name": "Lab LIS", "base_url": "https://lis.example"}, headers=w.admin.headers).json()
    ok = c.post(f"/api/v1/integrations/external-systems/{system['id']}/credentials", json={"credential_type": "api_key", "secret_ref": "vault://medmind/lis1/api-key"}, headers=w.admin.headers)
    assert ok.status_code == 201 and ok.json()["version"] == 1
    raw = c.post(f"/api/v1/integrations/external-systems/{system['id']}/credentials", json={"credential_type": "api_key", "secret_ref": "sk_live_raw_secret_value"}, headers=w.admin.headers)
    assert raw.status_code == 422
    rotated = c.post(f"/api/v1/integrations/external-systems/{system['id']}/credentials", json={"credential_type": "api_key", "secret_ref": "vault://medmind/lis1/api-key-v2"}, headers=w.admin.headers)
    assert rotated.json()["version"] == 2


# ---------------------------------------------------------------- operations


def test_latency_metrics_use_route_templates_only(w):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.core.metrics import LatencyRecorder, install_latency_middleware, recorder

    app = FastAPI()
    install_latency_middleware(app)

    @app.get("/x/{item_id}")
    def item(item_id: str):
        return {}

    client = TestClient(app)
    client.get(f"/x/{w.p1.id}")
    routes = [r["route"] for r in recorder.summary()]
    assert "/x/{item_id}" in routes and not any(str(w.p1.id) in r for r in routes)
    fresh = LatencyRecorder()
    for ms in (1, 2, 3, 100):
        fresh.record("GET", "/r", 200, ms)
    assert fresh.summary()[0]["p50_ms"] in (2, 3) and fresh.summary()[0]["p99_ms"] == 100
    latency = w.client.get("/api/v1/analytics/latency", headers=w.admin.headers)
    assert latency.status_code == 200 and latency.json()["scope"] == "this_worker_process"
    assert w.client.get("/api/v1/analytics/latency", headers=w.desk.headers).status_code == 403


def test_structured_logging_redacts_phi(capsys):
    from app.core.structured_logging import JsonFormatter, PhiRedactionFilter

    record = logging.LogRecord("t", logging.INFO, __file__, 1, "lookup for 29001011234567 by phone 01012345678", (), None)
    record.national_id = "29001011234567"
    record.route = "/api/v1/x"
    PhiRedactionFilter().filter(record)
    line = json.loads(JsonFormatter().format(record))
    assert "29001011234567" not in json.dumps(line) and "01012345678" not in json.dumps(line)
    assert line["national_id"] == "[redacted]" and line["route"] == "/api/v1/x"


def test_security_events_are_persisted(w):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.models.compliance import SecurityEventRecord
    from app.security.security_event_store import install_security_event_persistence
    from app.security.security_events import CREDENTIALS_MISSING, SECURITY_LOGGER_NAME, emit_security_event

    handler = install_security_event_persistence(w.factory)
    app = FastAPI()

    @app.get("/probe")
    def probe(request: Request):
        emit_security_event(request, CREDENTIALS_MISSING)
        return {}

    try:
        response = TestClient(app).get("/probe")
        assert response.status_code == 200
        with w.factory() as session:
            row = session.scalars(select(SecurityEventRecord)).one()
            assert row.event_code == CREDENTIALS_MISSING and row.route == "/probe"
    finally:
        logging.getLogger(SECURITY_LOGGER_NAME).removeHandler(handler)


def test_background_jobs_retry_then_dead_letter(w):
    from app.services import background_jobs as bj

    calls = {"n": 0}

    @bj.handler("test.flaky")
    def flaky(factory, payload):
        calls["n"] += 1
        raise RuntimeError("boom")

    with w.factory() as session:
        job = bj.enqueue(session, "test.flaky", max_retries=1, dedupe_key="flaky-1")
        assert bj.enqueue(session, "test.flaky", dedupe_key="flaky-1") is None  # dedupe
        session.commit()
        job_id = job.id
    assert bj.run_due(w.factory)["failed"] == 1
    from app.models.messaging import BackgroundJob
    from app.models._common import utcnow

    with w.factory() as session:
        session.get(BackgroundJob, job_id).run_after = utcnow()
        session.commit()
    assert bj.run_due(w.factory)["dead_letter"] == 1
    with w.factory() as session:
        row = session.get(BackgroundJob, job_id)
        assert row.state == "dead_letter" and row.last_error_code == "RuntimeError"
