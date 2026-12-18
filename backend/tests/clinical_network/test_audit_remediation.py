"""Regression tests for the independent audit of 2026-11-21 (defect register D-01 .. D-29).

Each test names the defect it pins. Everything runs offline: in-memory SQLite (with foreign keys
enforced, see world.py) and Alembic offline rendering. SQL Server behaviour is covered separately
in tests/sqlserver/ (NOT EXECUTED without an authorized scratch database).
"""

from __future__ import annotations

import io
import re
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import ForeignKeyConstraint, PrimaryKeyConstraint, UniqueConstraint
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.db.base import Base
from app.models._common import utcnow
from app.models.patient_record import ServiceEvent
from tests.clinical_network.world import World

BACKEND = Path(__file__).resolve().parents[2]

CHAIN = ["h2c4e6a8b0d1", "i3d5f7b9c1e2", "j4e6a8c0d2f3", "k5f7b9d1e3a4", "m6a8c0e2f4b5", "n7b9d1f3a5c6", "o8c0e2a4b6d7"]


def _render(direction: str) -> str:
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    buffer = io.StringIO()
    context = MigrationContext.configure(dialect_name="mssql", opts={"as_sql": True, "output_buffer": buffer})
    with Operations.context(context):
        for revision in CHAIN if direction == "upgrade" else list(reversed(CHAIN)):
            getattr(script.get_revision(revision).module, direction)()
    return buffer.getvalue()


def _statements(sql: str) -> list[str]:
    lines = [line for line in sql.splitlines() if line.strip() != "GO" and not line.lstrip().startswith("--")]
    return [s.strip() for s in re.split(r";\s*\n", "\n".join(lines) + "\n") if s.strip()]


# ====================================================================== D-18 / D-19: migrations


def test_every_foreign_key_targets_a_primary_or_unique_key():
    """SQL Server only accepts a FK whose referenced columns are a PK, a UNIQUE constraint or an
    unfiltered unique index. Checked for all foreign keys of all mapped tables."""
    checked = 0
    for table in Base.metadata.tables.values():
        for constraint in table.constraints:
            if not isinstance(constraint, ForeignKeyConstraint):
                continue
            checked += 1
            target = constraint.elements[0].column.table
            columns = [element.column.name for element in constraint.elements]
            keys = [
                [c.name for c in key.columns]
                for key in target.constraints
                if isinstance(key, (UniqueConstraint, PrimaryKeyConstraint))
            ] + [
                [c.name for c in index.columns]
                for index in target.indexes
                if index.unique and index.dialect_options["mssql"].get("where") is None
            ]
            assert columns in keys, (table.name, constraint.name, target.name, columns)
    assert checked >= 250


@pytest.mark.parametrize("direction", ["upgrade", "downgrade"])
def test_no_alter_column_while_a_dependent_constraint_exists(direction):
    """D-18: SQL Server refuses ALTER COLUMN while an index or constraint depends on the column
    (error 5074). Every dependent object must be dropped before and re-created after."""
    statements = _statements(_render(direction))
    dependants = {
        ("lab_reports", "diagnostic_attachment_id"): [
            "UQ_lab_reports_diagnostic_attachment", "FK_lab_reports_diagnostic_attachment",
            "UX_lab_reports_diagnostic_attachment", "CK_lab_reports_ai_attachment",
        ],
        ("staff_audit_logs", "user_id"): ["ix_staff_audit_logs_user_created", "ck_staff_audit_logs_staff_actor"],
        ("staff_audit_logs", "membership_id"): ["ck_staff_audit_logs_staff_actor"],
    }
    seen_alter = 0
    for position, statement in enumerate(statements):
        match = re.match(r"ALTER TABLE (\w+) ALTER COLUMN (\w+)", statement)
        if not match:
            continue
        seen_alter += 1
        names = dependants.get((match.group(1), match.group(2)), [])
        for name in names:
            created = [i for i, s in enumerate(statements[:position]) if name in s and ("ADD CONSTRAINT" in s or "CREATE" in s)]
            dropped = [i for i, s in enumerate(statements[:position]) if name in s and ("DROP" in s)]
            # The object either never exists at this point, or its last appearance before the ALTER is a DROP.
            last_create = max(created, default=-1)
            last_drop = max(dropped, default=-1)
            assert last_create < last_drop or last_create == -1, (direction, statement, name)
        if (match.group(1), match.group(2)) == ("lab_reports", "diagnostic_attachment_id"):
            after = statements[position + 1:]
            assert any("ADD CONSTRAINT [FK_lab_reports_diagnostic_attachment] FOREIGN KEY" in s for s in after), direction
    assert seen_alter >= (3 if direction == "upgrade" else 1)


