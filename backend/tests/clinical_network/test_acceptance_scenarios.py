"""The 15 acceptance scenarios of the gap analysis (section 7), end to end through the HTTP API.

OFFLINE EVIDENCE ONLY: these run on a private in-memory SQLite database. They prove the
application logic, authorization and transaction shape; they do NOT prove SQL Server
behaviour (locking, triggers, filtered indexes, isolation). The same scenarios that
depend on SQL Server are prepared in tests/sqlserver/ and reported NOT EXECUTED until an
authorized scratch database is provided (handover WP-10).
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select

from app.models import StaffAuditLog
from app.models.clinical_depth import ClinicalAIAuditEvent
from app.models.diagnostic_reports import DiagnosticReport, ReportAccessGrant, ReportRevision
from app.models.guards import ImmutableRecordError, verify_chain
from app.models.identity import PatientAccount
from app.models.messaging import InboxEvent, NotificationJob, OutboxEvent
from app.models.patient_record import PatientRecordIndex, RecordReleaseEvent, ServiceEvent
from app.services.event_pipeline import NotificationConsumer, consume, dispatch_due, publish_batch
from app.services.notification_catalog import seed_templates
from tests.clinical_network.world import World

RESULTS = [{"name": "Hemoglobin", "value": "13.2", "unit": "g/dL", "reference_min": "12", "reference_max": "16", "flag": "normal"}]


@pytest.fixture()
def net(monkeypatch, tmp_path):
    from app.api.clinical_network import clinical_network_routers
    from app.api.routers import admin_providers, auth, patient_access, provider_relationships, staff_ehr

    w = World(
        monkeypatch, tmp_path, NOTIFICATION_BACKOFF_SECONDS="0", NOTIFICATION_MAX_ATTEMPTS="3",
        routers=[auth.router, staff_ehr.router, patient_access.directory_router, admin_providers.router,
                 provider_relationships.router, *clinical_network_routers()],
    )
    with w.factory() as session:
        seed_templates(session)
    w.h1, w.h2 = w.org("hosp-1", "hospital"), w.org("hosp-2", "hospital")
    w.l1, w.l2 = w.org("lab-1", "diagnostic_lab"), w.org("lab-2", "diagnostic_lab")
    w.root = w.staff(w.h1, "root", "provider_admin", email="root@medmind.test")
    w.h1_admin, w.h1_desk = w.staff(w.h1, "admin", "provider_admin"), w.staff(w.h1, "desk", "receptionist")
    w.dr_a, w.dr_b = w.staff(w.h1, "a", "doctor"), w.staff(w.h1, "b", "doctor")
    w.dr_c, w.h2_admin = w.staff(w.h2, "c", "doctor"), w.staff(w.h2, "admin", "provider_admin")
    w.l1_admin, w.tech = w.staff(w.l1, "admin", "provider_admin"), w.staff(w.l1, "tech", "lab_staff")
    w.reviewer = w.staff(w.l1, "reviewer", "lab_staff", reviewer=True)
    w.l2_tech = w.staff(w.l2, "tech", "lab_staff")
    w.p1 = w.patient(w.h1, w.h2, phone="01011112222")
    w.p2 = w.patient(w.h1, phone="01033334444")
    w.enc = w.encounter(w.h1, w.p1, w.dr_a)
    w.enc_p2 = w.encounter(w.h1, w.p2, w.dr_a)
    c = w.client
    for code, category in (("CBC", "lab_test"), ("CXR", "radiology_exam")):
        assert c.post("/api/v1/service-catalog", json={"code": code, "category": category, "name_en": code, "name_ar": code}, headers=w.root.headers).status_code == 201
    w.rel = w.relate(w.h1, w.l1)
    agreement = c.post("/api/v1/service-agreements", json={"relationship_id": str(w.rel), "service_codes": ["CBC", "CXR"]}, headers=w.h1_admin.headers)
    assert agreement.status_code == 201, agreement.text
    w.agreement_id = agreement.json()["id"]
    assert c.post(f"/api/v1/service-agreements/{w.agreement_id}/status", json={"contract_status": "active"}, headers=w.l1_admin.headers).status_code == 200
    consent(w, w.p1)
    return w


def consent(w, patient, status="granted", consent_type="cross_provider_sharing"):
    r = w.client.put(f"/api/v1/staff/patients/{patient.id}/consents/{consent_type}", json={"status": status}, headers=w.h1_desk.headers)
    assert r.status_code == 200, r.text


def order(w, patient=None, encounter=None, code="CBC", destination=None):
    patient, encounter = patient or w.p1, encounter or w.enc
    sr = w.client.post("/api/v1/service-requests", json={"patient_id": str(patient.id), "encounter_id": str(encounter), "service_code": code,
                                                          "clinical_question": "Anaemia work-up"}, headers=w.dr_a.headers)
    assert sr.status_code == 201, sr.text
    return w.client.post("/api/v1/referrals", json={"service_request_id": sr.json()["id"], "destination_provider_id": str((destination or w.l1).id)}, headers=w.dr_a.headers)


def released_report(w, *, results=RESULTS):
    referral = order(w)
    assert referral.status_code == 201, referral.text
    ref = referral.json()
    c = w.client
    assert c.post(f"/api/v1/referrals/{ref['id']}/accept", headers=w.tech.headers).status_code == 200
    assert c.post(f"/api/v1/lab-orders/{ref['lab_order_id']}/collect", json={"specimen_type": "blood", "container_barcode": f"BC-{uuid4().hex[:6]}"}, headers=w.tech.headers).status_code == 201
    draft = c.post("/api/v1/lab-results", json={"lab_order_id": ref["lab_order_id"], "results": results}, headers=w.tech.headers)
    assert draft.status_code == 201, draft.text
    report_id = draft.json()["diagnostic_report_id"]
    assert c.post(f"/api/v1/diagnostic-reports/{report_id}/submit", headers=w.tech.headers).status_code == 200
    assert c.post(f"/api/v1/diagnostic-reports/{report_id}/review", json={"action": "approve"}, headers=w.reviewer.headers).status_code == 200
    released = c.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=w.reviewer.headers)
    assert released.status_code == 200, released.text
    return SimpleNamespace(referral=ref, report_id=report_id)


def portal_login(w, patient, *, verify_identity=True):
    c = w.client
    c.post("/api/v1/patient-auth/register", json={"national_id": patient.national_id, "phone": patient.phone, "password": "long-enough-pass"})
    code = w.gateway.sent[-1]["text"].split("code: ")[1][:6]
    verified = c.post("/api/v1/patient-auth/verify", json={"national_id": patient.national_id, "code": code, "password": "long-enough-pass"})
    assert verified.status_code == 200, verified.text
    if verify_identity:
        assert c.post(f"/api/v1/staff/patients/{patient.id}/portal-identity/verify", headers=w.h1_desk.headers).status_code == 200
    token = c.post("/api/v1/patient-auth/login", json={"national_id": patient.national_id, "password": "long-enough-pass"}).json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def pipeline(w):
    stats = publish_batch(w.factory, [NotificationConsumer(w.gateway)])
    return stats, dispatch_due(w.factory, w.gateway)


# 1 ------------------------------------------------------------------------------------------
def test_01_two_hospitals_two_labs_isolated_users(net):
    rel = released_report(net)
    c = net.client
    # Another lab cannot see the order or the report; another hospital's doctor cannot read H1's chart.
    assert c.get(f"/api/v1/lab-orders/{rel.referral['lab_order_id']}", headers=net.l2_tech.headers).status_code == 404
    assert c.get(f"/api/v1/diagnostic-reports/{rel.report_id}", headers=net.l2_tech.headers).status_code == 404
    assert c.get(f"/api/v1/staff/patients/{net.p1.id}/medical-history", headers=net.dr_c.headers).status_code == 404
    # A token never works with another tenant's X-Tenant-ID.
    crossed = {**net.tech.headers, "X-Tenant-ID": "hosp-1"}
    assert c.get(f"/api/v1/lab-orders/{rel.referral['lab_order_id']}", headers=crossed).status_code in (401, 403)


# 2 ------------------------------------------------------------------------------------------
def test_02_identity_linking_grants_no_chart_access(net):
    referral = order(net).json()
    net.client.post(f"/api/v1/referrals/{referral['id']}/accept", headers=net.tech.headers)
    from app.models import PatientProviderProfile

    with net.factory() as session:
        providers = set(session.scalars(select(PatientProviderProfile.provider_id).where(PatientProviderProfile.patient_id == net.p1.id)))
    assert providers == {net.h1.id, net.h2.id, net.l1.id}  # separate per-provider profiles
    # The lab's new profile gives it nothing of H1's chart, and H2 nothing of H1's.
    assert net.client.get(f"/api/v1/staff/patients/{net.p1.id}/medical-history", headers=net.tech.headers).status_code == 403
    assert net.client.get(f"/api/v1/providers/{net.h1.id}/shared-records/{net.p1.id}", headers=net.dr_c.headers).status_code == 404


# 3 ------------------------------------------------------------------------------------------
def test_03_double_booking_protection_is_declared_for_sql_server():
    """Concurrency must be proven on SQL Server (tests/sqlserver/test_sqlserver_acceptance.py::test_03, NOT EXECUTED offline).
    Offline we can only check the database-level guarantee is declared."""
    from app.models import Appointment

    index = next(i for i in Appointment.__table__.indexes if i.name == "UX_appointments_active_slot")
    assert index.unique and "cancelled" in str(index.dialect_options["mssql"]["where"])


# 4 ------------------------------------------------------------------------------------------
def test_04_referral_accepted_and_invalid_pairings_rejected(net):
    c = net.client
    assert order(net).status_code == 201  # H1 -> L1 with relationship, agreement and consent
    assert order(net, destination=net.l2).json()["detail"]["code"] == "NO_ACTIVE_RELATIONSHIP"  # unapproved pairing

    # Wrong patient / mismatched encounter: the encounter must belong to the patient and the provider.
    wrong = c.post("/api/v1/service-requests", json={"patient_id": str(net.p1.id), "encounter_id": str(net.enc_p2), "service_code": "CBC"}, headers=net.dr_a.headers)
    assert wrong.status_code == 404 and wrong.json()["detail"]["code"] == "ENCOUNTER_NOT_FOUND"
    foreign_encounter = net.encounter(net.h2, net.p1, net.dr_c)
    assert c.post("/api/v1/service-requests", json={"patient_id": str(net.p1.id), "encounter_id": str(foreign_encounter), "service_code": "CBC"}, headers=net.dr_a.headers).status_code == 404

    # Unauthorized requesters: a doctor without the patient in care, a receptionist, another doctor's request.
    assert c.post("/api/v1/service-requests", json={"patient_id": str(net.p1.id), "encounter_id": str(net.enc), "service_code": "CBC"}, headers=net.dr_b.headers).status_code in (403, 404)
    assert c.post("/api/v1/service-requests", json={"patient_id": str(net.p1.id), "encounter_id": str(net.enc), "service_code": "CBC"}, headers=net.h1_desk.headers).status_code == 403
    sr = c.post("/api/v1/service-requests", json={"patient_id": str(net.p1.id), "encounter_id": str(net.enc), "service_code": "CBC"}, headers=net.dr_a.headers).json()
    net.encounter(net.h1, net.p1, net.dr_b)
    other = c.post("/api/v1/referrals", json={"service_request_id": sr["id"], "destination_provider_id": str(net.l1.id)}, headers=net.dr_b.headers)
    assert other.status_code == 403 and other.json()["detail"]["code"] == "NOT_THE_REQUESTING_DOCTOR"

    # No consent -> refused; suspended agreement -> refused; suspended destination -> refused.
    consent(net, net.p2, status="granted")
    consent(net, net.p2, status="revoked")
    assert order(net, patient=net.p2, encounter=net.enc_p2).json()["detail"]["code"] == "CONSENT_REQUIRED"
    c.post(f"/api/v1/service-agreements/{net.agreement_id}/status", json={"contract_status": "suspended"}, headers=net.l1_admin.headers)
    assert order(net).json()["detail"]["code"] == "NO_SERVICE_AGREEMENT"
    c.post(f"/api/v1/service-agreements/{net.agreement_id}/status", json={"contract_status": "active"}, headers=net.l1_admin.headers)
    from app.models import Provider

    with net.factory() as session:
        lab = session.get(Provider, net.l1.id)
        lab.lifecycle_status, lab.is_active = "suspended", False
        session.commit()
    assert order(net).json()["detail"]["code"] == "DESTINATION_NOT_ELIGIBLE"


def test_04b_the_proposing_side_cannot_activate_its_own_agreement(net):
    rel = net.relate(net.h1, net.l2)
    created = net.client.post("/api/v1/service-agreements", json={"relationship_id": str(rel), "service_codes": ["CBC"]}, headers=net.h1_admin.headers).json()
    r = net.client.post(f"/api/v1/service-agreements/{created['id']}/status", json={"contract_status": "active"}, headers=net.h1_admin.headers)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "COUNTERPARTY_ACTIVATION_REQUIRED"


# 5 ------------------------------------------------------------------------------------------
def test_05_lab_reads_only_its_assigned_order_and_minimum_data(net):
    referral = order(net).json()
    c = net.client
    # Before acceptance: no patient details at all.
    assert c.get(f"/api/v1/lab-orders/{referral['lab_order_id']}", headers=net.tech.headers).status_code == 404
    c.post(f"/api/v1/referrals/{referral['id']}/accept", headers=net.tech.headers)
    view = c.get(f"/api/v1/lab-orders/{referral['lab_order_id']}", headers=net.tech.headers)
    assert view.status_code == 200
    body = view.json()
    flat = json.dumps(body)
    assert set(body["patient"]) == {"patient_id", "display_name", "date_of_birth", "gender", "medical_record_number"}
    assert net.p1.national_id not in flat and net.p1.phone not in flat
    assert body["accession_no"].startswith("ACC-") and body["clinical_question"] == "Anaemia work-up"
    # The lab never reaches the hospital's chart.
    assert c.get(f"/api/v1/staff/patients/{net.p1.id}/medical-history", headers=net.tech.headers).status_code == 403
    assert c.get(f"/api/v1/providers/{net.h1.id}/shared-records/{net.p1.id}", headers=net.tech.headers).status_code == 404


def test_05b_accession_numbers_are_unique_per_lab(net):
    a, b = order(net).json(), order(net).json()
    for ref in (a, b):
        net.client.post(f"/api/v1/referrals/{ref['id']}/accept", headers=net.tech.headers)
    assert net.client.put(f"/api/v1/lab-orders/{a['lab_order_id']}/external-accession", json={"external_accession_no": "EXT-1"}, headers=net.tech.headers).status_code == 200
    dup = net.client.put(f"/api/v1/lab-orders/{b['lab_order_id']}/external-accession", json={"external_accession_no": "EXT-1"}, headers=net.tech.headers)
    assert dup.status_code == 409 and dup.json()["detail"]["code"] == "ACCESSION_EXISTS"


# 6 ------------------------------------------------------------------------------------------
def test_06_upload_review_release_with_provenance(net):
    referral = order(net).json()
    c = net.client
    c.post(f"/api/v1/referrals/{referral['id']}/accept", headers=net.tech.headers)
    c.post(f"/api/v1/lab-orders/{referral['lab_order_id']}/collect", json={"specimen_type": "blood"}, headers=net.tech.headers)
    report_id = c.post("/api/v1/lab-results", json={"lab_order_id": referral["lab_order_id"], "results": RESULTS}, headers=net.tech.headers).json()["diagnostic_report_id"]
    pdf = b"%PDF-1.4\n% MedMind test report\n"
    upload = c.post(f"/api/v1/diagnostic-reports/{report_id}/documents", files={"file": ("r.pdf", pdf, "application/pdf")}, headers=net.tech.headers)
    assert upload.status_code == 201, upload.text
    fake = c.post(f"/api/v1/diagnostic-reports/{report_id}/documents", files={"file": ("x.pdf", b"MZ not a pdf", "application/pdf")}, headers=net.tech.headers)
    assert fake.status_code == 415

    # Lab staff cannot approve or release; the reviewer cannot skip the review.
    assert c.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=net.tech.headers).status_code == 403
    assert c.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=net.reviewer.headers).json()["detail"]["code"] == "REVISION_NOT_APPROVED"
    c.post(f"/api/v1/diagnostic-reports/{report_id}/submit", headers=net.tech.headers)
    rejected = c.post(f"/api/v1/diagnostic-reports/{report_id}/review", json={"action": "reject"}, headers=net.reviewer.headers)
    assert rejected.status_code == 422  # a rejection needs a comment
    c.post(f"/api/v1/diagnostic-reports/{report_id}/review", json={"action": "approve"}, headers=net.reviewer.headers)
    released = c.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=net.reviewer.headers)
    assert released.status_code == 200 and released.json()["status"] == "released"

    with net.factory() as session:
        report = session.get(DiagnosticReport, UUID(report_id))
        assert report.lab_order_id == UUID(referral["lab_order_id"]) and report.referral_id == UUID(referral["id"])
        assert report.patient_id == net.p1.id and report.provider_id == net.l1.id
        event = session.scalars(select(ServiceEvent)).one()
        release = session.scalars(select(RecordReleaseEvent)).one()
        index = session.scalars(select(PatientRecordIndex)).one()
        assert event.referral_id == report.referral_id and release.service_event_id == event.id
        assert index.release_id == release.id and index.diagnostic_report_id == report.id and index.source_provider_id == net.l1.id
        revision = session.scalars(select(ReportRevision)).one()
        assert revision.released_by_user_id == net.reviewer.user_id and revision.created_by_user_id == net.tech.user_id


def test_06b_author_cannot_release_own_report(net):
    referral = order(net).json()
    c = net.client
    c.post(f"/api/v1/referrals/{referral['id']}/accept", headers=net.reviewer.headers)
    c.post(f"/api/v1/lab-orders/{referral['lab_order_id']}/collect", json={"specimen_type": "blood"}, headers=net.reviewer.headers)
    report_id = c.post("/api/v1/lab-results", json={"lab_order_id": referral["lab_order_id"], "results": RESULTS}, headers=net.reviewer.headers).json()["diagnostic_report_id"]
    c.post(f"/api/v1/diagnostic-reports/{report_id}/submit", headers=net.reviewer.headers)
    r = c.post(f"/api/v1/diagnostic-reports/{report_id}/review", json={"action": "approve"}, headers=net.reviewer.headers)
    assert r.status_code == 403 and r.json()["detail"]["code"] == "REVIEWER_MUST_DIFFER"


def test_06c_quarantined_document_blocks_release(net):
    referral = order(net).json()
    c = net.client
    c.post(f"/api/v1/referrals/{referral['id']}/accept", headers=net.tech.headers)
    c.post(f"/api/v1/lab-orders/{referral['lab_order_id']}/collect", json={"specimen_type": "blood"}, headers=net.tech.headers)
    report_id = c.post("/api/v1/lab-results", json={"lab_order_id": referral["lab_order_id"], "results": RESULTS}, headers=net.tech.headers).json()["diagnostic_report_id"]
    up = c.post(f"/api/v1/diagnostic-reports/{report_id}/documents", files={"file": ("r.pdf", b"%PDF-1.4 x", "application/pdf")},
                data={"declared_national_id_last4": "0000"}, headers=net.tech.headers)
    assert up.json()["status"] == "quarantined"
    c.post(f"/api/v1/diagnostic-reports/{report_id}/submit", headers=net.tech.headers)
    c.post(f"/api/v1/diagnostic-reports/{report_id}/review", json={"action": "approve"}, headers=net.reviewer.headers)
    assert c.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=net.reviewer.headers).json()["detail"]["code"] == "DOCUMENT_NOT_RELEASABLE"


# 7 ------------------------------------------------------------------------------------------
def test_07_release_writes_outbox_atomically_and_duplicate_delivery_is_harmless(net, monkeypatch):
    referral = order(net).json()
    c = net.client
    c.post(f"/api/v1/referrals/{referral['id']}/accept", headers=net.tech.headers)
    c.post(f"/api/v1/lab-orders/{referral['lab_order_id']}/collect", json={"specimen_type": "blood"}, headers=net.tech.headers)
    report_id = c.post("/api/v1/lab-results", json={"lab_order_id": referral["lab_order_id"], "results": RESULTS}, headers=net.tech.headers).json()["diagnostic_report_id"]
    c.post(f"/api/v1/diagnostic-reports/{report_id}/submit", headers=net.tech.headers)
    c.post(f"/api/v1/diagnostic-reports/{report_id}/review", json={"action": "approve"}, headers=net.reviewer.headers)

    import app.services.diagnostic_report_service as module

    def broken(*args, **kwargs):
        raise RuntimeError("outbox unavailable")

    monkeypatch.setattr(module, "add_outbox_event", broken)
    with pytest.raises(RuntimeError):
        c.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=net.reviewer.headers)
    with net.factory() as session:  # nothing of the release survived
        assert session.get(DiagnosticReport, UUID(report_id)).status == "under_review"
        assert session.scalar(select(func.count()).select_from(PatientRecordIndex)) == 0
        assert session.scalar(select(func.count()).select_from(OutboxEvent)) == 0
    monkeypatch.undo()

    assert c.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=net.reviewer.headers).status_code == 200
    with net.factory() as session:
        event = session.scalars(select(OutboxEvent)).one()
        assert event.event_type == "lab.report.released"
        assert set(json.loads(event.payload_json)) == {"diagnostic_report_id", "revision_no", "release_id", "service_event_id"}
    pipeline(net)
    with net.factory() as session:  # duplicate delivery of the same event
        event = session.scalars(select(OutboxEvent)).one()
        assert consume(session, NotificationConsumer(net.gateway), event) is False
        session.commit()
        assert session.scalar(select(func.count()).select_from(InboxEvent)) == 1
        assert session.scalar(select(func.count()).select_from(NotificationJob).where(NotificationJob.channel == "in_app")) == 1


# 8 ------------------------------------------------------------------------------------------
def test_08_notifications_are_neutral_and_respect_verification_and_preferences(net):
    headers = portal_login(net, net.p1)
    net.client.patch("/api/v1/patients/me/notification-preferences", json={"preferences": [
        {"channel": "sms", "opt_in": True, "locale": "en"}, {"channel": "email", "opt_in": True, "locale": "en"}]}, headers=headers)
    sent_before = len(net.gateway.sent)
    released_report(net)
    pipeline(net)
    messages = net.gateway.sent[sent_before:]
    assert [m["channel"] for m in messages] == ["sms"]  # e-mail opted in but has no verified address
    assert messages[0]["text"] == "Your laboratory report is ready. Sign in to MedMind to view it."
    assert messages[0]["to"] == net.p1.phone
    for forbidden in ("13.2", "Hemoglobin", net.p1.national_id, "http", "Test Patient"):
        assert forbidden not in messages[0]["text"]
    inbox = net.client.get("/api/v1/patients/me/notifications", headers=headers).json()
    assert len(inbox) == 1 and "13.2" not in json.dumps(inbox)


def test_08b_revoked_notification_consent_leaves_only_the_portal_inbox(net, monkeypatch):
    headers = portal_login(net, net.p1)
    net.client.patch("/api/v1/patients/me/notification-preferences", json={"preferences": [{"channel": "sms", "opt_in": True}]}, headers=headers)
    with net.factory() as session:
        from app.models.patient_consent import PatientConsent

        session.add(PatientConsent(id=uuid4(), provider_id=net.l1.id, patient_id=net.p1.id, consent_type="report_notification",
                                   status="revoked", source="patient_app", scope="provider", revoked_at=datetime.now(timezone.utc)))
        session.commit()
    sent_before = len(net.gateway.sent)
    released_report(net)
    pipeline(net)
    assert net.gateway.sent[sent_before:] == []
    assert len(net.client.get("/api/v1/patients/me/notifications", headers=headers).json()) == 1


# 9 ------------------------------------------------------------------------------------------
def test_09_patient_portal_authorization(net):
    rel = released_report(net)
    p1 = portal_login(net, net.p1)
    c = net.client
    reports = c.get("/api/v1/patients/me/reports", headers=p1).json()
    assert [r["id"] for r in reports] == [rel.report_id]
    detail = c.get(f"/api/v1/patients/me/reports/{rel.report_id}", headers=p1).json()
    assert detail["content"]["results"][0]["value"] == "13.2"
    timeline = c.get("/api/v1/patients/me/timeline", headers=p1).json()
    assert timeline["total"] == 1 and timeline["items"][0]["source_provider_id"] == str(net.l1.id)
    event = c.get(f"/api/v1/patients/me/services/{timeline['items'][0]['service_event_id']}", headers=p1)
    assert event.status_code == 200

    # Another patient: same 404 as an unknown id, and the attempt is audited.
    p2 = portal_login(net, net.p2)
    assert c.get(f"/api/v1/patients/me/reports/{rel.report_id}", headers=p2).status_code == 404
    assert c.get(f"/api/v1/patients/me/reports/{uuid4()}", headers=p2).status_code == 404
    with net.factory() as session:
        assert session.scalars(select(StaffAuditLog).where(StaffAuditLog.reason_code == "NOT_OWN_RECORD")).first() is not None
    # Unrelated provider staff and staff tokens on portal routes.
    assert c.get("/api/v1/patients/me/reports", headers=net.dr_c.headers).status_code == 401
    assert c.get(f"/api/v1/diagnostic-reports/{rel.report_id}", headers=net.dr_c.headers).status_code == 404


def test_09b_unverified_portal_identity_sees_nothing(net):
    released_report(net)
    headers = portal_login(net, net.p1, verify_identity=False)
    assert net.client.get("/api/v1/patients/me/reports", headers=headers).status_code == 404
    with net.factory() as session:
        assert session.scalars(select(PatientAccount)).one().identity_state == "contact_verified"


def test_09c_signed_download_link_is_short_lived_and_audited(net, monkeypatch):
    referral = order(net).json()
    c = net.client
    c.post(f"/api/v1/referrals/{referral['id']}/accept", headers=net.tech.headers)
    c.post(f"/api/v1/lab-orders/{referral['lab_order_id']}/collect", json={"specimen_type": "blood"}, headers=net.tech.headers)
    report_id = c.post("/api/v1/lab-results", json={"lab_order_id": referral["lab_order_id"], "results": RESULTS}, headers=net.tech.headers).json()["diagnostic_report_id"]
    doc = c.post(f"/api/v1/diagnostic-reports/{report_id}/documents", files={"file": ("r.pdf", b"%PDF-1.4 body", "application/pdf")}, headers=net.tech.headers).json()
    headers = portal_login(net, net.p1)
    # Not released yet: the patient gets nothing.
    assert c.get(f"/api/v1/patients/me/reports/{report_id}/documents/{doc['id']}/download-url", headers=headers).status_code == 404
    c.post(f"/api/v1/diagnostic-reports/{report_id}/submit", headers=net.tech.headers)
    c.post(f"/api/v1/diagnostic-reports/{report_id}/review", json={"action": "approve"}, headers=net.reviewer.headers)
    c.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=net.reviewer.headers)
    url = c.get(f"/api/v1/patients/me/reports/{report_id}/documents/{doc['id']}/download-url", headers=headers).json()["url"]
    downloaded = c.get(url)
    assert downloaded.status_code == 200 and downloaded.content == b"%PDF-1.4 body" and downloaded.headers["cache-control"] == "no-store"
    assert c.get(url[:-3] + "AAA").status_code == 404  # tampered
    monkeypatch.setenv("SIGNED_URL_SECONDS", "-1")
    from app.core.config import get_settings

    get_settings.cache_clear()
    expired = c.get(f"/api/v1/patients/me/reports/{report_id}/documents/{doc['id']}/download-url", headers=headers).json()["url"]
    assert c.get(expired).status_code == 404
    with net.factory() as session:
        assert session.scalars(select(StaffAuditLog).where(StaffAuditLog.action == "medical_document.download")).one().actor_type == "patient"


# 10 -----------------------------------------------------------------------------------------
def test_10_ordering_doctor_sees_released_report_only_with_a_valid_grant(net):
    rel = released_report(net)
    c = net.client
    view = c.get(f"/api/v1/diagnostic-reports/{rel.report_id}", headers=net.dr_a.headers)
    assert view.status_code == 200 and view.json()["revision_status"] == "released"
    shared = c.get(f"/api/v1/providers/{net.l1.id}/shared-records/{net.p1.id}", headers=net.dr_a.headers).json()
    assert shared["access_basis"] == ["report_grant"] and len(shared["released_reports"]) == 1
    # No care relationship at H1 -> nothing; unrelated provider -> nothing.
    assert c.get(f"/api/v1/diagnostic-reports/{rel.report_id}", headers=net.dr_b.headers).status_code == 404
    assert c.get(f"/api/v1/diagnostic-reports/{rel.report_id}", headers=net.dr_c.headers).status_code == 404
    with net.factory() as session:
        assert session.scalars(select(StaffAuditLog).where(StaffAuditLog.access_basis == "report_grant")).first().purpose == "treatment"
    # Expired grant -> nothing.
    with net.factory() as session:
        grant = session.scalars(select(ReportAccessGrant)).one()
        grant.granted_at = datetime.now(timezone.utc) - timedelta(days=400)
        grant.expires_at = datetime.now(timezone.utc) - timedelta(days=1)
        session.commit()
    assert c.get(f"/api/v1/diagnostic-reports/{rel.report_id}", headers=net.dr_a.headers).status_code == 404


def test_10b_withdrawn_sharing_consent_ends_the_report_grant(net):
    rel = released_report(net)
    consent(net, net.p1, status="revoked")
    assert net.client.get(f"/api/v1/diagnostic-reports/{rel.report_id}", headers=net.dr_a.headers).status_code == 404


# 11 -----------------------------------------------------------------------------------------
def test_11_diagnostic_ai_cannot_release_and_clinical_ai_cannot_sign(net):
    c = net.client
    ai_headers = {**net.dr_a.headers, "X-MedMind-Service-Token": "g" * 40, "X-MedMind-Service-Name": "clinical_note_agent"}
    note = c.post(f"/api/v1/staff/patients/{net.p1.id}/clinical-notes", json={"encounter_id": str(net.enc), "note_type": "progress", "note_text": "x"}, headers=net.dr_a.headers)
    assert note.status_code == 201, note.text
    signed = c.post(f"/api/v1/staff/patients/{net.p1.id}/clinical-notes/{note.json()['note_id']}/sign", headers=ai_headers)
    assert signed.status_code == 403 and signed.json()["detail"]["code"] == "AI_IDENTITY_NOT_ALLOWED"
    created_signed = c.post(f"/api/v1/staff/patients/{net.p1.id}/clinical-notes", json={"encounter_id": str(net.enc), "note_text": "y", "sign": True}, headers=ai_headers)
    assert created_signed.status_code == 403
    assert c.post(f"/api/v1/clinical-notes/{note.json()['note_id']}/release", headers=ai_headers).status_code == 403
    with net.factory() as session:
        events = session.scalars(select(ClinicalAIAuditEvent)).all()
        assert {e.operation for e in events} == {"sign_attempt", "release_attempt"} and {e.decision for e in events} == {"denied"}
        # The database refuses to record an AI sign as allowed.
        from sqlalchemy.exc import IntegrityError

        session.add(ClinicalAIAuditEvent(id=uuid4(), provider_id=net.h1.id, service_name="x", operation="sign_attempt", decision="allowed"))
        with pytest.raises(IntegrityError):
            session.commit()


def test_11b_ai_extraction_alone_can_never_be_released(net):
    from app.models.lab_report import LabReport
    from app.services.diagnostic_report_service import DiagnosticReportService
    from app.security.staff_context import StaffContext

    referral = order(net).json()
    c = net.client
    c.post(f"/api/v1/referrals/{referral['id']}/accept", headers=net.tech.headers)
    c.post(f"/api/v1/lab-orders/{referral['lab_order_id']}/collect", json={"specimen_type": "blood"}, headers=net.tech.headers)
    report_id = c.post("/api/v1/lab-results", json={"lab_order_id": referral["lab_order_id"], "results": RESULTS}, headers=net.tech.headers).json()["diagnostic_report_id"]
    c.post(f"/api/v1/diagnostic-reports/{report_id}/submit", headers=net.tech.headers)
    c.post(f"/api/v1/diagnostic-reports/{report_id}/review", json={"action": "approve"}, headers=net.reviewer.headers)
    with net.factory() as session:  # swap the content for an AI-only extraction
        revision = session.scalars(select(ReportRevision)).one()
        lab = session.get(LabReport, revision.lab_report_id)
        from app.models import DiagnosticAttachment

        attachment = DiagnosticAttachment(id=uuid4(), attachment_id=f"att-{uuid4().hex[:8]}", provider_id=net.l1.id, session_id="s", original_filename="a.png",
                                          content_type="image/png", size_bytes=10, sha256="0" * 64, storage_key="k", status="processed")
        session.add(attachment)
        session.flush()
        lab.diagnostic_attachment_id, lab.source = attachment.id, "ai_extraction"
        session.commit()
    staff = StaffContext(user_id=net.reviewer.user_id, membership_id=net.reviewer.membership_id, provider_id=net.l1.id, role="lab_staff", doctor_id=None)
    with net.factory() as session:
        with pytest.raises(Exception) as excinfo:
            DiagnosticReportService(session).release(staff=staff, report_id=UUID(report_id))
        assert excinfo.value.detail["code"] == "HUMAN_CONTENT_REQUIRED"


# 12 -----------------------------------------------------------------------------------------
def test_12_failed_delivery_retries_dead_letters_and_never_duplicates(net):
    headers = portal_login(net, net.p1)
    net.client.patch("/api/v1/patients/me/notification-preferences", json={"preferences": [{"channel": "sms", "opt_in": True}]}, headers=headers)
    released_report(net)
    publish_batch(net.factory, [NotificationConsumer(net.gateway)])
    before = len(net.gateway.sent)
    net.gateway.fail_next = 1
    assert dispatch_due(net.factory, net.gateway)["retry"] == 1
    assert dispatch_due(net.factory, net.gateway)["sent"] == 1
    assert dispatch_due(net.factory, net.gateway) == {"sent": 0, "retry": 0, "dead_letter": 0}
    assert len(net.gateway.sent) - before == 1  # exactly one message, never a duplicate

    # A second report whose delivery keeps failing ends in the dead letter, and the report stays released.
    rel2 = released_report(net)
    publish_batch(net.factory, [NotificationConsumer(net.gateway)])
    net.gateway.fail_next = 10
    outcomes = [dispatch_due(net.factory, net.gateway) for _ in range(4)]
    assert sum(o["dead_letter"] for o in outcomes) == 1
    queues = net.client.get("/api/v1/ops/queues", headers=net.l1_admin.headers).json()
    assert queues["notifications"]["dead_letter"] == 1 and queues["alerts"][0]["code"] == "NOTIFICATION_DEAD_LETTERS"
    with net.factory() as session:
        assert session.get(DiagnosticReport, UUID(rel2.report_id)).status == "released"
    dead = net.client.get("/api/v1/ops/dead-letters", headers=net.l1_admin.headers).json()[0]
    net.gateway.fail_next = 0
    assert net.client.post(f"/api/v1/ops/notifications/{dead['id']}/requeue", headers=net.l1_admin.headers).status_code == 200
    assert dispatch_due(net.factory, net.gateway)["sent"] == 1


# 13 -----------------------------------------------------------------------------------------
def test_13_amendment_keeps_versions_and_notifies(net):
    rel = released_report(net)
    pipeline(net)
    c = net.client
    corrected = [{**RESULTS[0], "value": "11.1", "flag": "low"}]
    assert c.post(f"/api/v1/diagnostic-reports/{rel.report_id}/amend", json={"reason": "Analyzer recalibration", "results": corrected}, headers=net.tech.headers).status_code == 200
    # While the amendment is pending, readers still see the released version.
    assert c.get(f"/api/v1/diagnostic-reports/{rel.report_id}", headers=net.dr_a.headers).json()["content"]["results"][0]["value"] == "13.2"
    c.post(f"/api/v1/diagnostic-reports/{rel.report_id}/submit", headers=net.tech.headers)
    c.post(f"/api/v1/diagnostic-reports/{rel.report_id}/review", json={"action": "approve"}, headers=net.reviewer.headers)
    released = c.post(f"/api/v1/diagnostic-reports/{rel.report_id}/release", headers=net.reviewer.headers).json()
    assert released["status"] == "amended" and released["revision_no"] == 2 and released["change_reason"] == "Analyzer recalibration"
    revisions = c.get(f"/api/v1/diagnostic-reports/{rel.report_id}/revisions", headers=net.tech.headers).json()
    assert [(r["revision_no"], r["status"]) for r in revisions] == [(1, "superseded"), (2, "released")]
    pipeline(net)
    with net.factory() as session:
        assert session.scalars(select(OutboxEvent.event_type).order_by(OutboxEvent.occurred_at)).all() == ["lab.report.released", "report.amended"]
        assert {j.template_code for j in session.scalars(select(NotificationJob))} == {"lab_report_ready", "report_amended"}
        assert session.scalar(select(func.count()).select_from(PatientRecordIndex).where(PatientRecordIndex.is_current == True)) == 1  # noqa: E712
        # Released content is immutable (ORM guard here; trigger TR_report_revisions_protect_released on SQL Server).
        old = session.scalars(select(ReportRevision).where(ReportRevision.revision_no == 1)).one()
        old.content_json = "{}"
        with pytest.raises(ImmutableRecordError):
            session.flush()


# 14 -----------------------------------------------------------------------------------------
def test_14_audit_coverage_and_fhir_scope(net):
    rel = released_report(net)
    c = net.client
    c.get(f"/api/v1/diagnostic-reports/{rel.report_id}", headers=net.dr_a.headers)
    with net.factory() as session:
        for org in (net.h1, net.h2, net.l1):
            assert verify_chain(session, org.id)["valid"]
        actions = set(session.scalars(select(StaffAuditLog.action)))
    assert {"referral.create", "referral.accept", "specimen.collect", "diagnostic_report.release", "diagnostic_report.read"} <= actions
    assert c.get("/api/v1/ops/audit-chain/verify", headers=net.l1_admin.headers).json()["valid"] is True

    meta = c.get("/api/v1/fhir/metadata")
    assert meta.status_code == 200 and meta.json()["fhirVersion"] == "4.0.1"
    bundle = c.get("/api/v1/fhir/DiagnosticReport", params={"patient": str(net.p1.id)}, headers=net.dr_a.headers).json()
    assert bundle["resourceType"] == "Bundle" and bundle["total"] == 1 and bundle["entry"][0]["resource"]["meta"]["versionId"] == "1"
    observations = c.get("/api/v1/fhir/Observation", params={"patient": str(net.p1.id), "_count": 1}, headers=net.dr_a.headers).json()
    assert observations["entry"][0]["resource"]["valueQuantity"]["value"] == 13.2
    assert c.get("/api/v1/fhir/DiagnosticReport", params={"patient": str(net.p1.id)}, headers=net.dr_c.headers).json()["total"] == 0
    denied = c.get(f"/api/v1/fhir/Patient/{net.p1.id}", headers=net.l2_tech.headers)
    assert denied.status_code == 403 and denied.json()["resourceType"] == "OperationOutcome"
    missing = c.get("/api/v1/fhir/DiagnosticReport", headers=net.dr_a.headers)  # no blanket search without ?patient=
    assert missing.status_code == 400 and missing.json()["resourceType"] == "OperationOutcome"
    portal = portal_login(net, net.p1)
    assert c.get("/api/v1/fhir/DiagnosticReport", params={"patient": str(net.p1.id)}, headers=portal).json()["total"] == 1
    assert c.get("/api/v1/fhir/DiagnosticReport", params={"patient": str(net.p2.id)}, headers=portal).status_code == 404


# 15 -----------------------------------------------------------------------------------------
def test_15_new_lab_onboards_and_releases_without_code_or_schema_change(net):
    c = net.client
    created = c.post("/api/v1/admin/providers", json={"tenant_key": "lab-003", "name": "Lab C", "slug": "lab-c", "org_type": "diagnostic_lab"}, headers=net.root.headers)
    assert created.status_code == 201, created.text
    lab_c = created.json()["id"]
    assert c.post(f"/api/v1/admin/providers/{lab_c}/activate", json={"reason": "verified documents"}, headers=net.root.headers).status_code == 200
    invite = c.post(f"/api/v1/admin/providers/{lab_c}/invitations", json={"email": "admin@labc.test", "role": "provider_admin"}, headers=net.root.headers).json()
    assert c.post("/api/v1/invitations/accept", json={"token": invite["invitation_token"], "password": "lab-c-admin-pass"}).status_code == 201
    login = c.post("/api/v1/auth/login", json={"email": "admin@labc.test", "password": "lab-c-admin-pass"}, headers={"X-Tenant-ID": "lab-003"}).json()
    lab_admin = {"Authorization": f"Bearer {login['access_token']}", "X-Tenant-ID": "lab-003"}
    staff = {}
    for name in ("tech", "rev"):
        token = c.post("/api/v1/staff/invitations", json={"email": f"{name}@labc.test", "role": "lab_staff"}, headers=lab_admin).json()["invitation_token"]
        staff[name] = c.post("/api/v1/invitations/accept", json={"token": token, "password": f"lab-c-{name}-pass"}).json()
    c.post(f"/api/v1/users/{staff['rev']['user_id']}/role-assignments", json={"role_code": "diagnostic_reviewer"}, headers=lab_admin)

    def headers_for(name):
        token = c.post("/api/v1/auth/login", json={"email": f"{name}@labc.test", "password": f"lab-c-{name}-pass"}, headers={"X-Tenant-ID": "lab-003"}).json()["access_token"]
        return {"Authorization": f"Bearer {token}", "X-Tenant-ID": "lab-003"}

    rel = c.post("/api/v1/provider-relationships", json={"related_provider_id": lab_c, "relationship_type": "lab_partner"}, headers=net.h1_admin.headers).json()
    agreement = c.post("/api/v1/service-agreements", json={"relationship_id": rel["id"], "service_codes": ["CBC"]}, headers=net.h1_admin.headers).json()
    assert c.post(f"/api/v1/service-agreements/{agreement['id']}/status", json={"contract_status": "active"}, headers=lab_admin).status_code == 200

    tech, rev = headers_for("tech"), headers_for("rev")
    referral = order(net, destination=SimpleNamespace(id=UUID(lab_c))).json()
    c.post(f"/api/v1/referrals/{referral['id']}/accept", headers=tech)
    c.post(f"/api/v1/lab-orders/{referral['lab_order_id']}/collect", json={"specimen_type": "blood"}, headers=tech)
    report_id = c.post("/api/v1/lab-results", json={"lab_order_id": referral["lab_order_id"], "results": RESULTS}, headers=tech).json()["diagnostic_report_id"]
    c.post(f"/api/v1/diagnostic-reports/{report_id}/submit", headers=tech)
    c.post(f"/api/v1/diagnostic-reports/{report_id}/review", json={"action": "approve"}, headers=rev)
    released = c.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=rev)
    assert released.status_code == 200 and released.json()["status"] == "released"
    assert c.get(f"/api/v1/diagnostic-reports/{report_id}", headers=net.dr_a.headers).status_code == 200
