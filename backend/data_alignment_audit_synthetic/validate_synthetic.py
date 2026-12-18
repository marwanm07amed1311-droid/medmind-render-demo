"""Offline validation of the data_alignment_audit_synthetic dataset.

Output holds structural counts and outcomes only. It never contains source values.

Usage:
  python validate_synthetic.py [--json OUT.json] [--source-zip BASELINE.zip]

--source-zip adds carry-over checks against the excluded source files, read in memory.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import zipfile
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
KINDS = {"clinic": "clinic-001", "hospital": "hospital-001", "lab": "lab-001"}
ORG_TYPES = {"clinic": "clinic", "hospital": "hospital", "lab": "diagnostic_lab"}
TENANT_KEYS = {"clinic": "syn-clinic-001", "hospital": "syn-hospital-001", "lab": "syn-lab-001"}
TABLES = ("provider", "branches", "doctors", "services", "specialties", "working_hours", "rag")
SOURCE_PREFIX = "Graduation-Project-release/Backend/data_alignment_audit/"
REQUIRED = {
    "provider": {"id", "tenant_key", "name", "slug", "org_type", "verification_status", "default_language", "timezone", "currency_code", "phone", "email", "address", "is_active"},
    "branches": {"id", "provider_id", "code", "name_ar", "name_en", "address_ar", "address_en", "governorate", "timezone", "phone", "whatsapp", "is_active"},
    "doctors": {"id", "provider_id", "specialty_id", "specialty_name_ar", "specialty_name_en", "full_name_ar", "full_name_en", "gender", "consultation_fee", "experience_years", "rating_avg", "review_count", "verification_status", "accepting_new_patients", "is_active"},
    "services": {"id", "provider_id", "code", "name_ar", "name_en", "service_type", "duration_minutes", "price", "requires_preparation", "preparation_instructions_ar", "preparation_instructions_en", "is_active"},
    "specialties": {"id", "provider_id", "code", "name_ar", "name_en", "description_ar", "description_en", "is_active"},
    "working_hours": {"id", "provider_id", "doctor_id", "branch_id", "day_of_week", "start_time", "end_time", "slot_duration_minutes", "is_active", "created_at", "updated_at"},
    "rag": {"point_id", "tenant_id", "category", "title", "source_url", "chunk_id", "content"},
}
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
SECRET_RE = re.compile(r"(?i)(password|passwd|pwd|secret|api_?key|token)\s*[:=]|[a-z][a-z0-9+]*://[^\s/:@]+:[^\s/@]+@|sk-[A-Za-z0-9_-]{16,}|eyJ[A-Za-z0-9_-]{15,}\.|\$2[aby]\$\d\d\$")
URL_RE = re.compile(r"[a-z][a-z0-9+]*://([^/\s\"]+)", re.I)
EMAIL_RE = re.compile(r"[\w.+-]+@([\w-]+(?:\.[\w-]+)+)")
NATIONAL_ID_RE = re.compile(r"(?<!\d)[23]\d{13}(?!\d)")
MEDICAL_VALUE_RE = re.compile(r"(?i)\b\d+(\.\d+)?\s?(mg/dl|mmol/l|g/dl|u/l|iu/l)\b")
# Values shared by design: enums and settings that identify nobody.
SHARED_ENUMS = {"true", "false", "none", "verified", "ar", "egp", "africa/cairo", "clinic", "hospital", "diagnostic_lab",
                "consultation", "surgery", "diagnostic", "female", "male", "clinic_info", "hospital_info", "lab_info",
                "services", "policies", "test_instructions", "home_sampling"}
PERSONAL_FIELDS = {"full_name_ar", "full_name_en"}
IDENTIFYING_FIELDS = {"name", "slug", "tenant_key", "tenant_id", "email", "phone", "whatsapp", "address", "name_ar", "name_en", "address_ar", "address_en", "governorate", "code", "source_url", "chunk_id", "title", "content", "description_ar", "description_en", "preparation_instructions_ar", "preparation_instructions_en", "specialty_name_ar", "specialty_name_en"} | PERSONAL_FIELDS
GENERIC_TOKENS = {"dr", "the", "and", "for", "branch", "clinic", "hospital", "lab", "laboratory", "demo"}


class Result:
    def __init__(self) -> None:
        self.checks: list[dict] = []

    def add(self, name: str, passed: bool, count: int | None = None, note: str | None = None) -> None:
        row: dict = {"check": name, "result": "PASS" if passed else "FAIL"}
        if count is not None:
            row["count"] = count
        if note:
            row["note"] = note
        self.checks.append(row)

    @property
    def ok(self) -> bool:
        return all(row["result"] == "PASS" for row in self.checks)


def load() -> tuple[dict, list[str]]:
    data: dict = {}
    errors: list[str] = []
    for kind, prefix in KINDS.items():
        data[kind] = {}
        for table in TABLES:
            path = FOLDER / f"syn-{prefix}-{table}.json"
            try:
                data[kind][table] = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                data[kind][table] = []
                errors.append(path.name)
    return data, errors


def strings(value):
    if isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)
    elif isinstance(value, str):
        yield value


def leaf_pairs(value, key=None):
    if isinstance(value, dict):
        for name, item in value.items():
            yield from leaf_pairs(item, name)
    elif isinstance(value, list):
        for item in value:
            yield from leaf_pairs(item, key)
    elif isinstance(value, str):
        yield key, value


def tokens(text: str) -> set[str]:
    return {token.lower() for token in re.findall(r"[^\W\d_]{3,}", text)} - GENERIC_TOKENS


def source_checks(result: Result, data: dict, zip_path: Path, ignored_fields: frozenset[str] = frozenset()) -> None:
    source_values: set[str] = set()
    source_digits: set[str] = set()
    source_ids: set[str] = set()
    personal_tokens: set[str] = set()
    identifying_tokens: set[str] = set()
    files = 0
    with zipfile.ZipFile(zip_path) as archive:
        for name in archive.namelist():
            if not name.startswith(SOURCE_PREFIX) or name.endswith("/"):
                continue
            files += 1
            rows = json.loads(archive.read(name).decode("utf-8-sig"))
            for key, value in leaf_pairs(rows):
                if value.casefold() in SHARED_ENUMS:
                    continue
                if UUID_RE.match(value.lower()):
                    source_ids.add(value.lower())
                    continue
                if key in IDENTIFYING_FIELDS:
                    source_values.add(value.casefold())
                    digits = re.sub(r"\D", "", value)
                    if key in {"phone", "whatsapp"} and digits:
                        source_digits.add(digits)
                    if key in PERSONAL_FIELDS:
                        personal_tokens |= tokens(value)
                    elif key in {"name", "slug", "name_ar", "name_en", "address", "address_ar", "address_en"}:
                        identifying_tokens |= tokens(value)
    syn_pairs = [pair for kind in data.values() for rows in kind.values() for pair in leaf_pairs(rows) if pair[0] not in ignored_fields]
    syn_text = "\n".join(value for _, value in syn_pairs)
    result.add("source files read in memory", files == 21, files)
    exact = sum(1 for key, value in syn_pairs if value.casefold() in source_values)
    result.add("no source identifying value carried over exactly", exact == 0, exact)
    ids = sum(1 for _, value in syn_pairs if value.lower() in source_ids)
    result.add("no source identifier carried over", ids == 0, ids)
    # Compared per value: joining all digits would create false matches across fields.
    syn_digit_values = [re.sub(r"\D", "", value) for _, value in syn_pairs]
    contact = sum(1 for digits in source_digits if any(digits in candidate for candidate in syn_digit_values))
    result.add("no source phone or WhatsApp value carried over", contact == 0, contact)
    # Enum fields such as timezone and service_type share vocabulary by design.
    syn_tokens = set().union(*(tokens(value) for key, value in syn_pairs if key in IDENTIFYING_FIELDS))
    person = len(syn_tokens & personal_tokens)
    result.add("no source personal-name word carried over", person == 0, person)
    identifying = len(syn_tokens & identifying_tokens)
    result.add("no source provider, branch or address word carried over", identifying == 0, identifying, "Word-level comparison; generic words such as branch or clinic are ignored.")
    long_runs = 0
    for source in source_values:
        if len(source) >= 25 and source in syn_text.casefold():
            long_runs += 1
    result.add("no distinctive source text carried over", long_runs == 0, long_runs)


def validate(data: dict, errors: list[str], source_zip: Path | None) -> tuple[Result, dict]:
    result = Result()
    result.add("all 21 JSON files parse", not errors and sum(len(t) for t in data.values()) == 21, 21 - len(errors))

    missing = sum(1 for kind in data.values() for table, rows in kind.items() for row in rows if REQUIRED[table] - set(row))
    result.add("required fields exist", missing == 0, missing)
    extra = sum(1 for kind in data.values() for table, rows in kind.items() for row in rows if set(row) - REQUIRED[table])
    result.add("no unexpected fields", extra == 0, extra)

    all_ids: list[str] = []
    for kind in data.values():
        for table, rows in kind.items():
            key = "point_id" if table == "rag" else "id"
            all_ids += [row[key] for row in rows]
    result.add("identifiers are unique across the dataset", len(all_ids) == len(set(all_ids)), len(all_ids) - len(set(all_ids)))
    result.add("identifiers are UUIDs", all(UUID_RE.match(value) for value in all_ids), sum(1 for value in all_ids if not UUID_RE.match(value)))
    codes = [row["code"] for kind in data.values() for table in ("branches", "services", "specialties") for row in kind[table]]
    result.add("codes are unique", len(codes) == len(set(codes)), len(codes) - len(set(codes)))

    broken = 0
    for name, kind in data.items():
        provider = kind["provider"][0]["id"] if len(kind["provider"]) == 1 else None
        branches = {row["id"] for row in kind["branches"]}
        doctors = {row["id"] for row in kind["doctors"]}
        specialties = {row["id"]: row for row in kind["specialties"]}
        for table in ("branches", "doctors", "services", "specialties", "working_hours"):
            broken += sum(1 for row in kind[table] if row["provider_id"] != provider)
        for row in kind["doctors"]:
            spec = specialties.get(row["specialty_id"])
            if spec is None or spec["name_en"] != row["specialty_name_en"] or spec["name_ar"] != row["specialty_name_ar"]:
                broken += 1
        for row in kind["working_hours"]:
            if row["doctor_id"] not in doctors or row["branch_id"] not in branches:
                broken += 1
        broken += sum(1 for row in kind["rag"] if row["tenant_id"] != TENANT_KEYS[name])
    result.add("cross-file references resolve", broken == 0, broken)

    types_ok = all(len(data[k]["provider"]) == 1 and data[k]["provider"][0]["org_type"] == ORG_TYPES[k] and data[k]["provider"][0]["tenant_key"] == TENANT_KEYS[k] for k in KINDS)
    result.add("provider types are valid", types_ok)
    result.add("clinic, hospital and lab are distinguishable", len({data[k]["provider"][0]["org_type"] for k in KINDS}) == 3 and len(data["hospital"]["doctors"]) > len(data["clinic"]["doctors"]) > len(data["lab"]["doctors"]))
    lab_rows = data["lab"]
    lab_free = not lab_rows["doctors"] and not lab_rows["working_hours"] and not lab_rows["specialties"] and all("doctor_id" not in row for row in lab_rows["services"]) and bool(lab_rows["services"]) and all(row["service_type"] == "diagnostic" for row in lab_rows["services"])
    result.add("lab data does not require a doctor", lab_free)
    result.add("multiple branches for each provider", all(len(data[k]["branches"]) >= 2 for k in KINDS))

    bad_hours = 0
    for kind in data.values():
        for row in kind["working_hours"]:
            if not 0 <= row["day_of_week"] <= 6 or not row["start_time"] < row["end_time"] or row["slot_duration_minutes"] <= 0:
                bad_hours += 1
    result.add("working hours are well formed", bad_hours == 0, bad_hours)
    chunk_ids = [row["chunk_id"] for kind in data.values() for row in kind["rag"]]
    result.add("RAG chunk identifiers are unique", len(chunk_ids) == len(set(chunk_ids)))
    result.add("RAG metadata is complete", all(row["title"] and row["content"] and row["category"] for kind in data.values() for row in kind["rag"]))

    pairs = [pair for kind in data.values() for rows in kind.values() for pair in leaf_pairs(rows)]
    text = "\n".join(value for _, value in pairs)
    result.add("no credentials", not SECRET_RE.search(text), len(SECRET_RE.findall(text)))
    hosts = URL_RE.findall(text)
    result.add("no live endpoints: all URLs use a reserved .invalid host", all(host.endswith(".invalid") for host in hosts), sum(1 for host in hosts if not host.endswith(".invalid")))
    emails = EMAIL_RE.findall(text)
    result.add("all emails use a reserved .invalid domain", all(domain.endswith(".invalid") for domain in emails), sum(1 for domain in emails if not domain.endswith(".invalid")))
    phones = [value for key, value in pairs if key in {"phone", "whatsapp"}]
    result.add("all phones use the non-working +20000000 form", all(value.startswith("+20000000") for value in phones), sum(1 for value in phones if not value.startswith("+20000000")))
    result.add("no national-ID-shaped values", not NATIONAL_ID_RE.search(text), len(NATIONAL_ID_RE.findall(text)))
    result.add("no patient fields", not any(key and "patient" in key and key != "accepting_new_patients" for key, _ in pairs))
    result.add("no lab result values", not MEDICAL_VALUE_RE.search(text), len(MEDICAL_VALUE_RE.findall(text)))

    if source_zip is not None:
        source_checks(result, data, source_zip)

    counts = {kind: {table: len(rows) for table, rows in tables.items()} for kind, tables in data.items()}
    return result, counts


# ------------------------------------------------------------ schema-aligned dataset

SCHEMA_FOLDER = FOLDER / "schema_aligned"
SCHEMA_METADATA = "dataset-metadata.json"
SCHEMA_README = "README.md"
SCHEMA_TABLES = (
    "providers", "branches", "specialties", "departments", "department_specialties", "services",
    "service_specialties", "doctors", "doctor_branches", "doctor_services", "doctor_working_hours",
    "doctor_schedule_exceptions", "doctor_availability_slots", "patients", "patient_provider_profiles",
    "patient_branch_profiles", "appointments", "appointment_status_history",
)
# Governorate names are public geography, so they legitimately appear in real data too.
PUBLIC_GEOGRAPHY_FIELDS = frozenset({"governorate"})
SINGLE_LOCATION_NAMES = ("haram", "maadi", "الهرم", "المعادي")
DOCTORLESS_TABLES = ("doctor_working_hours", "doctor_availability_slots", "appointments")
# Compared with real provider text. Enums and generic values would match by coincidence.
CONTACT_AND_NAME_FIELDS = {"name", "slug", "tenant_key", "email", "phone", "whatsapp", "address", "name_ar", "name_en", "address_ar", "address_en", "full_name_ar", "full_name_en", "license_number"}
REAL_PROVIDER_DATASETS = ("DS-KB-PROVIDER", "DS-OVERLAP-REFERENCES")


def load_schema_aligned(folder: Path = SCHEMA_FOLDER) -> tuple[dict, dict, list[str]]:
    tables: dict = {}
    errors: list[str] = []
    for table in SCHEMA_TABLES:
        path = folder / f"syn-schema-{table.replace('_', '-')}.json"
        try:
            tables[table] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            tables[table] = []
            errors.append(path.name)
    metadata: dict = {}
    try:
        metadata = json.loads((folder / SCHEMA_METADATA).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        errors.append(SCHEMA_METADATA)
    expected = {f"syn-schema-{table.replace('_', '-')}.json" for table in SCHEMA_TABLES} | {SCHEMA_METADATA, SCHEMA_README}
    if folder.is_dir():
        errors += sorted(path.name for path in folder.iterdir() if path.name not in expected)
    return tables, metadata, errors


def _orm():
    """Imports only the model definitions. They create no engine and load no settings."""
    backend = str(FOLDER.parent)
    if backend not in sys.path:
        sys.path.insert(0, backend)
    import app.models  # noqa: F401
    from app.db.base import Base

    return Base.metadata


def _type_problem(column, value) -> bool:
    """True when the JSON value could not be stored in this column."""
    from datetime import date, datetime, time
    from decimal import Decimal, InvalidOperation

    from sqlalchemy import Boolean, CHAR, Date, DateTime, Integer, LargeBinary, Numeric, String, Text, Time, Unicode, UnicodeText
    from sqlalchemy.dialects.mssql import DATETIMEOFFSET, UNIQUEIDENTIFIER

    kind = column.type
    try:
        if isinstance(kind, UNIQUEIDENTIFIER):
            return not (isinstance(value, str) and UUID_RE.match(value))
        if isinstance(kind, Boolean):
            return not isinstance(value, bool)
        if isinstance(kind, Integer):
            return isinstance(value, bool) or not isinstance(value, int)
        if isinstance(kind, Numeric):
            number = Decimal(value)
            sign, digits, exponent = number.as_tuple()
            return sign == 1 or -exponent > kind.scale or len(digits) + exponent > kind.precision - kind.scale
        if isinstance(kind, LargeBinary):
            return not (value.startswith("hex:") and bytes.fromhex(value[4:]))
        if isinstance(kind, Time):
            return time.fromisoformat(value) is None
        if isinstance(kind, Date):
            return date.fromisoformat(value) is None
        if isinstance(kind, DATETIMEOFFSET):
            return datetime.fromisoformat(value).tzinfo is None
        if isinstance(kind, DateTime):
            return datetime.fromisoformat(value).tzinfo is not None
        if isinstance(kind, (String, Text)):
            if not isinstance(value, str) or (kind.length and len(value) > kind.length):
                return True
            if isinstance(kind, CHAR) and len(value) != kind.length:
                return True
            # A non-Unicode column would corrupt Arabic text.
            return not isinstance(kind, (Unicode, UnicodeText)) and not value.isascii()
    except (AttributeError, TypeError, ValueError, InvalidOperation):
        return True
    return True


def _filter_applies(where: str, row: dict) -> bool | None:
    """Evaluates a filtered index predicate. None means it could not be read, which fails the check."""
    for part in str(where).split(" AND "):
        part = part.strip()
        if match := re.fullmatch(r"(\w+) IS (NOT )?NULL", part):
            if (row.get(match[1]) is None) == bool(match[2]):
                return False
        elif match := re.fullmatch(r"(\w+)=\((\d)\)", part):
            if bool(row.get(match[1])) != bool(int(match[2])):
                return False
        elif match := re.fullmatch(r"(\w+)<>'(\w+)'", part):
            if row.get(match[1]) == match[2]:
                return False
        else:
            return None
    return True


def _schema_checks(result: Result, tables: dict, metadata) -> None:
    from sqlalchemy import ForeignKeyConstraint, UniqueConstraint

    known = sum(1 for table in tables if table not in metadata.tables)
    result.add("every generated table exists in the ORM", known == 0, known)
    orm = {name: metadata.tables[name] for name in tables if name in metadata.tables}
    unknown = sum(1 for name, table in orm.items() for row in tables[name] for field in row if field not in table.c)
    result.add("every generated field exists on its ORM table", unknown == 0, unknown)
    required = 0
    for name, table in orm.items():
        needed = [c.name for c in table.c if not c.nullable and c.server_default is None and c.default is None]
        required += sum(1 for row in tables[name] for field in needed if row.get(field) is None)
    result.add("required columns hold values", required == 0, required)
    nullable = sum(1 for name, table in orm.items() for row in tables[name] for field, value in row.items() if field in table.c and value is None and not table.c[field].nullable)
    result.add("no NULL in a non-nullable column", nullable == 0, nullable)
    types = sum(1 for name, table in orm.items() for row in tables[name] for field, value in row.items() if field in table.c and value is not None and _type_problem(table.c[field], value))
    result.add("values fit their column type, length and format", types == 0, types)

    primary = 0
    for name, table in orm.items():
        keys = [tuple(row.get(c.name) for c in table.primary_key.columns) for row in tables[name]]
        primary += len(keys) - len(set(keys))
    result.add("primary keys are unique", primary == 0, primary)
    every_id = [row["id"] for rows in tables.values() for row in rows if "id" in row]
    result.add("identifiers are unique across the dataset", len(every_id) == len(set(every_id)), len(every_id) - len(set(every_id)))

    duplicates = 0
    for name, table in orm.items():
        for constraint in table.constraints:
            if isinstance(constraint, UniqueConstraint):
                keys = [tuple(row.get(c.name) for c in constraint.columns) for row in tables[name]]
                duplicates += len(keys) - len(set(keys))
    result.add("unique constraints hold", duplicates == 0, duplicates)
    filtered = unreadable = 0
    for name, table in orm.items():
        for index in table.indexes:
            if not index.unique:
                continue
            where = index.dialect_options["mssql"]["where"]
            keys = []
            for row in tables[name]:
                applies = True if where is None else _filter_applies(where, row)
                unreadable += applies is None
                if applies:
                    keys.append(tuple(row.get(c.name) for c in index.columns))
            filtered += len(keys) - len(set(keys))
    result.add("unique and filtered unique indexes hold", filtered == 0 and unreadable == 0, filtered + unreadable)

    broken = checked = 0
    for name, table in orm.items():
        for constraint in table.constraints:
            if not isinstance(constraint, ForeignKeyConstraint):
                continue
            target = constraint.elements[0].column.table.name
            columns = [element.parent.name for element in constraint.elements]
            references = [element.column.name for element in constraint.elements]
            parents = {tuple(row.get(field) for field in references) for row in tables.get(target, [])}
            for row in tables[name]:
                values = tuple(row.get(field) for field in columns)
                if all(value is not None for value in values):
                    checked += 1
                    broken += values not in parents
    result.add("every foreign key resolves, including composite keys", broken == 0 and checked > 0, broken, f"{checked} references checked")

    # SQLite does not apply SQL Server's LIKE character classes, so these are checked here.
    formats = sum(1 for row in tables.get("patients", []) if not (re.fullmatch(r"\d{7,}", row["patient_code"]) and re.fullmatch(r"\d{4}", row["national_id_last4"]) and len(row["national_id_hash"]) == 64))
    result.add("patient code, last-4 and hash formats match the CHECK constraints", formats == 0, formats)


def memory_database(tables: dict):
    """A private in-memory SQLite database, with the ORM's filtered indexes and foreign keys enforced."""
    from datetime import date, datetime, time
    from decimal import Decimal
    from uuid import UUID

    from sqlalchemy import Date, DateTime, DefaultClause, MetaData, Numeric, LargeBinary, Time, create_engine, event, insert, text
    from sqlalchemy.dialects.mssql import DATETIMEOFFSET, UNIQUEIDENTIFIER
    from sqlalchemy.ext.compiler import compiles
    from sqlalchemy.pool import StaticPool

    metadata = _orm()

    @compiles(UNIQUEIDENTIFIER, "sqlite")
    def _uuid_ddl(type_, compiler, **kwargs):
        return "CHAR(36)"

    @compiles(DATETIMEOFFSET, "sqlite")
    def _offset_ddl(type_, compiler, **kwargs):
        return "DATETIME"

    engine = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})

    @event.listens_for(engine, "connect")
    def _connect(connection, _record):
        connection.create_function("len", 1, lambda value: None if value is None else len(value))
        connection.create_function("sysutcdatetime", 0, lambda: "2026-01-05 08:00:00")
        connection.execute("PRAGMA foreign_keys=ON")

    copy = MetaData()
    for table in metadata.tables.values():
        table.to_metadata(copy)
    for table in copy.tables.values():
        for column in table.columns:
            default = str(column.server_default.arg).lower() if column.server_default is not None else ""
            if "newid" in default:
                column.server_default = None
            elif "sysutc" in default or "getutc" in default or "datetimeoffset" in default:
                column.server_default = DefaultClause(text("CURRENT_TIMESTAMP"))
        for index in table.indexes:
            where = index.dialect_options["mssql"]["where"]
            if where is not None:
                index.dialect_options["sqlite"]["where"] = where
    copy.create_all(engine)

    def convert(column, value):
        if value is None:
            return None
        kind = column.type
        if isinstance(kind, UNIQUEIDENTIFIER):
            return UUID(value)
        if isinstance(kind, LargeBinary):
            return bytes.fromhex(value[4:])
        if isinstance(kind, Numeric):
            return Decimal(value)
        if isinstance(kind, Time):
            return time.fromisoformat(value)
        if isinstance(kind, Date):
            return date.fromisoformat(value)
        if isinstance(kind, DateTime):  # DATETIMEOFFSET is a DateTime in SQLAlchemy
            return datetime.fromisoformat(value)
        return value

    with engine.begin() as connection:
        # The reference chain is acyclic for these tables, and SCHEMA_TABLES follows it.
        for name in SCHEMA_TABLES:
            table = copy.tables[name]
            for row in tables.get(name, []):
                connection.execute(insert(table).values({field: convert(table.c[field], value) for field, value in row.items()}))
    return engine


