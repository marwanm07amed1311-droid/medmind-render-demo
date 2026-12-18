"""Shared safety layer for all tests under Backend, including Diagnostic Agent/tests.

pytest.ini makes Backend the rootdir for both suites, so this file loads first. It stops
the run if the database target or environment is unclear, before importing application code.
"""

import json
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parent
GUARD_DIR = BACKEND_ROOT / "tools" / "test_guard"
GUARD_TEST_FILE = "test_test_guard.py"

if str(GUARD_DIR) not in sys.path:
    sys.path.insert(0, str(GUARD_DIR))

import medmind_test_guard as guard  # noqa: E402

_problems = guard.evaluate_environment(os.environ, Path.cwd(), BACKEND_ROOT)
if _problems:
    raise guard.AmbiguousTestEnvironment(
        "MEDMIND test guard stopped the run before any test or application import:\n- " + "\n- ".join(_problems)
    )

guard.apply_offline_environment(os.environ, GUARD_DIR, BACKEND_ROOT)

_owns_log = not os.environ.get(guard.LOG_VARIABLE)
if _owns_log:
    _handle, _path = tempfile.mkstemp(prefix="medmind_guard_", suffix=".log")
    os.close(_handle)
    os.environ[guard.LOG_VARIABLE] = _path

guard.activate()

_blocked = guard.blocked_collection(BACKEND_ROOT)
collect_ignore = list(_blocked)


class _BlockedModule(pytest.File):
    """Stands in for a blocked test file: pytest never imports it."""

    def collect(self):
        return []


def pytest_pycollect_makemodule(module_path, parent):
    # collect_ignore does not apply to a file named on the command line.
    if module_path.resolve().relative_to(BACKEND_ROOT).as_posix() in _blocked:
        return _BlockedModule.from_parent(parent, path=module_path)
    return None


def _guard_rows() -> list[dict]:
    path = os.environ.get(guard.LOG_VARIABLE)
    if not path or not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _unexpected(rows: list[dict]) -> list[dict]:
    """Refusals outside the guard's own negative tests mean a test tried something forbidden."""
    return [row for row in rows if row["category"] != "child-python" and GUARD_TEST_FILE not in row["test"]]


def pytest_collection_modifyitems(items):
    for item in items:
        name = item.path.name
        item.add_marker("in_memory_sqlite" if name in guard.IN_MEMORY_SQLITE_TESTS else "offline")


def pytest_collection_finish(session):
    outside = guard.modules_outside_root(sys.modules, BACKEND_ROOT)
    if outside:
        pytest.exit("MEDMIND test guard: project modules loaded from outside this Backend folder.", returncode=3)


def pytest_sessionfinish(session, exitstatus):
    if _unexpected(_guard_rows()) and session.exitstatus == 0:
        session.exitstatus = 1


def pytest_terminal_summary(terminalreporter):
    rows = _guard_rows()
    unexpected = _unexpected(rows)
    writer = terminalreporter
    writer.write_sep("-", "MEDMIND test guard")
    writer.write_line(f"mode: {guard.OFFLINE_MODE} | child Python processes: {sum(r['category'] == 'child-python' for r in rows)}")
    writer.write_line(f"blocked test files: {len(_blocked)} | expected refusals in guard tests: {sum(r['category'] != 'child-python' for r in rows) - len(unexpected)}")
    if unexpected:
        writer.write_line(f"UNEXPECTED REFUSALS: {len(unexpected)}. This run is not offline-clean.", red=True)
        for (test, category), count in Counter((row["test"].split(" ")[0], row["category"]) for row in unexpected).most_common(20):
            writer.write_line(f"  {count} {category} {test}")
    else:
        writer.write_line("unexpected refusals: 0")
    for name, reason in sorted(_blocked.items()):
        writer.write_line(f"  blocked: {name}: {reason}")


def pytest_unconfigure(config):
    path = os.environ.get(guard.LOG_VARIABLE)
    if _owns_log and path and os.path.exists(path):
        try:
            os.unlink(path)
        except OSError:
            pass
