"""ST-01-D and ST-01-E: faults and concurrency helpers. They test the helpers, not any database."""

import json
import threading

import pytest

from .concurrency import (
    SIMULATED_CONCURRENCY,
    DeadlockObserved,
    LockTimeoutObserved,
    SimulatedLockTable,
    WorkerConfig,
    build_schedule,
    run_workers,
    schedule_hash,
)
from .conftest import st01
from .evidence import SIMULATED
from .faults import (
    DuplicateRequestSimulator,
    FaultPlan,
    FaultRule,
    InjectedFailure,
    InjectedTimeout,
    SimulatedUnitOfWork,
    run_steps,
    run_with_retry,
)

D = "ST-01-D faults"
E = "ST-01-E concurrency"


def _fires(plan, point, calls):
    fired = []
    for number in range(1, calls + 1):
        try:
            plan.hit(point)
        except (InjectedFailure, InjectedTimeout):
            fired.append(number)
    return fired


@st01("ST-D-01", D, "FaultPlan", SIMULATED, "A fault fires exactly at the planned call")
def test_operation_failure_at_a_planned_call():
    plan = FaultPlan(1, [FaultRule("step", frozenset({2, 4}))])

    assert _fires(plan, "step", 5) == [2, 4]
    assert [row["fired"] for row in plan.history] == [False, True, False, True, False]


@st01("ST-D-02", D, "FaultPlan", SIMULATED, "A timeout fault raises a timeout, and costs no real time")
def test_timeout_fault():
    plan = FaultPlan(1, [FaultRule("step", frozenset({1}), kind="timeout")])

    with pytest.raises(InjectedTimeout):
        plan.hit("step")


@st01("ST-D-03", D, "FaultPlan", SIMULATED, "A probabilistic plan repeats exactly from its seed")
def test_random_faults_are_reproducible():
    rule = FaultRule("step", probability=0.3)

    first = _fires(FaultPlan(42, [rule]), "step", 200)
    again = _fires(FaultPlan(42, [rule]), "step", 200)
    other = _fires(FaultPlan(43, [rule]), "step", 200)

    assert first == again
    assert first != other
    assert first


@st01("ST-D-04", D, "FaultPlan", SIMULATED, "An unknown fault kind is refused")
def test_unknown_fault_kind_is_refused():
    with pytest.raises(ValueError):
        FaultPlan(1, [FaultRule("step", kind="explode")])


@st01("ST-D-05", D, "run_with_retry", SIMULATED, "Retries stop at success, and report every attempt")
def test_retry_succeeds_after_faults():
    plan = FaultPlan(1, [FaultRule("step", frozenset({1, 2}))])

    def operation(attempt):
        plan.hit("step")
        return attempt

    result = run_with_retry(operation, attempts=5)

    assert (result.outcome, result.attempts, result.value) == ("succeeded", 3, 3)
    assert result.errors == ["InjectedFailure", "InjectedFailure"]
    assert result.verification == "simulated"


@st01("ST-D-06", D, "run_with_retry", SIMULATED, "Retries give up at the limit, and don't hide unrelated errors")
def test_retry_limit_and_real_errors():
    plan = FaultPlan(1, [FaultRule("step", frozenset({1, 2, 3}))])

    assert run_with_retry(lambda _: plan.hit("step"), attempts=2).outcome == "exhausted"
    with pytest.raises(KeyError):
        run_with_retry(lambda _: {}["missing"], attempts=2)


@st01("ST-D-07", D, "SimulatedUnitOfWork", SIMULATED, "A fault part-way leaves the store unchanged, and is labelled simulated")
def test_partial_failure_is_simulated_rollback():
    store = {"before": 1}
    unit = SimulatedUnitOfWork(store)
    plan = FaultPlan(1, [FaultRule("second", frozenset({1}))])

    result = run_steps(
        [("first", lambda u: u.write("a", 1)), ("second", lambda u: u.write("b", 2)), ("third", lambda u: u.write("c", 3))],
        unit, plan,
    )

    assert result.completed == ["first"]
    assert result.failed_step == "second"
    assert store == {"before": 1}
    assert result.state == "rolled_back_simulated"
    assert result.verification == "simulated"
    assert unit.verification == "simulated"


