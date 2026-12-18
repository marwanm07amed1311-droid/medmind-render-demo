"""Engineering closure (21 Nov 2026): remaining APIs, D-27, D-32, D-33, migration o8c0e2a4b6d7,
radiology end to end, diagnostics job status, provider settings, appointment types.

Everything runs offline (in-memory SQLite, foreign keys ON) through the real HTTP stack where an
API exists. SQL Server behaviour is in tests/sqlserver (NOT EXECUTED).
"""

from __future__ import annotations

import io
import re
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from alembic.config import Config
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import HTTPException
from sqlalchemy import select, update

from app.db.base import Base
from tests.clinical_network.test_acceptance_scenarios import (  # noqa: F401  (fixture + helpers reused)
    RESULTS,
    consent,
    net,
    order,
    portal_login,
)

BACKEND = Path(__file__).resolve().parents[2]


# ====================================================================== coded cancellation reasons


def _render(revision: str, direction: str) -> str:
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    buffer = io.StringIO()
    context = MigrationContext.configure(dialect_name="mssql", opts={"as_sql": True, "output_buffer": buffer})
    with Operations.context(context):
        getattr(script.get_revision(revision).module, direction)()
    return buffer.getvalue()


def test_cancellation_code_migration_matches_the_model():
    table = Base.metadata.tables["appointments"]
    column = table.c.cancellation_reason_code
    assert column.nullable and column.type.length == 40
    fk = next(iter(column.foreign_keys))
    assert fk.constraint.name == "FK_appointments_cancellation_reason" and fk.target_fullname == "appointment_cancellation_reasons.code"
    model_check = next(c for c in table.constraints if c.name == "CK_appointments_cancellation_code")

    up = _render("o8c0e2a4b6d7", "upgrade")
    assert "ALTER TABLE appointments ADD cancellation_reason_code VARCHAR(40) NULL" in up
    assert "ADD CONSTRAINT [FK_appointments_cancellation_reason] FOREIGN KEY(cancellation_reason_code) REFERENCES appointment_cancellation_reasons (code)" in up
    assert str(model_check.sqltext) in up
    down = _render("o8c0e2a4b6d7", "downgrade")
    assert down.index("THROW 50001") < down.index("DROP COLUMN cancellation_reason_code")  # lossy step guarded first


def test_cancellation_code_is_validated_and_written(net):
    from app.models.clinical_depth import AppointmentCancellationReason
    from app.repositories.appointment_repository import AppointmentRepository
    from app.schemas.appointment import StaffAppointmentCancelRequest
    from app.services.appointment_service import AppointmentService

    with net.factory() as session:
        session.add_all([
            AppointmentCancellationReason(id=uuid4(), code="PATIENT_REQUEST", initiated_by="patient", label_en="Patient request", label_ar="طلب المريض", is_active=True),
            AppointmentCancellationReason(id=uuid4(), code="OLD_CODE", initiated_by="provider", label_en="Old", label_ar="قديم", is_active=False),
        ])
        session.commit()
        service = AppointmentService.__new__(AppointmentService)
        service.repository = AppointmentRepository(session)
        service._require_active_cancellation_reason("PATIENT_REQUEST")  # active: accepted
        for bad in ("OLD_CODE", "NOPE"):
            with pytest.raises(HTTPException) as exc:
                service._require_active_cancellation_reason(bad)
            assert exc.value.status_code == 422 and exc.value.detail["code"] == "INVALID_CANCELLATION_REASON"

    # The staff request accepts the optional code and nothing else new (extra="forbid").
    assert StaffAppointmentCancelRequest(reason="x", reason_code="PATIENT_REQUEST").reason_code == "PATIENT_REQUEST"
    assert StaffAppointmentCancelRequest().reason_code is None
    with pytest.raises(Exception):
        StaffAppointmentCancelRequest(reason_code="")

    # The UPDATE carries the code; without one it binds NULL (unchanged behaviour).
    class Capture:
        def execute(self, statement, params):
            self.sql, self.params = str(statement), params
            return SimpleNamespace(rowcount=1)

    capture = Capture()
    repo = AppointmentRepository(capture)
    assert repo.mark_appointment_cancelled(provider_id=uuid4(), appointment_id=uuid4(), reason=None, reason_code="PATIENT_REQUEST")
    assert "cancellation_reason_code = :reason_code" in capture.sql and capture.params["reason_code"] == "PATIENT_REQUEST"
    repo.mark_appointment_cancelled(provider_id=uuid4(), appointment_id=uuid4(), reason="free text")
    assert capture.params["reason_code"] is None and capture.params["reason"] == "free text"


