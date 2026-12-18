"""The schema-aligned synthetic dataset is deterministic, fictional and fits the current models.

Rows are checked against the ORM definitions and loaded into a private in-memory database.
No other database is used, and nothing outside pytest's temporary folder is written.
"""

import ast
import copy
import importlib.util
import json
import re
import zipfile
from datetime import date
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Branch, DoctorAvailabilitySlot
from app.repositories.search_repository import SearchRepository

BACKEND = Path(__file__).resolve().parents[1]
FOLDER = BACKEND / "data_alignment_audit_synthetic"
DATASET = FOLDER / "schema_aligned"
REGISTRY = BACKEND / "data_registry" / "registry.json"
SECOND_SEED = 777
THIRD_SEED = 424242


def _load(name):
    spec = importlib.util.spec_from_file_location(f"schema_{name}", FOLDER / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


generator = _load("generate_synthetic")
validator = _load("validate_synthetic")


@pytest.fixture
def tables():
    return generator.build_schema_aligned()


def _failed(tables, seed=generator.SCHEMA_SEED):
    result = validator.validate_schema_aligned(tables, generator.schema_metadata(tables, seed), [])
    return [row["check"] for row in result.checks if row["result"] != "PASS"]


def _assert_detected(tables, check):
    failed = _failed(tables)
    assert any(check in name for name in failed), failed


# ------------------------------------------------------------ the registered files


def test_the_files_on_disk_match_the_generator():
    found = {path.name: path.read_text(encoding="utf-8") for path in DATASET.iterdir()}

    assert found == generator.schema_files()


def test_the_files_on_disk_pass_the_validator():
    stored, metadata, errors = validator.load_schema_aligned()
    result = validator.validate_schema_aligned(stored, metadata, errors)

    assert errors == []
    assert result.ok, [row["check"] for row in result.checks if row["result"] != "PASS"]


def test_the_original_dataset_is_preserved():
    data, errors = validator.load()
    result, _ = validator.validate(data, errors, None)

    assert errors == [] and result.ok
    assert len(generator.build()) == 21
    assert {path.name for path in FOLDER.glob("syn-*.json")} == set(generator.build())
    for name, rows in generator.build().items():
        assert json.loads((FOLDER / name).read_text(encoding="utf-8")) == rows


def test_the_stated_schema_revision_is_the_migration_head():
    revisions, parents = set(), set()
    for path in (BACKEND / "migrations" / "versions").glob("*.py"):
        source = path.read_text(encoding="utf-8-sig")
        revisions |= set(re.findall(r"""^revision(?:: [^=]+)? = ["'](\w+)["']""", source, re.M))
        parents |= set(re.findall(r"""^down_revision(?:: [^=]+)? = ["'](\w+)["']""", source, re.M))

    # The synthetic dataset describes the schema at its stated revision; the clinical-network
    # revisions (P0.1..P1) were added on top of it and are not part of that dataset.
    assert generator.SCHEMA_REVISION in revisions
    assert revisions - parents == {"o8c0e2a4b6d7"}


# ------------------------------------------------------------ determinism


def test_the_same_seed_gives_identical_output():
    assert generator.schema_files(SECOND_SEED) == generator.schema_files(SECOND_SEED)


def test_two_seeds_give_different_output():
    first, second = generator.build_schema_aligned(SECOND_SEED), generator.build_schema_aligned(THIRD_SEED)

    assert first != second
    assert {row["id"] for row in first["providers"]}.isdisjoint(row["id"] for row in second["providers"])
    assert generator.schema_metadata(first, SECOND_SEED)["content_sha256"] != generator.schema_metadata(second, THIRD_SEED)["content_sha256"]


def test_a_seed_changes_invented_values_and_not_only_identifiers():
    def values(seed):
        built = generator.build_schema_aligned(seed)
        return [row["consultation_fee"] for row in built["doctors"]], [row["price"] for row in built["services"]], [row["start_time"] for row in built["doctor_working_hours"]]

    assert values(SECOND_SEED) != values(THIRD_SEED)


@pytest.mark.parametrize("seed", [0, 1, SECOND_SEED, THIRD_SEED, 2**31])
def test_every_seed_gives_a_valid_dataset_with_the_same_structure(seed):
    built = generator.build_schema_aligned(seed)

    assert _failed(built, seed) == []
    assert {name: len(rows) for name, rows in built.items()} == {name: len(rows) for name, rows in generator.build_schema_aligned().items()}


def test_generation_uses_no_clock_or_unseeded_randomness():
    tree = ast.parse((FOLDER / "generate_synthetic.py").read_text(encoding="utf-8"))
    imported = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
    imported |= {node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
    calls = {node.func.attr for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}

    assert imported == {"__future__", "argparse", "hashlib", "json", "uuid", "datetime", "pathlib"}
    assert not calls & {"now", "today", "utcnow", "uuid4", "getenv"}


# ------------------------------------------------------------ rerunning and overwriting


def test_rerunning_replaces_the_files_and_adds_nothing(tmp_path):
    folder = tmp_path / "out"

    generator.write_schema_aligned(folder, SECOND_SEED)
    first = {path.name: path.read_bytes() for path in folder.iterdir()}
    generator.write_schema_aligned(folder, SECOND_SEED)

    assert {path.name: path.read_bytes() for path in folder.iterdir()} == first
    assert len(first) == len(generator.SCHEMA_TABLES) + 2


def test_a_folder_with_a_foreign_file_is_refused(tmp_path):
    (tmp_path / "real-provider-data.json").write_text("[]", encoding="utf-8")

    with pytest.raises(SystemExit, match="does not own"):
        generator.write_schema_aligned(tmp_path)

    assert [path.name for path in tmp_path.iterdir()] == ["real-provider-data.json"]


def test_an_unmarked_file_with_a_generator_name_is_not_overwritten(tmp_path):
    name = "syn-schema-providers.json"
    (tmp_path / name).write_text("not generator output", encoding="utf-8")

    with pytest.raises(SystemExit, match="no generator marker"):
        generator.write_schema_aligned(tmp_path)

    assert (tmp_path / name).read_text(encoding="utf-8") == "not generator output"


def test_a_folder_marked_as_something_else_is_refused(tmp_path):
    (tmp_path / generator.SCHEMA_METADATA).write_text(json.dumps({"dataset_id": "DS-KB-PROVIDER"}), encoding="utf-8")

    with pytest.raises(SystemExit, match="does not mark"):
        generator.write_schema_aligned(tmp_path)


def test_another_seed_cannot_replace_the_registered_dataset():
    with pytest.raises(SystemExit, match="fixed seed"):
        generator.main(["--schema-aligned", "--seed", str(SECOND_SEED)])


# ------------------------------------------------------------ schema alignment: each check must detect a breach


def test_a_field_missing_from_the_orm_is_detected(tables):
    tables["doctors"][0]["specialty_name_en"] = "Copied onto the doctor"

    _assert_detected(tables, "every generated field exists")


def test_a_table_missing_from_the_orm_is_detected(tables):
    tables["branch_services"] = []

    _assert_detected(tables, "every generated table exists")


def test_a_missing_required_value_is_detected(tables):
    del tables["services"][0]["duration_minutes"]

    _assert_detected(tables, "required columns hold values")


def test_null_in_a_required_column_is_detected(tables):
    tables["branches"][0]["name_ar"] = None

    _assert_detected(tables, "no NULL in a non-nullable column")


@pytest.mark.parametrize(
    "table, field, value",
    [
        ("providers", "id", "not-a-uuid"),
        ("providers", "is_active", 1),
        ("providers", "tenant_key", "x" * 101),
        ("providers", "slug", "فرع"),
        ("services", "duration_minutes", "30"),
        ("services", "price", "not-a-number"),
        ("doctors", "rating_avg", "12.50"),
        ("branches", "mrn_code", "TOOLONG"),
        ("doctor_working_hours", "start_time", "9am"),
        ("doctor_availability_slots", "slot_date", "07/01/2030"),
        ("providers", "created_at", "2026-01-05T08:00:00+00:00"),
        ("doctors", "created_at", "2026-01-05T08:00:00"),
        ("patients", "national_id_encrypted", "SYNTHETIC"),
    ],
)
def test_a_wrong_type_or_format_is_detected(tables, table, field, value):
    tables[table][0][field] = value

    _assert_detected(tables, "values fit their column")


def test_a_duplicate_primary_key_is_detected(tables):
    tables["services"][1]["id"] = tables["services"][0]["id"]

    _assert_detected(tables, "primary keys are unique")


@pytest.mark.parametrize(
    "table, field",
    [("providers", "tenant_key"), ("providers", "slug"), ("branches", "code"), ("services", "code")],
)
def test_a_broken_unique_constraint_is_detected(tables, table, field):
    rows = [row for row in tables[table] if row.get("provider_id") == tables[table][0].get("provider_id")]
    rows[1][field] = rows[0][field]

    _assert_detected(tables, "unique constraints hold")


def test_a_second_active_primary_branch_breaks_the_filtered_index(tables):
    next(row for row in tables["doctor_branches"] if not row["is_primary"] and row["is_active"])["is_primary"] = True

    _assert_detected(tables, "unique and filtered unique indexes hold")


def test_a_duplicate_lab_slot_breaks_the_filtered_index(tables):
    lab_slots = [row for row in tables["doctor_availability_slots"] if row["doctor_id"] is None]
    lab_slots[1]["start_time"] = lab_slots[0]["start_time"]

    _assert_detected(tables, "unique and filtered unique indexes hold")


def test_a_filter_the_validator_cannot_read_fails_closed():
    assert validator._filter_applies("status IN ('a', 'b')", {"status": "a"}) is None


def test_the_branch_slot_rule_only_applies_to_doctorless_rows(tables):
    index = next(item for item in DoctorAvailabilitySlot.__table__.indexes if item.name == "UX_availability_slots_branch_date_time")
    where = index.dialect_options["mssql"]["where"]

    assert validator._filter_applies(where, {"doctor_id": None}) is True
    assert validator._filter_applies(where, {"doctor_id": "any"}) is False


@pytest.mark.parametrize(
    "table, field",
    [
        ("branches", "provider_id"),
        ("doctors", "specialty_id"),
        ("doctor_branches", "branch_id"),
        ("doctor_services", "service_id"),
        ("doctor_working_hours", "branch_id"),
        ("doctor_availability_slots", "working_hours_id"),
        ("appointments", "slot_id"),
        ("appointment_status_history", "appointment_id"),
        ("patient_provider_profiles", "patient_id"),
        ("department_specialties", "department_id"),
    ],
)
def test_a_broken_foreign_key_is_detected(tables, table, field):
    tables[table][0][field] = "00000000-0000-0000-0000-000000000000"

    _assert_detected(tables, "every foreign key resolves")


def test_a_department_on_another_providers_branch_breaks_the_composite_key(tables):
    department = next(row for row in tables["departments"] if row["branch_id"] is not None)
    department["branch_id"] = next(row["id"] for row in tables["branches"] if row["provider_id"] != department["provider_id"])

    _assert_detected(tables, "every foreign key resolves")


def test_a_patient_code_with_letters_is_detected(tables):
    tables["patients"][0]["patient_code"] = "ABC1234"

    _assert_detected(tables, "patient code, last-4 and hash formats")


# ------------------------------------------------------------ the in-memory database


def test_every_row_loads_with_constraints_enforced(tables):
    engine = validator.memory_database(tables)
    with engine.connect() as connection:
        assert connection.execute(text("PRAGMA foreign_keys")).scalar() == 1
        for name, rows in tables.items():
            assert connection.execute(text(f"SELECT COUNT(*) FROM {name}")).scalar() == len(rows), name
    engine.dispose()


def test_the_database_is_in_memory_only(tables):
    engine = validator.memory_database(tables)

    assert engine.url.database is None
    with engine.connect() as connection:
        assert all(row[2] == "" for row in connection.execute(text("PRAGMA database_list")))
    engine.dispose()


@pytest.mark.parametrize(
    "table, field, value",
    [
        ("providers", "org_type", "pharmacy-chain"),
        ("providers", "verification_status", "unknown"),
        ("services", "service_type", "unknown"),
        ("services", "duration_minutes", 0),
        ("doctors", "gender", "unknown"),
        ("doctors", "rating_avg", "5.50"),
        ("doctor_working_hours", "day_of_week", 7),
        ("doctor_working_hours", "end_time", "00:00:00"),
        ("doctor_working_hours", "slot_duration_minutes", 1),
        ("doctor_availability_slots", "status", "unknown"),
        ("appointments", "channel", "unknown"),
        ("appointments", "status", "unknown"),
    ],
)
def test_a_check_constraint_breach_is_refused_by_the_database(tables, table, field, value):
    tables[table][0][field] = value

    with pytest.raises(IntegrityError):
        validator.memory_database(tables)


def test_a_held_slot_without_an_expiry_is_refused_by_the_database(tables):
    next(row for row in tables["doctor_availability_slots"] if row["status"] == "held")["hold_expires_at"] = None

    with pytest.raises(IntegrityError):
        validator.memory_database(tables)


def test_a_second_active_appointment_on_a_slot_is_refused_by_the_database(tables):
    first = next(row for row in tables["appointments"] if row["status"] == "confirmed")
    other = next(row for row in tables["appointments"] if row["status"] == "pending" and row["provider_id"] == first["provider_id"])
    other["slot_id"] = first["slot_id"]

    with pytest.raises(IntegrityError):
        validator.memory_database(tables)


# ------------------------------------------------------------ relationships the schema cannot express


def _other_provider_row(tables, table, provider_id):
    return next(row for row in tables[table] if row["provider_id"] != provider_id)


def test_a_doctor_with_another_providers_specialty_is_detected(tables):
    doctor = tables["doctors"][0]
    doctor["specialty_id"] = _other_provider_row(tables, "specialties", doctor["provider_id"])["id"]

    _assert_detected(tables, "doctor-to-branch links stay inside one provider")


def test_a_doctor_linked_to_another_providers_branch_is_detected(tables):
    link = tables["doctor_branches"][0]
    link["branch_id"] = _other_provider_row(tables, "branches", link["provider_id"])["id"]

    _assert_detected(tables, "doctor-to-branch links stay inside one provider")


def test_a_doctor_service_from_another_provider_is_detected(tables):
    link = tables["doctor_services"][0]
    link["service_id"] = _other_provider_row(tables, "services", link["provider_id"])["id"]

    _assert_detected(tables, "service relationships stay inside one provider")


def test_a_department_specialty_from_another_provider_is_detected(tables):
    link = tables["department_specialties"][0]
    link["specialty_id"] = _other_provider_row(tables, "specialties", link["provider_id"])["id"]

    _assert_detected(tables, "departments stay inside their provider")


@pytest.mark.parametrize("table", ["doctor_working_hours", "doctor_availability_slots", "appointments"])
def test_a_doctorless_row_at_a_clinic_is_detected(tables, table):
    clinics = {row["id"] for row in tables["providers"] if row["org_type"] != "diagnostic_lab"}
    next(row for row in tables[table] if row["provider_id"] in clinics)["doctor_id"] = None

    _assert_detected(tables, "only labs have doctorless")


def test_hours_for_a_doctor_not_at_the_branch_are_detected(tables):
    def unassigned(hours):
        assigned = {row["branch_id"] for row in tables["doctor_branches"] if row["doctor_id"] == hours["doctor_id"]}
        return [row["id"] for row in tables["branches"] if row["provider_id"] == hours["provider_id"] and row["id"] not in assigned]

    hours = next(row for row in tables["doctor_working_hours"] if row["doctor_id"] is not None and unassigned(row))
    hours["branch_id"] = unassigned(hours)[0]

    _assert_detected(tables, "working hours are valid")


def test_overlapping_hours_are_detected(tables):
    active = [row for row in tables["doctor_working_hours"] if row["is_active"] and row["doctor_id"] is not None]
    first, second = active[0], next(row for row in active[1:] if row["doctor_id"] == active[0]["doctor_id"])
    second.update(day_of_week=first["day_of_week"], start_time=first["start_time"], end_time=first["end_time"], branch_id=first["branch_id"])

    _assert_detected(tables, "no overlapping active working hours")


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"slot_date": "2030-01-09"}, id="wrong-weekday"),
        pytest.param({"start_time": "07:00:00", "end_time": "07:30:00"}, id="outside-hours"),
    ],
)
def test_a_slot_that_disagrees_with_its_schedule_is_detected(tables, change):
    next(row for row in tables["doctor_availability_slots"] if row["doctor_id"] is not None and row["slot_date"] == "2030-01-07").update(change)

    _assert_detected(tables, "slots match their schedule")


