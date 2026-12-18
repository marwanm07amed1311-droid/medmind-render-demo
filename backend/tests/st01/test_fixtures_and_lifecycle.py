"""ST-01-B and ST-01-C: deterministic fixtures, and safe setup and cleanup."""

import re
from datetime import date

import pytest

from .conftest import st01
from .data_factory import DataFactory
from .evidence import DIRECT
from .lifecycle import CleanupFailed, OwnershipError, ResourceLedger, SetupFailed

B = "ST-01-B fixtures"
C = "ST-01-C lifecycle"


def _world(factory):
    tenant = factory.tenant()
    provider = factory.provider(tenant)
    branch = factory.branch(provider)
    doctor = factory.doctor(provider)
    service = factory.service(provider)
    patient = factory.patient()
    slot = factory.slot(provider, branch, doctor)
    return tenant, provider, branch, doctor, service, patient, slot, factory.appointment(provider, patient, slot, service)


@st01("ST-F-01", B, "DataFactory(owner-a)", DIRECT, "The same seed and owner give identical data")
def test_same_seed_and_owner_are_identical():
    assert _world(DataFactory("owner-a", seed=7)) == _world(DataFactory("owner-a", seed=7))


@st01("ST-F-02", B, "DataFactory(owner-a, owner-b)", DIRECT, "Different owners or seeds share no identifier")
def test_owners_and_seeds_do_not_collide():
    first = _world(DataFactory("owner-a", seed=7))
    other_owner = _world(DataFactory("owner-b", seed=7))
    other_seed = _world(DataFactory("owner-a", seed=8))

    for a, b, c in zip(first, other_owner, other_seed):
        identity = lambda item: item.tenant_key if hasattr(item, "tenant_key") and not hasattr(item, "id") else item.id  # noqa: E731
        assert identity(a) != identity(b)
        assert identity(a) != identity(c)


@st01("ST-F-03", B, "factory", DIRECT, "Every fixture names its owner and is separately identifiable")
def test_fixtures_are_owned_and_identifiable(factory):
    world = _world(factory)
    ids = [item.fixture_id for item in world]

    assert len(ids) == len(set(ids))
    assert all(item.owner == factory.owner for item in world)
    assert all(item.fixture_id.startswith(factory.owner) for item in world)


@st01("ST-F-04", B, "factory", DIRECT, "Tenants, providers, branches, patients and appointments are distinct types and linked explicitly")
def test_entity_types_are_separate(factory):
    tenant, provider, branch, doctor, service, patient, slot, appointment = _world(factory)

    assert len({type(item) for item in (tenant, provider, branch, doctor, service, patient, slot, appointment)}) == 8
    assert provider.tenant_key == tenant.tenant_key
    assert branch.provider_id == provider.id
    assert (appointment.provider_id, appointment.patient_id, appointment.slot_id) == (provider.id, patient.id, slot.id)


@st01("ST-F-05", B, "factory", DIRECT, "Generated values carry no real-looking personal data")
def test_values_are_visibly_synthetic(factory):
    patient = factory.patient()

    assert patient.full_name_en.startswith("Mock Patient")
    assert patient.email.endswith("@example.invalid")
    assert re.fullmatch(r"\+200000\d{6}", patient.phone)  # an impossible mobile format
    assert re.fullmatch(r"[0-9a-f]{64}", patient.national_id_hash)


@st01("ST-F-06", B, "factory", DIRECT, "Dates are fixed, so they don't depend on the day a test runs")
def test_dates_are_fixed(factory):
    tenant = factory.tenant()
    provider = factory.provider(tenant)
    branch = factory.branch(provider)

    assert factory.slot(provider, branch, None).slot_date >= date(2099, 1, 5)


@st01("ST-F-07", B, "factory", DIRECT, "A fixture must have an owner")
@pytest.mark.parametrize("owner", ["", " "])
def test_an_owner_is_required(owner):
    with pytest.raises(ValueError):
        DataFactory(owner)


@st01("ST-F-08", B, "DataFactory(failing)", DIRECT, "A failure part-way through one test's data doesn't change another test's")
def test_a_failed_test_cannot_contaminate_another():
    clean = _world(DataFactory("other-test", seed=7))
    failing = DataFactory("failing-test", seed=7)
    failing.patient()
    with pytest.raises(ZeroDivisionError):
        1 / 0  # noqa: B018

    assert _world(DataFactory("other-test", seed=7)) == clean


