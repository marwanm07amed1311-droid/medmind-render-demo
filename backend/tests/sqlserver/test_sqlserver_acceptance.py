"""Clinical-network checks that ONLY SQL Server can prove (gap analysis section 7 and 9).

Status in this delivery: NOT EXECUTED (no authorized scratch database was available).
Run (on an approved, isolated scratch database, after `alembic upgrade head` there):

    MEDMIND_SQLSERVER_SCRATCH_URL='mssql+pyodbc://...' MEDMIND_SQLSERVER_SCRATCH_APPROVED='MedMind_Scratch_WP10' \
    python -I -B -m pytest -p no:cacheprovider -p no:randomly tests/sqlserver/test_sqlserver_acceptance.py

The offline guard blocks this file; run it from an environment where the guard's
database refusal is lifted for this explicit file only (see docs/clinical_network/SQLSERVER_VERIFICATION.md).
"""

from __future__ import annotations

import threading
from uuid import uuid4

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.sqlserver.scratch_target import scratch_engine


@pytest.fixture(scope="module")
def engine():
    return scratch_engine()


def test_migration_head_is_applied(engine):
    with engine.connect() as conn:
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "o8c0e2a4b6d7"
        for name in ("TR_report_revisions_protect_released", "TR_record_release_events_append_only",
                     "TR_clinical_note_versions_append_only", "TR_staff_audit_logs_append_only", "TR_clinical_notes_protect_signed"):
            assert conn.execute(text("SELECT 1 FROM sys.triggers WHERE name = :n"), {"n": name}).first(), name


