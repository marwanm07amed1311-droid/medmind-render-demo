"""Per-test evidence records, with sensitive text removed before anything is written."""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path

DIRECT = "direct"  # the behaviour under test was exercised for real, with no database
SIMULATED = "simulated"  # a stand-in or a fake took part, so this isn't evidence of database behaviour
NOT_RUN = "not_run"
VERIFICATIONS = frozenset({DIRECT, SIMULATED, NOT_RUN})
REQUIRED_FIELDS = (
    "test_id", "test_name", "stage", "fixture_id", "started_at", "ended_at", "outcome",
    "assertion_summary", "error_details", "verification", "evidence_location",
)

_RULES = [
    (re.compile(r"mssql\+\w+://\S+", re.I), "<connection-string>"),
    (re.compile(r"\b(?:DRIVER|SERVER|DATABASE|UID|PWD|Initial Catalog|Data Source)\s*=\s*[^;\s]+;?", re.I), "<connection-part>"),
    (re.compile(r"\bBearer\s+\S+", re.I), "Bearer <token>"),
    (re.compile(r"\beyJ[\w-]{6,}\.[\w-]{6,}\.[\w-]*"), "<jwt>"),
    (re.compile(r"\b(password|passwd|secret|token|api[_-]?key)\b\s*[=:]\s*\S+", re.I), r"\1=<removed>"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "<email>"),
    (re.compile(r"\+?\b\d{10,16}\b"), "<number>"),
]


def redact(text: str) -> str:
    """Removes credentials, connection strings, tokens, e-mail addresses, phone and ID numbers."""
    for pattern, replacement in _RULES:
        text = pattern.sub(replacement, text)
    return text


class EvidenceWriter:
    """Appends one JSON line per test. Thread-safe. With no path, records stay in memory."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else None
        self.records: list[dict] = []
        self._lock = threading.Lock()

    def write(self, record: dict) -> None:
        missing = [name for name in REQUIRED_FIELDS if name not in record]
        if missing:
            raise ValueError(f"An evidence record is missing: {', '.join(missing)}")
        if record["verification"] not in VERIFICATIONS:
            raise ValueError("Unknown verification label.")
        clean = {key: redact(value) if isinstance(value, str) else value for key, value in record.items()}
        with self._lock:
            self.records.append(clean)
            if self.path is not None:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(clean, sort_keys=True) + "\n")


def outcome_from_reports(reports: dict) -> str:
    """Combines setup, call and teardown. A cleanup failure is never hidden by a passing test."""
    setup, call, teardown = reports.get("setup"), reports.get("call"), reports.get("teardown")
    if setup is not None and setup.failed:
        return "setup_error"
    if teardown is not None and teardown.failed:
        return "cleanup_error"
    for report in (setup, call):
        if report is not None and report.skipped:
            return "xfailed_expected_behavior_gap" if hasattr(report, "wasxfail") else "not_run"
    if call is None:
        return "not_run"
    if call.failed:
        return "failed"
    return "xpassed" if hasattr(call, "wasxfail") else "passed"


def error_text(reports: dict) -> str:
    for phase in ("setup", "call", "teardown"):
        report = reports.get(phase)
        if report is not None and (report.failed or report.skipped):
            crash = getattr(report.longrepr, "reprcrash", None)
            text = getattr(crash, "message", None) or (report.longrepr[2] if isinstance(report.longrepr, tuple) else str(report.longrepr))
            return redact(str(text))[:500]
    return ""