def test_check_constraint_keeps_codes_on_cancelled_rows_only():
    check = next(c for c in Base.metadata.tables["appointments"].constraints if c.name == "CK_appointments_cancellation_code")
    assert re.sub(r"\s+", " ", str(check.sqltext)) == "cancellation_reason_code IS NULL OR status='cancelled'"


# ====================================================================== emergency contacts


def test_emergency_contacts_are_self_service_masked_encrypted_and_isolated(net):
    from app.models.identity import PatientEmergencyContact
    from app.models.staff_audit_log import StaffAuditLog

    c = net.client
    unverified = portal_login(net, net.p2, verify_identity=False)  # contact verified only
    assert c.get("/api/v1/patients/me/emergency-contacts", headers=unverified).status_code == 403

    p1 = portal_login(net, net.p1)
    body = {"full_name": "Next of kin", "relationship": "sibling", "phone": "01099988877"}
    created = c.post("/api/v1/patients/me/emergency-contacts", json=body, headers=p1)
    assert created.status_code == 201, created.text
    out = created.json()
    assert out["phone_masked"].endswith("877") and "01099988877" not in created.text
    assert c.post("/api/v1/patients/me/emergency-contacts", json={**body, "phone": "abc"}, headers=p1).status_code == 422
    assert c.post("/api/v1/patients/me/emergency-contacts", json={**body, "extra": 1}, headers=p1).status_code == 422
    with net.factory() as session:
        row = session.get(PatientEmergencyContact, UUID(out["id"]))
        assert b"01099988877" not in row.phone_encrypted and row.patient_id == net.p1.id
        assert session.scalars(select(StaffAuditLog).where(StaffAuditLog.action == "patient.emergency_contact.add")).one().actor_type == "patient"
    assert [x["id"] for x in c.get("/api/v1/patients/me/emergency-contacts", headers=p1).json()] == [out["id"]]

    for _ in range(4):
        assert c.post("/api/v1/patients/me/emergency-contacts", json=body, headers=p1).status_code == 201
    limit = c.post("/api/v1/patients/me/emergency-contacts", json=body, headers=p1)
    assert limit.status_code == 409 and limit.json()["detail"]["code"] == "EMERGENCY_CONTACT_LIMIT"

    # Another patient cannot see or delete p1's contact (same 404 as an unknown id).
    from app.models.identity import PatientAccount

    with net.factory() as session:
        session.execute(update(PatientAccount).where(PatientAccount.patient_id == net.p2.id).values(identity_state="identity_verified"))
        session.commit()
    assert c.get("/api/v1/patients/me/emergency-contacts", headers=unverified).json() == []
    assert c.delete(f"/api/v1/patients/me/emergency-contacts/{out['id']}", headers=unverified).status_code == 404
    assert c.delete(f"/api/v1/patients/me/emergency-contacts/{out['id']}", headers=p1).status_code == 204
    assert len(c.get("/api/v1/patients/me/emergency-contacts", headers=p1).json()) == 4
    # No staff route exists for emergency contacts (visibility policy pending, OD-CN-21).
    assert c.get(f"/api/v1/staff/patients/{net.p1.id}/emergency-contacts", headers=net.dr_a.headers).status_code in (404, 405)


# ====================================================================== doctor specialties


