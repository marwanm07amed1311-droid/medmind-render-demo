"""ST-01-A: the execution guard. Every attempt here is refused before any connection is made.

Named test_test_guard.py on purpose: the root conftest treats shared-guard refusals in a file of this
name as the guard's own negative tests, and any elsewhere as a failure. That rule is unchanged.
"""

import os
import sqlite3

import medmind_test_guard as shared_guard
import pyodbc
import pytest
import sqlalchemy
from medmind_test_guard import OfflineGuardError
from sqlalchemy.orm import Session

from . import execution_guard as eg
from .conftest import st01
from .evidence import DIRECT
from .lifecycle import ResourceLedger

STAGE = "ST-01-A guard"
TARGET = "mssql+pyodbc:///?odbc_connect=DRIVER%3Dx%3BSERVER%3Doffline.invalid"


def _chain_has(error, kind):
    while error is not None:
        if isinstance(error, kind):
            return True
        error = error.__cause__ or error.__context__
    return False


@st01("ST-G-01", STAGE, "none", DIRECT, "With no mode set, the decision is offline")
def test_default_is_offline():
    decision = eg.decide_mode({})

    assert (decision.mode, decision.allowed) == ("offline", True)
    assert "defaulted" in decision.reason


@st01("ST-G-02", STAGE, "none", DIRECT, "An explicit offline mode is allowed, and this session is in it")
def test_this_session_is_offline():
    assert eg.decide_mode(os.environ).mode == "offline"
    assert os.environ[shared_guard.MODE_VARIABLE] == "offline"
    assert os.environ["DB_SERVER"] == shared_guard.OFFLINE_DB_SERVER
    assert os.environ["DB_NAME"] == shared_guard.OFFLINE_DB_NAME
    assert eg.shared_guard_is_active()


@pytest.mark.parametrize("value", ["", " ", "OFFLINE", " offline", "offline ", "off", "offline,database", "1"])
@st01("ST-G-03", STAGE, "none", DIRECT, "An invalid or ambiguous mode is refused, with a reason")
def test_invalid_or_ambiguous_mode_fails_closed(value):
    decision = eg.decide_mode({shared_guard.MODE_VARIABLE: value})

    assert decision.allowed is False
    assert decision.reason
    assert value == "" or value.strip() == "" or value not in decision.reason


@pytest.mark.parametrize("value", sorted(eg.FORBIDDEN_MODES) + ["SQLSERVER", " database "])
@st01("ST-G-04", STAGE, "none", DIRECT, "A database-backed mode is refused, by name of rule")
def test_database_modes_are_forbidden(value):
    decision = eg.decide_mode({shared_guard.MODE_VARIABLE: value})

    assert decision.allowed is False
    assert decision.reason == "a database-backed mode is explicitly forbidden"
    with pytest.raises(eg.ExecutionBlocked):
        eg.require_offline({shared_guard.MODE_VARIABLE: value})


@pytest.mark.parametrize(
    "environ",
    [
        {"DB_NAME": "MedMind_Booking_DB"},
        {"DB_NAME": "MedMind_Audit_Final2"},
        {"DB_SERVER": "localhost"},
        {"DB_SERVER": "localhost", "DB_NAME": shared_guard.OFFLINE_DB_NAME},
        {"DB_PASSWORD": "fake-value"},
        {"APP_ENV": "staging"},
        {"MEDMIND_DB_INTEGRATION": "1"},
        {"MEDMIND_SYNTHETIC_DB_NAME": "fake-name"},
        {"SQLCMDSERVER": "fake-server"},
    ],
    ids=["production-name", "audit-name", "server", "real-server-offline-name", "password", "staging", "integration", "synthetic", "sqlcmd"],
)
@st01("ST-G-05", STAGE, "none", DIRECT, "Environment variables can't enable a database, and the refusal doesn't echo values")
def test_configuration_overrides_are_refused(environ, tmp_path):
    with pytest.raises(eg.ExecutionBlocked) as refused:
        eg.require_offline(environ, tmp_path, tmp_path)

    for value in environ.values():
        if value not in ("1",) and value != shared_guard.OFFLINE_DB_NAME:
            assert value not in str(refused.value)


@st01("ST-G-06", STAGE, "none", DIRECT, "A .env file nearby is refused")
def test_a_dotenv_file_is_refused(tmp_path):
    (tmp_path / ".env").write_text("DB_NAME=fake-name\n", encoding="utf-8")

    with pytest.raises(eg.ExecutionBlocked):
        eg.require_offline({}, tmp_path, tmp_path)


