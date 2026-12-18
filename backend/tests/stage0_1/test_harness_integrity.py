"""The guard stays as it is, and the isolated test setup doesn't change or replace it.

These tests read source as text, and look at a function object without calling it.
blocked_collection is never called here, because calling it checks whether Database_latest exists.
"""

import ast
import sys
from pathlib import Path
from types import SimpleNamespace

import medmind_test_guard as guard
import pytest
import stage0_offline_plugin as plugin

BACKEND = Path(__file__).resolve().parents[2]
PLUGIN = BACKEND / "tests" / "stage0" / "stage0_offline_plugin.py"


def test_the_guard_function_is_the_original():
    function = guard.blocked_collection

    assert function.__module__ == "medmind_test_guard"
    assert function.__name__ == "blocked_collection"
    assert Path(function.__code__.co_filename).resolve() == BACKEND / "tools" / "test_guard" / "medmind_test_guard.py"


def test_the_plugin_assigns_nothing_onto_the_guard():
    tree = ast.parse(PLUGIN.read_text(encoding="utf-8"))

    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                assert not (isinstance(target, ast.Attribute) and getattr(target.value, "id", "") == "guard"), node.lineno


def test_the_plugin_never_calls_the_protected_check():
    calls = {
        node.func.attr
        for node in ast.walk(ast.parse(PLUGIN.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and getattr(node.func.value, "id", "") == "guard"
    }

    assert calls == {"evaluate_environment", "apply_offline_environment", "activate", "AmbiguousTestEnvironment"}


def test_the_shared_guard_is_active_in_this_run():
    assert guard._active is True


def test_the_root_conftest_did_not_load():
    root = BACKEND / "conftest.py"
    loaded = [name for name, module in list(sys.modules.items()) if getattr(module, "__file__", None) and Path(module.__file__).resolve() == root]

    assert loaded == []


# These pass made-up options to the plugin's checks. A real run without the flags is never tried,
# because if the check had a fault, that run would load the root conftest.


def _early_config(*, noconftest=False, confcutdir=None):
    return SimpleNamespace(known_args_namespace=SimpleNamespace(noconftest=noconftest, confcutdir=confcutdir))


@pytest.mark.parametrize("confcutdir", [None, str(BACKEND), str(BACKEND.parent)], ids=["none", "backend", "above"])
def test_the_plugin_refuses_a_setup_that_could_load_the_root_conftest(confcutdir):
    with pytest.raises(pytest.UsageError):
        plugin.pytest_load_initial_conftests(_early_config(confcutdir=confcutdir), None, [])


@pytest.mark.parametrize(
    "options",
    [{"noconftest": True}, {"confcutdir": str(BACKEND / "tests" / "st01")}],
    ids=["noconftest", "below-backend"],
)
def test_the_plugin_allows_a_setup_that_cannot_load_it(options):
    assert plugin.pytest_load_initial_conftests(_early_config(**options), None, []) is None


@pytest.mark.parametrize(
    "relative",
    [
        "tests/test_weekly_schema_and_migration.py",
        "tests/test_booking_concurrency_db.py",
        "tests/test_synthetic_db_offline.py",
        "tests/test_doctor_verification.py",
        "tests/test_weekly_outbound_calls.py",
    ],
)
def test_the_plugin_refuses_to_collect_blocked_files(relative):
    # Only the name is checked. The file itself isn't opened or imported.
    assert plugin.pytest_ignore_collect(BACKEND / relative, None) is True
    with pytest.raises(pytest.exit.Exception):
        plugin.pytest_collect_file(BACKEND / relative, None)


def test_the_plugin_lets_other_files_through():
    path = BACKEND / "tests" / "stage0_1" / "test_harness_integrity.py"

    assert plugin.pytest_ignore_collect(path, None) is None
    assert plugin.pytest_collect_file(path, None) is None