def _application_rule_checks(result: Result, tables: dict) -> None:
    """Rules the application enforces in code, which the schema cannot express."""
    providers = {row["id"]: row for row in tables["providers"]}
    branches = {row["id"]: row for row in tables["branches"]}
    doctors = {row["id"]: row for row in tables["doctors"]}
    services = {row["id"]: row for row in tables["services"]}
    specialties = {row["id"]: row for row in tables["specialties"]}
    departments = {row["id"]: row for row in tables["departments"]}
    hours = {row["id"]: row for row in tables["doctor_working_hours"]}
    slots = {row["id"]: row for row in tables["doctor_availability_slots"]}
    patients = {row["id"]: row for row in tables["patients"]}
    labs = {pid for pid, row in providers.items() if row["org_type"] == "diagnostic_lab"}

    def provider_of(lookup: dict, key) -> str | None:
        row = lookup.get(key)
        return row["provider_id"] if row else None

    broken = sum(1 for row in tables["branches"] if row["provider_id"] not in providers)
    result.add("branches belong to their provider", broken == 0, broken)
    broken = sum(1 for row in tables["doctors"] if provider_of(specialties, row["specialty_id"]) != row["provider_id"])
    broken += sum(1 for row in tables["doctor_branches"] if provider_of(doctors, row["doctor_id"]) != row["provider_id"] or provider_of(branches, row["branch_id"]) != row["provider_id"])
    primaries: dict = {}
    for row in tables["doctor_branches"]:
        if row["is_primary"] and row["is_active"]:
            primaries[row["doctor_id"]] = primaries.get(row["doctor_id"], 0) + 1
    broken += sum(1 for count in primaries.values() if count > 1)
    result.add("doctor-to-branch links stay inside one provider, with at most one active primary", broken == 0, broken)
    broken = sum(1 for row in tables["departments"] if row["branch_id"] is not None and provider_of(branches, row["branch_id"]) != row["provider_id"])
    broken += sum(1 for row in tables["department_specialties"] if provider_of(departments, row["department_id"]) != row["provider_id"] or provider_of(specialties, row["specialty_id"]) != row["provider_id"])
    result.add("departments stay inside their provider and branch", broken == 0, broken)
    broken = sum(1 for row in tables["doctor_services"] if provider_of(doctors, row["doctor_id"]) != row["provider_id"] or provider_of(services, row["service_id"]) != row["provider_id"])
    broken += sum(1 for row in tables["service_specialties"] if provider_of(services, row["service_id"]) != row["provider_id"] or provider_of(specialties, row["specialty_id"]) != row["provider_id"])
    result.add("service relationships stay inside one provider", broken == 0, broken)

    wrong = sum(1 for table in DOCTORLESS_TABLES for row in tables[table] if row["doctor_id"] is None and row["provider_id"] not in labs)
    result.add("only labs have doctorless schedules, slots and appointments", wrong == 0, wrong)

    links = {(row["doctor_id"], row["branch_id"]): row for row in tables["doctor_branches"]}
    broken = 0
    for row in tables["doctor_working_hours"]:
        if provider_of(branches, row["branch_id"]) != row["provider_id"]:
            broken += 1
        if row["doctor_id"] is not None:
            link = links.get((row["doctor_id"], row["branch_id"]))
            if provider_of(doctors, row["doctor_id"]) != row["provider_id"] or link is None or (row["is_active"] and not link["is_active"]):
                broken += 1
        if not 0 <= row["day_of_week"] <= 6 or not row["start_time"] < row["end_time"] or not 5 <= row["slot_duration_minutes"] <= 240:
            broken += 1
    result.add("working hours are valid, and doctors are assigned to the branch", broken == 0, broken)

    overlap = 0
    active_hours = [row for row in tables["doctor_working_hours"] if row["is_active"]]
    for first_index, first in enumerate(active_hours):
        for second in active_hours[first_index + 1:]:
            same_owner = first["doctor_id"] == second["doctor_id"] and (first["doctor_id"] is not None or first["branch_id"] == second["branch_id"])
            if same_owner and first["day_of_week"] == second["day_of_week"] and first["start_time"] < second["end_time"] and second["start_time"] < first["end_time"]:
                overlap += 1
    result.add("no overlapping active working hours for one doctor or lab branch", overlap == 0, overlap)

    from datetime import date

    def minutes(value: str) -> int:
        return int(value[:2]) * 60 + int(value[3:5])

    broken = 0
    for row in slots.values():
        source = hours.get(row["working_hours_id"])
        if source is None or source["doctor_id"] != row["doctor_id"] or source["branch_id"] != row["branch_id"] or source["provider_id"] != row["provider_id"]:
            broken += 1
            continue
        start, end = minutes(row["start_time"]), minutes(row["end_time"])
        aligned = (start - minutes(source["start_time"])) % source["slot_duration_minutes"] == 0 and end - start == source["slot_duration_minutes"]
        if date.fromisoformat(row["slot_date"]).weekday() != source["day_of_week"] or not aligned or start < minutes(source["start_time"]) or end > minutes(source["end_time"]):
            broken += 1
        if (row["status"] == "held") != (row["hold_expires_at"] is not None):
            broken += 1
    result.add("slots match their schedule's owner, weekday, duration and hours", broken == 0, broken)

    broken = 0
    for row in tables["doctor_schedule_exceptions"]:
        if (row["doctor_id"], row["branch_id"]) not in links or provider_of(doctors, row["doctor_id"]) != row["provider_id"]:
            broken += 1
    result.add("schedule exceptions use a doctor assigned to the branch", broken == 0, broken)

    doctor_services = {(row["doctor_id"], row["service_id"]) for row in tables["doctor_services"] if row["is_active"]}
    profiles = {(row["patient_id"], row["provider_id"]) for row in tables["patient_provider_profiles"]}
    branch_profiles = {(row["patient_id"], row["branch_id"]) for row in tables["patient_branch_profiles"]}
    broken = 0
    for row in tables["appointments"]:
        slot = slots.get(row["slot_id"])
        patient = patients.get(row["patient_id"])
        service = services.get(row["service_id"])
        if slot is None or patient is None or service is None or service["provider_id"] != row["provider_id"] or not service["is_active"]:
            broken += 1
            continue
        same = all(slot[field] == row[other] for field, other in (("provider_id", "provider_id"), ("doctor_id", "doctor_id"), ("branch_id", "branch_id"), ("slot_date", "scheduled_date"), ("start_time", "start_time"), ("end_time", "end_time")))
        booked = (slot["status"] == "booked") == (row["status"] != "cancelled")
        if not same or not booked or patient["full_name_ar"] != row["patient_name"] or patient["phone"] != row["phone"]:
            broken += 1
        if (row["patient_id"], row["provider_id"]) not in profiles or (row["patient_id"], row["branch_id"]) not in branch_profiles:
            broken += 1
        if row["doctor_id"] is None:
            broken += service["service_type"] != "diagnostic"
        else:
            broken += (row["doctor_id"], row["service_id"]) not in doctor_services
        if not re.fullmatch(r"APT-\d{6}-[0-9A-F]{8}", row["appointment_reference"]):
            broken += 1
    result.add("appointments agree with their slot, patient, service and doctor", broken == 0, broken)

    history: dict = {}
    for row in tables["appointment_status_history"]:
        history.setdefault(row["appointment_id"], []).append(row)
    appointments = {row["id"]: row for row in tables["appointments"]}
    broken = sum(1 for key in appointments if key not in history or history[key][0]["event_type"] != "created" or history[key][-1]["new_status"] != appointments[key]["status"])
    broken += sum(1 for key in history if key not in appointments)
    result.add("status history starts at created and ends at the current status", broken == 0, broken)

    doctor_free = all(row["provider_id"] not in labs for table in ("doctors", "specialties", "departments", "doctor_branches", "doctor_services") for row in tables[table])
    tests_only = all(row["service_type"] == "diagnostic" for row in tables["services"] if row["provider_id"] in labs)
    result.add("lab data has no doctor, specialty or department rows, and only diagnostic services", doctor_free and tests_only)