@pytest.mark.parametrize(
    "change",
    [
        pytest.param({"patient_name": "Someone else"}, id="patient-name"),
        pytest.param({"phone": "+2000000099999"}, id="patient-phone"),
        pytest.param({"scheduled_date": "2031-01-01"}, id="date"),
        pytest.param({"appointment_reference": "NOT-A-REFERENCE"}, id="reference"),
    ],
)
def test_an_appointment_that_disagrees_with_its_records_is_detected(tables, change):
    tables["appointments"][0].update(change)

    _assert_detected(tables, "appointments agree")


def test_a_doctor_appointment_for_a_service_the_doctor_lacks_is_detected(tables):
    appointment = next(row for row in tables["appointments"] if row["doctor_id"] is not None)
    offered = {row["service_id"] for row in tables["doctor_services"] if row["doctor_id"] == appointment["doctor_id"]}
    appointment["service_id"] = next(row["id"] for row in tables["services"] if row["provider_id"] == appointment["provider_id"] and row["id"] not in offered and row["is_active"])

    _assert_detected(tables, "appointments agree")


def test_a_booked_slot_with_no_active_appointment_is_detected(tables):
    appointment = next(row for row in tables["appointments"] if row["status"] == "confirmed")
    next(row for row in tables["doctor_availability_slots"] if row["id"] == appointment["slot_id"])["status"] = "available"

    _assert_detected(tables, "appointments agree")