def test_national_id_copy_skips_incomplete_legacy_rows():
    """D-19: the copy into patient_identifiers must not fail on a legacy row with a NULL part."""
    sql = _render("upgrade")
    copy = next(s for s in _statements(sql) if s.startswith("INSERT INTO patient_identifiers"))
    for column in ("national_id_hash", "national_id_encrypted", "national_id_last4"):
        assert f"p.{column} IS NOT NULL" in copy


# ====================================================================== D-24: test evidence


def test_sqlite_harness_enforces_composite_foreign_keys(monkeypatch, tmp_path):
    """D-24: the clinical suite runs with SQLite foreign keys ON, so a row that mixes one provider's
    patient with another provider is refused by the composite FK, exactly as on SQL Server."""
    world = World(monkeypatch, tmp_path, routers=[])
    h1 = world.org("fk-h1", "hospital")
    h2 = world.org("fk-h2", "hospital")
    patient = world.patient(h1)  # registered at h1 only
    with world.factory() as session:
        session.add(ServiceEvent(
            id=uuid4(), provider_id=h2.id, patient_id=patient.id, event_type="consultation",
            title="x", status="completed", occurred_at=utcnow(),
        ))
        with pytest.raises(IntegrityError):
            session.flush()


# ====================================================================== D-01 .. D-04: patient portal identity

PASS = "long-enough-pass"


@pytest.fixture()
def portal(monkeypatch, tmp_path):
    from app.services.notification_catalog import seed_templates

    w = World(monkeypatch, tmp_path, VERIFICATION_RESEND_COOLDOWN_SECONDS="0")
    with w.factory() as session:
        seed_templates(session)
    w.h1 = w.org("hosp-1", "hospital")
    w.h1_desk = w.staff(w.h1, "desk", "receptionist")
    w.dr = w.staff(w.h1, "a", "doctor")
    w.p1 = w.patient(w.h1)
    w.enc = w.encounter(w.h1, w.p1, w.dr)
    return w


def _register(w, password=PASS):
    response = w.client.post("/api/v1/patient-auth/register", json={"national_id": w.p1.national_id, "phone": w.p1.phone, "password": password})
    assert response.status_code == 202
    return response


def _last_code(w):
    return w.gateway.sent[-1]["text"].split("code: ")[1][:6]


def _verify(w, code, password=PASS):
    return w.client.post("/api/v1/patient-auth/verify", json={"national_id": w.p1.national_id, "code": code, "password": password})


def _login(w, password=PASS):
    return w.client.post("/api/v1/patient-auth/login", json={"national_id": w.p1.national_id, "password": password})


