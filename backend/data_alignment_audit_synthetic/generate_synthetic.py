"""Generate the fictional data_alignment_audit_synthetic datasets.

Every value here is invented for testing. Nothing is read from any source data.
Output is deterministic. Contact values use reserved, non-working forms.

Two datasets:
  - The original 21 files, whose field names follow the excluded data_alignment_audit files.
  - schema_aligned/, one file per ORM table, which follows the current models and
    the rules the application enforces. It varies only with --seed.

Usage:
  python generate_synthetic.py [output_folder]
  python generate_synthetic.py --schema-aligned [--seed N] [--out FOLDER]
"""

from __future__ import annotations

import argparse
import hashlib
import json
import uuid
from datetime import date, timedelta
from pathlib import Path

NAMESPACE = uuid.UUID("7f1b2c9e-4d3a-5e6f-8a7b-0c1d2e3f4a5b")
TIMEZONE = "Africa/Cairo"
CURRENCY = "EGP"
STAMP = "2026-01-05T08:00:00.000000Z"
OPEN_DAYS = [0, 1, 2, 3, 5, 6]
EMAIL_DOMAIN = "example.invalid"
URL_HOST = "kb.example.invalid"


def sid(*parts: object) -> str:
    return str(uuid.uuid5(NAMESPACE, "/".join(str(part) for part in parts)))


def phone(number: int) -> str:
    """A +20 value with a reserved-style 000 prefix, which no real line uses."""
    return f"+20000000{number:05d}"


GREEK = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Eta", "Theta"]
GREEK_AR = ["ألفا", "بيتا", "جاما", "دلتا", "إبسيلون", "زيتا", "إيتا", "ثيتا"]
HOSPITAL_SPECIALTIES = [
    ("SYN-SPEC-A", "Synthetic Specialty A", "تخصص تجريبي أ"),
    ("SYN-SPEC-B", "Synthetic Specialty B", "تخصص تجريبي ب"),
    ("SYN-SPEC-C", "Synthetic Specialty C", "تخصص تجريبي ج"),
    ("SYN-SPEC-D", "Synthetic Specialty D", "تخصص تجريبي د"),
    ("SYN-SPEC-E", "Synthetic Specialty E", "تخصص تجريبي هـ"),
    ("SYN-SPEC-F", "Synthetic Specialty F", "تخصص تجريبي و"),
]
TENANTS = {
    "clinic": {
        "tenant_key": "syn-clinic-001",
        "org_type": "clinic",
        "name": "Fictiva Demo Clinic",
        "code_prefix": "SYNC",
        "branches": 2,
        "phone_base": 100,
    },
    "hospital": {
        "tenant_key": "syn-hospital-001",
        "org_type": "hospital",
        "name": "Fictiva Demo Hospital",
        "code_prefix": "SYNH",
        "branches": 2,
        "phone_base": 200,
    },
    "lab": {
        "tenant_key": "syn-lab-001",
        "org_type": "diagnostic_lab",
        "name": "Fictiva Demo Lab",
        "code_prefix": "SYNL",
        "branches": 2,
        "phone_base": 300,
    },
}


def provider_row(kind: str) -> dict:
    tenant = TENANTS[kind]
    return {
        "id": sid("provider", kind),
        "tenant_key": tenant["tenant_key"],
        "name": tenant["name"],
        "slug": tenant["tenant_key"] + "-demo",
        "org_type": tenant["org_type"],
        "verification_status": "verified",
        "default_language": "ar",
        "timezone": TIMEZONE,
        "currency_code": CURRENCY,
        "phone": phone(tenant["phone_base"]),
        "email": f"contact@{tenant['tenant_key']}.{EMAIL_DOMAIN}",
        "address": f"{tenant['phone_base']} Placeholder Road, Synthville",
        "is_active": True,
    }


def branch_rows(kind: str) -> list[dict]:
    tenant = TENANTS[kind]
    rows = []
    for index in range(1, tenant["branches"] + 1):
        rows.append(
            {
                "id": sid("branch", kind, index),
                "provider_id": sid("provider", kind),
                "code": f"{tenant['code_prefix']}-{index:02d}",
                "name_ar": f"فرع تجريبي {index} - {kind}",
                "name_en": f"Synthetic Branch {index} ({kind})",
                "address_ar": f"عنوان تجريبي {index}",
                "address_en": f"{index} Sample Lane, Synthville",
                "governorate": "Synthia",
                "timezone": TIMEZONE,
                "phone": phone(tenant["phone_base"] + index),
                "whatsapp": None if kind == "clinic" else phone(tenant["phone_base"] + 50 + index),
                "is_active": True,
            }
        )
    return rows