def test_doctor_specialties_are_provider_scoped(net):
    from app.models.specialty import Specialty

    with net.factory() as session:
        cardio = Specialty(id=uuid4(), provider_id=net.h1.id, code="CARD", name_ar="قلب", name_en="Cardiology", is_active=True)
        retired = Specialty(id=uuid4(), provider_id=net.h1.id, code="OLD", name_ar="قديم", name_en="Old", is_active=False)
        foreign = Specialty(id=uuid4(), provider_id=net.h2.id, code="NEU", name_ar="أعصاب", name_en="Neurology", is_active=True)
        session.add_all([cardio, retired, foreign])
        session.commit()
        ids = SimpleNamespace(cardio=cardio.id, retired=retired.id, foreign=foreign.id)
    c = net.client
    url = f"/api/v1/doctors/{net.dr_a.doctor_id}/specialties"
    primary = c.get(url, headers=net.h1_desk.headers).json()["primary_specialty_id"]

    put = c.put(url, json={"specialty_ids": [str(ids.cardio), primary]}, headers=net.h1_admin.headers)
    assert put.status_code == 200, put.text
    assert [s["code"] for s in put.json()["additional"]] == ["CARD"]  # the primary stays primary, not duplicated
    assert c.get(url, headers=net.h1_desk.headers).json()["additional"][0]["specialty_id"] == str(ids.cardio)
    for bad in (ids.retired, ids.foreign, uuid4()):
        r = c.put(url, json={"specialty_ids": [str(bad)]}, headers=net.h1_admin.headers)
        assert r.status_code == 422 and r.json()["detail"]["code"] == "SPECIALTY_NOT_FOUND"
    assert c.put(url, json={"specialty_ids": [str(ids.cardio)]}, headers=net.h1_desk.headers).status_code == 403  # no settings permission
    assert c.get(url, headers=net.h2_admin.headers).status_code == 404  # another provider's doctor
    assert c.put(url, json={"specialty_ids": []}, headers=net.h1_admin.headers).json()["additional"] == []  # replace semantics


# ====================================================================== provider settings and appointment types


def test_provider_settings_are_tenant_scoped_and_permissioned(net):
    c = net.client
    assert c.put("/api/v1/provider-settings/portal.locale", json={"value": "ar"}, headers=net.h1_admin.headers).status_code == 200
    assert c.get("/api/v1/provider-settings", headers=net.h1_admin.headers).json() == {"portal.locale": "ar"}
    assert c.put("/api/v1/provider-settings/portal.locale", json={"value": "en"}, headers=net.h1_admin.headers).json() == {"portal.locale": "en"}
    assert c.get("/api/v1/provider-settings", headers=net.h2_admin.headers).json() == {}  # other tenant sees nothing
    assert c.put("/api/v1/provider-settings/bad key!", json={"value": "x"}, headers=net.h1_admin.headers).status_code == 422
    assert c.get("/api/v1/provider-settings", headers=net.h1_desk.headers).status_code == 403
    assert c.put("/api/v1/provider-settings/x", json={"value": "y"}, headers=net.dr_a.headers).status_code == 403


def test_appointment_types_are_tenant_scoped(net):
    c = net.client
    body = {"code": "TELE", "name_en": "Video visit", "name_ar": "زيارة مرئية", "modality": "tele"}
    assert c.post("/api/v1/appointment-types", json=body, headers=net.h1_admin.headers).status_code == 201
    assert c.post("/api/v1/appointment-types", json={**body, "modality": "drone"}, headers=net.h1_admin.headers).status_code == 422
    assert c.post("/api/v1/appointment-types", json=body, headers=net.h1_desk.headers).status_code == 403
    assert [t["code"] for t in c.get("/api/v1/appointment-types", headers=net.h1_desk.headers).json()] == ["TELE"]
    assert c.get("/api/v1/appointment-types", headers=net.h2_admin.headers).json() == []


# ====================================================================== radiology end to end