@st01("ST-D-08", D, "SimulatedUnitOfWork", SIMULATED, "With no fault, the steps commit together")
def test_no_fault_commits():
    store = {}

    result = run_steps([("first", lambda u: u.write("a", 1))], SimulatedUnitOfWork(store), FaultPlan(1, []))

    assert store == {"a": 1}
    assert result.state == "committed"


@st01("ST-D-09", D, "DuplicateRequestSimulator", SIMULATED, "A duplicate replays, and different data conflicts")
def test_duplicate_requests():
    simulator = DuplicateRequestSimulator()

    assert simulator.submit("key", {"a": 1}, lambda: "first") == ("executed", "first")
    assert simulator.submit("key", {"a": 1}, lambda: "second") == ("replay", "first")
    assert simulator.submit("key", {"a": 2}, lambda: "third") == ("conflict", None)
    assert simulator.executions == 1
    assert simulator.verification == "simulated"


@st01("ST-D-10", D, "DuplicateRequestSimulator", SIMULATED, "Concurrent duplicates execute once in the simulator")
def test_concurrent_duplicates_execute_once():
    simulator = DuplicateRequestSimulator()
    config = WorkerConfig(seed=3, workers=8, operations=40)

    result = run_workers(config, build_schedule(config, ["submit"], ["key"]), lambda _op: simulator.submit("key", 1, lambda: "value"))

    assert simulator.executions == 1
    assert result.log.outcomes() == {"succeeded": 40}


# ------------------------------------------------------------ concurrency


@st01("ST-C-01", E, "WorkerConfig(seed=11)", SIMULATED, "The schedule repeats exactly from its seed")
def test_schedule_is_reproducible():
    config = WorkerConfig(seed=11, workers=8, operations=4000)
    first = build_schedule(config, ["create", "cancel", "reschedule"], [f"s{index}" for index in range(20)])
    again = build_schedule(config, ["create", "cancel", "reschedule"], [f"s{index}" for index in range(20)])
    other = build_schedule(WorkerConfig(seed=12, workers=8, operations=4000), ["create", "cancel", "reschedule"], [f"s{index}" for index in range(20)])

    assert first == again
    assert schedule_hash(first) == schedule_hash(again)
    assert schedule_hash(first) != schedule_hash(other)
    assert len({item.operation_id for item in first}) == 4000


@st01("ST-C-02", E, "WorkerConfig", SIMULATED, "An invalid configuration is refused")
@pytest.mark.parametrize("values", [(1, 0, 1), (1, 1, 0)], ids=["no-workers", "no-operations"])
def test_invalid_config_is_refused(values):
    with pytest.raises(ValueError):
        WorkerConfig(*values)


@st01("ST-C-03", E, "WorkerConfig(seed=5)", SIMULATED, "All workers start together at one barrier")
def test_workers_start_at_a_barrier():
    config = WorkerConfig(seed=5, workers=4, operations=4)
    schedule = [item.__class__(item.operation_id, index, item.kind, item.target) for index, item in enumerate(build_schedule(config, ["x"], ["t"]))]
    entered = threading.Event()
    started_before_release = []

    def handler(_op):
        started_before_release.append(entered.is_set())

    result = run_workers(config, schedule, handler, on_ready=entered.set)

    assert started_before_release == [True] * 4
    assert result.timed_out_workers == []


