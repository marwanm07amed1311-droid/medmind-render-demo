"""The data registry stays consistent, matches the files on disk, and enforces its policies."""

import copy
import importlib.util
import json
from pathlib import Path

import pytest

FOLDER = Path(__file__).resolve().parents[1] / "data_registry"


def _module():
    spec = importlib.util.spec_from_file_location("validate_registry", FOLDER / "validate_registry.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


validator = _module()
REGISTRY = json.loads((FOLDER / "registry.json").read_text(encoding="utf-8"))


def _entry(dataset_id):
    return next(entry for entry in REGISTRY["datasets"] if entry["id"] == dataset_id)


def test_the_registry_is_valid():
    assert validator.validate_entries(REGISTRY) == []


def test_the_registry_matches_files_on_disk():
    assert validator.verify_disk(REGISTRY) == []


def test_the_template_has_every_required_field():
    template = json.loads((FOLDER / "dataset_template.json").read_text(encoding="utf-8"))

    assert set(template) == validator.REQUIRED
    assert template["approved_uses"] == ["retain_only"]


def _changed(dataset_id, change):
    registry = copy.deepcopy(REGISTRY)
    change(next(entry for entry in registry["datasets"] if entry["id"] == dataset_id))
    return validator.validate_entries(registry)


@pytest.mark.parametrize(
    "dataset_id, change",
    [
        pytest.param("DS-BACKUP-FULL", lambda e: e.update(approved_uses=["internal_reference"]), id="backup-beyond-retention"),
        pytest.param("DS-SQL-FULL-SCRIPT", lambda e: e.update(approved_uses=["public_search"]), id="patient-script-public"),
        pytest.param("DS-KB-PROVIDER", lambda e: e.update(approved_uses=["public_search"]), id="unverified-provider-public"),
        pytest.param("DS-KB-PROVIDER", lambda e: e.update(approved_uses=["test_fixture"]), id="real-data-as-test-fixture"),
        pytest.param("DS-ORIGINAL-ENV", lambda e: e.update(approved_uses=["internal_reference"]), id="credential-file-beyond-retention"),
        pytest.param("DS-KB-PROVIDER", lambda e: e.update(classification="unknown"), id="unknown-classification"),
        pytest.param("DS-KB-PROVIDER", lambda e: e.pop("provenance"), id="missing-provenance"),
        pytest.param("DS-KB-PROVIDER", lambda e: e.update(usage_restrictions=[]), id="missing-restrictions"),
        pytest.param("DS-KB-PROVIDER", lambda e: e.update(history=[]), id="missing-history"),
        pytest.param("DS-KB-PROVIDER", lambda e: e.update(purpose="contact person@example.com"), id="email-in-registry"),
        pytest.param("DS-KB-PROVIDER", lambda e: e.update(purpose="call 01012345678"), id="phone-in-registry"),
        pytest.param("DS-KB-PROVIDER", lambda e: e.update(purpose="postgresql://user:pass@host/db"), id="credential-url-in-registry"),
    ],
)
def test_policy_breaches_are_refused(dataset_id, change):
    assert _changed(dataset_id, change)


def test_duplicate_ids_are_refused():
    registry = copy.deepcopy(REGISTRY)
    registry["datasets"].append(copy.deepcopy(registry["datasets"][0]))

    assert validator.validate_entries(registry)


def test_a_changed_file_is_detected():
    registry = copy.deepcopy(REGISTRY)
    entry = next(item for item in registry["datasets"] if item["id"] == "DS-SYNTHETIC-JSON")
    entry["aggregate_sha256"] = "0" * 64

    assert validator.verify_disk(registry)


def test_owner_decisions_are_recorded():
    decisions = {item["topic"] for item in REGISTRY["owner_decisions"]}

    assert {"provider_visibility", "database_target", "existing_backups", "synthetic_concurrency"} <= decisions


def test_held_out_synthetic_files_stay_unreleased():
    entry = _entry("DS-DBLATEST-SYNTHETIC")

    assert entry["status"] == "classified_not_released"
    assert entry["approved_uses"] == ["retain_only"]


def test_every_restricted_dataset_is_retention_only():
    for entry in REGISTRY["datasets"]:
        if entry["classification"] in {"database_backup_restricted", "patient_clinical_restricted", "credential_bearing"}:
            assert entry["approved_uses"] == ["retain_only"], entry["id"]