def test_radiology_order_to_patient_release_end_to_end(net):
    c = net.client
    referral = order(net, code="CXR")
    assert referral.status_code == 201, referral.text
    ref = referral.json()
    assert ref["radiology_order_id"] and ref["lab_order_id"] is None
    assert c.post(f"/api/v1/referrals/{ref['id']}/accept", headers=net.tech.headers).status_code == 200
    study_body = {"study_instance_uid": "1.2.840.10008.1", "modality": "CR", "performed_at": "2026-11-21T10:00:00Z"}
    # Another lab cannot touch the order (same 404).
    assert c.post(f"/api/v1/radiology-orders/{ref['radiology_order_id']}/studies", json=study_body, headers=net.l2_tech.headers).status_code == 404
    study = c.post(f"/api/v1/radiology-orders/{ref['radiology_order_id']}/studies", json=study_body, headers=net.tech.headers)
    assert study.status_code == 201, study.text
    bad = c.post("/api/v1/radiology-results", json={"radiology_order_id": ref["radiology_order_id"], "radiology_study_id": str(uuid4()),
                                                     "findings": "x", "impression": "y"}, headers=net.tech.headers)
    assert bad.status_code in (404, 422)  # a study of another order is never accepted
    draft = c.post("/api/v1/radiology-results", json={"radiology_order_id": ref["radiology_order_id"], "radiology_study_id": study.json()["id"],
                                                       "findings": "Lungs clear.", "impression": "Normal study."}, headers=net.tech.headers)
    assert draft.status_code == 201, draft.text
    report_id = draft.json()["diagnostic_report_id"]
    assert c.post(f"/api/v1/diagnostic-reports/{report_id}/submit", headers=net.tech.headers).status_code == 200
    assert c.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=net.reviewer.headers).status_code == 409  # not approved yet
    assert c.post(f"/api/v1/diagnostic-reports/{report_id}/review", json={"action": "approve"}, headers=net.reviewer.headers).status_code == 200
    assert c.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=net.reviewer.headers).status_code == 200
    headers = portal_login(net, net.p1)
    released = c.get(f"/api/v1/patients/me/reports/{report_id}", headers=headers)
    assert released.status_code == 200 and "Normal study." in released.text
    assert c.get(f"/api/v1/patients/me/reports/{report_id}", headers=portal_login_other(net)).status_code == 404


def portal_login_other(net):
    return portal_login(net, net.p2)


# ====================================================================== diagnostics job status


def test_diagnostics_job_status_is_tenant_scoped(net):
    from app.models.diagnostic_attachment import DiagnosticAttachment

    columns = {c.name: c for c in DiagnosticAttachment.__table__.columns}
    with net.factory() as session:
        values = {"id": uuid4(), "provider_id": net.l1.id, "attachment_id": "b" * 32}
        for name, column in columns.items():
            if name in values or column.nullable or column.server_default is not None or column.default is not None:
                continue
            python_type = column.type.python_type
            values[name] = {str: "pending" if name == "status" else "x", int: 1}.get(python_type, None)
        session.add(DiagnosticAttachment(**values))
        session.commit()
    ok = net.client.get(f"/api/v1/diagnostics/jobs/{'b' * 32}", headers=net.tech.headers)
    assert ok.status_code == 200, ok.text
    assert ok.json()["lab_report_id"] is None and ok.json()["radiology_report_id"] is None
    assert net.client.get(f"/api/v1/diagnostics/jobs/{'b' * 32}", headers=net.l2_tech.headers).status_code == 404
    assert net.client.get(f"/api/v1/diagnostics/jobs/{'c' * 32}", headers=net.tech.headers).status_code == 404


# ====================================================================== D-33 legacy diagnostics writes


def _staff_ctx(staff, org, role):
    from app.security.staff_context import StaffContext

    return StaffContext(user_id=staff.user_id, membership_id=staff.membership_id, provider_id=org.id, role=role, doctor_id=staff.doctor_id)


def test_d33_result_writes_go_through_the_engine(net):
    from app.models.staff_audit_log import StaffAuditLog
    from app.services.diagnostic_write_authorization import DiagnosticResultWriteAuthorizer

    bound = SimpleNamespace(id=uuid4(), provider_id=net.h1.id, patient_id=net.p1.id)
    with net.factory() as session:
        # Doctor in care (dr_a has the encounter): allowed. Unbound: nothing to check.
        DiagnosticResultWriteAuthorizer(session, _staff_ctx(net.dr_a, net.h1, "doctor"), action="t")(bound)
        DiagnosticResultWriteAuthorizer(session, _staff_ctx(net.dr_b, net.h1, "doctor"), action="t")(SimpleNamespace(id=uuid4(), provider_id=net.h1.id, patient_id=None))
        # Doctor without a care relationship: uniform 404, audited.
        with pytest.raises(HTTPException) as exc:
            DiagnosticResultWriteAuthorizer(session, _staff_ctx(net.dr_b, net.h1, "doctor"), action="diagnostics.pathology.persist")(bound)
        assert exc.value.status_code == 404
    with net.factory() as session:
        denied = session.scalars(select(StaffAuditLog).where(StaffAuditLog.action == "diagnostics.pathology.persist")).one()
        assert denied.outcome == "denied" and denied.membership_id == net.dr_b.membership_id


