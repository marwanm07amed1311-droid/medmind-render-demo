"""ST-01-F: evidence records."""

import json
from types import SimpleNamespace

import pytest

from .conftest import _state, st01
from .evidence import DIRECT, REQUIRED_FIELDS, EvidenceWriter, error_text, outcome_from_reports, redact

F = "ST-01-F evidence"


def _record(**changes):
    base = {name: "x" for name in REQUIRED_FIELDS}
    base["verification"] = DIRECT
    return {**base, **changes}


@pytest.mark.parametrize(
    "text, leaked",
    [
        ("mssql+pyodbc:///?odbc_connect=DRIVER%3Dx", "odbc_connect"),
        ("DRIVER={x};SERVER=fake-host;DATABASE=fake_db;UID=fake_user;PWD=fake-pass", "fake-pass"),
        ("SERVER=fake-host;DATABASE=fake_db", "fake_db"),
        ("Authorization: Bearer fake.token.value", "fake.token.value"),
        ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.c2lnbmF0dXJl", "eyJhbGci"),
        ("password=fake-pass", "fake-pass"),
        ("api_key: fake-key", "fake-key"),
        ("contact mock.person@example.invalid", "mock.person"),
        ("phone +201000000000", "201000000000"),
        ("national id 29001011234567", "29001011234567"),
    ],
    ids=["url", "odbc", "server-database", "bearer", "jwt", "password", "api-key", "email", "phone", "national-id"],
)
@st01("ST-E-01", F, "none", DIRECT, "Credentials, connection strings, tokens and personal details are removed from text")
def test_redaction(text, leaked):
    assert leaked not in redact(text)


@st01("ST-E-02", F, "none", DIRECT, "A record with a missing field or unknown label is refused")
@pytest.mark.parametrize("record", [{"test_id": "x"}, _record(verification="proved")], ids=["missing-field", "unknown-label"])
def test_incomplete_records_are_refused(record):
    with pytest.raises(ValueError):
        EvidenceWriter().write(record)


@st01("ST-E-03", F, "tmp_path", DIRECT, "Records are written as JSON lines, redacted")
def test_records_are_written_redacted(tmp_path):
    path = tmp_path / "nested" / "evidence.jsonl"
    writer = EvidenceWriter(path)

    writer.write(_record(error_details="PWD=fake-pass;", test_id="T-1"))

    row = json.loads(path.read_text(encoding="utf-8"))
    assert row["test_id"] == "T-1"
    assert "fake-pass" not in row["error_details"]


def _phase(**values):
    defaults = {"failed": False, "skipped": False, "longrepr": None}
    return SimpleNamespace(**{**defaults, **values})


@pytest.mark.parametrize(
    "reports, expected",
    [
        ({"setup": _phase(), "call": _phase(), "teardown": _phase()}, "passed"),
        ({"setup": _phase(), "call": _phase(failed=True), "teardown": _phase()}, "failed"),
        ({"setup": _phase(failed=True), "teardown": _phase()}, "setup_error"),
        ({"setup": _phase(), "call": _phase(), "teardown": _phase(failed=True)}, "cleanup_error"),
        ({"setup": _phase(skipped=True), "teardown": _phase()}, "not_run"),
        ({"setup": _phase(), "call": _phase(skipped=True, wasxfail="gap"), "teardown": _phase()}, "xfailed_expected_behavior_gap"),
        ({"setup": _phase(), "call": _phase(wasxfail="gap"), "teardown": _phase()}, "xpassed"),
    ],
    ids=["passed", "failed", "setup-error", "cleanup-error", "not-run", "xfailed", "xpassed"],
)
@st01("ST-E-04", F, "none", DIRECT, "Outcomes are explicit, and a cleanup failure isn't hidden by a passing test")
def test_outcome_mapping(reports, expected):
    assert outcome_from_reports(reports) == expected


@st01("ST-E-05", F, "none", DIRECT, "Error details come from the failure message, redacted")
def test_error_text_is_redacted():
    report = _phase(failed=True, longrepr=SimpleNamespace(reprcrash=SimpleNamespace(message="failed with PWD=fake-pass;")))

    assert "fake-pass" not in error_text({"call": report})


@st01("ST-E-06", F, "none", DIRECT, "This session's hook is recording this package's tests")
def test_the_session_writer_exists():
    assert isinstance(_state["writer"], EvidenceWriter)