def specialty_rows(kind: str) -> list[dict]:
    if kind == "lab":
        return []
    source = HOSPITAL_SPECIALTIES if kind == "hospital" else HOSPITAL_SPECIALTIES[:1]
    return [
        {
            "id": sid("specialty", kind, code),
            "provider_id": sid("provider", kind),
            "code": f"{code}-{kind.upper()}",
            "name_ar": name_ar,
            "name_en": name_en,
            "description_ar": f"وصف تجريبي: {name_ar}",
            "description_en": f"Fictional description of {name_en}",
            "is_active": True,
        }
        for code, name_en, name_ar in source
    ]


def doctor_rows(kind: str) -> list[dict]:
    if kind == "lab":
        return []
    rows = []
    for index, specialty in enumerate(specialty_rows(kind)):
        hospital = kind == "hospital"
        rows.append(
            {
                "id": sid("doctor", kind, index),
                "provider_id": sid("provider", kind),
                "specialty_id": specialty["id"],
                "specialty_name_ar": specialty["name_ar"],
                "specialty_name_en": specialty["name_en"],
                "full_name_ar": f"د. تجريبي {GREEK_AR[index]}",
                "full_name_en": f"Dr. Testcase {GREEK[index]}",
                "gender": ("female" if index % 2 else "male") if hospital else None,
                "consultation_fee": f"{100 + 25 * index}.00" if hospital else None,
                "experience_years": 5 + index if hospital else None,
                "rating_avg": "4.00" if hospital else None,
                "review_count": 10 + index if hospital else 0,
                "verification_status": "verified",
                "accepting_new_patients": True,
                "is_active": True,
            }
        )
    return rows


def service_rows(kind: str) -> list[dict]:
    prepared = {"lab": {1, 3}, "hospital": {5}, "clinic": set()}[kind]
    plan = {
        "clinic": [("consultation", 30, None)],
        "hospital": [("consultation", 30, 200), ("consultation", 30, 225), ("consultation", 30, 250), ("consultation", 45, 275), ("consultation", 45, 300), ("surgery", 120, 5000), ("surgery", 180, 7500)],
        "lab": [("diagnostic", 15, 50), ("diagnostic", 15, 75), ("diagnostic", 15, 100), ("diagnostic", 20, 125), ("diagnostic", 20, 150)],
    }[kind]
    rows = []
    for index, (service_type, minutes, price) in enumerate(plan):
        needs = index in prepared
        rows.append(
            {
                "id": sid("service", kind, index),
                "provider_id": sid("provider", kind),
                "code": f"{TENANTS[kind]['code_prefix']}-SVC-{index + 1:02d}",
                "name_ar": f"خدمة تجريبية {index + 1}",
                "name_en": f"Synthetic service {index + 1}",
                "service_type": service_type,
                "duration_minutes": minutes,
                "price": f"{price}.00" if price is not None else None,
                "requires_preparation": needs,
                "preparation_instructions_ar": "تعليمات تجريبية فقط" if needs else None,
                "preparation_instructions_en": "Fictional instructions for testing only" if needs else None,
                "is_active": True,
            }
        )
    return rows


def working_hour_rows(kind: str) -> list[dict]:
    rows = []
    branches = branch_rows(kind)
    for doctor_index, doctor in enumerate(doctor_rows(kind)):
        branch = branches[doctor_index % len(branches)]
        days = OPEN_DAYS if kind == "clinic" else OPEN_DAYS[doctor_index % 3 : doctor_index % 3 + 3]
        for day in days:
            start = 9 + (doctor_index % 4)
            rows.append(
                {
                    "id": sid("hours", kind, doctor_index, day),
                    "provider_id": sid("provider", kind),
                    "doctor_id": doctor["id"],
                    "branch_id": branch["id"],
                    "day_of_week": day,
                    "start_time": f"{start:02d}:00:00",
                    "end_time": f"{start + 4:02d}:00:00",
                    "slot_duration_minutes": 30,
                    "is_active": True,
                    "created_at": STAMP,
                    "updated_at": STAMP,
                }
            )
    return rows


RAG_PLAN = {
    "clinic": ["clinic_info", "clinic_info", "services", "services", "services"],
    "hospital": ["hospital_info", "hospital_info", "policies", "policies", "policies"],
    "lab": ["lab_info", "lab_info", "test_instructions", "test_instructions", "home_sampling"],
}
RAG_TEXT = {
    "clinic_info": ("About this synthetic clinic", "This fictional clinic exists only for automated tests. It has no real address, staff or patients."),
    "services": ("Synthetic services overview", "This fictional text describes how a demo clinic might list its services. No real service or price is described."),
    "hospital_info": ("About this synthetic hospital", "This fictional hospital exists only for automated tests. It has no real address, staff or patients."),
    "policies": ("Synthetic visiting policy", "This fictional policy text is a placeholder for retrieval tests. It is not guidance from any real organization."),
    "lab_info": ("About this synthetic lab", "This fictional laboratory exists only for automated tests. It has no real address, staff or patients."),
    "test_instructions": ("معلومات تجريبية", "هذا نص تجريبي خيالي لاختبارات الاسترجاع فقط، ولا يتضمن أي إرشادات طبية حقيقية."),
    "home_sampling": ("Synthetic home visit notes", "This fictional text is a placeholder for retrieval tests. No real home service is offered."),
}