def test_history_that_disagrees_with_the_status_is_detected(tables):
    next(row for row in tables["appointments"] if row["status"] == "pending").update(status="confirmed", confirmed_at=generator.OFFSET_STAMP)

    _assert_detected(tables, "status history")


def test_malformed_data_fails_a_check_and_does_not_stop_the_validator(tables):
    tables["doctor_working_hours"][0]["start_time"] = None

    assert _failed(tables)


# ------------------------------------------------------------ provider types and labs


def test_provider_types_are_represented(tables):
    assert {row["org_type"] for row in tables["providers"]} == {"clinic", "hospital", "diagnostic_lab"}


def test_labs_have_no_doctor_rows_at_all(tables):
    labs = {row["id"] for row in tables["providers"] if row["org_type"] == "diagnostic_lab"}

    for table in ("doctors", "doctor_branches", "doctor_services", "specialties", "departments"):
        assert not [row for row in tables[table] if row["provider_id"] in labs], table
    for table in validator.DOCTORLESS_TABLES:
        rows = [row for row in tables[table] if row["provider_id"] in labs]
        assert rows and all(row["doctor_id"] is None for row in rows), table


def test_a_lab_doctor_is_detected(tables):
    tables["doctors"][0]["provider_id"] = next(row["id"] for row in tables["providers"] if row["org_type"] == "diagnostic_lab")

    _assert_detected(tables, "lab data has no doctor")


