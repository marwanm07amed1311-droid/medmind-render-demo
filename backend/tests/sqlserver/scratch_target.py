"""Scratch SQL Server target for the clinical-network integration tests (handover WP-10 / TEST-01).

The tests run ONLY when all of these hold, otherwise they are skipped or the run stops:
- MEDMIND_SQLSERVER_SCRATCH_URL is a SQLAlchemy mssql+pyodbc URL that names its database
  explicitly (odbc_connect strings are refused: their database cannot be checked before connecting);
- its database name is listed in MEDMIND_SQLSERVER_SCRATCH_APPROVED (owner-approved names);
- the name is not MedMind_Booking_DB (never) and not MedMind_Audit_Final2 unless
  MEDMIND_ALLOW_AUDIT_BASELINE=yes after an independent isolation check;
- AFTER connecting, SELECT DB_NAME() returns that same approved name (a login's default
  database or a server-side redirect cannot land the tests elsewhere; audit D-30);
- the database contains the marker table dbo.medmind_scratch_marker (created by the operator).

The offline test guard blocks this directory entirely (tools/test_guard BLOCKED_TESTS).
"""

from __future__ import annotations

import os

import pytest
from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.engine import make_url

PROTECTED = {"medmind_booking_db"}
AUDIT_BASELINE = "medmind_audit_final2"


def _refuse(reason: str) -> None:
    pytest.exit(f"Refusing the SQL Server target: {reason}", returncode=4)


def scratch_engine():
    raw = os.environ.get("MEDMIND_SQLSERVER_SCRATCH_URL", "")
    if not raw:
        pytest.skip("NOT EXECUTED: no authorized SQL Server scratch database (MEDMIND_SQLSERVER_SCRATCH_URL unset)")
    url = make_url(raw)
    if "odbc_connect" in url.query:
        _refuse("odbc_connect URLs are not accepted; name the database in the URL.")
    name = (url.database or "").strip().lower()
    approved = {n.strip().lower() for n in os.environ.get("MEDMIND_SQLSERVER_SCRATCH_APPROVED", "").split(",") if n.strip()}
    if not url.drivername.startswith("mssql") or not name or name in PROTECTED or name not in approved:
        _refuse("not an approved scratch database.")
    if name == AUDIT_BASELINE and os.environ.get("MEDMIND_ALLOW_AUDIT_BASELINE") != "yes":
        _refuse("MedMind_Audit_Final2 needs MEDMIND_ALLOW_AUDIT_BASELINE=yes after an isolation check.")
    engine = create_engine(url, isolation_level="READ COMMITTED")

    @event.listens_for(engine, "connect")
    def _check_every_connection(dbapi_connection, _record):  # pragma: no cover - SQL Server only
        cursor = dbapi_connection.cursor()
        try:
            cursor.execute("SELECT DB_NAME()")
            actual = (cursor.fetchone()[0] or "").strip().lower()
        finally:
            cursor.close()
        if actual != name or actual in PROTECTED:
            dbapi_connection.close()
            raise RuntimeError(f"connected to {actual!r}, expected the approved scratch database {name!r}")

    with engine.connect() as connection:
        actual = (connection.execute(text("SELECT DB_NAME()")).scalar_one() or "").strip().lower()
    if actual != name or actual in PROTECTED:
        _refuse(f"connected to {actual!r}, not the approved {name!r}.")
    if "medmind_scratch_marker" not in inspect(engine).get_table_names():
        _refuse("dbo.medmind_scratch_marker is missing on the target.")
    return engine
