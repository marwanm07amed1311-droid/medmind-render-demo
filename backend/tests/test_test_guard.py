"""Negative tests: the shared guard refuses each route and stops on an unclear environment.

Socket tests use reserved names and addresses, and every route is refused before connecting.
"""

import asyncio
import json
import os
import socket
import sqlite3
import subprocess
import sys
from pathlib import Path

import httpx
import pyodbc
import pytest
import sqlalchemy

import medmind_test_guard as guard
from medmind_test_guard import OfflineGuardError

BACKEND = Path(__file__).resolve().parents[1]
PRODUCTION = "MedMind_Booking_DB"


def _socket(host, port):
    sock = socket.socket()
    sock.settimeout(1)
    try:
        sock.connect((host, port))
    finally:
        sock.close()


def _refused(action):
    with pytest.raises(Exception) as caught:  # noqa: PT011
        action()
    chain = caught.value
    while chain is not None:
        if isinstance(chain, OfflineGuardError):
            return
        chain = chain.__cause__ or chain.__context__
    pytest.fail(f"not refused by the guard: {type(caught.value).__name__}")


async def _open(host, port):
    await asyncio.open_connection(host, port)


async def _http():
    async with httpx.AsyncClient() as client:
        await client.get("https://guard-test.invalid/")


@pytest.mark.parametrize(
    "action",
    [
        pytest.param(lambda: _socket("192.0.2.1", 443), id="public-address"),
        pytest.param(lambda: _socket("127.0.0.1", 1433), id="localhost-sql-server"),
        pytest.param(lambda: _socket("127.0.0.1", 5432), id="localhost-postgres"),
        pytest.param(lambda: _socket("127.0.0.1", 6333), id="localhost-qdrant"),
        pytest.param(lambda: socket.getaddrinfo("guard-test.invalid", 443), id="dns"),
        pytest.param(lambda: asyncio.run(_open("guard-test.invalid", 443)), id="asyncio-name"),
        pytest.param(lambda: asyncio.run(_open("192.0.2.1", 443)), id="asyncio-address"),
        pytest.param(lambda: asyncio.run(_open("127.0.0.1", 5432)), id="asyncio-localhost-postgres"),
        pytest.param(lambda: asyncio.run(_http()), id="httpx"),
    ],
)
def test_network_routes_are_refused(action):
    _refused(action)


def test_pyodbc_is_refused():
    _refused(lambda: pyodbc.connect("DRIVER=x;SERVER=offline.invalid"))


def test_a_sql_server_engine_is_refused():
    engine = sqlalchemy.create_engine("mssql+pyodbc:///?odbc_connect=DRIVER%3Dx%3BSERVER%3Doffline.invalid")
    _refused(engine.connect)


def test_a_sqlite_file_is_refused(tmp_path):
    target = tmp_path / "refused.db"

    _refused(lambda: sqlite3.connect(target))
    assert not target.exists()


def test_a_sqlite_engine_on_a_file_is_refused(tmp_path):
    target = tmp_path / "refused.db"
    engine = sqlalchemy.create_engine(f"sqlite:///{target.as_posix()}")

    _refused(engine.connect)
    assert not target.exists()


def test_a_temporary_sqlite_file_is_refused():
    _refused(lambda: sqlite3.connect(""))


def test_an_in_memory_database_cannot_attach_a_file(tmp_path):
    target = tmp_path / "attached.db"
    connection = sqlite3.connect(":memory:")
    try:
        with pytest.raises(sqlite3.DatabaseError):
            connection.execute("ATTACH DATABASE ? AS other", (str(target),))
    finally:
        connection.close()
    assert not target.exists()


def test_a_sqlite_extension_is_refused():
    connection = sqlite3.connect(":memory:")
    try:
        if not hasattr(connection, "enable_load_extension"):
            pytest.skip("This Python build has no SQLite extension support.")
        _refused(lambda: connection.enable_load_extension(True))
    finally:
        connection.close()


@pytest.mark.parametrize(
    "command",
    [
        pytest.param(["sqlcmd", "-?"], id="sqlcmd"),
        pytest.param(["alembic", "upgrade", "head"], id="alembic"),
        pytest.param(["powershell.exe", "-Command", "exit"], id="powershell"),
        pytest.param(["cmd.exe", "/c", "exit"], id="cmd"),
        pytest.param(["curl.exe", "--version"], id="other-program"),
        pytest.param([sys.executable, "-I", "-c", "pass"], id="python-isolated"),
        pytest.param([sys.executable, "-S", "-c", "pass"], id="python-no-site"),
        pytest.param([sys.executable, "-E", "-c", "pass"], id="python-ignore-env"),
        pytest.param([sys.executable, "-BI", "-c", "pass"], id="python-combined-flags"),
    ],
)
def test_unguarded_processes_are_refused(command):
    _refused(lambda: subprocess.run(command, check=False, timeout=60))