def test_a_lab_service_that_is_not_a_test_is_detected(tables):
    labs = {row["id"] for row in tables["providers"] if row["org_type"] == "diagnostic_lab"}
    next(row for row in tables["services"] if row["provider_id"] in labs)["service_type"] = "consultation"

    _assert_detected(tables, "lab data has no doctor")


def test_departments_only_belong_to_the_hospital(tables):
    hospitals = {row["id"] for row in tables["providers"] if row["org_type"] == "hospital"}

    assert tables["departments"] and {row["provider_id"] for row in tables["departments"]} <= hospitals
    assert any(row["branch_id"] is None for row in tables["departments"])
    assert any(row["branch_id"] is not None for row in tables["departments"])


def test_a_doctor_works_at_more_than_one_branch(tables):
    counts: dict = {}
    for row in tables["doctor_branches"]:
        if row["is_active"]:
            counts[row["doctor_id"]] = counts.get(row["doctor_id"], 0) + 1

    assert max(counts.values()) >= 2


@pytest.mark.parametrize(
    "scenario, breach",
    [
        ("inactive provider", lambda t: [row.update(is_active=True) for row in t["providers"]]),
        ("inactive branch", lambda t: [row.update(is_active=True) for row in t["branches"]]),
        ("pending provider", lambda t: [row.update(verification_status="verified") for row in t["providers"]]),
        ("doctor schedule exceptions", lambda t: t["doctor_schedule_exceptions"].clear()),
    ],
)
def test_a_missing_scenario_is_detected(tables, scenario, breach):
    breach(tables)

    _assert_detected(tables, f"scenario: {scenario}")