def rag_rows(kind: str) -> list[dict]:
    tenant = TENANTS[kind]["tenant_key"]
    rows = []
    counters: dict[str, int] = {}
    for category in RAG_PLAN[kind]:
        counters[category] = counters.get(category, 0) + 1
        number = counters[category]
        title, content = RAG_TEXT[category]
        chunk_id = f"{tenant}:{category}:{category}_doc:chunk-{number:03d}"
        rows.append(
            {
                "point_id": sid("rag", kind, category, number),
                "tenant_id": tenant,
                "category": category,
                "title": title,
                "source_url": f"https://{URL_HOST}/{tenant}/{category}",
                "chunk_id": chunk_id,
                "content": f"{content} ({number})",
            }
        )
    return rows


BUILDERS = {
    "provider": lambda kind: [provider_row(kind)],
    "branches": branch_rows,
    "doctors": doctor_rows,
    "services": service_rows,
    "specialties": specialty_rows,
    "working_hours": working_hour_rows,
    "rag": rag_rows,
}
SOURCE_PREFIX = {"clinic": "clinic-001", "hospital": "hospital-001", "lab": "lab-001"}


def build() -> dict[str, list[dict]]:
    """File name to rows. Names mirror the excluded files, under a syn- prefix."""
    return {
        f"syn-{SOURCE_PREFIX[kind]}-{name}.json": builder(kind)
        for kind in TENANTS
        for name, builder in BUILDERS.items()
    }


# ------------------------------------------------------------ schema-aligned dataset

SCHEMA_SEED = 20261104
SCHEMA_REVISION = "g1b7d4c9e2a8"  # Alembic head the models were read at. A test detects drift.
SCHEMA_FOLDER = "schema_aligned"
SCHEMA_FILE_PREFIX = "syn-schema-"
SCHEMA_METADATA = "dataset-metadata.json"
SCHEMA_README = "README.md"
NAIVE_STAMP = "2026-01-05T08:00:00"
OFFSET_STAMP = "2026-01-05T08:00:00+00:00"
# A fixed Monday, so day_of_week (Python weekday, 0 = Monday) lines up with slot dates.
REFERENCE_MONDAY = date(2030, 1, 7)
SLOTS_PER_SCHEDULE = 3
SCHEMA_TABLES = (
    "providers", "branches", "specialties", "departments", "department_specialties", "services",
    "service_specialties", "doctors", "doctor_branches", "doctor_services", "doctor_working_hours",
    "doctor_schedule_exceptions", "doctor_availability_slots", "patients", "patient_provider_profiles",
    "patient_branch_profiles", "appointments", "appointment_status_history",
)
# These tables use a plain DateTime. Every other timestamp column carries an offset.
NAIVE_TIMESTAMP_TABLES = {"providers", "branches", "specialties", "departments", "department_specialties"}