def _scenario_checks(result: Result, tables: dict) -> None:
    """Each required scenario must actually be present, not merely allowed."""
    by_type: dict = {}
    for row in tables["providers"]:
        by_type.setdefault(row["org_type"], []).append(row)

    def count(table: str, provider_id: str, **match) -> int:
        return sum(1 for row in tables[table] if row.get("provider_id") == provider_id and all(row.get(k) == v for k, v in match.items()))

    def active_provider(kind: str) -> str | None:
        rows = [row for row in by_type.get(kind, []) if row["is_active"] and row["verification_status"] == "verified"]
        return rows[0]["id"] if rows else None

    clinic, hospital, lab = active_provider("clinic"), active_provider("hospital"), active_provider("diagnostic_lab")
    result.add("scenario: clinic with multiple branches and doctors", bool(clinic) and count("branches", clinic) >= 2 and count("doctors", clinic) >= 2)
    result.add("scenario: hospital with multiple departments, branches and doctors", bool(hospital) and count("departments", hospital) >= 2 and count("branches", hospital) >= 2 and count("doctors", hospital) >= 2)
    result.add("scenario: lab with multiple branches and tests", bool(lab) and count("branches", lab) >= 2 and count("services", lab, service_type="diagnostic") >= 2)
    doctor_booked = any(row["doctor_id"] is not None for row in tables["appointments"])
    doctor_open = any(row["doctor_id"] is not None and row["status"] == "available" for row in tables["doctor_availability_slots"])
    result.add("scenario: doctor-based availability and appointment", doctor_booked and doctor_open)
    lab_slots = [row for row in tables["doctor_availability_slots"] if row["doctor_id"] is None and row["provider_id"] == lab]
    lab_appointments = [row for row in tables["appointments"] if row["doctor_id"] is None and row["provider_id"] == lab]
    result.add("scenario: lab availability and booking without a doctor", any(row["status"] == "available" for row in lab_slots) and bool(lab_appointments))

    def differs(rows: list[dict], owner: str) -> bool:
        plans: dict = {}
        for row in rows:
            plans.setdefault(row["branch_id"], set()).add((row[owner], row["day_of_week"], row["start_time"], row["end_time"]))
        values = list(plans.values())
        return len(values) >= 2 and any(item != values[0] for item in values[1:])

    active_hours = [row for row in tables["doctor_working_hours"] if row["is_active"]]
    result.add("scenario: different working hours across branches", all(differs([row for row in active_hours if row["provider_id"] == pid], "doctor_id") for pid in (clinic, hospital, lab) if pid))

    active_branches = {row["id"]: row["provider_id"] for row in tables["branches"] if row["is_active"]}
    active_services = {row["id"]: row["provider_id"] for row in tables["services"] if row["is_active"]}
    bookable = {row["id"] for row in tables["doctors"] if row["is_active"] and row["verification_status"] == "verified"}
    offered: dict = {}
    for link in tables["doctor_branches"]:
        if link["is_active"] and link["branch_id"] in active_branches and link["doctor_id"] in bookable:
            for service in tables["doctor_services"]:
                if service["doctor_id"] == link["doctor_id"] and service["is_active"] and service["service_id"] in active_services:
                    offered.setdefault(service["service_id"], set()).add(link["branch_id"])
    partial = [service for service, where in offered.items() if 0 < len(where) < sum(1 for pid in active_branches.values() if pid == active_services[service])]
    result.add("scenario: a service reaches one branch but not another, through doctors", bool(partial), len(partial), "Derived from doctor links. The schema has no service-to-branch table, so this cannot be shown for lab tests.")
    result.add("scenario: inactive provider", any(not row["is_active"] for row in tables["providers"]))
    result.add("scenario: inactive branch of an active provider", any(not row["is_active"] and row["provider_id"] in (clinic, hospital, lab) for row in tables["branches"]))
    result.add("scenario: pending provider", any(row["verification_status"] == "pending" for row in tables["providers"]))
    result.add("scenario: pending, rejected and inactive doctors", {"pending", "rejected"} <= {row["verification_status"] for row in tables["doctors"]} and any(not row["is_active"] for row in tables["doctors"]))
    optional = (("providers", "phone"), ("providers", "email"), ("providers", "address"), ("branches", "address_en"), ("branches", "governorate"), ("branches", "latitude"), ("doctors", "license_number"), ("doctors", "consultation_fee"), ("doctors", "gender"), ("services", "price"), ("services", "description_en"), ("patients", "email"))
    result.add("scenario: missing optional data", all(any(row[field] is None for row in tables[table]) for table, field in optional))
    statuses = {row["status"] for row in tables["doctor_availability_slots"]}
    result.add("scenario: available, booked, held and blocked slots", statuses == {"available", "booked", "held", "blocked"})
    appointment_states = {row["status"] for row in tables["appointments"]}
    result.add("scenario: confirmed, pending and cancelled appointments", {"confirmed", "pending", "cancelled"} <= appointment_states)
    exception_types = {row["exception_type"] for row in tables["doctor_schedule_exceptions"]}
    result.add("scenario: doctor schedule exceptions", exception_types == {"unavailable", "custom_hours"})
    result.add("scenario: split lab shifts on one day", any(sum(1 for other in active_hours if other["doctor_id"] is None and other["branch_id"] == row["branch_id"] and other["day_of_week"] == row["day_of_week"]) > 1 for row in active_hours if row["doctor_id"] is None))