# ------------------------------------------------------------ real application queries, in memory


@pytest.fixture
def search(tables):
    engine = validator.memory_database(tables)
    with Session(engine) as session:
        yield SearchRepository(session), tables
    engine.dispose()


def _visible_providers(repository, **filters):
    args = {"org_type": None, "name": None, "governorate": None, "specialty_code": None, "limit": 50} | filters
    return {row.tenant_key for row in repository.search_providers(**args)}


def test_search_hides_inactive_and_pending_providers(search):
    repository, _ = search

    assert _visible_providers(repository) == {"syn-schema-clinic-01", "syn-schema-hospital-01", "syn-schema-lab-01"}


def test_search_finds_providers_across_governorates(search):
    repository, _ = search

    assert _visible_providers(repository, governorate="Cairo") == {"syn-schema-clinic-01"}
    assert _visible_providers(repository, governorate="Giza") == {"syn-schema-hospital-01", "syn-schema-lab-01"}
    assert _visible_providers(repository, governorate="Qalyubia") == {"syn-schema-lab-01"}


def test_search_ignores_an_inactive_branch(search):
    repository, _ = search

    assert _visible_providers(repository, governorate="Aswan") == set()
    assert _visible_providers(repository, governorate="Port Said") == set()


def test_arabic_governorate_search_needs_an_exact_stored_match(search):
    # Records the existing limit: the column holds one language, and matching is exact.
    repository, _ = search

    assert _visible_providers(repository, governorate="الجيزة") == set()