# Governorate names are public geography. Everything at street level is invented.
GOVERNORATES = {
    "Cairo": ("القاهرة", 30.04, 31.24), "Alexandria": ("الإسكندرية", 31.20, 29.92), "Aswan": ("أسوان", 24.09, 32.90),
    "Giza": ("الجيزة", 30.01, 31.21), "Dakahlia": ("الدقهلية", 31.04, 31.38), "Sohag": ("سوهاج", 26.56, 31.69),
    "Qalyubia": ("القليوبية", 30.46, 31.18), "Port Said": ("بورسعيد", 31.26, 32.28), "Minya": ("المنيا", 28.11, 30.75),
    "Luxor": ("الأقصر", 25.69, 32.64), "Red Sea": ("البحر الأحمر", 27.26, 33.81),
}
# Branches are (governorate, is_active).
SCHEMA_PROVIDERS = (
    {"key": "clinic-01", "org_type": "clinic", "name": "Fictiva Schema Clinic 01", "verification": "verified", "active": True, "sparse": False,
     "branches": (("Cairo", True), ("Alexandria", True), ("Aswan", False)), "specialties": 2, "services": ("consultation", "consultation", "follow_up", "teleconsultation")},
    {"key": "hospital-01", "org_type": "hospital", "name": "Fictiva Schema Hospital 01", "verification": "verified", "active": True, "sparse": False,
     "branches": (("Giza", True), ("Dakahlia", True), ("Sohag", False)), "specialties": 4, "services": ("consultation", "consultation", "consultation", "procedure", "surgery")},
    {"key": "lab-01", "org_type": "diagnostic_lab", "name": "Fictiva Schema Lab 01", "verification": "verified", "active": True, "sparse": False,
     "branches": (("Qalyubia", True), ("Giza", True), ("Port Said", False)), "specialties": 0, "services": ("diagnostic",) * 6},
    {"key": "clinic-02", "org_type": "clinic", "name": "Fictiva Schema Clinic 02 Inactive", "verification": "verified", "active": False, "sparse": False,
     "branches": (("Minya", True),), "specialties": 1, "services": ("consultation",)},
    {"key": "lab-02", "org_type": "diagnostic_lab", "name": "Fictiva Schema Lab 02 Pending", "verification": "pending", "active": True, "sparse": True,
     "branches": (("Luxor", True), ("Red Sea", True)), "specialties": 0, "services": ("diagnostic", "diagnostic")},
)
# Department specialties use specialty indexes. Departments with no branch are provider-wide.
SCHEMA_DEPARTMENTS = (
    {"index": 1, "branch": None, "active": True, "specialties": (0, 1)},
    {"index": 2, "branch": 0, "active": True, "specialties": (2,)},
    {"index": 3, "branch": 1, "active": True, "specialties": (3,)},
    {"index": 4, "branch": 2, "active": False, "specialties": ()},
)
# Branch plans are (branch, is_primary, link_active, days, start_hour). Each doctor's days never
# overlap across branches, and each branch gets different hours.
SCHEMA_DOCTORS = {
    "clinic-01": (
        {"specialty": 0, "status": "verified", "services": (0, 1), "branches": ((0, True, True, (0, 2), 9), (1, False, True, (1, 3), 16), (2, False, False, (5,), 10))},
        {"specialty": 1, "status": "verified", "services": (0, 2), "branches": ((1, True, True, (0, 1, 5), 10),)},
        {"specialty": 1, "status": "pending", "sparse": True, "services": (0,), "branches": ((0, True, True, (6,), 11),)},
    ),
    "hospital-01": (
        {"specialty": 0, "status": "verified", "services": (0, 3), "branches": ((0, True, True, (0, 2), 9), (1, False, True, (1, 3), 13))},
        {"specialty": 1, "status": "verified", "services": (1, 3), "branches": ((0, True, True, (1, 3, 5), 10),)},
        {"specialty": 2, "status": "verified", "services": (2, 4), "branches": ((1, True, True, (0, 2), 15),)},
        {"specialty": 3, "status": "verified", "services": (2,), "branches": ((1, True, True, (5, 6), 8),)},
        {"specialty": 3, "status": "rejected", "services": (2,), "branches": ((0, True, True, (6,), 12),)},
        {"specialty": 0, "status": "verified", "active": False, "services": (0,), "branches": ((2, True, False, (0,), 9),)},
    ),
    "clinic-02": (
        {"specialty": 0, "status": "verified", "services": (0,), "branches": ((0, True, True, (0,), 9),)},
    ),
}
# Branch-level lab hours are (branch, days, shifts), with no doctor. Shifts are (start, end).
SCHEMA_LAB_HOURS = {
    "lab-01": ((0, (0, 1, 2, 3, 5, 6), ((8, 14),)), (1, (0, 2, 5), ((8, 12), (14, 18))), (2, (0,), ((9, 11),))),
    "lab-02": ((0, (1,), ((9, 12),)),),
}
SCHEMA_BOOKING_PROVIDERS = ("clinic-01", "hospital-01", "lab-01")
SCHEMA_GAPS = (
    {"topic": "branch_services", "finding": "No service-to-branch table. For doctors, availability is derived through doctor_services and doctor_branches. A lab test cannot be limited to a branch: any active diagnostic service is bookable at any active branch of the lab."},
    {"topic": "doctor_departments", "finding": "No doctor-to-department link. A doctor relates to a department only through a shared specialty."},
    {"topic": "lab_slot_services", "finding": "Slots have no service column, so a slot cannot be limited to particular tests."},
    {"topic": "branch_closures", "finding": "doctor_schedule_exceptions requires a doctor, so a lab or branch closure cannot be recorded."},
    {"topic": "geography", "finding": "branches.governorate is the only location column. City, district and neighborhood exist only as free text in the address, and governorate search is an exact text match in one language."},
    {"topic": "provider_type_rule", "finding": "A doctorless schedule, slot or appointment is limited to labs in application code. No database constraint enforces it."},
)


def _number(seed: int, *parts: object) -> int:
    """A stable value from the seed. Unlike random, this cannot change between Python versions."""
    return int.from_bytes(hashlib.sha256("/".join(str(part) for part in (seed, *parts)).encode("utf-8")).digest()[:8], "big")