def test_d33_adapters_authorize_before_writing_and_routes_bind_the_authorizer(net):
    from app.api.routers import diagnostics
    from app.services.pathology_persistence_adapter import PathologyPersistenceAdapter
    from app.services.radiology_persistence_adapter import RadiologyPersistenceAdapter

    attachment = SimpleNamespace(id=uuid4(), provider_id=net.h1.id, patient_id=net.p1.id)
    writes = []

    class Attachments:
        def get(self, *, provider_id, attachment_id):
            return attachment

    class Never:
        def __getattr__(self, name):
            writes.append(name)
            raise AssertionError("persistence must not be reached after a denial")

    def deny(_attachment):
        raise HTTPException(status_code=404, detail={"code": "PATIENT_NOT_FOUND"})

    request = SimpleNamespace(attachment_id="a" * 32, results=[])
    for adapter in (
        PathologyPersistenceAdapter(attachment_service=Attachments(), lab_persistence_service=Never(), authorize=deny),
        RadiologyPersistenceAdapter(attachment_service=Attachments(), radiology_persistence_service=Never(), authorize=deny),
    ):
        with pytest.raises(HTTPException):
            adapter.persist(provider_id=net.h1.id, request=request)
    assert writes == []

    real = PathologyPersistenceAdapter(attachment_service=Attachments(), lab_persistence_service=Never())
    diagnostics._bind_authorizer(real, deny)
    assert real.authorize is deny
    fake = SimpleNamespace(persist=lambda **_: None)
    diagnostics._bind_authorizer(fake, deny)
    assert not hasattr(fake, "authorize")  # test doubles are left alone
    for path in ("/diagnostics/pathology-results", "/diagnostics/radiology-results"):
        route = next(r for r in diagnostics.router.routes if r.path == path)
        assert any(d.call is diagnostics._result_write_authorizer for d in route.dependant.dependencies), path


# ====================================================================== D-27 download links re-authorized


def _released_with_document(net):
    c = net.client
    ref = order(net).json()
    c.post(f"/api/v1/referrals/{ref['id']}/accept", headers=net.tech.headers)
    c.post(f"/api/v1/lab-orders/{ref['lab_order_id']}/collect", json={"specimen_type": "blood"}, headers=net.tech.headers)
    report_id = c.post("/api/v1/lab-results", json={"lab_order_id": ref["lab_order_id"], "results": RESULTS}, headers=net.tech.headers).json()["diagnostic_report_id"]
    document = c.post(f"/api/v1/diagnostic-reports/{report_id}/documents", files={"file": ("r.pdf", b"%PDF-1.4 body", "application/pdf")}, headers=net.tech.headers)
    assert document.status_code == 201, document.text
    c.post(f"/api/v1/diagnostic-reports/{report_id}/submit", headers=net.tech.headers)
    c.post(f"/api/v1/diagnostic-reports/{report_id}/review", json={"action": "approve"}, headers=net.reviewer.headers)
    assert c.post(f"/api/v1/diagnostic-reports/{report_id}/release", headers=net.reviewer.headers).status_code == 200
    return report_id, document.json()["id"]


def test_d27_a_patient_link_dies_with_the_session(net):
    c = net.client
    report_id, document_id = _released_with_document(net)
    headers = portal_login(net, net.p1)
    url = c.get(f"/api/v1/patients/me/reports/{report_id}/documents/{document_id}/download-url", headers=headers).json()["url"]
    assert c.get(url).status_code == 200
    assert c.post("/api/v1/patient-auth/logout", headers=headers).status_code == 204
    gone = c.get(url)
    assert gone.status_code == 404 and gone.json()["detail"]["code"] == "LINK_INVALID"