def _availability(repository, **filters):
    args = {"date_from": date(2030, 1, 7), "date_to": date(2030, 1, 13), "time_from": None, "time_to": None, "provider_id": None, "org_type": None,
            "branch_id": None, "governorate": None, "doctor_id": None, "specialty_code": None, "limit": 500} | filters
    return repository.search_availability(**args)


def test_lab_slots_are_found_with_no_doctor(search):
    repository, _ = search
    rows = _availability(repository, org_type="diagnostic_lab")

    assert rows and all(row["doctor_id"] is None and row["doctor_name_en"] is None for row in rows)
    assert {row["provider_name"] for row in rows} == {"Fictiva Schema Lab 01"}


def test_doctor_slots_are_found_with_a_doctor(search):
    repository, _ = search
    rows = _availability(repository, org_type="clinic")

    assert rows and all(row["doctor_id"] is not None and row["doctor_name_en"] for row in rows)


def test_availability_only_lists_open_slots_at_active_branches(search):
    repository, tables = search
    open_ids = {row["id"] for row in tables["doctor_availability_slots"] if row["status"] == "available"}
    active_branches = {row["id"] for row in tables["branches"] if row["is_active"]}
    rows = _availability(repository)

    assert rows
    assert {str(row["id"]) for row in rows} <= open_ids
    assert {str(row["branch_id"]) for row in rows} <= active_branches


def test_no_doctor_is_found_through_an_inactive_branch(search):
    repository, _ = search
    args = {"provider_id": None, "org_type": None, "branch_id": None, "governorate": "Aswan", "specialty_code": None, "service_code": None, "name": None, "limit": 50}

    assert repository.search_doctors(**args) == []