def build_schema_aligned(seed: int = SCHEMA_SEED) -> dict[str, list[dict]]:
    """Table name to rows, following app/models. The seed changes IDs and invented values, never the structure."""
    tables: dict[str, list[dict]] = {name: [] for name in SCHEMA_TABLES}

    def rid(table: str, *key: object) -> str:
        return sid("schema", seed, table, *key)

    def add(table: str, **row: object) -> dict:
        stamp = NAIVE_STAMP if table in NAIVE_TIMESTAMP_TABLES else OFFSET_STAMP
        if table != "appointment_status_history":  # It records changed_at instead.
            row.update(created_at=stamp)
        if table not in ("department_specialties", "service_specialties", "appointment_status_history"):
            row.update(updated_at=stamp)
        tables[table].append(row)
        return row

    doctor_rows_by_provider: dict[str, list[dict]] = {}
    links: dict[str, list[tuple]] = {}
    for provider_index, plan in enumerate(SCHEMA_PROVIDERS, 1):
        key, sparse = plan["key"], plan["sparse"]
        provider_id = rid("providers", key)
        tenant = f"syn-schema-{key}"
        add("providers", id=provider_id, tenant_key=tenant, name=plan["name"], slug=f"{tenant}-demo", org_type=plan["org_type"],
            verification_status=plan["verification"], default_language="ar", timezone=TIMEZONE, currency_code=CURRENCY,
            phone=None if sparse else phone(10000 + provider_index * 100), email=None if sparse else f"contact@{tenant}.{EMAIL_DOMAIN}",
            address=None if sparse else f"{provider_index} Placeholder Road, Synthville", is_active=plan["active"])

        for index, (governorate, active) in enumerate(plan["branches"]):
            name_ar, latitude, longitude = GOVERNORATES[governorate]
            zone = "ABCDE"[index]
            located = active and not sparse
            add("branches", id=rid("branches", key, index), provider_id=provider_id, code=f"SYN{provider_index}-{index + 1:02d}",
                name_ar=f"فرع تجريبي {provider_index}-{index + 1}", name_en=f"Synthetic Branch {provider_index}-{index + 1}",
                address_ar=None if sparse else f"عنوان تجريبي {index + 1}، حي تجريبي {zone}",
                address_en=None if sparse else f"{index + 1} Sample Lane, Synthzone {zone}, Synthville",
                governorate=None if sparse and index else governorate,
                latitude=f"{latitude + _number(seed, 'lat', key, index) % 11 / 100 - 0.05:.6f}" if located else None,
                longitude=f"{longitude + _number(seed, 'lon', key, index) % 11 / 100 - 0.05:.6f}" if located else None,
                phone=None if sparse else phone(10000 + provider_index * 100 + index + 1),
                whatsapp=phone(10000 + provider_index * 100 + 50 + index) if active and not sparse else None,
                timezone=TIMEZONE, is_active=active, mrn_code=None if sparse else f"S{provider_index}{'ABCDE'[index]}")

        for index in range(plan["specialties"]):
            letter = "ABCDEF"[index]
            add("specialties", id=rid("specialties", key, index), provider_id=provider_id, code=f"SYN{provider_index}-SPEC-{letter}",
                name_ar=f"تخصص تجريبي {provider_index}-{index + 1}", name_en=f"Synthetic Specialty {provider_index}-{letter}",
                description_ar=f"وصف تجريبي {index + 1}", description_en=f"Fictional description {index + 1}", is_active=True)

        if plan["org_type"] == "hospital":
            for department in SCHEMA_DEPARTMENTS:
                number = department["index"]
                department_id = rid("departments", key, number)
                add("departments", id=department_id, provider_id=provider_id,
                    branch_id=None if department["branch"] is None else rid("branches", key, department["branch"]),
                    code=f"SYN{provider_index}-DEPT-{number}", name_ar=f"قسم تجريبي {number}", name_en=f"Synthetic Unit {number}",
                    description_ar=None, description_en=f"Fictional unit {number}" if number % 2 else None,
                    phone=phone(10000 + provider_index * 100 + 70 + number), is_active=department["active"])
                for specialty in department["specialties"]:
                    add("department_specialties", id=rid("department_specialties", key, number, specialty), provider_id=provider_id,
                        department_id=department_id, specialty_id=rid("specialties", key, specialty))

        for index, service_type in enumerate(plan["services"]):
            diagnostic = service_type == "diagnostic"
            prepared = diagnostic and index % 2 == 1
            bare = sparse or index == len(plan["services"]) - 1
            add("services", id=rid("services", key, index), provider_id=provider_id, code=f"SYN{provider_index}-SVC-{index + 1:02d}",
                name_ar=f"خدمة تجريبية {provider_index}-{index + 1}", name_en=f"Synthetic service {provider_index}-{index + 1}",
                description_ar=None if bare else f"وصف خدمة تجريبية {index + 1}", description_en=None if bare else f"Fictional service {index + 1}",
                duration_minutes=15 if diagnostic else 30, price=None if bare else f"{100 + _number(seed, 'price', key, index) % 40 * 5}.00",
                service_type=service_type, requires_preparation=prepared,
                preparation_instructions_ar="تعليمات تجريبية فقط" if prepared else None,
                preparation_instructions_en="Fictional instructions for testing only" if prepared else None,
                is_active=index != len(plan["services"]) - 1 or len(plan["services"]) == 1,
                voice_label_ar=None, voice_label_en=None, voice_featured_rank=1 if index == 0 and not sparse else None)
            if not diagnostic and plan["specialties"]:
                specialty = index % plan["specialties"]
                add("service_specialties", id=rid("service_specialties", key, index), provider_id=provider_id,
                    service_id=rid("services", key, index), specialty_id=rid("specialties", key, specialty))

        for doctor_index, doctor in enumerate(SCHEMA_DOCTORS.get(key, ())):
            doctor_id = rid("doctors", key, doctor_index)
            bare = doctor.get("sparse", False)
            active = doctor.get("active", True)
            row = add("doctors", id=doctor_id, provider_id=provider_id, specialty_id=rid("specialties", key, doctor["specialty"]),
                      full_name_ar=f"د. تجريبي {GREEK_AR[doctor_index]} {provider_index}", full_name_en=f"Dr. Testcase {GREEK[doctor_index]} {provider_index}",
                      license_number=None if bare else f"SYN-LIC-{provider_index}{doctor_index:03d}",
                      bio_ar=None, bio_en=None if bare else "Fictional biography for testing only.",
                      consultation_fee=None if bare else f"{150 + _number(seed, 'fee', key, doctor_index) % 30 * 5}.00", teleconsultation_fee=None,
                      experience_years=None if bare else 3 + _number(seed, 'years', key, doctor_index) % 20,
                      gender=None if bare else ("female" if doctor_index % 2 else "male"), photo_url=None,
                      rating_avg=None if bare else f"{3 + _number(seed, 'rating', key, doctor_index) % 2}.{_number(seed, 'tenth', key, doctor_index) % 10}0",
                      review_count=_number(seed, 'reviews', key, doctor_index) % 50, accepting_new_patients=active,
                      verification_status=doctor["status"], is_active=active)
            doctor_rows_by_provider.setdefault(key, []).append(row)
            for branch, primary, link_active, _days, _start in doctor["branches"]:
                add("doctor_branches", id=rid("doctor_branches", key, doctor_index, branch), provider_id=provider_id, doctor_id=doctor_id,
                    branch_id=rid("branches", key, branch), is_primary=primary, is_active=link_active)
            for service in doctor["services"]:
                add("doctor_services", id=rid("doctor_services", key, doctor_index, service), provider_id=provider_id, doctor_id=doctor_id,
                    service_id=rid("services", key, service), fee_override=None, duration_override_minutes=None, is_active=True)

        def schedule(owner: str, doctor_id: str | None, branch: int, day: int, start: int, end: int, minutes: int, active: bool) -> None:
            hours_id = rid("doctor_working_hours", key, owner, branch, day, start)
            branch_id = rid("branches", key, branch)
            add("doctor_working_hours", id=hours_id, provider_id=provider_id, doctor_id=doctor_id, branch_id=branch_id, day_of_week=day,
                start_time=f"{start:02d}:00:00", end_time=f"{end:02d}:00:00", slot_duration_minutes=minutes, is_active=active)
            slot_date = (REFERENCE_MONDAY + timedelta(days=day)).isoformat()
            for number in range(SLOTS_PER_SCHEDULE):
                begin = start * 60 + number * minutes
                finish = begin + minutes
                row = add("doctor_availability_slots", id=rid("doctor_availability_slots", key, owner, branch, day, start, number), provider_id=provider_id,
                          doctor_id=doctor_id, branch_id=branch_id, working_hours_id=hours_id, slot_date=slot_date,
                          start_time=f"{begin // 60:02d}:{begin % 60:02d}:00", end_time=f"{finish // 60:02d}:{finish % 60:02d}:00",
                          status="available", hold_expires_at=None, hold_reference=None, is_waitlist_fill=False)
                if doctor_id is None or active:
                    links.setdefault(key, []).append((row, owner, active))

        for doctor_index, doctor in enumerate(SCHEMA_DOCTORS.get(key, ())):
            doctor_id = rid("doctors", key, doctor_index)
            for branch, _primary, link_active, days, start in doctor["branches"]:
                begin = start + _number(seed, 'shift', key, doctor_index, branch) % 2
                for day in days:
                    schedule(f"doctor-{doctor_index}", doctor_id, branch, day, begin, begin + 4, 30, link_active and doctor.get("active", True))
        for branch, days, shifts in SCHEMA_LAB_HOURS.get(key, ()):
            branch_active = plan["branches"][branch][1]
            for day in days:
                for start, end in shifts:
                    schedule("lab", None, branch, day, start, end, 15, branch_active)

    # Exceptions fall after the reference week, so no generated slot contradicts them.
    clinic_id, clinic_doctor = rid("providers", "clinic-01"), rid("doctors", "clinic-01", 0)
    exception_date = REFERENCE_MONDAY + timedelta(days=7)
    add("doctor_schedule_exceptions", id=rid("doctor_schedule_exceptions", 1), provider_id=clinic_id, doctor_id=clinic_doctor,
        branch_id=rid("branches", "clinic-01", 0), exception_date=exception_date.isoformat(), exception_type="unavailable",
        start_time=None, end_time=None, reason="Fictional day off", is_active=True)
    add("doctor_schedule_exceptions", id=rid("doctor_schedule_exceptions", 2), provider_id=clinic_id, doctor_id=clinic_doctor,
        branch_id=rid("branches", "clinic-01", 1), exception_date=(exception_date + timedelta(days=1)).isoformat(), exception_type="custom_hours",
        start_time="12:00:00", end_time="14:00:00", reason=None, is_active=True)

    for number in range(1, 4):
        tag = f"{number:04d}"
        add("patients", id=rid("patients", number), date_of_birth=None, gender=None if number == 3 else ("male" if number % 2 else "female"),
            phone=phone(19000 + number), email=None if number == 3 else f"patient{tag}@{EMAIL_DOMAIN}", preferred_language="ar" if number % 2 else "en",
            location=None, digital_literacy_flag=None, is_active=True, patient_code=f"91{number:05d}",
            national_id_hash=hashlib.sha256(f"medmind-synthetic-schema-patient/{seed}/{tag}".encode("ascii")).hexdigest(),
            national_id_encrypted="hex:" + b"SYNTHETIC".hex(), national_id_last4="0000",
            full_name_ar=f"مريض تجريبي {tag}", full_name_en=f"Synthetic Patient {tag}")
    patients = {row["id"]: row for row in tables["patients"]}

    profiles: set[tuple] = set()
    branch_profiles: set[tuple] = set()
    plan_rows = ((0, "confirmed", "voice", "ai_agent"), (1, "pending", "web", "patient"), (2, "cancelled", "whatsapp", "staff"))
    for provider_index, plan in enumerate(SCHEMA_PROVIDERS, 1):
        key = plan["key"]
        if key not in SCHEMA_BOOKING_PROVIDERS:
            continue
        provider_id = rid("providers", key)
        verified = {row["id"] for row in doctor_rows_by_provider.get(key, ()) if row["verification_status"] == "verified" and row["is_active"]}
        candidates = [row for row, _owner, active in links[key] if active and (row["doctor_id"] is None or row["doctor_id"] in verified)]
        for offset, status, channel, created_by in plan_rows:
            slot = candidates[offset]
            patient_id = rid("patients", offset + 1)
            patient = patients[patient_id]
            if slot["doctor_id"] is None:
                service_id = rid("services", key, 0)
            else:
                service_id = next(row["service_id"] for row in tables["doctor_services"] if row["doctor_id"] == slot["doctor_id"])
            appointment_id = rid("appointments", key, offset)
            if status != "cancelled":
                slot["status"] = "booked"
            add("appointments", id=appointment_id, provider_id=provider_id,
                appointment_reference=f"APT-{slot['slot_date'][2:].replace('-', '')}-{_number(seed, 'reference', key, offset) % 16 ** 8:08X}",
                patient_id=patient_id, patient_name=patient["full_name_ar"], phone=patient["phone"], slot_id=slot["id"], doctor_id=slot["doctor_id"],
                branch_id=slot["branch_id"], service_id=service_id, scheduled_date=slot["slot_date"], start_time=slot["start_time"], end_time=slot["end_time"],
                channel=channel, status=status, notes=None, cancellation_reason="Fictional reason" if status == "cancelled" else None,
                confirmed_at=OFFSET_STAMP if status == "confirmed" else None, cancelled_at=OFFSET_STAMP if status == "cancelled" else None,
                created_by_type=created_by, created_by_reference=None, reschedule_count=0)
            events = [("created", None, "pending", None, slot["id"])]
            if status != "pending":
                events.append((status, "pending", status, slot["id"] if status == "cancelled" else None, None))
            for number, (event, previous, new, old_slot, new_slot) in enumerate(events):
                add("appointment_status_history", id=rid("appointment_status_history", key, offset, number), provider_id=provider_id,
                    appointment_id=appointment_id, event_type=event, previous_status=previous, new_status=new, old_slot_id=old_slot, new_slot_id=new_slot,
                    changed_by="system", actor_reference=None, reason=None, changed_at=OFFSET_STAMP)
            if (patient_id, provider_id) not in profiles:
                profiles.add((patient_id, provider_id))
                granted = offset != 1
                add("patient_provider_profiles", id=rid("patient_provider_profiles", key, offset), patient_id=patient_id, provider_id=provider_id,
                    medical_record_number=f"SYN-PMRN-{provider_index}{offset:03d}", preferred_channel=channel if channel != "staff" else "web",
                    consent_status="granted" if granted else "pending", consent_timestamp=OFFSET_STAMP if granted else None, is_active=True)
            if (patient_id, slot["branch_id"]) not in branch_profiles:
                branch_profiles.add((patient_id, slot["branch_id"]))
                add("patient_branch_profiles", id=rid("patient_branch_profiles", key, offset), provider_id=provider_id, branch_id=slot["branch_id"],
                    patient_id=patient_id, medical_record_number=f"SYN-{provider_index}{offset:05d}", is_active=True)
        # The next two slots show the other states a slot can be in.
        held, blocked = candidates[3], candidates[4]
        held.update(status="held", hold_expires_at=(REFERENCE_MONDAY.isoformat() + "T06:00:00+00:00"), hold_reference=f"SYN-HOLD-{provider_index}")
        blocked.update(status="blocked")
    return tables


