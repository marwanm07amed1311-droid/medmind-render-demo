"""Concurrency support: a recorded schedule, barriers, per-operation logs and timeouts.

Threads and Python locks only. **This doesn't show anything about SQL Server locking, sp_getapplock or
transactions.** The same seed repeats the schedule, not the order threads actually interleave.
"""

from __future__ import annotations

import hashlib
import json
import random
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SIMULATED_CONCURRENCY = "simulated_threads_not_sql_server"


class LockTimeoutObserved(TimeoutError):
    """A simulated lock wasn't granted in time."""


class DeadlockObserved(RuntimeError):
    """Granting a simulated lock would have completed a wait cycle."""


@dataclass(frozen=True)
class WorkerConfig:
    seed: int
    workers: int
    operations: int
    run_timeout_s: float = 30.0

    def __post_init__(self) -> None:
        if self.workers < 1 or self.operations < 1 or self.run_timeout_s <= 0:
            raise ValueError("Workers, operations and the timeout must be positive.")


@dataclass(frozen=True)
class ScheduledOperation:
    operation_id: str
    worker: int
    kind: str
    target: str


def build_schedule(config: WorkerConfig, kinds: list[str], targets: list[str]) -> list[ScheduledOperation]:
    """Fully decided before any thread starts, from the seed alone."""
    rng = random.Random(config.seed)
    return [
        ScheduledOperation(f"op-{config.seed}-{index:06d}", rng.randrange(config.workers), rng.choice(kinds), rng.choice(targets))
        for index in range(config.operations)
    ]


def schedule_hash(schedule: list[ScheduledOperation]) -> str:
    return hashlib.sha256(json.dumps([asdict(item) for item in schedule], sort_keys=True).encode()).hexdigest()


@dataclass
class OperationRecord:
    operation_id: str
    worker: int
    kind: str
    target: str
    outcome: str
    started_at: str
    ended_at: str
    elapsed_ms: float
    error_type: str | None = None
    concurrency: str = SIMULATED_CONCURRENCY


class OperationLog:
    """Thread-safe. Holds error types, never messages or payloads."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.records: list[OperationRecord] = []

    def add(self, record: OperationRecord) -> None:
        with self._lock:
            self.records.append(record)

    def outcomes(self) -> dict[str, int]:
        with self._lock:
            counts: dict[str, int] = {}
            for record in self.records:
                counts[record.outcome] = counts.get(record.outcome, 0) + 1
            return counts

    def write_jsonl(self, path: Path) -> str:
        with self._lock:
            lines = [json.dumps(asdict(record), sort_keys=True) for record in sorted(self.records, key=lambda item: item.operation_id)]
        body = "\n".join(lines) + "\n"
        Path(path).write_text(body, encoding="utf-8")
        return hashlib.sha256(body.encode()).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _classify(error: BaseException) -> str:
    if isinstance(error, DeadlockObserved):
        return "deadlock_observed"
    if isinstance(error, LockTimeoutObserved):
        return "lock_timeout"
    if isinstance(error, TimeoutError):
        return "timeout"
    return "failed"


@dataclass
class RunResult:
    log: OperationLog
    timed_out_workers: list[int] = field(default_factory=list)
    schedule_sha256: str = ""
    concurrency: str = SIMULATED_CONCURRENCY


def run_workers(config: WorkerConfig, schedule: list[ScheduledOperation], handler: Callable[[ScheduledOperation], Any], *, on_ready: Callable[[], None] | None = None) -> RunResult:
    """Starts all workers at one barrier, runs each one's operations in order, and reports every outcome.

    A worker still running at the run timeout is reported, and its unstarted operations are recorded
    as not_run. Daemon threads, so a stuck handler can't hang the test session.
    """
    log = OperationLog()
    barrier = threading.Barrier(config.workers + 1)
    stop = threading.Event()
    per_worker: dict[int, list[ScheduledOperation]] = {index: [] for index in range(config.workers)}
    for item in schedule:
        per_worker[item.worker].append(item)

    def record(item, outcome, started, began, error=None):
        log.add(OperationRecord(item.operation_id, item.worker, item.kind, item.target, outcome, started, _now(),
                                round((time.perf_counter() - began) * 1000, 3), type(error).__name__ if error else None))

    def work(index: int) -> None:
        barrier.wait(timeout=config.run_timeout_s)
        for item in per_worker[index]:
            began, started = time.perf_counter(), _now()
            if stop.is_set():
                record(item, "not_run", started, began)
                continue
            try:
                handler(item)
                record(item, "succeeded", started, began)
            except Exception as error:
                record(item, _classify(error), started, began, error)

    threads = [threading.Thread(target=work, args=(index,), name=f"st01-worker-{index}", daemon=True) for index in range(config.workers)]
    for thread in threads:
        thread.start()
    if on_ready is not None:
        on_ready()
    barrier.wait(timeout=config.run_timeout_s)

    deadline = time.monotonic() + config.run_timeout_s
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    stop.set()
    timed_out = [index for index, thread in enumerate(threads) if thread.is_alive()]
    return RunResult(log, timed_out, schedule_hash(schedule))


class SimulatedLockTable:
    """Exclusive named locks with timeouts and wait-cycle detection, in Python. Not SQL Server's lock manager."""

    concurrency = SIMULATED_CONCURRENCY

    def __init__(self) -> None:
        self._condition = threading.Condition()
        self._holders: dict[str, str] = {}
        self._waiting: dict[str, str] = {}

    def _would_deadlock(self, owner: str, resource: str) -> bool:
        current = self._holders.get(resource)
        seen = set()
        while current is not None and current not in seen:
            if current == owner:
                return True
            seen.add(current)
            wanted = self._waiting.get(current)
            current = self._holders.get(wanted) if wanted else None
        return False

    def acquire(self, owner: str, resource: str, *, timeout_s: float) -> None:
        deadline = time.monotonic() + timeout_s
        with self._condition:
            while self._holders.get(resource) not in (None, owner):
                if self._would_deadlock(owner, resource):
                    raise DeadlockObserved(resource)
                self._waiting[owner] = resource
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self._waiting.pop(owner, None)
                    raise LockTimeoutObserved(resource)
                self._condition.wait(remaining)
            self._waiting.pop(owner, None)
            self._holders[resource] = owner

    def release_all(self, owner: str) -> None:
        with self._condition:
            for resource in [name for name, holder in self._holders.items() if holder == owner]:
                del self._holders[resource]
            self._waiting.pop(owner, None)
            self._condition.notify_all()
