"""Write one agent_execution_logs row (blueprint G). Identifiers, outcome and numeric metrics only: no PHI."""

from __future__ import annotations

import json
import re
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.models.compliance import AgentExecutionLog

_NAME = re.compile(r"^[a-z0-9_.:-]{1,60}$")
_REQUEST_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,64}$")
OUTCOMES = frozenset({"success", "error", "timeout", "handoff"})


def record(
    session: Session, *, agent: str, request_id: str, outcome: str, duration_ms: int,
    provider_id: UUID | None = None, metrics: dict[str, int | float] | None = None, error_code: str | None = None,
) -> AgentExecutionLog:
    if not _NAME.match(agent) or not _REQUEST_ID.match(request_id):
        raise ValueError("agent and request_id must be short identifiers")
    if outcome not in OUTCOMES:
        raise ValueError("unknown outcome")
    if duration_ms < 0:
        raise ValueError("duration_ms must be non-negative")
    clean: dict[str, int | float] = {}
    for key, value in (metrics or {}).items():
        # Numbers only: free text here could carry patient data.
        if not _NAME.match(str(key)) or isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("metrics must map short names to numbers")
        clean[str(key)] = value
    encoded = json.dumps(clean, sort_keys=True) if clean else None
    if encoded and len(encoded) > 1000:
        raise ValueError("metrics too large")
    row = AgentExecutionLog(
        id=uuid4(), provider_id=provider_id, agent=agent, request_id=request_id, outcome=outcome,
        duration_ms=duration_ms, metrics=encoded, error_code=(error_code or None) and error_code[:60],
    )
    session.add(row)
    session.flush()
    return row
