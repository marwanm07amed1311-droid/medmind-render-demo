"""In-process request metrics for GET /analytics/latency and /ops/metrics (gap analysis 5.9).

A bounded window of recent durations per (method, route template). Route templates
(never concrete paths) are recorded, so patient ids never appear in metrics. Values
are per worker process; a deployment exports them to its monitoring system.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

WINDOW = 2000


class LatencyRecorder:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._samples: dict[tuple[str, str], deque] = defaultdict(lambda: deque(maxlen=WINDOW))
        self._errors: dict[tuple[str, str], int] = defaultdict(int)
        self._counts: dict[tuple[str, str], int] = defaultdict(int)

    def record(self, method: str, route: str, status_code: int, duration_ms: float) -> None:
        key = (method, route)
        with self._lock:
            self._samples[key].append(duration_ms)
            self._counts[key] += 1
            if status_code >= 500:
                self._errors[key] += 1

    @staticmethod
    def _pct(values: list[float], pct: float) -> float:
        if not values:
            return 0.0
        ordered = sorted(values)
        index = min(len(ordered) - 1, max(0, int(round(pct / 100 * (len(ordered) - 1)))))
        return round(ordered[index], 2)

    def summary(self) -> list[dict]:
        with self._lock:
            items = [(k, list(v), self._counts[k], self._errors[k]) for k, v in self._samples.items()]
        return sorted(
            (
                {"method": m, "route": r, "count": c, "errors_5xx": e, "p50_ms": self._pct(v, 50), "p95_ms": self._pct(v, 95), "p99_ms": self._pct(v, 99)}
                for (m, r), v, c, e in items
            ),
            key=lambda row: (-row["p95_ms"], row["route"]),
        )

    def prometheus(self) -> str:
        lines = ["# TYPE medmind_request_latency_ms summary"]
        for row in self.summary():
            labels = f'method="{row["method"]}",route="{row["route"]}"'
            for q in ("50", "95", "99"):
                lines.append(f'medmind_request_latency_ms{{{labels},quantile="0.{q}"}} {row[f"p{q}_ms"]}')
            lines.append(f"medmind_requests_total{{{labels}}} {row['count']}")
            lines.append(f"medmind_requests_5xx_total{{{labels}}} {row['errors_5xx']}")
        return "\n".join(lines) + "\n"


recorder = LatencyRecorder()


def install_latency_middleware(app) -> None:
    @app.middleware("http")
    async def _latency(request, call_next):
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            route = request.scope.get("route")
            template = getattr(route, "path", "unmatched")
            recorder.record(request.method, template, status_code, (time.perf_counter() - started) * 1000)