def test_03_concurrent_slot_booking_has_one_winner(engine):
    """Scenario 3: two transactions insert an active appointment for the same slot; UX_appointments_active_slot keeps one."""
    with engine.connect() as conn:
        slot = conn.execute(text("SELECT TOP 1 id, provider_id, branch_id FROM doctor_availability_slots WHERE status = 'available'")).first()
        patient = conn.execute(text("SELECT TOP 1 id FROM patients")).first()
    if slot is None or patient is None:
        pytest.skip("NOT EXECUTED: scratch database has no seeded slot/patient")
    barrier, outcomes = threading.Barrier(2), []

    def book():
        try:
            with engine.begin() as conn:
                barrier.wait()
                conn.execute(text(
                    "INSERT INTO appointments (id, provider_id, appointment_reference, patient_id, patient_name, phone, slot_id, branch_id, "
                    "scheduled_date, start_time, end_time, channel, status, created_by_type, reschedule_count) VALUES "
                    "(NEWID(), :p, :ref, :pt, N'x', '0', :s, :b, CAST(SYSUTCDATETIME() AS date), '10:00', '10:15', 'staff', 'pending', 'staff', 0)"),
                    {"p": slot.provider_id, "ref": f"T-{uuid4().hex[:8]}", "pt": patient.id, "s": slot.id, "b": slot.branch_id})
            outcomes.append("ok")
        except (IntegrityError, DBAPIError):
            outcomes.append("refused")

    threads = [threading.Thread(target=book) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(outcomes) == ["ok", "refused"]


def test_released_revision_cannot_be_updated_by_sql(engine):
    with engine.connect() as conn:
        row = conn.execute(text("SELECT TOP 1 id FROM report_revisions WHERE status = 'released'")).first()
    if row is None:
        pytest.skip("NOT EXECUTED: run the API release flow on the scratch database first")
    with pytest.raises(DBAPIError):
        with engine.begin() as conn:
            conn.execute(text("UPDATE report_revisions SET content_json = N'{}' WHERE id = :i"), {"i": row.id})


def test_audit_rows_are_append_only(engine):
    with engine.connect() as conn:
        row = conn.execute(text("SELECT TOP 1 id FROM staff_audit_logs")).first()
    if row is None:
        pytest.skip("NOT EXECUTED: no audit rows on the scratch database")
    with pytest.raises(DBAPIError):
        with engine.begin() as conn:
            conn.execute(text("DELETE FROM staff_audit_logs WHERE id = :i"), {"i": row.id})


def test_filtered_unique_indexes_behave_on_sql_server(engine):
    """NULLs are equal in a UNIQUE constraint on SQL Server; the filtered indexes must allow many NULLs."""
    with engine.connect() as conn:
        for name in ("UX_lab_orders_provider_external_accession", "UX_lab_reports_diagnostic_attachment",
                     "UX_record_release_events_report_revision", "UX_record_release_events_note_revision", "UX_background_jobs_dedupe"):
            filtered = conn.execute(text("SELECT has_filter FROM sys.indexes WHERE name = :n"), {"n": name}).scalar_one()
            assert filtered, name


def test_outbox_rows_are_claimed_once_by_concurrent_publishers(engine):
    """UPDLOCK + READPAST: two concurrent claimers never read the same unpublished row."""
    with engine.begin() as conn:
        provider = conn.execute(text("SELECT TOP 1 id FROM providers")).scalar_one()
        ids = [uuid4() for _ in range(10)]
        for event_id in ids:
            conn.execute(text("INSERT INTO outbox_events (id, event_type, aggregate_type, aggregate_id, provider_id, payload_json, occurred_at, publish_attempts) "
                              "VALUES (:i, 'test.event', 'test', :i, :p, N'{}', SYSUTCDATETIME(), 0)"), {"i": event_id, "p": provider})
    barrier, seen = threading.Barrier(2), []

    def claim():
        with engine.begin() as conn:
            barrier.wait()
            rows = conn.execute(text("SELECT TOP 5 id FROM outbox_events WITH (UPDLOCK, READPAST, ROWLOCK) "
                                     "WHERE published_at IS NULL AND event_type = 'test.event' ORDER BY occurred_at")).scalars().all()
            seen.append(set(rows))  # both claimers hold their locks until here, inside their transactions

    threads = [threading.Thread(target=claim) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert not (seen[0] & seen[1])
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM outbox_events WHERE event_type = 'test.event'"))


# ---------------------------------------------------------------- added by the independent audit (2026-11-21)


def test_connected_database_is_the_approved_scratch(engine):
    """D-30: the guard re-checks DB_NAME() on every connection; this asserts it on the test's own one."""
    import os

    approved = {n.strip().lower() for n in os.environ.get("MEDMIND_SQLSERVER_SCRATCH_APPROVED", "").split(",")}
    with engine.connect() as conn:
        name = conn.execute(text("SELECT DB_NAME()")).scalar_one().lower()
    assert name in approved and name != "medmind_booking_db"


def test_clinical_network_constraints_are_trusted_and_triggers_enabled(engine):
    """WITH NOCHECK or a disabled trigger would silently void the tenant and immutability guarantees."""
    with engine.connect() as conn:
        untrusted_fk = conn.execute(text(
            "SELECT name FROM sys.foreign_keys WHERE is_disabled = 1 OR is_not_trusted = 1")).scalars().all()
        untrusted_ck = conn.execute(text(
            "SELECT name FROM sys.check_constraints WHERE is_disabled = 1 OR is_not_trusted = 1")).scalars().all()
        disabled = conn.execute(text(
            "SELECT name FROM sys.triggers WHERE is_disabled = 1 AND name LIKE 'TR[_]%'")).scalars().all()
    assert untrusted_fk == [] and untrusted_ck == [] and disabled == []


def test_altered_columns_kept_their_foreign_keys(engine):
    """D-18: FK_lab_reports_diagnostic_attachment was dropped and re-created around ALTER COLUMN."""
    with engine.connect() as conn:
        fk = conn.execute(text("SELECT is_not_trusted FROM sys.foreign_keys WHERE name = 'FK_lab_reports_diagnostic_attachment'")).first()
        nullable = conn.execute(text(
            "SELECT c.is_nullable FROM sys.columns c JOIN sys.tables t ON t.object_id = c.object_id "
            "WHERE t.name = 'lab_reports' AND c.name = 'diagnostic_attachment_id'")).scalar_one()
    assert fk is not None and fk.is_not_trusted == 0 and nullable == 1


def _first(conn, sql):
    row = conn.execute(text(sql)).first()
    if row is None:
        pytest.skip("NOT EXECUTED: the scratch database has no seeded provider/patient")
    return row


def test_notification_and_job_claims_have_one_winner(engine):
    """D-13 / D-14: two workers claim the same job at the same moment; exactly one wins."""
    from sqlalchemy.orm import Session

    from app.models._common import utcnow
    from app.models.messaging import BackgroundJob, NotificationJob, OutboxEvent
    from app.services.background_jobs import claim_background_job
    from app.services.event_pipeline import claim_notification_job

    with engine.connect() as conn:
        profile = _first(conn, "SELECT TOP 1 patient_id, provider_id FROM patient_provider_profiles")
    with Session(engine) as session:
        event_row = OutboxEvent(id=uuid4(), event_type="audit.test", aggregate_type="test", aggregate_id=uuid4(),
                                provider_id=profile.provider_id, patient_id=profile.patient_id, payload_json="{}")
        session.add(event_row)
        session.flush()
        job = NotificationJob(id=uuid4(), event_id=event_row.id, patient_id=profile.patient_id, provider_id=profile.provider_id,
                              channel="sms", template_code="lab_report_ready", locale="ar", dedupe_key=uuid4().hex,
                              status="pending", attempts=0, max_attempts=3, next_attempt_at=utcnow())
        background = BackgroundJob(id=uuid4(), job_type="tokens.purge", state="queued", retry_count=0, max_retries=1, payload_json="{}")
        session.add_all([job, background])
        session.commit()
        job_id, background_id = job.id, background.id

    for claim in (lambda s: claim_notification_job(s, job_id), lambda s: claim_background_job(s, background_id, "w")):
        barrier, wins = threading.Barrier(2), []

        def run(claim=claim):
            with Session(engine) as session:
                barrier.wait()
                wins.append(claim(session))

        threads = [threading.Thread(target=run) for _ in range(2)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        assert sorted(wins) == [False, True]


def test_audit_chain_stays_valid_under_concurrent_writers(engine):
    """sp_getapplock + UPDLOCK/HOLDLOCK serialise the chain head per provider: no fork, no gap."""
    from sqlalchemy.orm import Session

    from app.models.guards import verify_chain
    from app.services.audit_writer import write_audit

    provider_id = uuid4()  # staff_audit_logs has no FK on provider_id; rows are append-only, so a fresh id
    barrier = threading.Barrier(4)

    def writer():
        barrier.wait()
        for _ in range(10):
            with Session(engine) as session:
                write_audit(session, provider_id=provider_id, action="audit.concurrency", resource_type="test",
                            outcome="success", actor_type="system", commit=True)

    threads = [threading.Thread(target=writer) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    with Session(engine) as session:
        result = verify_chain(session, provider_id)
        seqs = session.execute(text("SELECT chain_seq FROM staff_audit_logs WHERE provider_id = :p ORDER BY chain_seq"),
                               {"p": provider_id}).scalars().all()
    assert result["valid"] and seqs == list(range(1, 41))


def test_concurrent_release_of_one_report_has_one_winner(engine):
    """D-16: two reviewers release the same approved revision at once: one 200, one 409, one release event."""
    from fastapi import HTTPException
    from sqlalchemy.orm import Session

    from app.security.staff_context import StaffContext
    from app.services.diagnostic_report_service import DiagnosticReportService

    with engine.connect() as conn:
        target = conn.execute(text(
            "SELECT TOP 1 r.id AS report_id, r.provider_id, m.id AS membership_id, m.user_id, m.role "
            "FROM diagnostic_reports r JOIN report_revisions v ON v.diagnostic_report_id = r.id AND v.revision_no = r.current_revision_no "
            "JOIN provider_memberships m ON m.provider_id = r.provider_id AND m.is_active = 1 AND m.role = 'lab_staff' "
            "JOIN user_role_assignments a ON a.user_id = m.user_id AND a.provider_id = r.provider_id AND a.revoked_at IS NULL "
            "JOIN roles ro ON ro.id = a.role_id AND ro.code = 'diagnostic_reviewer' "
            "WHERE v.status = 'approved' AND v.created_by_user_id <> m.user_id AND ISNULL(v.submitted_by_user_id, m.user_id) <> m.user_id")).first()
    if target is None:
        pytest.skip("NOT EXECUTED: seed an approved report (API flow up to approval) on the scratch database first")
    staff = StaffContext(user_id=target.user_id, membership_id=target.membership_id, provider_id=target.provider_id, role=target.role, doctor_id=None)
    barrier, outcomes = threading.Barrier(2), []

    def release():
        with Session(engine) as session:
            barrier.wait()
            try:
                DiagnosticReportService(session).release(staff=staff, report_id=target.report_id)
                outcomes.append(200)
            except HTTPException as exc:
                outcomes.append(exc.status_code)

    threads = [threading.Thread(target=release) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(outcomes) == [200, 409]
    with engine.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM record_release_events WHERE diagnostic_report_id = :r"),
                            {"r": target.report_id}).scalar_one() == 1


def test_composite_foreign_keys_refuse_cross_tenant_rows(engine):
    """Tenant isolation at the database: a service event cannot pair a patient with a provider they are not registered at."""
    with engine.connect() as conn:
        pair = conn.execute(text(
            "SELECT TOP 1 pr.id AS provider_id, pa.id AS patient_id FROM providers pr CROSS JOIN patients pa "
            "WHERE NOT EXISTS (SELECT 1 FROM patient_provider_profiles x WHERE x.provider_id = pr.id AND x.patient_id = pa.id)")).first()
    if pair is None:
        pytest.skip("NOT EXECUTED: needs two providers and a patient registered at only one")
    with pytest.raises(IntegrityError):
        with engine.begin() as conn:
            conn.execute(text(
                "INSERT INTO service_events (id, provider_id, patient_id, event_type, title, status, occurred_at) "
                "VALUES (NEWID(), :p, :pt, 'consultation', N'x', 'completed', SYSUTCDATETIME())"),
                {"p": pair.provider_id, "pt": pair.patient_id})