def test_os_system_is_refused():
    _refused(lambda: os.system("exit"))


CHILD_PROBE = (
    "import socket\n"
    "try:\n"
    "    socket.getaddrinfo('guard-test.invalid', 443)\n"
    "    print('REACHED')\n"
    "except ConnectionError:\n"
    "    print('REFUSED')\n"
)


def test_a_child_python_inherits_the_guard():
    run = subprocess.run([sys.executable, "-B", "-c", CHILD_PROBE], capture_output=True, text=True, timeout=180)

    assert run.stdout.strip() == "REFUSED"


def test_a_child_with_a_custom_environment_keeps_the_guard():
    env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}

    run = subprocess.run([sys.executable, "-B", "-c", CHILD_PROBE], capture_output=True, text=True, timeout=180, env=env)

    assert run.stdout.strip() == "REFUSED"


def test_a_script_with_unbalanced_quotes_can_still_run():
    run = subprocess.run([sys.executable, "-B", "-c", "print('it' + \"'s\")"], capture_output=True, text=True, timeout=180)

    assert run.stdout.strip() == "it's"


# ------------------------------------------------------------ what must still work


def test_in_memory_sqlite_is_allowed():
    connection = sqlite3.connect(":memory:")
    try:
        assert connection.execute("select 1").fetchone() == (1,)
    finally:
        connection.close()


def test_an_in_memory_sqlite_engine_is_allowed():
    with sqlalchemy.create_engine("sqlite://").connect() as connection:
        assert connection.execute(sqlalchemy.text("select 1")).scalar() == 1


def test_non_database_loopback_is_allowed():
    server = socket.socket()
    server.bind(("127.0.0.1", 0))
    server.listen(1)
    try:
        _socket("127.0.0.1", server.getsockname()[1])
    finally:
        server.close()


# ------------------------------------------------------------ environment decisions


@pytest.mark.parametrize(
    "environ",
    [
        pytest.param({"DB_NAME": PRODUCTION}, id="production-name"),
        pytest.param({"DB_NAME": PRODUCTION.lower()}, id="production-name-lowercase"),
        pytest.param({"DB_NAME": "MedMind_Audit_Final2"}, id="audit-name"),
        pytest.param({"DB_NAME": "any_other_name"}, id="any-other-name"),
        pytest.param({"DB_SERVER": "localhost"}, id="server-only"),
        pytest.param({"DB_SERVER": guard.OFFLINE_DB_SERVER}, id="offline-server-only"),
        pytest.param({"DB_NAME": guard.OFFLINE_DB_NAME}, id="offline-name-only"),
        pytest.param({"DB_SERVER": "localhost", "DB_NAME": guard.OFFLINE_DB_NAME}, id="real-server-offline-name"),
        pytest.param({"DB_PASSWORD": "x"}, id="db-password"),
        pytest.param({"APP_ENV": "staging"}, id="app-env-staging"),
        pytest.param({"APP_ENV": "production"}, id="app-env-production"),
        pytest.param({"MEDMIND_DB_INTEGRATION": "1"}, id="db-integration-flag"),
        pytest.param({"MEDMIND_SYNTHETIC_DB_NAME": "x"}, id="synthetic-db-name"),
        pytest.param({"LANGGRAPH_POSTGRES_URI": "x"}, id="postgres-uri"),
        pytest.param({"SQLCMDSERVER": "x"}, id="sqlcmd-server"),
        pytest.param({guard.MODE_VARIABLE: "integration"}, id="integration-mode"),
        pytest.param({guard.MODE_VARIABLE: ""}, id="empty-mode"),
        pytest.param({guard.MODE_VARIABLE: "OFFLINE"}, id="wrong-case-mode"),
    ],
)
def test_unclear_environments_are_refused(environ, tmp_path):
    problems = guard.evaluate_environment(environ, tmp_path, tmp_path)

    assert problems
    assert not any(value and value in " ".join(problems) for key, value in environ.items() if key != guard.MODE_VARIABLE and value not in ("x", "1"))


@pytest.mark.parametrize("nested", [False, True])
def test_a_dotenv_file_is_refused(tmp_path, nested):
    (tmp_path / ".env").write_text("DB_NAME=refused\n", encoding="utf-8")
    start = tmp_path / "a" / "b" if nested else tmp_path
    start.mkdir(parents=True, exist_ok=True)

    assert guard.evaluate_environment({}, start, start)


@pytest.mark.parametrize(
    "environ",
    [
        pytest.param({}, id="empty"),
        pytest.param({"DB_SERVER": guard.OFFLINE_DB_SERVER, "DB_NAME": guard.OFFLINE_DB_NAME}, id="offline-pair"),
        pytest.param({guard.MODE_VARIABLE: guard.OFFLINE_MODE}, id="explicit-offline"),
        pytest.param({"OPENAI_API_KEY": "x"}, id="scrubbed-key"),
    ],
)
def test_clear_environments_are_accepted(environ, tmp_path):
    assert guard.evaluate_environment(environ, tmp_path, tmp_path) == []