@st01("ST-G-07", STAGE, "none", DIRECT, "Under strict mode, creating any engine is refused, including an in-memory one")
@pytest.mark.parametrize("url", [TARGET, "sqlite://", "sqlite:///:memory:", "postgresql://fake.invalid/x"], ids=["sql-server", "sqlite-default", "sqlite-memory", "postgres"])
def test_engine_creation_is_refused(url):
    assert eg.is_strict()

    with pytest.raises(eg.DatabaseAccessDenied):
        sqlalchemy.create_engine(url)


@st01("ST-G-08", STAGE, "none", DIRECT, "Under strict mode, in-memory SQLite is refused by an audit hook, before it opens")
@pytest.mark.parametrize("target", [":memory:", "file::memory:?cache=shared"], ids=["memory", "uri-memory"])
def test_sqlite_is_refused_before_it_opens(target):
    with pytest.raises(eg.DatabaseAccessDenied):
        sqlite3.connect(target)


@st01("ST-G-09", STAGE, "none", DIRECT, "An engine made before strict mode still can't connect, begin or check out")
def test_an_existing_engine_cannot_connect():
    engine = object.__new__(sqlalchemy.engine.Engine)

    for attempt in (engine.connect, engine.raw_connection, engine.begin):
        with pytest.raises(eg.DatabaseAccessDenied):
            attempt()


@st01("ST-G-10", STAGE, "none", DIRECT, "A session can be built, but using it can't reach a database")
def test_a_session_cannot_reach_a_database():
    engine = object.__new__(sqlalchemy.engine.Engine)
    session = Session(bind=engine)

    with pytest.raises(eg.DatabaseAccessDenied):
        session.connection()


@st01("ST-G-11", STAGE, "ledger", DIRECT, "A cleanup step that tries to connect is refused, and the failure is visible")
def test_cleanup_cannot_bypass_the_guard():
    resources = ResourceLedger("owner")

    def bad_teardown():
        sqlalchemy.create_engine(TARGET)

    resources.register("resource", bad_teardown)

    with pytest.raises(Exception) as caught:
        resources.cleanup()

    assert "DatabaseAccessDenied" in str(caught.value)


@st01("ST-G-12", STAGE, "ledger", DIRECT, "A setup step that tries to connect is refused")
def test_setup_cannot_bypass_the_guard():
    resources = ResourceLedger("owner")

    with pytest.raises(Exception) as caught:
        resources.run_setup(lambda _: sqlite3.connect(":memory:"))

    assert _chain_has(caught.value, eg.DatabaseAccessDenied)
    assert resources.setup_failed


@st01("ST-G-13", STAGE, "none", DIRECT, "Each refusal leaves an auditable record, with the operation and the test")
def test_refusals_are_auditable():
    before = len(eg.denials())

    with pytest.raises(eg.DatabaseAccessDenied):
        sqlalchemy.create_engine(TARGET)

    latest = eg.denials()[before:]
    assert [row["operation"] for row in latest] == ["sqlalchemy.create_engine"]
    assert "test_refusals_are_auditable" in latest[0]["test"]
    assert "offline.invalid" not in str(latest)


@st01("ST-G-14", STAGE, "none", DIRECT, "Strict mode restores everything it replaced, without leaving the session strict for nested use")
def test_nested_strict_mode_unwinds():
    depth_before = eg.is_strict()
    with eg.strict_no_database():
        assert eg.is_strict()

    assert eg.is_strict() == depth_before
    with pytest.raises(eg.DatabaseAccessDenied):
        sqlalchemy.create_engine(TARGET)


# ------------------------------------------------------------ the shared guard, on its own


@pytest.mark.st01_shared_guard_layer
@st01("ST-G-15", STAGE, "none", DIRECT, "With strict mode off, the shared guard still refuses the SQL Server driver")
def test_shared_guard_refuses_pyodbc():
    assert not eg.is_strict()

    with pytest.raises(OfflineGuardError):
        pyodbc.connect("DRIVER=x;SERVER=offline.invalid")


@pytest.mark.st01_shared_guard_layer
@st01("ST-G-16", STAGE, "none", DIRECT, "With strict mode off, a SQL Server engine connects to nothing: the shared guard refuses first")
def test_shared_guard_refuses_a_sql_server_engine():
    engine = sqlalchemy.create_engine(TARGET)

    with pytest.raises(Exception) as caught:  # noqa: PT011
        engine.connect()

    assert _chain_has(caught.value, OfflineGuardError)


@pytest.mark.st01_shared_guard_layer
@st01("ST-G-17", STAGE, "none", DIRECT, "The shared guard's blocked list still holds every database test file")
def test_blocked_database_files_stay_blocked():
    for name in ("tests/test_booking_concurrency_db.py", "tests/test_appointment_idempotency_db.py", "tests/test_weekly_acceptance_db.py", "tests/test_reschedule_concurrency_scratch_db.py"):
        assert name in shared_guard.BLOCKED_TESTS