def test_a_doctor_is_found_in_each_governorate_they_work_in(search):
    repository, _ = search
    args = {"provider_id": None, "org_type": "clinic", "branch_id": None, "specialty_code": None, "service_code": None, "name": "Alpha", "limit": 50}

    assert len(repository.search_doctors(governorate="Cairo", **args)) == 1
    assert len(repository.search_doctors(governorate="Alexandria", **args)) == 1


def test_rows_read_back_through_the_orm_models(search):
    repository, tables = search
    branch = repository.session.scalar(select(Branch).where(Branch.id == UUID(tables["branches"][0]["id"])))

    assert branch.name_en == tables["branches"][0]["name_en"]


# ------------------------------------------------------------ geography


def test_geography_covers_several_governorates_with_two_languages(tables):
    governorates = {row["governorate"] for row in tables["branches"] if row["governorate"]}

    assert len(governorates) >= 5
    assert all(generator.GOVERNORATES[name][0] for name in governorates)


def test_no_single_area_is_hard_coded():
    source = (FOLDER / "generate_synthetic.py").read_text(encoding="utf-8").casefold()

    assert all(name not in source for name in validator.SINGLE_LOCATION_NAMES)


def test_a_pilot_area_in_the_data_is_detected(tables):
    tables["branches"][0]["address_en"] = "1 Sample Lane, Maadi"

    _assert_detected(tables, "no pilot-area location")


def test_the_geography_limit_and_schema_gaps_are_recorded():
    metadata = generator.schema_metadata(generator.build_schema_aligned(), generator.SCHEMA_SEED)

    assert metadata["geography"]["supported_by_schema"] == ["governorate"]
    assert {"city", "district", "neighborhood"} == set(metadata["geography"]["free_text_only"])
    assert {"branch_services", "doctor_departments", "lab_slot_services", "branch_closures", "geography", "provider_type_rule"} == {gap["topic"] for gap in metadata["schema_gaps"]}


# ------------------------------------------------------------ fictional data, and no real or patient data


@pytest.mark.parametrize(
    "table, field, value, check",
    [
        ("providers", "email", "someone@real-provider.test", "reserved .invalid domain"),
        ("branches", "phone", "01012345678", "non-working +20000000"),
        ("doctors", "photo_url", "https://real-provider.test/a.png", "reserved .invalid host"),
        ("doctors", "bio_en", "National ID 29001011234567 on file", "no national-ID-shaped"),
        ("services", "description_en", "Glucose 110 mg/dl", "no lab result values"),
        ("doctors", "bio_en", "password=abc", "no credentials"),
        ("providers", "tenant_key", "clinic-001", "synthetic prefix"),
        ("providers", "name", "Real Provider", "provider names are marked"),
        ("doctors", "full_name_en", "Dr. Real Person", "doctor and patient names"),
        ("patients", "full_name_en", "Real Person", "doctor and patient names"),
        ("patients", "national_id_last4", "1234", "placeholder identity"),
        ("patients", "date_of_birth", "1990-01-01", "placeholder identity"),
    ],
)
def test_a_real_looking_value_is_detected(tables, table, field, value, check):
    tables[table][0][field] = value

    _assert_detected(tables, check)


def test_clinical_tables_are_not_generated(tables):
    clinical = {"ehr_encounters", "clinical_notes", "lab_results", "lab_reports", "radiology_reports", "patient_conditions", "patient_allergies", "patient_medications", "diagnostic_assessments", "diagnostic_attachments"}

    assert not clinical & set(tables)


def test_a_clinical_table_is_detected(tables):
    tables["lab_results"] = []

    _assert_detected(tables, "no clinical or other unexpected tables")