def test_d01_unverified_account_cannot_sign_in_or_use_a_token(portal):
    from app.models.identity import PatientAccount
    from app.security.tokens import create_patient_access_token
    from app.services.session_service import SessionService

    _register(portal)
    refused = _login(portal)
    assert refused.status_code == 403 and refused.json()["detail"]["code"] == "CONTACT_NOT_VERIFIED"
    assert _login(portal, "wrong-password").status_code == 401  # nothing is revealed without the password
    # Even a validly signed token for an active session is refused while the account is unverified.
    with portal.factory() as session:
        account = session.scalars(select(PatientAccount)).one()
        issued = SessionService(session).start_patient_session(patient_account_id=account.id)
        session.commit()
        token, _ = create_patient_access_token(patient_account_id=account.id, patient_id=account.patient_id, session_id=issued.session.id)
    assert portal.client.get("/api/v1/patients/me", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_d01_me_shows_no_record_data_until_identity_is_verified(portal):
    _register(portal)
    assert _verify(portal, _last_code(portal)).json()["identity_state"] == "contact_verified"
    headers = {"Authorization": f"Bearer {_login(portal).json()['access_token']}"}
    me = portal.client.get("/api/v1/patients/me", headers=headers).json()
    assert me["identity_state"] == "contact_verified"
    assert me["display_name"] is None and me["date_of_birth"] is None and me["providers"] == []
    assert portal.client.get("/api/v1/patients/me/notifications", headers=headers).status_code == 403

    assert portal.client.post(f"/api/v1/staff/patients/{portal.p1.id}/portal-identity/verify", headers=portal.h1_desk.headers).status_code == 200
    headers = {"Authorization": f"Bearer {_login(portal).json()['access_token']}"}
    me = portal.client.get("/api/v1/patients/me", headers=headers).json()
    assert me["display_name"] and [p["provider_id"] for p in me["providers"]] == [str(portal.h1.id)]
    assert portal.client.get("/api/v1/patients/me/notifications", headers=headers).status_code == 200


def test_d02_a_squatter_can_neither_block_nor_take_over_the_account(portal):
    # Someone who knows the national ID and the phone on record registers first; the code goes to the patient's phone.
    _register(portal, "squatter-password")
    squatter_code = _last_code(portal)
    # The real patient registers again: their password replaces the squatter's and a new code is sent.
    _register(portal, PASS)
    patient_code = _last_code(portal)
    assert len(portal.gateway.sent) == 2 and all(m["to"] == portal.p1.phone for m in portal.gateway.sent)
    assert _verify(portal, squatter_code, PASS).status_code == 400  # the old code is void
    assert _verify(portal, patient_code, "squatter-password").status_code == 400  # code + someone else's password
    assert _verify(portal, patient_code, PASS).json()["identity_state"] == "contact_verified"
    assert _login(portal, "squatter-password").status_code == 401
    assert _login(portal, PASS).status_code == 200
    # Once verified, registering again changes nothing (recovery is the password reset).
    _register(portal, "another-password-x")
    assert len(portal.gateway.sent) == 2 and _login(portal, PASS).status_code == 200


def test_d02_codes_are_not_resent_within_the_cooldown(monkeypatch, tmp_path):
    w = World(monkeypatch, tmp_path, VERIFICATION_RESEND_COOLDOWN_SECONDS="600")
    w.h1 = w.org("hosp-1", "hospital")
    w.p1 = w.patient(w.h1)
    _register(w)
    _register(w, "other-password-1")
    assert len(w.gateway.sent) == 1  # no SMS flooding of the patient's phone
    assert _verify(w, _last_code(w), PASS).status_code == 200  # and the first registration still stands


def test_d03_failed_delivery_after_a_match_answers_like_no_match(portal):
    from app.models.identity import PatientAccount

    portal.gateway.fail_next = 1
    matched = _register(portal)
    unknown = portal.client.post("/api/v1/patient-auth/register", json={"national_id": "29999999999999", "phone": "01000000000", "password": PASS})
    assert matched.status_code == unknown.status_code == 202 and matched.json() == unknown.json()
    with portal.factory() as session:
        assert session.scalars(select(PatientAccount)).all() == []  # rolled back: the patient can simply try again


def test_d04_patient_reads_a_released_note_and_nothing_else(portal):
    c = portal.client
    draft = c.post(f"/api/v1/staff/patients/{portal.p1.id}/clinical-notes",
                   json={"encounter_id": str(portal.enc), "note_text": "Follow-up in one week.", "sign": True}, headers=portal.dr.headers)
    assert draft.status_code == 201, draft.text
    note_id = draft.json()["note_id"]
    unreleased = c.post(f"/api/v1/staff/patients/{portal.p1.id}/clinical-notes",
                        json={"encounter_id": str(portal.enc), "note_text": "Internal.", "sign": True}, headers=portal.dr.headers).json()["note_id"]
    _register(portal)
    _verify(portal, _last_code(portal))
    assert c.post(f"/api/v1/staff/patients/{portal.p1.id}/portal-identity/verify", headers=portal.h1_desk.headers).status_code == 200
    headers = {"Authorization": f"Bearer {_login(portal).json()['access_token']}"}
    assert c.get(f"/api/v1/patients/me/notes/{note_id}", headers=headers).status_code == 404  # not released yet
    assert c.post(f"/api/v1/medical-reports/{note_id}/release", headers=portal.dr.headers).status_code == 200
    note = c.get(f"/api/v1/patients/me/notes/{note_id}", headers=headers)
    assert note.status_code == 200 and note.json()["note_text"] == "Follow-up in one week."
    assert c.get(f"/api/v1/patients/me/notes/{unreleased}", headers=headers).status_code == 404
    assert c.get(f"/api/v1/patients/me/notes/{uuid4()}", headers=headers).status_code == 404


# ====================================================================== D-05 .. D-12: staff authorization


@pytest.fixture()
def staffw(monkeypatch, tmp_path):
    w = World(monkeypatch, tmp_path)
    w.h1 = w.org("hosp-1", "hospital")
    w.h2 = w.org("hosp-2", "hospital")
    w.admin = w.staff(w.h1, "admin", "provider_admin")
    w.root = w.staff(w.h1, "root", "provider_admin", email="root@medmind.test")
    w.desk = w.staff(w.h1, "desk", "receptionist")
    w.lab = w.staff(w.h1, "lab", "lab_staff")
    w.dr_a = w.staff(w.h1, "a", "doctor")
    w.dr_b = w.staff(w.h1, "b", "doctor")
    w.p1 = w.patient(w.h1)
    w.enc = w.encounter(w.h1, w.p1, w.dr_a)  # dr_a treats p1; dr_b does not
    return w


def test_d05_reviewer_role_only_for_doctors_and_lab_staff(staffw):
    c = staffw.client
    url = "/api/v1/users/{}/role-assignments"
    refused = c.post(url.format(staffw.desk.user_id), json={"role_code": "diagnostic_reviewer"}, headers=staffw.admin.headers)
    assert refused.status_code == 422 and refused.json()["detail"]["code"] == "ROLE_NOT_ASSIGNABLE"
    assert c.post(url.format(staffw.lab.user_id), json={"role_code": "diagnostic_reviewer"}, headers=staffw.admin.headers).status_code == 201
    # The API never accepted other roles (schema), and still does not.
    assert c.post(url.format(staffw.desk.user_id), json={"role_code": "doctor"}, headers=staffw.admin.headers).status_code == 422


def test_d06_a_doctor_shares_only_patients_in_their_care(staffw):
    c = staffw.client
    assert c.put(f"/api/v1/staff/patients/{staffw.p1.id}/consents/cross_provider_sharing",
                 json={"status": "granted", "scope": "network"}, headers=staffw.desk.headers).status_code == 200
    body = {"grantee_provider_id": str(staffw.h2.id), "scope": "history_only", "purpose": "continuity_of_care"}
    url = f"/api/v1/patients/{staffw.p1.id}/access-grants"
    assert c.post(url, json=body, headers=staffw.dr_b.headers).status_code == 404  # same answer as an unknown patient
    assert c.get(url, headers=staffw.dr_b.headers).status_code == 404
    assert c.post(url, json=body, headers=staffw.dr_a.headers).status_code == 201
    assert c.post(url, json={**body, "scope": "reports_only"}, headers=staffw.admin.headers).status_code == 201  # §1 provider-wide
    with staffw.factory() as session:
        from app.models.staff_audit_log import StaffAuditLog

        denied = session.scalars(select(StaffAuditLog).where(StaffAuditLog.action == "access_grant.create", StaffAuditLog.outcome == "denied")).all()
        assert len(denied) == 1 and denied[0].membership_id == staffw.dr_b.membership_id


def test_d07_an_existing_account_joins_a_provider_only_with_its_password(staffw):
    c = staffw.client
    # dr_b already has an account (at hosp-1); hosp-2 invites the same e-mail address.
    h2_admin = staffw.staff(staffw.h2, "admin2", "provider_admin")
    invite = c.post("/api/v1/staff/invitations", json={"email": staffw.dr_b.email, "role": "receptionist"}, headers=h2_admin.headers)
    assert invite.status_code == 201, invite.text
    token = invite.json()["invitation_token"]
    assert c.post("/api/v1/invitations/accept", json={"token": token, "password": "not-their-password"}).status_code == 400
    assert c.post("/api/v1/invitations/accept", json={"token": token, "password": "correct-horse-battery"}).status_code == 201


def test_d08_staff_cannot_record_app_consent_or_bypass_the_call_consent_route(staffw):
    c = staffw.client
    base = f"/api/v1/staff/patients/{staffw.p1.id}/consents"
    assert c.put(f"{base}/report_notification", json={"status": "granted", "source": "patient_app"}, headers=staffw.desk.headers).status_code == 422
    assert c.put(f"{base}/outbound_voice_call", json={"status": "granted"}, headers=staffw.desk.headers).status_code == 422
    recorded = c.put(f"{base}/report_notification", json={"status": "granted"}, headers=staffw.desk.headers)
    assert recorded.status_code == 200 and recorded.json()["source"] == "staff"
    assert c.put(f"{base}/report_notification", json={"status": "granted"}, headers=staffw.dr_b.headers).status_code == 404  # D-06 rule


def test_d09_platform_administration_needs_mfa_when_required(monkeypatch, tmp_path):
    from app.security.tokens import create_access_token

    w = World(monkeypatch, tmp_path, MFA_ENFORCEMENT="required")
    w.h1 = w.org("hosp-1", "hospital")
    root = w.staff(w.h1, "root", "provider_admin", email="root@medmind.test")
    target = w.org("lab-9", "diagnostic_lab")
    url = f"/api/v1/admin/providers/{target.id}/invitations"
    body = {"email": "first.admin@lab9.test", "role": "provider_admin"}
    no_mfa = w.client.post(url, json=body, headers=root.headers)
    assert no_mfa.status_code == 403 and no_mfa.json()["detail"]["code"] == "MFA_REQUIRED"
    token = create_access_token(user_id=root.user_id, membership_id=root.membership_id, provider_id=w.h1.id, mfa=True)
    assert w.client.post(url, json=body, headers={"Authorization": f"Bearer {token}", "X-Tenant-ID": "hosp-1"}).status_code == 201


def test_d10_engine_branch_check_follows_the_scope_mode(monkeypatch, tmp_path):
    from app.security.authorization import REPORT, Actor, ResourceRef, authorize
    from app.security.staff_context import StaffContext

    for mode, allowed in (("legacy_unassigned", True), ("assigned_only", False)):
        w = World(monkeypatch, tmp_path, STAFF_BRANCH_SCOPE_MODE=mode)
        h1 = w.org("hosp-1", "hospital")
        lab = w.staff(h1, "lab", "lab_staff")  # no branch assignment
        patient = w.patient(h1)
        ctx = StaffContext(user_id=lab.user_id, membership_id=lab.membership_id, provider_id=h1.id, role="lab_staff", doctor_id=None)
        with w.factory() as session:
            decision = authorize(session, Actor.from_staff(ctx), patient.id,
                                 ResourceRef(category=REPORT, owner_provider_id=h1.id, branch_id=h1.branch_id), "lab_processing")
        assert decision.allowed is allowed, (mode, decision)
        if not allowed:
            assert decision.reason_code == "BRANCH_OUT_OF_SCOPE"


def test_d11_appointment_reads_follow_the_receptionists_branches(staffw):
    from app.repositories.appointment_repository import AppointmentRepository
    from app.services.appointment_service import AppointmentService
    from app.security.staff_context import StaffContext

    class Capturing:
        def execute(self, statement, params):
            self.sql, self.params = str(statement), params
            # The list is an expanding parameter, so SQL Server and SQLite both get "IN (?, ?, ...)".
            self.expanding = {b.key for b in statement._bindparams.values() if b.expanding}
            return self

        def mappings(self):
            return self

        def first(self):
            return None

        def all(self):
            return []

    capture = Capturing()
    repo = AppointmentRepository(capture)
    branch = uuid4()
    repo.list_appointments_by_patient(provider_id=uuid4(), patient_id=uuid4(), include_cancelled=False, limit=5, scope_branch_ids=frozenset({branch}))
    assert "appointment.branch_id IN" in capture.sql and "scope_branch_ids" in capture.expanding
    assert capture.params["scope_branch_filter"] == 1 and capture.params["scope_branch_ids"] == [str(branch)]
    repo.get_appointment_by_reference(provider_id=uuid4(), appointment_reference="APT-1")
    assert capture.params["scope_branch_filter"] == 0  # no restriction requested: unchanged behaviour
    repo.get_appointment_by_reference(provider_id=uuid4(), appointment_reference="APT-1", scope_branch_ids=frozenset())
    assert capture.params["scope_branch_filter"] == 1 and capture.params["scope_branch_ids"] == ["00000000-0000-0000-0000-000000000000"]

    # The service derives the scope from the staff member's assignments.
    assert staffw.client.put(f"/api/v1/staff/memberships/{staffw.desk.membership_id}/branches", json={"branch_ids": [str(staffw.h1.branch_id)]},
                             headers=staffw.admin.headers).status_code == 200
    with staffw.factory() as session:
        service = AppointmentService.__new__(AppointmentService)
        service.repository = AppointmentRepository(session)
        desk = StaffContext(user_id=staffw.desk.user_id, membership_id=staffw.desk.membership_id, provider_id=staffw.h1.id, role="receptionist", doctor_id=None)
        admin = StaffContext(user_id=staffw.admin.user_id, membership_id=staffw.admin.membership_id, provider_id=staffw.h1.id, role="provider_admin", doctor_id=None)
        assert service._staff_read_scope(desk) == {"scope_branch_ids": frozenset({staffw.h1.branch_id})}
        assert service._staff_read_scope(admin) == {}


def test_d12_a_denied_request_never_commits_the_callers_pending_writes(staffw):
    from app.models.patient_record import ServiceEvent as SE
    from app.security.authorization import HISTORY, Actor, AuthorizationEngine, ResourceRef
    from app.security.staff_context import StaffContext
    from fastapi import HTTPException

    ctx = StaffContext(user_id=staffw.dr_b.user_id, membership_id=staffw.dr_b.membership_id, provider_id=staffw.h1.id, role="doctor", doctor_id=staffw.dr_b.doctor_id)
    event_id = uuid4()
    with staffw.factory() as session:
        session.add(SE(id=event_id, provider_id=staffw.h1.id, patient_id=staffw.p1.id, event_type="consultation", title="x", status="completed", occurred_at=utcnow()))
        session.flush()
        with pytest.raises(HTTPException):
            AuthorizationEngine(session).require(Actor.from_staff(ctx), staffw.p1.id, ResourceRef(category=HISTORY, owner_provider_id=staffw.h1.id), "treatment")
    with staffw.factory() as session:
        assert session.get(SE, event_id) is None  # the pending write was rolled back, the denial was audited
        from app.models.staff_audit_log import StaffAuditLog

        assert session.scalars(select(StaffAuditLog).where(StaffAuditLog.outcome == "denied")).one().reason_code == "NO_CARE_RELATIONSHIP"


# ====================================================================== D-13 .. D-17: concurrency and delivery

from tests.clinical_network.test_acceptance_scenarios import (  # noqa: E402  (fixture + helpers reused)
    RESULTS,
    net,  # noqa: F401
    order,
    portal_login,
)


def _external_job(net):
    """An SMS notification job in "pending", produced by the real release -> outbox -> consumer path."""
    from app.models.messaging import NotificationJob
    from app.services.event_pipeline import NotificationConsumer, publish_batch

    headers = portal_login(net, net.p1)
    net.client.patch("/api/v1/patients/me/notification-preferences", json={"preferences": [{"channel": "sms", "opt_in": True}]}, headers=headers)
    _released(net)
    publish_batch(net.factory, [NotificationConsumer(net.gateway)])
    with net.factory() as session:
        return session.scalars(select(NotificationJob).where(NotificationJob.channel == "sms")).one().id


def _approved(net):
    referral = order(net).json()
    c = net.client
    assert c.post(f"/api/v1/referrals/{referral['id']}/accept", headers=net.tech.headers).status_code == 200
    c.post(f"/api/v1/lab-orders/{referral['lab_order_id']}/collect", json={"specimen_type": "blood", "container_barcode": f"BC-{uuid4().hex[:6]}"}, headers=net.tech.headers)
    report_id = c.post("/api/v1/lab-results", json={"lab_order_id": referral["lab_order_id"], "results": RESULTS}, headers=net.tech.headers).json()["diagnostic_report_id"]
    assert c.post(f"/api/v1/diagnostic-reports/{report_id}/submit", headers=net.tech.headers).status_code == 200
    assert c.post(f"/api/v1/diagnostic-reports/{report_id}/review", json={"action": "approve"}, headers=net.reviewer.headers).status_code == 200
    return report_id


def _released(net):
    report_id = _approved(net)
    assert net.client.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=net.reviewer.headers).status_code == 200
    return report_id