@st01("ST-C-04", E, "WorkerConfig(seed=6)", SIMULATED, "Every operation has an ID, timestamps, an explicit outcome and a simulated label")
def test_every_operation_is_recorded():
    config = WorkerConfig(seed=6, workers=4, operations=50)
    schedule = build_schedule(config, ["create", "cancel"], ["t1", "t2"])

    def handler(op):
        if op.kind == "cancel":
            raise ValueError("fake-sensitive-detail")

    result = run_workers(config, schedule, handler)
    records = result.log.records

    assert sorted(record.operation_id for record in records) == sorted(item.operation_id for item in schedule)
    assert {record.outcome for record in records} == {"succeeded", "failed"}
    assert all(record.started_at <= record.ended_at for record in records)
    assert all(record.concurrency == SIMULATED_CONCURRENCY for record in records)
    assert {record.error_type for record in records if record.outcome == "failed"} == {"ValueError"}
    assert result.schedule_sha256 == schedule_hash(schedule)
    assert "fake-sensitive-detail" not in json.dumps([record.__dict__ for record in records])


@st01("ST-C-05", E, "WorkerConfig(seed=7)", SIMULATED, "Each worker runs its own operations in schedule order")
def test_each_worker_keeps_schedule_order():
    config = WorkerConfig(seed=7, workers=3, operations=60)
    schedule = build_schedule(config, ["x"], ["t"])
    seen = {}
    lock = threading.Lock()

    def handler(op):
        with lock:
            seen.setdefault(op.worker, []).append(op.operation_id)

    run_workers(config, schedule, handler)

    for worker, ids in seen.items():
        assert ids == [item.operation_id for item in schedule if item.worker == worker]


@st01("ST-C-06", E, "WorkerConfig(seed=8)", SIMULATED, "A stuck worker is reported as timed out, and doesn't hang the run")
def test_a_stuck_worker_is_reported():
    config = WorkerConfig(seed=8, workers=2, operations=4, run_timeout_s=0.3)
    schedule = build_schedule(config, ["x"], ["t"])
    release = threading.Event()

    def handler(op):
        if op.worker == schedule[0].worker:
            release.wait(5)

    result = run_workers(config, schedule, handler)
    release.set()

    assert schedule[0].worker in result.timed_out_workers


@st01("ST-C-07", E, "SimulatedLockTable", SIMULATED, "A held simulated lock times out for another owner, and frees on release")
def test_simulated_lock_timeout():
    table = SimulatedLockTable()
    table.acquire("a", "r", timeout_s=0.1)

    with pytest.raises(LockTimeoutObserved):
        table.acquire("b", "r", timeout_s=0.05)

    table.release_all("a")
    table.acquire("b", "r", timeout_s=0.1)


@st01("ST-C-08", E, "SimulatedLockTable", SIMULATED, "A wait cycle is observed as a deadlock")
def test_simulated_deadlock_is_observed():
    table = SimulatedLockTable()
    table.acquire("a", "r1", timeout_s=0.1)
    table.acquire("b", "r2", timeout_s=0.1)
    outcome = {}

    def a_waits():
        try:
            table.acquire("a", "r2", timeout_s=2)
            outcome["a"] = "granted"
        except DeadlockObserved:
            outcome["a"] = "deadlock"

    thread = threading.Thread(target=a_waits, daemon=True)
    thread.start()
    while "a" not in table._waiting:
        pass

    with pytest.raises(DeadlockObserved):
        table.acquire("b", "r1", timeout_s=2)

    table.release_all("b")
    thread.join(2)
    assert outcome == {"a": "granted"}


@st01("ST-C-09", E, "WorkerConfig(seed=9)", SIMULATED, "Lock outcomes are classified in the log, and evidence is safe across threads")
def test_lock_outcomes_are_classified(tmp_path):
    config = WorkerConfig(seed=9, workers=8, operations=400)
    table = SimulatedLockTable()

    def handler(op):
        table.acquire(op.operation_id, "shared", timeout_s=0)
        table.release_all(op.operation_id)

    result = run_workers(config, build_schedule(config, ["x"], ["t"]), handler)
    outcomes = result.log.outcomes()
    path = tmp_path / "log.jsonl"
    digest = result.log.write_jsonl(path)

    assert sum(outcomes.values()) == 400
    assert set(outcomes) <= {"succeeded", "lock_timeout", "deadlock_observed"}
    assert len(path.read_text(encoding="utf-8").splitlines()) == 400
    assert len(digest) == 64
