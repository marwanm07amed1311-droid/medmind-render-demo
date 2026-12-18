"""ST-01 hooks and fixtures. Applies to tests in this folder only; the shared root conftest still loads first."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import pytest

from . import execution_guard
from .data_factory import DataFactory
from .evidence import EvidenceWriter, error_text, outcome_from_reports
from .lifecycle import ResourceLedger

_state = {"writer": EvidenceWriter()}


def pytest_addoption(parser):
    parser.addoption("--st01-evidence", default=None, help="JSONL file for ST-01 evidence records.")


def pytest_configure(config):
    config.addinivalue_line("markers", "st01(test_id, stage, fixture, verification, summary): ST-01 evidence metadata")
    config.addinivalue_line("markers", "st01_shared_guard_layer: runs without strict mode, to prove the shared guard alone refuses")
    path = config.getoption("--st01-evidence", default=None)
    _state["writer"] = EvidenceWriter(Path(path) if path else None)


def _in_this_package(item) -> bool:
    return Path(__file__).resolve().parent in Path(str(item.fspath)).resolve().parents


def pytest_collection_modifyitems(items):
    for item in items:
        if _in_this_package(item) and item.get_closest_marker("st01") is None:
            raise pytest.UsageError(f"{item.nodeid} has no st01 evidence marker")


@pytest.fixture(autouse=True)
def _st01_no_database(request):
    """Every test here runs under the guard, including its setup and cleanup."""
    execution_guard.require_offline(backend_root=Path(__file__).resolve().parents[2], start_dir=Path(__file__).resolve().parents[2])
    assert execution_guard.shared_guard_is_active(), "the shared offline guard is not active"
    if request.node.get_closest_marker("st01_shared_guard_layer"):
        yield
        return
    with execution_guard.strict_no_database():
        yield


@pytest.fixture
def factory(request):
    return DataFactory(owner=request.node.nodeid)


@pytest.fixture
def ledger(request):
    """A cleanup failure surfaces as a test error, so it can't pass unseen."""
    resources = ResourceLedger(owner=request.node.nodeid)
    yield resources
    resources.cleanup()


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if not _in_this_package(item):
        return
    reports = item.__dict__.setdefault("_st01_reports", {})
    reports[report.when] = report
    times = item.__dict__.setdefault("_st01_times", [])
    times.append((call.start, call.stop))
    if report.when != "teardown":
        return
    marker = item.get_closest_marker("st01")
    meta = marker.kwargs
    writer = _state["writer"]
    writer.write({
        "test_id": meta["test_id"],
        "test_name": item.nodeid,
        "stage": meta["stage"],
        "fixture_id": meta["fixture"],
        "started_at": datetime.fromtimestamp(times[0][0], timezone.utc).isoformat(),
        "ended_at": datetime.fromtimestamp(times[-1][1], timezone.utc).isoformat(),
        "outcome": outcome_from_reports(reports),
        "assertion_summary": meta["summary"],
        "error_details": error_text(reports),
        "verification": meta["verification"],
        "evidence_location": str(writer.path) if writer.path else "in memory",
    })


def st01(test_id, stage, fixture, verification, summary):
    """Shorthand for the evidence marker."""
    return pytest.mark.st01(test_id=test_id, stage=stage, fixture=fixture, verification=verification, summary=summary)