def test_d13_a_notification_job_is_claimed_by_exactly_one_worker(net):
    from app.models.messaging import NotificationJob
    from app.services.event_pipeline import claim_notification_job, dispatch_due

    job_id = _external_job(net)
    # Two workers that both selected the job: the first claim wins, the second changes nothing.
    with net.factory() as first, net.factory() as second:
        assert claim_notification_job(first, job_id) is True
        assert claim_notification_job(second, job_id) is False
    with net.factory() as session:
        job = session.get(NotificationJob, job_id)
        assert job.status == "sending" and job.attempts == 1
    # A job claimed by another worker is not sent again by this one.
    sent_before = len(net.gateway.sent)
    assert dispatch_due(net.factory, net.gateway) == {"sent": 0, "retry": 0, "dead_letter": 0}
    assert len(net.gateway.sent) == sent_before


def test_d14_a_background_job_is_claimed_by_exactly_one_worker(net):
    from app.models.messaging import BackgroundJob
    from app.services import background_jobs as bj

    with net.factory() as session:
        job = bj.enqueue(session, "tokens.purge")
        session.commit()
        job_id = job.id
    with net.factory() as first, net.factory() as second:
        assert bj.claim_background_job(first, job_id, "worker-a") is True
        assert bj.claim_background_job(second, job_id, "worker-b") is False
    with net.factory() as session:
        job = session.get(BackgroundJob, job_id)
        assert job.state == "running" and job.locked_by == "worker-a"
    assert bj.run_due(net.factory) == {"succeeded": 0, "failed": 0, "dead_letter": 0}


