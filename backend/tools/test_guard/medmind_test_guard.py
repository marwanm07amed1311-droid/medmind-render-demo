"""Fail-closed offline guard shared by the Backend and Diagnostic Agent test suites.

Backend/conftest.py checks the environment before any application import, then
activates this guard. tools/test_guard/sitecustomize.py activates it in child
Python processes through PYTHONPATH.

Allowed: in-process code, non-database loopback, and strictly in-memory SQLite.
Refused: non-local network and DNS, database drivers and database ports including
localhost, SQLite files, unguarded programs, and unclear database targets.

A refusal records the test ID and a category only: never a host, URL, connection
string, or argument.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

OFFLINE_DB_SERVER = "offline.invalid"
OFFLINE_DB_NAME = "MEDMIND_OFFLINE_NO_DB"
MODE_VARIABLE = "MEDMIND_TEST_MODE"
OFFLINE_MODE = "offline"
LOG_VARIABLE = "MEDMIND_GUARD_LOG"
GUARD_INTERNAL = {MODE_VARIABLE, LOG_VARIABLE, "MEDMIND_GUARD_ACTIVE"}

LOOPBACK = {"127.0.0.1", "::1", "localhost", "0.0.0.0", "::", ""}
DATABASE_PORTS = {1433, 1434, 3306, 5432, 6333, 6334, 27017, 6379}
DATABASE_TOOLS = ("sqlcmd", "osql", "bcp.exe", "sqlpackage", "ssms", "psql", "alembic")
SHELLS = ("powershell", "pwsh", "cmd.exe", "bash", "wsl")
DRIVERS = ("pyodbc", "pymssql", "psycopg", "psycopg2", "asyncpg", "pymysql", "aioodbc")
SQLITE_ATTACH = 24

# Settings that name a database or change the target. Any of these makes the run ambiguous.
AMBIGUOUS_TARGET = re.compile(r"^(DB_.+|APP_ENV|SQLCMD.*|LANGGRAPH_POSTGRES_URI|MEDMIND_.+)$", re.IGNORECASE)
# Credentials and live endpoints. Removed from the test process, so no test can use them.
SCRUBBED = re.compile(
    r"(API_?KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL|POSTGRES|WEBHOOK|^MCP_|^LANGSMITH|^LANGCHAIN|^N8N|^QDRANT|^RAG_PRIMARY|PROXY)",
    re.IGNORECASE,
)

# Test files that never run under the offline guard, and why.
BLOCKED_TESTS = {
    "tests/test_appointment_idempotency_db.py": "database integration",
    "tests/test_booking_concurrency_db.py": "database integration",
    "tests/test_doctor_verification_committed_db.py": "database integration",
    "tests/test_doctor_verification_concurrency_db.py": "database integration",
    "tests/test_doctor_verification_http_db.py": "database integration",
    "tests/test_lab_booking_without_doctor_db.py": "database integration",
    "tests/test_reschedule_concurrency_scratch_db.py": "database integration",
    "tests/test_reschedule_verification_db.py": "database integration",
    "tests/test_weekly_acceptance_db.py": "database integration",
    "tests/test_scratch_runner_offline.py": "starts PowerShell, which the guard cannot follow",
    "tests/test_synthetic_runner_offline.py": "starts PowerShell, which the guard cannot follow",
    "tests/test_weekly_schema_and_migration.py": "runs migration code",
    "tests/sqlserver/test_sqlserver_acceptance.py": "database integration (SQL Server scratch database only)",
}
# Collection needs these held-out files. Blocked only while they are absent.
HELD_OUT_TESTS = {
    "tests/test_concurrency_target_offline.py": "reads held-out Database_latest files during collection",
    "tests/test_synthetic_db_offline.py": "reads held-out Database_latest files during collection",
}
IN_MEMORY_SQLITE_TESTS = {
    "test_synthetic_schema_dataset.py",
    "test_weekly_admin_and_relationships.py",
    "test_weekly_outbound_calls.py",
    "test_weekly_patients_and_analytics.py",
}


class OfflineGuardError(ConnectionError):
    """A test attempted something the offline guard does not allow."""


class AmbiguousTestEnvironment(RuntimeError):
    """The database target or execution environment is unclear."""


def evaluate_environment(environ, start_dir: Path, backend_root: Path) -> list[str]:
    """Return the reasons this run is unsafe, by name only. Empty means it is clear."""
    problems: list[str] = []

    mode = environ.get(MODE_VARIABLE, OFFLINE_MODE)
    if mode != OFFLINE_MODE:
        problems.append(f"{MODE_VARIABLE} must be '{OFFLINE_MODE}': no other test mode is enabled.")

    server = environ.get("DB_SERVER")
    name = environ.get("DB_NAME")
    if (server, name) not in ((None, None), (OFFLINE_DB_SERVER, OFFLINE_DB_NAME)):
        problems.append("DB_SERVER and DB_NAME must be unset or both hold the offline test values.")

    for key in sorted(environ):
        if key.upper() in ("DB_SERVER", "DB_NAME") or key.upper() in GUARD_INTERNAL:
            continue
        if AMBIGUOUS_TARGET.match(key):
            problems.append(f"{key} is set: it could change the database target or test mode.")

    seen = set()
    for folder in (Path(start_dir).resolve(), Path(backend_root).resolve()):
        for candidate in (folder, *folder.parents):
            if candidate in seen:
                continue
            seen.add(candidate)
            try:
                found = (candidate / ".env").is_file()
            except OSError:
                found = False
            if found:
                problems.append(f"A .env file exists in {candidate}: settings could load a real target.")
    return problems


def apply_offline_environment(environ, guard_dir: Path, backend_root: Path) -> None:
    """Remove credentials and live endpoints, and set an explicit non-working database target."""
    for key in list(environ):
        if key.upper() not in GUARD_INTERNAL and SCRUBBED.search(key):
            del environ[key]
    environ["DB_SERVER"] = OFFLINE_DB_SERVER
    environ["DB_NAME"] = OFFLINE_DB_NAME
    environ[MODE_VARIABLE] = OFFLINE_MODE
    environ["HF_HUB_OFFLINE"] = "1"
    environ["TRANSFORMERS_OFFLINE"] = "1"
    environ["LANGSMITH_TRACING"] = "false"
    environ["LANGCHAIN_TRACING_V2"] = "false"
    environ["ANONYMIZED_TELEMETRY"] = "false"
    parts = [str(guard_dir), str(backend_root), str(backend_root / "agent")]
    existing = environ.get("PYTHONPATH")
    if existing:
        parts += [part for part in existing.split(os.pathsep) if part and part not in parts]
    environ["PYTHONPATH"] = os.pathsep.join(parts)


def blocked_collection(backend_root: Path) -> dict[str, str]:
    """Test files to leave uncollected, relative to the Backend folder, with reasons."""
    blocked = dict(BLOCKED_TESTS)
    if not (Path(backend_root).parent / "Database_latest").exists():
        blocked.update(HELD_OUT_TESTS)
    return blocked


def modules_outside_root(modules, backend_root: Path) -> list[str]:
    """Names of project modules that did not load from this Backend folder."""
    root = str(Path(backend_root).resolve()).lower() + os.sep
    outside = []
    for name, module in list(modules.items()):
        if name.split(".")[0] not in {"app", "medmind", "rag", "mcp_server", "voice_gateway"}:
            continue
        location = getattr(module, "__file__", None)
        if location and not str(Path(location).resolve()).lower().startswith(root):
            outside.append(name)
    return outside


def _record(category: str) -> None:
    path = os.environ.get(LOG_VARIABLE)
    if not path:
        return
    row = {"t": round(time.time(), 1), "test": os.environ.get("PYTEST_CURRENT_TEST", "(no test)"), "category": category}
    try:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(row) + "\n")
    except OSError:
        pass


def _deny(category: str) -> None:
    _record(category)
    raise OfflineGuardError(f"offline guard refused: {category}")


def _check_address(address) -> None:
    if isinstance(address, tuple) and len(address) >= 2:
        if address[1] in DATABASE_PORTS:
            _deny("database-port")
        if str(address[0]) not in LOOPBACK:
            _deny("non-local-network")


def _is_in_memory_sqlite(database) -> bool:
    if isinstance(database, bytes):
        database = database.decode("utf-8", "replace")
    if not isinstance(database, str):
        return False
    if database == ":memory:" or database.startswith("file::memory:"):
        return True
    return database.startswith("file:") and "mode=memory" in database


def _sqlite_authorizer(action, *_args):
    # An in-memory connection could otherwise ATTACH a database file.
    return 1 if action == SQLITE_ATTACH else 0  # SQLITE_DENY, SQLITE_OK


def _command_words(command) -> list[str]:
    if isinstance(command, (list, tuple)):
        return [str(item) for item in command]
    # Windows gives one joined line. A -c script can hold unbalanced quotes, so this never raises.
    return [word.strip('"') for word in re.findall(r'"(?:[^"\\]|\\.)*"|\S+', str(command))]


def _check_subprocess(args) -> None:
    words = _command_words(args[1])
    text = " ".join(words).lower()
    executable = os.path.basename(str(args[0] or (words[0] if words else ""))).lower()
    first = os.path.basename(words[0]).lower() if words else ""
    if any(tool in text for tool in DATABASE_TOOLS):
        _deny("database-tool")
    if any(shell in executable or shell in first for shell in SHELLS):
        _deny("unguarded-shell")
    if "python" not in executable and "python" not in first:
        _deny("unguarded-program")
    # Interpreter options come before -c, -m or the script path.
    for word in words[1:]:
        if word in ("-c", "-m") or not word.startswith("-"):
            break
        if not word.startswith("--") and set(word[1:]) & set("ISE"):
            _deny("unguarded-python-flags")
    env = args[3]
    if isinstance(env, dict):
        # Keep a custom child environment under the guard.
        guard_dir = os.path.dirname(os.path.abspath(__file__))
        env["PYTHONPATH"] = guard_dir + os.pathsep + env.get("PYTHONPATH", "")
        if os.environ.get(LOG_VARIABLE):
            env.setdefault(LOG_VARIABLE, os.environ[LOG_VARIABLE])
    _record("child-python")


def _audit_hook(event, args) -> None:
    if event in ("socket.connect", "socket.sendto"):
        _check_address(args[1])
    elif event == "socket.getaddrinfo":
        host = args[0].decode("ascii", "replace") if isinstance(args[0], bytes) else args[0]
        if host is not None and str(host) not in LOOPBACK:
            _deny("non-local-dns")
    elif event in ("socket.gethostbyname", "socket.gethostbyaddr"):
        if str(args[0]) not in LOOPBACK:
            _deny("non-local-dns")
    elif event == "sqlite3.connect":
        if not _is_in_memory_sqlite(args[0]):
            _deny("database-sqlite-file")
    elif event in ("sqlite3.enable_load_extension", "sqlite3.load_extension"):
        _deny("database-sqlite-extension")
    elif event == "subprocess.Popen":
        _check_subprocess(args)
    elif event in ("os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.startfile"):
        _deny("unguarded-program")


_active = False


def activate() -> None:
    """Install the guard once in this process. An audit hook cannot be removed."""
    global _active
    if _active:
        return
    _active = True
    sys.addaudithook(_audit_hook)

    def refuse_driver(*_args, **_kwargs):
        _deny("database-driver")

    for name in DRIVERS:
        try:
            module = __import__(name)
        except ImportError:
            continue
        module.connect = refuse_driver
        if name == "pyodbc":
            module.pooling = False

    # The authorizer can only be set once a connection is fully built, so wrap connect.
    import sqlite3
    import sqlite3.dbapi2

    original_sqlite_connect = sqlite3.dbapi2.connect

    def guarded_sqlite_connect(*args, **kwargs):
        connection = original_sqlite_connect(*args, **kwargs)
        connection.set_authorizer(_sqlite_authorizer)
        return connection

    sqlite3.connect = guarded_sqlite_connect
    sqlite3.dbapi2.connect = guarded_sqlite_connect

    try:
        import asyncio.windows_events as windows_events
    except ImportError:
        windows_events = None
    if windows_events is not None:
        original = windows_events.IocpProactor.connect

        def guarded_connect(self, conn, address):
            # ConnectEx raises no socket.connect audit event.
            _check_address(address)
            return original(self, conn, address)

        windows_events.IocpProactor.connect = guarded_connect

    os.environ["MEDMIND_GUARD_ACTIVE"] = "1"