def test_d27_a_staff_link_dies_with_the_membership(net):
    from app.models.auth import ProviderMembership

    c = net.client
    report_id, document_id = _released_with_document(net)
    url = c.get(f"/api/v1/medical-documents/{document_id}/download-url", headers=net.tech.headers).json()["url"]
    assert c.get(url).status_code == 200
    with net.factory() as session:
        session.execute(update(ProviderMembership).where(ProviderMembership.id == net.tech.membership_id).values(is_active=False))
        session.commit()
    assert c.get(url).status_code == 404


def test_d27_a_patient_link_dies_when_identity_is_withdrawn(net):
    from app.models.identity import PatientAccount

    c = net.client
    report_id, document_id = _released_with_document(net)
    headers = portal_login(net, net.p1)
    url = c.get(f"/api/v1/patients/me/reports/{report_id}/documents/{document_id}/download-url", headers=headers).json()["url"]
    with net.factory() as session:
        session.execute(update(PatientAccount).where(PatientAccount.patient_id == net.p1.id).values(identity_state="suspended"))
        session.commit()
    assert c.get(url).status_code == 404


# ====================================================================== D-32 explicit revocation session


def test_d32_the_production_repository_must_carry_a_session(net):
    from app.api.dependencies import staff_access_session
    from app.repositories.auth_repository import AuthRepository
    from app.services.staff_access_service import StaffAccessService

    with net.factory() as session:
        assert staff_access_session(StaffAccessService(AuthRepository(session))) is session
    broken = AuthRepository.__new__(AuthRepository)  # a refactor that loses the session
    with pytest.raises(RuntimeError):
        staff_access_session(StaffAccessService(broken))
    assert staff_access_session(SimpleNamespace(repository=SimpleNamespace())) is None  # test doubles only


# ====================================================================== SQL Server target guard (offline)


@pytest.mark.parametrize(
    "url, approved",
    [
        ("mssql+pyodbc://@scratch-host/MedMind_Booking_DB?driver=ODBC+Driver+18+for+SQL+Server", "MedMind_Booking_DB"),
        ("mssql+pyodbc://@scratch-host/SomeOtherDb?driver=ODBC+Driver+18+for+SQL+Server", "MedMind_Scratch_WP10"),
        ("mssql+pyodbc:///?odbc_connect=DRIVER%3D%7BODBC%7D%3BDATABASE%3DMedMind_Booking_DB", "MedMind_Booking_DB"),
        ("sqlite:///MedMind_Scratch_WP10", "MedMind_Scratch_WP10"),
        ("mssql+pyodbc://@scratch-host/MedMind_Audit_Final2?driver=x", "MedMind_Audit_Final2"),
    ],
)
def test_the_sql_server_scratch_guard_refuses_before_connecting(monkeypatch, url, approved):
    """The guard refuses the protected database even when someone "approves" it, unapproved names,
    odbc_connect strings, non-SQL Server URLs and the audit baseline without its isolation flag.
    Every refusal happens before an engine is created, so nothing is ever contacted."""
    import sqlalchemy

    from tests.sqlserver import scratch_target

    monkeypatch.setenv("MEDMIND_SQLSERVER_SCRATCH_URL", url)
    monkeypatch.setenv("MEDMIND_SQLSERVER_SCRATCH_APPROVED", approved)
    monkeypatch.delenv("MEDMIND_ALLOW_AUDIT_BASELINE", raising=False)

    def no_engine(*args, **kwargs):  # pragma: no cover - reaching it is the failure
        raise AssertionError("the guard created an engine for a refused target")

    monkeypatch.setattr(scratch_target, "create_engine", no_engine)
    monkeypatch.setattr(sqlalchemy, "create_engine", no_engine)
    with pytest.raises(pytest.exit.Exception):
        scratch_target.scratch_engine()


def test_the_sql_server_tests_skip_without_a_scratch_url(monkeypatch):
    from tests.sqlserver import scratch_target

    monkeypatch.delenv("MEDMIND_SQLSERVER_SCRATCH_URL", raising=False)
    with pytest.raises(pytest.skip.Exception, match="NOT EXECUTED"):
        scratch_target.scratch_engine()