def test_d15_work_abandoned_by_a_crashed_worker_is_retried(net):
    from datetime import timedelta

    from sqlalchemy import update as sa_update

    from app.models.messaging import BackgroundJob, NotificationJob
    from app.services import background_jobs as bj
    from app.services.event_pipeline import claim_notification_job, dispatch_due, reclaim_stale_sending

    job_id = _external_job(net)
    with net.factory() as session:
        assert claim_notification_job(session, job_id)
    assert reclaim_stale_sending(net.factory, older_than_seconds=900) == 0  # recent: still owned by its worker
    with net.factory() as session:
        session.execute(sa_update(NotificationJob).where(NotificationJob.id == job_id).values(updated_at=utcnow() - timedelta(hours=1)))
        session.commit()
    assert reclaim_stale_sending(net.factory, older_than_seconds=900) == 1
    assert dispatch_due(net.factory, net.gateway)["sent"] == 1

    with net.factory() as session:
        job = bj.enqueue(session, "tokens.purge")
        session.commit()
        job_id = job.id
    with net.factory() as session:
        assert bj.claim_background_job(session, job_id, "crashed")
        session.execute(sa_update(BackgroundJob).where(BackgroundJob.id == job_id).values(started_at=utcnow() - timedelta(hours=1)))
        session.commit()
    assert bj.reclaim_stale_running(net.factory, older_than_seconds=900) == 1
    with net.factory() as session:
        job = session.get(BackgroundJob, job_id)
        assert job.state == "failed" and job.retry_count == 1 and job.last_error_code == "STALE_RUNNING_RECLAIMED"
    assert "jobs.reclaim_stale" in bj.HANDLERS


