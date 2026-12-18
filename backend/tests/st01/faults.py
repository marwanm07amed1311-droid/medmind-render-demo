"""Deterministic offline fault injection.

Everything here is SIMULATED. A rollback in this module restores a Python dictionary: it says nothing
about a database transaction. Results carry that label so they can't be mistaken for database evidence.
"""

from __future__ import annotations

import random
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

SIMULATED = "simulated"


class InjectedFailure(RuntimeError):
    """A failure this harness caused on purpose."""


class InjectedTimeout(TimeoutError):
    """A timeout this harness caused on purpose. No time passes."""


@dataclass(frozen=True)
class FaultRule:
    point: str
    on_calls: frozenset[int] = frozenset()
    kind: str = "failure"
    # Instead of fixed calls: fail each call with this chance, from the plan's seed.
    probability: float = 0.0


class FaultPlan:
    """The same seed and rules give the same faults at the same calls, every run."""

    def __init__(self, seed: int, rules: list[FaultRule]) -> None:
        for rule in rules:
            if rule.kind not in ("failure", "timeout"):
                raise ValueError("A fault is a failure or a timeout.")
        self.seed = seed
        self._rules = {rule.point: rule for rule in rules}
        self._random = {rule.point: random.Random(f"{seed}:{rule.point}") for rule in rules}
        self._calls: dict[str, int] = {}
        self._lock = threading.Lock()
        self.history: list[dict[str, Any]] = []

    def hit(self, point: str) -> None:
        """Call this at an injection point. Raises when the plan says this call fails."""
        with self._lock:
            call = self._calls.get(point, 0) + 1
            self._calls[point] = call
            rule = self._rules.get(point)
            fires = False
            if rule is not None:
                fires = call in rule.on_calls or (rule.probability > 0 and self._random[point].random() < rule.probability)
            self.history.append({"point": point, "call": call, "fired": fires, "kind": rule.kind if fires else None})
        if fires:
            raise InjectedTimeout(point) if rule.kind == "timeout" else InjectedFailure(point)


@dataclass
class RetryResult:
    outcome: str
    attempts: int
    errors: list[str]
    value: Any = None
    verification: str = SIMULATED


def run_with_retry(operation: Callable[[int], Any], *, attempts: int) -> RetryResult:
    """Retries on injected faults only, with no sleep. Any other error is a real bug and propagates."""
    if attempts < 1:
        raise ValueError("At least one attempt is needed.")
    errors: list[str] = []
    for attempt in range(1, attempts + 1):
        try:
            return RetryResult("succeeded", attempt, errors, operation(attempt))
        except (InjectedFailure, InjectedTimeout) as error:
            errors.append(type(error).__name__)
    return RetryResult("exhausted", attempts, errors)


@dataclass
class SimulatedUnitOfWork:
    """Buffers writes to a dictionary. A stand-in for shaping tests, NOT evidence of a rollback."""

    store: dict[str, Any]
    verification: str = field(default=SIMULATED, init=False)
    state: str = field(default="open", init=False)
    _pending: dict[str, Any] = field(default_factory=dict, init=False)

    def write(self, key: str, value: Any) -> None:
        if self.state != "open":
            raise RuntimeError("This unit of work has ended.")
        self._pending[key] = value

    def commit(self) -> None:
        self.store.update(self._pending)
        self._pending.clear()
        self.state = "committed"

    def rollback(self) -> None:
        self._pending.clear()
        self.state = "rolled_back_simulated"


@dataclass
class PartialResult:
    completed: list[str]
    failed_step: str | None
    state: str
    verification: str = SIMULATED


def run_steps(steps: list[tuple[str, Callable[[SimulatedUnitOfWork], None]]], unit: SimulatedUnitOfWork, plan: FaultPlan) -> PartialResult:
    """Runs named steps with an injection point before each. A fault stops the rest."""
    completed: list[str] = []
    for name, step in steps:
        try:
            plan.hit(name)
            step(unit)
        except (InjectedFailure, InjectedTimeout):
            unit.rollback()
            return PartialResult(completed, name, unit.state)
        completed.append(name)
    unit.commit()
    return PartialResult(completed, None, unit.state)


class DuplicateRequestSimulator:
    """Shapes duplicate and concurrent request tests. It does NOT exercise IdempotencyService or sp_getapplock."""

    verification = SIMULATED

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._results: dict[str, tuple[Any, Any]] = {}
        self.executions = 0

    def submit(self, key: str, payload: Any, operation: Callable[[], Any]) -> tuple[str, Any]:
        with self._lock:
            if key in self._results:
                stored_payload, value = self._results[key]
                return ("replay", value) if stored_payload == payload else ("conflict", None)
            self.executions += 1
            value = operation()
            self._results[key] = (payload, value)
            return "executed", value
