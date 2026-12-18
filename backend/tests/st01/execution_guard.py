"""ST-01 execution guard: a stricter layer on top of tools/test_guard/medmind_test_guard.py.

The shared guard stays in charge and is not changed. It allows in-memory SQLite, which other tests
need. ST-01 is stricter: no database connection of any kind, in setup, tests or cleanup.

Three independent stops:
  decide_mode / require_offline   the execution mode and environment, before anything runs
  strict_no_database              engine creation, engine and pool checkout, while a test runs
  an audit hook                   sqlite3.connect while strict, which no patch can get around
"""

from __future__ import annotations

import os
import sys
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

import medmind_test_guard as shared_guard
import sqlalchemy
import sqlalchemy.engine
import sqlalchemy.pool

OFFLINE = shared_guard.OFFLINE_MODE
# Named so the refusal can say why. Anything else that isn't exactly "offline" is refused too.
FORBIDDEN_MODES = frozenset({"database", "db", "sqlserver", "sql_server", "mssql", "integration", "staging", "production", "live"})


class ExecutionBlocked(RuntimeError):
    """The run may not proceed. The reason names the rule, never a value from the environment."""


class DatabaseAccessDenied(RuntimeError):
    """A database engine, connection or session checkout was attempted under ST-01."""


@dataclass(frozen=True)
class ModeDecision:
    mode: str
    allowed: bool
    reason: str


def decide_mode(environ) -> ModeDecision:
    """Fails closed: only a missing value or exactly "offline" is allowed, and both mean offline."""
    if shared_guard.MODE_VARIABLE not in environ:
        return ModeDecision(OFFLINE, True, "mode not set: defaulted to offline")
    value = environ[shared_guard.MODE_VARIABLE]
    if value == OFFLINE:
        return ModeDecision(OFFLINE, True, "mode explicitly offline")
    if str(value).strip().lower() in FORBIDDEN_MODES:
        return ModeDecision("refused", False, "a database-backed mode is explicitly forbidden")
    return ModeDecision("refused", False, "an unknown or ambiguous mode value is refused")


def require_offline(environ=None, start_dir=None, backend_root=None) -> ModeDecision:
    """Raises ExecutionBlocked unless the mode, the environment and the shared guard are all clear."""
    environ = os.environ if environ is None else environ
    decision = decide_mode(environ)
    if not decision.allowed:
        raise ExecutionBlocked(decision.reason)
    here = Path(start_dir or Path.cwd())
    problems = shared_guard.evaluate_environment(environ, here, Path(backend_root or here))
    if problems:
        # evaluate_environment names variables and rules, never their values.
        raise ExecutionBlocked("; ".join(problems))
    return decision


def shared_guard_is_active(environ=None) -> bool:
    environ = os.environ if environ is None else environ
    return bool(shared_guard._active) and environ.get("MEDMIND_GUARD_ACTIVE") == "1"


# ------------------------------------------------------------ the running test

_lock = threading.Lock()
_depth = 0
_denials: list[dict] = []


def denials() -> list[dict]:
    """What strict mode refused in this process, as an auditable list."""
    with _lock:
        return list(_denials)


def _deny(operation: str):
    with _lock:
        _denials.append({"operation": operation, "test": os.environ.get("PYTEST_CURRENT_TEST", "(no test)").split(" ")[0]})
    raise DatabaseAccessDenied(f"ST-01 refused {operation}: no database connection is authorized")


def _audit(event, args):
    if _depth and event == "sqlite3.connect":
        _deny("sqlite3.connect")


sys.addaudithook(_audit)  # Inert until strict_no_database runs. An audit hook can't be removed.


def is_strict() -> bool:
    return _depth > 0


def _refuse(operation):
    def refused(*_args, **_kwargs):
        _deny(operation)

    return refused


@contextmanager
def strict_no_database():
    """While active, nothing can create an engine or check out a connection, on any thread."""
    global _depth
    targets = [
        (sqlalchemy, "create_engine", "sqlalchemy.create_engine"),
        (sqlalchemy.engine, "create_engine", "sqlalchemy.engine.create_engine"),
        (sqlalchemy.engine.Engine, "connect", "Engine.connect"),
        (sqlalchemy.engine.Engine, "raw_connection", "Engine.raw_connection"),
        (sqlalchemy.engine.Engine, "begin", "Engine.begin"),
        (sqlalchemy.pool.Pool, "connect", "Pool.connect"),
    ]
    saved = [(owner, name, getattr(owner, name)) for owner, name, _ in targets]
    with _lock:
        _depth += 1
    try:
        for owner, name, label in targets:
            setattr(owner, name, _refuse(label))
        yield
    finally:
        for owner, name, original in saved:
            setattr(owner, name, original)
        with _lock:
            _depth -= 1