def test_d16_a_losing_concurrent_release_answers_409_and_leaves_no_trace(net, monkeypatch):
    from app.models.diagnostic_reports import DiagnosticReport
    from app.models.patient_record import RecordReleaseEvent
    from app.services import diagnostic_report_service as drs

    report_id = _approved(net)

    def collide(*args, **kwargs):  # what the database answers when another release committed first
        raise IntegrityError("INSERT INTO record_release_events", {}, Exception("UX_record_release_events_report_revision"))

    monkeypatch.setattr(drs, "add_outbox_event", collide)
    response = net.client.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=net.reviewer.headers)
    assert response.status_code == 409 and response.json()["detail"]["code"] == "REPORT_CHANGED_CONCURRENTLY"
    with net.factory() as session:
        assert session.get(DiagnosticReport, UUID(report_id)).released_revision_no is None
        assert session.scalars(select(RecordReleaseEvent)).all() == []
    monkeypatch.undo()
    assert net.client.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=net.reviewer.headers).status_code == 200
    # Sequentially, the second release of the same revision is refused as a conflict too.
    again = net.client.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=net.reviewer.headers)
    assert again.status_code == 409


def test_d17_push_is_never_queued_without_a_device_registry(net):
    from app.models.messaging import NotificationJob
    from app.services.event_pipeline import NotificationConsumer, publish_batch

    headers = portal_login(net, net.p1)
    net.client.patch("/api/v1/patients/me/notification-preferences", json={"preferences": [{"channel": "push", "opt_in": True}]}, headers=headers)
    _released(net)
    publish_batch(net.factory, [NotificationConsumer(net.gateway)])
    with net.factory() as session:
        channels = {job.channel for job in session.scalars(select(NotificationJob))}
    assert channels == {"in_app"}