def _canonical(rows: object) -> str:
    return json.dumps(rows, indent=2, ensure_ascii=False, sort_keys=False) + "\n"


def schema_metadata(tables: dict[str, list[dict]], seed: int) -> dict:
    return {
        "dataset_id": "DS-SYNTHETIC-SCHEMA",
        "classification": "synthetic_test_data",
        "fictional": True,
        "notice": "Entirely fictional test data. Not a real provider, doctor, patient, address or contact. Must never enter an operational database.",
        "generator": "Backend/data_alignment_audit_synthetic/generate_synthetic.py",
        "seed": seed,
        "schema_source": "Backend/app/models, read as static definitions. No database was opened.",
        "schema_revision": SCHEMA_REVISION,
        "reference_week_start": REFERENCE_MONDAY.isoformat(),
        "row_counts": {name: len(rows) for name, rows in tables.items()},
        "content_sha256": hashlib.sha256(_canonical(tables).encode("utf-8")).hexdigest(),
        "geography": {
            "note": "Governorate names are public geography. Addresses, coordinates at this precision and all providers are invented. Coordinates are rounded and identify no building.",
            "supported_by_schema": ["governorate"],
            "free_text_only": ["city", "district", "neighborhood"],
            "governorates": [{"name_en": name, "name_ar": values[0]} for name, values in GOVERNORATES.items()],
        },
        "schema_gaps": list(SCHEMA_GAPS),
    }