def test_credentials_and_live_endpoints_are_removed(tmp_path):
    environ = {key: "x" for key in ("OPENAI_API_KEY", "GROQ_API_KEY", "MCP_SERVER_TOKEN", "N8N_WHATSAPP_WEBHOOK_URL", "QDRANT_URL", "HTTPS_PROXY", "JWT_SECRET_KEY", "PATH")}

    guard.apply_offline_environment(environ, tmp_path, tmp_path)

    assert set(environ) & {"OPENAI_API_KEY", "GROQ_API_KEY", "MCP_SERVER_TOKEN", "N8N_WHATSAPP_WEBHOOK_URL", "QDRANT_URL", "HTTPS_PROXY", "JWT_SECRET_KEY"} == set()
    assert environ["PATH"] == "x"
    assert environ["DB_SERVER"] == guard.OFFLINE_DB_SERVER
    assert environ["DB_NAME"] == guard.OFFLINE_DB_NAME


def test_this_session_has_the_explicit_offline_target():
    assert os.environ["DB_SERVER"] == guard.OFFLINE_DB_SERVER
    assert os.environ["DB_NAME"] == guard.OFFLINE_DB_NAME
    assert os.environ[guard.MODE_VARIABLE] == guard.OFFLINE_MODE


def test_the_application_cannot_default_to_production_in_a_session():
    from app.core.config import Settings
    from app.db import session as db_session

    assert Settings(_env_file=None).db_name == guard.OFFLINE_DB_NAME
    assert PRODUCTION.lower() not in str(db_session.engine.url.render_as_string(hide_password=True)).lower()


def test_project_modules_outside_the_backend_are_detected(tmp_path):
    outsider = type(sys)("app.outsider")
    outsider.__file__ = str(tmp_path / "outsider.py")

    assert guard.modules_outside_root({"app.outsider": outsider}, BACKEND) == ["app.outsider"]


def test_every_database_test_file_is_blocked():
    named = {f"tests/{path.name}" for path in (BACKEND / "tests").glob("test_*_db.py")}

    assert named <= set(guard.BLOCKED_TESTS)
    assert named


# ------------------------------------------------------------ the whole pytest process


def _child_pytest(*args, extra_env=None, drop=()):
    env = {key: value for key, value in os.environ.items() if key not in {guard.LOG_VARIABLE, "PYTEST_CURRENT_TEST", *drop}}
    env.update(extra_env or {})
    return subprocess.run(
        [sys.executable, "-B", "-m", "pytest", "-p", "no:cacheprovider", "-o", "addopts=", *args],
        cwd=BACKEND, env=env, capture_output=True, text=True, timeout=300,
    )


@pytest.mark.parametrize(
    "extra_env",
    [
        pytest.param({"DB_NAME": PRODUCTION, "DB_SERVER": "localhost"}, id="production-target"),
        pytest.param({"APP_ENV": "staging"}, id="staging"),
        pytest.param({"MEDMIND_DB_INTEGRATION": "1"}, id="db-integration-flag"),
        pytest.param({guard.MODE_VARIABLE: "integration"}, id="integration-mode"),
    ],
)
def test_pytest_stops_before_collecting_on_an_unclear_target(extra_env):
    run = _child_pytest("--collect-only", "-q", "tests/test_env_template_safety.py", extra_env=extra_env)
    output = run.stdout + run.stderr

    assert run.returncode != 0
    assert "MEDMIND test guard stopped the run" in output
    assert "test_sensitive_settings_hold_their_placeholder" not in output
    assert PRODUCTION not in output


@pytest.mark.parametrize("name", ["test_booking_concurrency_db.py", "test_weekly_schema_and_migration.py", "test_scratch_runner_offline.py"])
def test_a_blocked_file_is_not_collected_even_when_named(name):
    run = _child_pytest("--collect-only", "-q", f"tests/{name}")

    assert f"tests/{name}::" not in run.stdout


def test_a_swallowed_refusal_still_fails_the_session(tmp_path):
    run = _child_pytest("tests/guard_probe_case.py", "-q", extra_env={guard.LOG_VARIABLE: str(tmp_path / "guard.log")})

    assert run.returncode != 0
    assert "UNEXPECTED REFUSALS" in run.stdout
    rows = [json.loads(line) for line in (tmp_path / "guard.log").read_text(encoding="utf-8").splitlines()]
    assert {row["category"] for row in rows} == {"non-local-dns"}
    assert set(rows[0]) == {"t", "test", "category"}
    assert "guard-test" not in (tmp_path / "guard.log").read_text(encoding="utf-8")