# ====================================================================== D-20 .. D-22: FHIR output


def _nulls(value, path="$"):
    if value is None:
        return [path]
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in _nulls(v, f"{path}.{k}")]
    if isinstance(value, list):
        return [p for i, v in enumerate(value) for p in _nulls(v, f"{path}[{i}]")]
    return []


def test_d20_fhir_observations_never_carry_null_elements(net):
    c = net.client
    referral = order(net).json()
    c.post(f"/api/v1/referrals/{referral['id']}/accept", headers=net.tech.headers)
    c.post(f"/api/v1/lab-orders/{referral['lab_order_id']}/collect", json={"specimen_type": "blood"}, headers=net.tech.headers)
    results = [
        {"name": "CRP", "value": "3", "reference_max": "5"},  # no unit, no lower bound
        {"name": "Culture", "reference_text": "no growth"},  # qualitative: no value at all
        {"name": "Glucose", "value": "0", "unit": "mmol/L", "reference_min": "0", "reference_max": "6.1"},
    ]
    report_id = c.post("/api/v1/lab-results", json={"lab_order_id": referral["lab_order_id"], "results": results}, headers=net.tech.headers).json()["diagnostic_report_id"]
    c.post(f"/api/v1/diagnostic-reports/{report_id}/documents", files={"file": ("r.pdf", b"%PDF-1.4 body", "application/pdf")}, headers=net.tech.headers)
    c.post(f"/api/v1/diagnostic-reports/{report_id}/submit", headers=net.tech.headers)
    c.post(f"/api/v1/diagnostic-reports/{report_id}/review", json={"action": "approve"}, headers=net.reviewer.headers)
    assert c.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=net.reviewer.headers).status_code == 200

    bundle = c.get("/api/v1/fhir/Observation", params={"patient": str(net.p1.id)}, headers=net.dr_a.headers).json()
    assert _nulls(bundle) == []
    by_name = {e["resource"]["code"]["text"]: e["resource"] for e in bundle["entry"]}
    assert by_name["CRP"]["valueQuantity"] == {"value": 3.0} and by_name["CRP"]["referenceRange"] == [{"high": {"value": 5.0}}]
    assert "valueQuantity" not in by_name["Culture"] and by_name["Culture"]["referenceRange"] == [{"text": "no growth"}]
    assert by_name["Glucose"]["valueQuantity"] == {"value": 0.0, "unit": "mmol/L"}
    assert by_name["Glucose"]["referenceRange"] == [{"low": {"value": 0.0}, "high": {"value": 6.1}}]

    # The next link is a properly encoded URL.
    page = c.get("/api/v1/fhir/Observation", params={"patient": str(net.p1.id), "_count": 1}, headers=net.dr_a.headers).json()
    next_url = next(link["url"] for link in page["link"] if link["relation"] == "next")
    assert "_offset=1" in next_url and " " not in next_url

    # D-22: a patient's DocumentReference points to the portal route, a doctor's to the staff route.
    staff_docs = c.get("/api/v1/fhir/DocumentReference", params={"patient": str(net.p1.id)}, headers=net.dr_a.headers).json()
    assert _nulls(staff_docs) == []
    assert staff_docs["entry"][0]["resource"]["content"][0]["attachment"]["url"].startswith("/api/v1/medical-documents/")
    portal = portal_login(net, net.p1)
    patient_docs = c.get("/api/v1/fhir/DocumentReference", params={"patient": str(net.p1.id)}, headers=portal).json()
    url = patient_docs["entry"][0]["resource"]["content"][0]["attachment"]["url"]
    assert url.startswith(f"/api/v1/patients/me/reports/{report_id}/documents/")
    assert c.get(url, headers=portal).status_code == 200  # and the patient can actually use it