def _fiction_checks(result: Result, tables: dict, metadata: dict) -> None:
    pairs = [pair for rows in tables.values() for pair in leaf_pairs(rows)]
    # The hash is hexadecimal, and can look like a national ID by chance.
    text = "\n".join(value for key, value in pairs if key != "national_id_hash")
    result.add("metadata marks the dataset synthetic and fictional", metadata.get("classification") == "synthetic_test_data" and metadata.get("fictional") is True and metadata.get("dataset_id") == "DS-SYNTHETIC-SCHEMA")
    result.add("metadata counts match the rows", metadata.get("row_counts") == {name: len(rows) for name, rows in tables.items()})
    result.add("tenant keys and slugs use the synthetic prefix", all(row["tenant_key"].startswith("syn-") and row["slug"].startswith("syn-") for row in tables["providers"]))
    result.add("provider names are marked fictional", all("Fictiva" in row["name"] for row in tables["providers"]))
    result.add("branch, service, specialty and unit names are marked", all("Synthetic" in row["name_en"] and "تجريبي" in row["name_ar"] for table in ("branches", "services", "specialties", "departments") for row in tables[table]))
    result.add("doctor and patient names are marked", all(("Testcase" in row["full_name_en"]) and "تجريبي" in row["full_name_ar"] for row in tables["doctors"]) and all("Synthetic" in row["full_name_en"] and "تجريبي" in row["full_name_ar"] for row in tables["patients"]))
    result.add("no credentials", not SECRET_RE.search(text), len(SECRET_RE.findall(text)))
    hosts = URL_RE.findall(text)
    result.add("all URLs use a reserved .invalid host", all(host.endswith(".invalid") for host in hosts), sum(1 for host in hosts if not host.endswith(".invalid")))
    emails = EMAIL_RE.findall(text)
    result.add("all emails use a reserved .invalid domain", all(domain.endswith(".invalid") for domain in emails), sum(1 for domain in emails if not domain.endswith(".invalid")))
    phones = [value for key, value in pairs if key in {"phone", "whatsapp"}]
    result.add("all phones use the non-working +20000000 form", bool(phones) and all(value.startswith("+20000000") for value in phones), sum(1 for value in phones if not value.startswith("+20000000")))
    result.add("no national-ID-shaped values", not NATIONAL_ID_RE.search(text), len(NATIONAL_ID_RE.findall(text)))
    result.add("no lab result values", not MEDICAL_VALUE_RE.search(text), len(MEDICAL_VALUE_RE.findall(text)))
    result.add("patient records hold only the placeholder identity values", all(row["national_id_last4"] == "0000" and row["national_id_encrypted"] == "hex:" + b"SYNTHETIC".hex() and row["date_of_birth"] is None for row in tables["patients"]))
    clinical = sorted(set(tables) - set(SCHEMA_TABLES))
    result.add("no clinical or other unexpected tables", not clinical, len(clinical))
    governorates = {row["governorate"] for row in tables["branches"] if row["governorate"]}
    result.add("branches cover several governorates", len(governorates) >= 5, len(governorates))
    listed = {row["name_en"] for row in metadata.get("geography", {}).get("governorates", [])}
    result.add("every governorate is in the geography fixture, with Arabic and English names", governorates <= listed and all(row["name_ar"] for row in metadata.get("geography", {}).get("governorates", [])))
    lowered = text.casefold()
    found = sum(1 for name in SINGLE_LOCATION_NAMES if name in lowered)
    result.add("no pilot-area location is used", found == 0, found)


