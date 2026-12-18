"""Runs selected tests with no database engine, without loading Backend/conftest.py.

Backend/conftest.py calls guard.blocked_collection, which checks whether Database_latest exists.
The owner's orders forbid that check, and also forbid changing or bypassing the guard. So this
plugin doesn't touch that function. It requires a configuration in which that conftest can't load,
and refuses the run otherwise. It never calls or replaces any guard function except the ones the
root conftest uses to switch the guard on, which it calls unchanged.

Load it with -p stage0_offline_plugin, plus --noconftest or a --confcutdir below Backend. It reads
the guard's own lists of blocked test files, and refuses to collect any of them.
"""

from __future__ import annotations

import os
import sys
import types
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[2]
GUARD_DIR = BACKEND_ROOT / "tools" / "test_guard"
ROOT_CONFTEST = BACKEND_ROOT / "conftest.py"

if str(GUARD_DIR) not in sys.path:
    sys.path.insert(0, str(GUARD_DIR))

import medmind_test_guard as guard  # noqa: E402

# Not listed by the guard, but they reach Database_latest or migration code.
_NOT_SAFE_HERE = {"tests/test_doctor_verification.py"}
_BLOCKED = set(guard.BLOCKED_TESTS) | set(guard.HELD_OUT_TESTS) | _NOT_SAFE_HERE

_problems = guard.evaluate_environment(os.environ, Path.cwd(), BACKEND_ROOT)
if _problems:
    raise guard.AmbiguousTestEnvironment("Stopped before any test:\n- " + "\n- ".join(_problems))

guard.apply_offline_environment(os.environ, GUARD_DIR, BACKEND_ROOT)
guard.activate()


def _audit(event, args):
    if event == "sqlite3.connect":
        raise RuntimeError("No SQLite connection, in memory or otherwise.")
    if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
        if "database_latest" in os.fsdecode(args[0]).lower():
            raise RuntimeError("Database_latest is off-limits.")


sys.addaudithook(_audit)


class _NoDatabase:
    def __getattr__(self, name):
        raise RuntimeError("No database session or engine.")


def _get_db_session():
    yield _NoDatabase()


def _install_inert_session_module() -> None:
    """app.db.session builds an engine when imported, so it must never be imported here."""
    if "app.db.session" in sys.modules:
        raise RuntimeError("app.db.session was imported before the stub.")
    stub = types.ModuleType("app.db.session")
    stub.st01_stub = True  # tests/st01/route_app.py recognises this
    stub.get_db_session = _get_db_session
    stub.engine = _NoDatabase()
    sys.modules["app.db.session"] = stub


_install_inert_session_module()


@pytest.hookimpl(tryfirst=True)
def pytest_load_initial_conftests(early_config, parser, args):
    """Runs before any conftest loads, so a wrong command stops here, not after the check."""
    options = early_config.known_args_namespace
    if getattr(options, "noconftest", False):
        return
    cut = getattr(options, "confcutdir", None)
    cut_path = Path(cut).resolve() if cut else None
    if cut_path is None or cut_path == BACKEND_ROOT or BACKEND_ROOT not in cut_path.parents:
        raise pytest.UsageError("Use --noconftest or a --confcutdir below Backend: Backend/conftest.py must not load.")


def _is_blocked(path) -> bool:
    try:
        relative = Path(path).resolve().relative_to(BACKEND_ROOT).as_posix()
    except ValueError:
        return False
    return relative in _BLOCKED or Path(path).name in guard.IN_MEMORY_SQLITE_TESTS


def pytest_ignore_collect(collection_path, config):
    """pytest walks each folder on the way to the requested file. Blocked files seen there get no node."""
    return True if _is_blocked(collection_path) else None


def pytest_collect_file(file_path, parent):
    """pytest_ignore_collect isn't consulted for a file named on the command line, so that stops here."""
    if _is_blocked(file_path):
        pytest.exit(f"Refused to collect {Path(file_path).name}: not safe under these orders.", returncode=3)
    return None


def pytest_collection_finish(session):
    for module in list(sys.modules.values()):
        location = getattr(module, "__file__", None)
        if location and Path(location).resolve() == ROOT_CONFTEST:
            pytest.exit("Backend/conftest.py was loaded. Stopping.", returncode=3)