def test_d21_d22_fhir_value_and_category_mapping_helpers():
    from app.api.routers.fhir import _observation_value, _reference_range

    assert _observation_value({"value": "positive"}) == {"valueString": "positive"}
    assert _observation_value({"value": None}) == {}
    assert _reference_range({"reference_min": "abc"}) == {}


# ====================================================================== D-23: correlation ids


def test_d23_audit_rows_carry_the_request_id(staffw):
    from app.core.api_baseline import install_api_baseline
    from app.core.config import get_settings
    from app.models.staff_audit_log import StaffAuditLog

    install_api_baseline(staffw.client.app, get_settings())
    response = staffw.client.post(
        f"/api/v1/patients/{staffw.p1.id}/access-grants",
        json={"grantee_provider_id": str(staffw.h2.id), "scope": "history_only", "purpose": "continuity_of_care"},
        headers={**staffw.dr_b.headers, "X-Request-ID": "audit-trace-0001"},
    )
    assert response.status_code == 404 and response.headers["X-Request-ID"] == "audit-trace-0001"
    with staffw.factory() as session:
        row = session.scalars(select(StaffAuditLog).where(StaffAuditLog.action == "access_grant.create")).one()
        assert row.correlation_id == "audit-trace-0001"


def test_d16_release_and_amend_lock_the_report_row_on_sql_server():
    """Offline evidence for D-16: the lock the service takes compiles to UPDLOCK on SQL Server."""
    from sqlalchemy.dialects import mssql

    from sqlalchemy.dialects import sqlite

    from app.services.diagnostic_report_service import locked_report_statement

    # SQLAlchemy's mssql dialect silently drops with_for_update(); the explicit hint is what locks.
    assert "WITH (UPDLOCK, ROWLOCK)" in str(locked_report_statement(uuid4()).compile(dialect=mssql.dialect()))
    assert "UPDLOCK" not in str(locked_report_statement(uuid4()).compile(dialect=sqlite.dialect()))
    source = (BACKEND / "app/services/diagnostic_report_service.py").read_text(encoding="utf-8")
    assert source.count("self._own_locked(staff, report_id)") == 2  # release and amend