def schema_readme(seed: int) -> str:
    gaps = "\n".join(f"- **{gap['topic']}:** {gap['finding']}" for gap in SCHEMA_GAPS)
    return f"""# Synthetic schema-aligned dataset

**Entirely fictional. For tests only. It must never enter an operational database.**

Generated by `../generate_synthetic.py --schema-aligned`, seed {seed}. Do not edit by hand. There is one JSON file per ORM table, and `{SCHEMA_METADATA}` holds the classification, seed and counts.

Validate with `../validate_synthetic.py --schema-aligned`. No real provider, doctor or patient value is used, and no source data is read.

## What the schema cannot represent

{gaps}
"""


def schema_files(seed: int = SCHEMA_SEED) -> dict[str, str]:
    """File name to text, for the whole dataset."""
    tables = build_schema_aligned(seed)
    files = {f"{SCHEMA_FILE_PREFIX}{name.replace('_', '-')}.json": _canonical(rows) for name, rows in tables.items()}
    files[SCHEMA_METADATA] = _canonical(schema_metadata(tables, seed))
    files[SCHEMA_README] = schema_readme(seed)
    return files


def write_schema_aligned(folder: Path, seed: int = SCHEMA_SEED) -> int:
    """Replaces this generator's own files. Refuses a folder holding anything else, or another dataset."""
    files = schema_files(seed)
    folder.mkdir(parents=True, exist_ok=True)
    foreign = sorted(path.name for path in folder.iterdir() if path.name not in files)
    if foreign:
        raise SystemExit(f"Refused: {folder} holds {len(foreign)} file(s) this generator does not own.")
    marker = folder / SCHEMA_METADATA
    if marker.exists():
        try:
            existing = json.loads(marker.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            existing = {}
        if existing.get("dataset_id") != "DS-SYNTHETIC-SCHEMA" or existing.get("classification") != "synthetic_test_data":
            raise SystemExit(f"Refused: {marker.name} does not mark this folder as generator output.")
    elif any(folder.iterdir()):
        raise SystemExit("Refused: the folder has files but no generator marker.")
    for name, text in files.items():
        (folder / name).write_text(text, encoding="utf-8", newline="\n")
    return len(files)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Generate the fictional synthetic datasets.")
    parser.add_argument("folder", nargs="?", help="Output folder for the original 21 files")
    parser.add_argument("--schema-aligned", action="store_true", help="Generate the schema-aligned dataset instead")
    parser.add_argument("--seed", type=int, default=SCHEMA_SEED)
    parser.add_argument("--out", help="Output folder for the schema-aligned dataset")
    args = parser.parse_args(argv)
    here = Path(__file__).resolve().parent
    if args.schema_aligned:
        default = here / SCHEMA_FOLDER
        folder = Path(args.out).resolve() if args.out else default
        if folder == default and args.seed != SCHEMA_SEED:
            raise SystemExit("Refused: the registered dataset uses the fixed seed. Give another seed its own --out folder.")
        print(f"wrote {write_schema_aligned(folder, args.seed)} files")
        return
    folder = Path(args.folder) if args.folder else here
    folder.mkdir(parents=True, exist_ok=True)
    for name, rows in build().items():
        (folder / name).write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"wrote {len(build())} files")


if __name__ == "__main__":
    main()