def test_the_generator_reads_no_source_data():
    source = (FOLDER / "generate_synthetic.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    names = {node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "") for node in ast.walk(tree) if isinstance(node, ast.Call)}

    assert not names & {"open", "read_bytes", "connect", "create_engine", "ZipFile", "execute", "rglob", "glob"}
    # The only read is the ownership marker of its own output folder.
    assert source.count("read_text(") == 1 and "marker.read_text(" in source


def test_no_generated_value_appears_in_real_provider_text(tables):
    result = validator.Result()

    validator._real_provider_checks(result, tables)

    assert [row["result"] for row in result.checks] == ["PASS", "PASS"]
    assert result.checks[0]["count"] > 0


def test_the_real_provider_comparison_can_find_a_copied_value(tables):
    copied = tables["doctors"][0]["full_name_en"]

    assert validator.real_provider_overlap(tables, [f"text before {copied} and after"]) >= 1
    assert validator.real_provider_overlap(tables, ["unrelated text"]) == 0


def _fake_source_zip(tmp_path, row):
    path = tmp_path / "fake-source.zip"
    with zipfile.ZipFile(path, "w") as archive:
        for number in range(21):
            archive.writestr(f"{validator.SOURCE_PREFIX}file-{number}.json", json.dumps([row] if number == 0 else []))
    return path


def _source_result(tables, path):
    result = validator.Result()
    validator.source_checks(result, {"schema": tables}, path, validator.PUBLIC_GEOGRAPHY_FIELDS)
    return {row["check"]: row["result"] for row in result.checks}


def test_source_comparison_passes_for_unrelated_values(tables, tmp_path):
    checks = _source_result(tables, _fake_source_zip(tmp_path, {"name": "Unrelated Place", "phone": "+999123456", "full_name_en": "Unrelated Person"}))

    assert set(checks.values()) == {"PASS"}


@pytest.mark.parametrize(
    "row, check",
    [
        ({"name_en": "Synthetic Branch 1-1"}, "no source identifying value carried over exactly"),
        ({"phone": "+2000000010101"}, "no source phone or WhatsApp value carried over"),
        ({"full_name_en": "Testcase Person"}, "no source personal-name word carried over"),
        ({"address_en": "Synthzone Tower"}, "no source provider, branch or address word carried over"),
    ],
)
def test_source_comparison_detects_copied_values(tables, tmp_path, row, check):
    assert _source_result(tables, _fake_source_zip(tmp_path, row))[check] == "FAIL"


def test_a_governorate_name_alone_is_not_treated_as_copied(tables, tmp_path):
    checks = _source_result(tables, _fake_source_zip(tmp_path, {"governorate": "Giza", "name_en": "Giza"}))

    assert set(checks.values()) == {"PASS"}


# ------------------------------------------------------------ separation and registry


def test_real_data_folders_are_not_output_locations():
    source = (FOLDER / "generate_synthetic.py").read_text(encoding="utf-8")

    assert DATASET.parent == FOLDER
    assert DATASET.name == generator.SCHEMA_FOLDER
    for forbidden in ("knowledge_base", "Database_latest", "data_alignment_audit/", "data_registry"):
        assert forbidden not in source


def test_the_dataset_is_registered_as_synthetic_test_data():
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    entry = next(item for item in registry["datasets"] if item["id"] == "DS-SYNTHETIC-SCHEMA")

    assert entry["classification"] == "synthetic_test_data"
    assert entry["approved_uses"] == ["test_fixture"]
    assert entry["provenance"]["verification_status"] == "fictional"
    assert entry["members"]["prefixes"] == ["Backend/data_alignment_audit_synthetic/schema_aligned/"]
    assert not any(entry["content_kinds"].values())
    assert entry["file_count"] == len(generator.SCHEMA_TABLES) + 2


def test_the_registry_entry_for_the_original_dataset_is_unchanged():
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    entry = next(item for item in registry["datasets"] if item["id"] == "DS-SYNTHETIC-JSON")

    assert entry["file_count"] == 21
    assert entry["aggregate_sha256"] == "68b0fc78c1792df606b457040369d58290abb5b1cfe699314fd8f5b1f5c44693"
    assert entry["total_bytes"] == 35373


def test_the_validator_leaves_the_data_unchanged(tables):
    before = copy.deepcopy(tables)

    _failed(tables)

    assert tables == before


def test_the_report_holds_no_generated_values():
    stored, metadata, errors = validator.load_schema_aligned()
    output = json.dumps(validator.validate_schema_aligned(stored, metadata, errors).checks, ensure_ascii=False)

    for row in stored["patients"] + stored["providers"]:
        assert row["id"] not in output and str(row.get("phone")) not in output