def real_provider_overlap(tables: dict, texts) -> int:
    """How many generated names, contacts or addresses appear in the given real provider text."""
    values = {value for rows in tables.values() for key, value in leaf_pairs(rows) if key in CONTACT_AND_NAME_FIELDS and len(value) >= 6}
    combined = "\n".join(texts).casefold()
    return sum(1 for value in values if value.casefold() in combined)


def _real_provider_checks(result: Result, tables: dict) -> None:
    registry = json.loads((FOLDER.parent / "data_registry" / "registry.json").read_text(encoding="utf-8"))
    working = FOLDER.parents[1]
    texts: list[str] = []
    for entry in registry["datasets"]:
        if entry["id"] in REAL_PROVIDER_DATASETS:
            members = [working / relative for relative in entry["members"].get("files", [])]
            for prefix in entry["members"].get("prefixes", []):
                members += [path for path in (working / prefix).rglob("*") if path.is_file()]
            texts += [path.read_text(encoding="utf-8", errors="replace") for path in members if path.is_file()]
    result.add("real provider text in the working copy was read in memory", bool(texts), len(texts))
    overlap = real_provider_overlap(tables, texts)
    result.add("no generated name, contact or address appears in that text", overlap == 0, overlap)


def validate_schema_aligned(tables: dict, metadata: dict, errors: list[str], source_zip: Path | None = None) -> Result:
    result = Result()
    result.add("dataset files parse, with no unexpected files", not errors, len(errors))

    def run(name: str, check, *args) -> None:
        # Malformed data must fail its check, not stop the validator.
        try:
            check(result, *args)
        except (AttributeError, KeyError, StopIteration, TypeError, ValueError) as error:
            result.add(f"{name} could not complete on this data", False, note=type(error).__name__)

    orm = _orm()
    run("schema checks", _schema_checks, tables, orm)
    try:
        memory_database(tables).dispose()
        result.add("all rows load into an in-memory database built from the ORM, with CHECK, foreign key and filtered unique rules enforced", True)
    except Exception as error:  # Any refusal is a failed check. The reason is kept short.
        result.add("all rows load into an in-memory database built from the ORM, with CHECK, foreign key and filtered unique rules enforced", False, note=type(error).__name__)
    run("application rule checks", _application_rule_checks, tables)
    run("scenario checks", _scenario_checks, tables)
    run("fiction checks", _fiction_checks, tables, metadata)
    run("real provider checks", _real_provider_checks, tables)
    if source_zip is not None:
        source_checks(result, {"schema": tables}, source_zip, PUBLIC_GEOGRAPHY_FIELDS)
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json")
    parser.add_argument("--source-zip")
    parser.add_argument("--schema-aligned", action="store_true", help="Also validate schema_aligned/ against the ORM")
    args = parser.parse_args()
    data, errors = load()
    result, counts = validate(data, errors, Path(args.source_zip) if args.source_zip else None)
    report = {"overall": "PASS" if result.ok else "FAIL", "files": 21 - len(errors), "source_comparison_ran": bool(args.source_zip), "counts": counts, "checks": result.checks}
    if args.schema_aligned:
        tables, metadata, schema_errors = load_schema_aligned()
        schema_result = validate_schema_aligned(tables, metadata, schema_errors, Path(args.source_zip) if args.source_zip else None)
        report = {"overall": "PASS" if result.ok and schema_result.ok else "FAIL", "original_dataset": report,
                  "schema_aligned": {"overall": "PASS" if schema_result.ok else "FAIL", "seed": metadata.get("seed"), "schema_revision": metadata.get("schema_revision"), "content_sha256": metadata.get("content_sha256"), "row_counts": metadata.get("row_counts"), "source_comparison_ran": bool(args.source_zip), "checks": schema_result.checks}}
        result.checks = result.checks + schema_result.checks
    if args.json:
        Path(args.json).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    for row in result.checks:
        count = f" ({row['count']})" if "count" in row else ""
        print(f"{row['result']}  {row['check']}{count}")
    print(f"OVERALL {report['overall']}")
    return 0 if result.ok else 1


if __name__ == "__main__":
    sys.exit(main())