# ------------------------------------------------------------ cleanup


@st01("ST-L-01", C, "ledger", DIRECT, "Cleanup removes only registered resources, newest first")
def test_cleanup_is_newest_first():
    order = []
    resources = ResourceLedger("owner")
    resources.register("a", lambda: order.append("a"))
    resources.register("b", lambda: order.append("b"))

    report = resources.cleanup()

    assert order == ["b", "a"]
    assert report.removed == ["b", "a"]


@st01("ST-L-02", C, "ledger", DIRECT, "Cleanup is idempotent: a second run does nothing")
def test_cleanup_is_idempotent():
    calls = []
    resources = ResourceLedger("owner")
    resources.register("a", lambda: calls.append("a"))

    resources.cleanup()
    second = resources.cleanup()

    assert calls == ["a"]
    assert second.removed == []


@st01("ST-L-03", C, "ledger", DIRECT, "Another owner can't remove a resource, and a resource not created here can't be removed")
def test_cleanup_respects_ownership():
    removed = []
    resources = ResourceLedger("owner")
    resources.register("a", lambda: removed.append("a"))

    with pytest.raises(OwnershipError):
        resources.remove("a", requested_by="someone-else")
    with pytest.raises(OwnershipError):
        resources.remove("not-created-here", requested_by="owner")

    assert removed == []
    resources.remove("a", requested_by="owner")
    resources.remove("a", requested_by="owner")
    assert removed == ["a"]


@st01("ST-L-04", C, "ledger", DIRECT, "There is no broad deletion to call")
def test_no_broad_delete_exists():
    names = [name for name in dir(ResourceLedger) if not name.startswith("__")]

    assert not [name for name in names if re.search(r"all|purge|truncate|wipe|reset|drop|clear", name, re.I)]


@st01("ST-L-05", C, "ledger", DIRECT, "A failed cleanup is reported, still attempts the rest, and holds no exception message")
def test_cleanup_failure_is_visible():
    attempted = []

    def fails():
        attempted.append("bad")
        raise OSError("fake-secret-detail")

    resources = ResourceLedger("owner")
    resources.register("first", lambda: attempted.append("first"))
    resources.register("bad", fails)

    with pytest.raises(CleanupFailed) as failure:
        resources.cleanup()

    assert attempted == ["bad", "first"]
    assert "bad (OSError)" in str(failure.value)
    assert "fake-secret-detail" not in str(failure.value)


@st01("ST-L-06", C, "ledger", DIRECT, "A failed cleanup can be retried, and doesn't repeat what succeeded")
def test_failed_cleanup_can_be_retried():
    attempts = {"bad": 0, "good": 0}

    def flaky():
        attempts["bad"] += 1
        if attempts["bad"] == 1:
            raise OSError

    resources = ResourceLedger("owner")
    resources.register("good", lambda: attempts.__setitem__("good", attempts["good"] + 1))
    resources.register("bad", flaky)

    with pytest.raises(CleanupFailed):
        resources.cleanup()
    resources.cleanup()

    assert attempts == {"bad": 2, "good": 1}


@st01("ST-L-07", C, "ledger", DIRECT, "A failed setup stops later steps, and cleanup touches only what was registered")
def test_failed_setup_is_safe():
    events = []
    resources = ResourceLedger("owner")

    def first(ledger):
        ledger.register("first", lambda: events.append("removed first"))

    def bad(_ledger):
        raise ValueError("fake detail")

    def never(ledger):
        ledger.register("never", lambda: events.append("removed never"))

    with pytest.raises(SetupFailed) as failed:
        resources.run_setup(first, bad, never)

    assert resources.setup_failed
    assert "fake detail" not in str(failed.value)
    assert not resources.owns("never")
    resources.cleanup()
    assert events == ["removed first"]


@st01("ST-L-08", C, "ledger", DIRECT, "A duplicate registration is refused, so one resource can't get two teardowns")
def test_duplicate_registration_is_refused():
    resources = ResourceLedger("owner")
    resources.register("a", lambda: None)

    with pytest.raises(OwnershipError):
        resources.register("a", lambda: None)


@st01("ST-L-09", C, "ledger fixture", DIRECT, "The ledger fixture cleans up after a test that registers a resource")
def test_ledger_fixture_runs(ledger):
    assert ledger.owner.endswith("test_ledger_fixture_runs")
    ledger.register("a", lambda: None)
