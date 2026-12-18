"""The synthetic data_alignment dataset stays deterministic, consistent and fictional."""

import importlib.util
import json
from pathlib import Path

FOLDER = Path(__file__).resolve().parents[1] / "data_alignment_audit_synthetic"


def _load(name):
    spec = importlib.util.spec_from_file_location(f"synthetic_{name}", FOLDER / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_validator_passes():
    validator = _load("validate_synthetic")
    data, errors = validator.load()
    result, _ = validator.validate(data, errors, None)

    assert errors == []
    assert result.ok, [row["check"] for row in result.checks if row["result"] != "PASS"]


def test_the_files_match_the_generator():
    built = _load("generate_synthetic").build()

    assert len(built) == 21
    for name, rows in built.items():
        assert json.loads((FOLDER / name).read_text(encoding="utf-8")) == rows, name


def test_a_broken_reference_is_detected():
    validator = _load("validate_synthetic")
    data, errors = validator.load()
    data["hospital"]["working_hours"][0]["doctor_id"] = "00000000-0000-0000-0000-000000000000"

    result, _ = validator.validate(data, errors, None)

    assert not result.ok


def test_a_real_looking_contact_is_detected():
    validator = _load("validate_synthetic")
    data, errors = validator.load()
    data["clinic"]["provider"][0]["email"] = "someone@not-reserved.test"

    result, _ = validator.validate(data, errors, None)

    assert not result.ok


def test_a_lab_doctor_requirement_is_detected():
    validator = _load("validate_synthetic")
    data, errors = validator.load()
    data["lab"]["services"][0]["doctor_id"] = "00000000-0000-0000-0000-000000000000"

    result, _ = validator.validate(data, errors, None)

    assert not result.ok
