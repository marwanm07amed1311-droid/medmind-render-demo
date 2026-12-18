"""Offline validation of the data registry. It reads files and changes nothing.

Usage, from Backend:
  python data_registry/validate_registry.py
  python data_registry/validate_registry.py --verify-zip PATH_TO_BASELINE.zip

Output holds identifiers, counts and outcomes only. Exit code 1 means a check failed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import zipfile
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
BACKEND = FOLDER.parent
WORKING = BACKEND.parent
WORK_AREA = WORKING.parent
ZIP_ROOT = "Graduation-Project-release/"

CLASSIFICATIONS = {"database_backup_restricted", "patient_clinical_restricted", "credential_bearing", "real_provider_mixed", "synthetic_test_data", "synthetic_infrastructure", "medical_education_content", "database_scripts_restricted", "generated_artifact", "review_required", "configuration_template", "deferred_change_set"}
LOCATIONS = {"baseline_zip", "working_copy", "work_area", "external_file"}
STATUSES = {"registered", "preserved_excluded", "held_out", "retained_working", "deferred", "classified_not_released"}
VERIFICATION = {"unverified", "source_recorded", "source_reviewed_approved", "fictional", "not_applicable"}
USES = {"retain_only", "internal_reference", "public_search", "rag_source", "bookable", "test_reference", "test_fixture", "in_memory_test_fixture"}
REVIEW = {"unreviewed", "automated_scan", "structural_review", "partial_human_view", "validated"}
RESTRICTED = {"database_backup_restricted", "patient_clinical_restricted", "credential_bearing", "database_scripts_restricted", "review_required"}
PUBLIC_USES = {"public_search", "bookable", "rag_source"}
REQUIRED = {"id", "name", "classification", "content_kinds", "location", "members", "file_count", "total_bytes", "aggregate_sha256", "purpose", "status", "provenance", "usage_restrictions", "approved_uses", "current_uses", "review", "history"}
KINDS = {"factual_provider_data", "descriptive_possibly_copyrighted", "personal_information", "patient_or_clinical"}
PROVENANCE = {"source_name", "source_urls", "date_collected", "last_verified", "verification_status", "data_owner"}
FORBIDDEN_TEXT = re.compile(
    r"[a-z][a-z0-9+]*://[^\s/:@\"]+:[^\s/@\"]+@|\$2[aby]\$\d\d\$|-----BEGIN|sk-[A-Za-z0-9_-]{16,}|eyJ[A-Za-z0-9_-]{15,}\."
    r"|[\w.+-]+@[\w-]+\.[a-z]{2,}|(?<![\d.])(\+?20|0)1[0125]\d{8}(?!\d)|(?<![\d.])[23]\d{13}(?!\d)"
)


def validate_entries(registry: dict) -> list[str]:
    """Structural and policy rules. Returns problems as dataset ID plus reason."""
    problems: list[str] = []
    datasets = registry.get("datasets")
    if not isinstance(datasets, list) or not datasets:
        return ["registry has no datasets"]
    ids = [entry.get("id") for entry in datasets]
    if len(ids) != len(set(ids)):
        problems.append("dataset ids are not unique")
    if FORBIDDEN_TEXT.search(json.dumps(registry, ensure_ascii=False)):
        problems.append("registry contains a credential, email, phone or national-ID-shaped value")
    for entry in datasets:
        name = entry.get("id", "?")
        missing = REQUIRED - set(entry)
        if missing:
            problems.append(f"{name}: missing fields")
            continue
        for field, allowed in (("classification", CLASSIFICATIONS), ("location", LOCATIONS), ("status", STATUSES)):
            if entry[field] not in allowed:
                problems.append(f"{name}: invalid {field}")
        if set(entry["content_kinds"]) != KINDS:
            problems.append(f"{name}: content_kinds incomplete")
        provenance = entry["provenance"]
        if set(provenance) != PROVENANCE:
            problems.append(f"{name}: provenance incomplete")
            continue
        if provenance["verification_status"] not in VERIFICATION:
            problems.append(f"{name}: invalid verification_status")
        approved = set(entry["approved_uses"])
        if not approved or approved - USES or set(entry["current_uses"]) - USES:
            problems.append(f"{name}: invalid uses")
        if entry["review"].get("status") not in REVIEW:
            problems.append(f"{name}: invalid review status")
        if not entry["usage_restrictions"]:
            problems.append(f"{name}: usage restrictions missing")
        if not entry["history"]:
            problems.append(f"{name}: history missing")
        if approved & PUBLIC_USES and provenance["verification_status"] != "source_reviewed_approved":
            problems.append(f"{name}: public or operational use needs a reviewed and approved source")
        if approved & PUBLIC_USES and (entry["classification"] in RESTRICTED or entry["content_kinds"]["patient_or_clinical"]):
            problems.append(f"{name}: restricted data cannot have a public or operational use")
        if entry["classification"] in {"database_backup_restricted", "patient_clinical_restricted", "credential_bearing"} and approved != {"retain_only"}:
            problems.append(f"{name}: restricted data may only be retained")
        if approved & {"test_fixture", "in_memory_test_fixture"} and entry["classification"] not in {"synthetic_test_data", "synthetic_infrastructure"}:
            problems.append(f"{name}: test fixtures must be synthetic")
        if provenance["verification_status"] == "fictional" and entry["content_kinds"]["personal_information"]:
            problems.append(f"{name}: fictional data cannot be recorded as personal information")
    return problems


def _matches(entry: dict, path: str) -> bool:
    members = entry["members"]
    return path in members.get("files", []) or any(path.startswith(prefix) for prefix in members.get("prefixes", []))


def _aggregate(rows: list[tuple[str, str]]) -> str:
    lines = sorted(f"{digest}  {path}" for path, digest in rows)
    return hashlib.sha256(("\n".join(lines) + "\n").encode("utf-8")).hexdigest()


def _check_members(entry: dict, rows: list[tuple[str, str, int]], problems: list[str]) -> None:
    if len(rows) != entry["file_count"]:
        problems.append(f"{entry['id']}: file count differs ({len(rows)} found)")
    if sum(row[2] for row in rows) != entry["total_bytes"]:
        problems.append(f"{entry['id']}: byte total differs")
    if _aggregate([(row[0], row[1]) for row in rows]) != entry["aggregate_sha256"]:
        problems.append(f"{entry['id']}: aggregate hash differs")


def verify_disk(registry: dict) -> list[str]:
    """Checks datasets in the working copy and work area against the files on disk."""
    problems: list[str] = []
    for entry in registry["datasets"]:
        if entry["location"] not in {"working_copy", "work_area"}:
            continue
        base = WORKING if entry["location"] == "working_copy" else WORK_AREA
        rows = []
        for relative in entry["members"].get("files", []):
            path = base / relative
            if path.is_file():
                rows.append((relative, hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_size))
        for prefix in entry["members"].get("prefixes", []):
            folder = base / prefix
            if folder.is_dir():
                for path in folder.rglob("*"):
                    if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                        rows.append((path.relative_to(base).as_posix(), hashlib.sha256(path.read_bytes()).hexdigest(), path.stat().st_size))
        _check_members(entry, rows, problems)
    return problems


def verify_zip(registry: dict, zip_path: Path) -> tuple[list[str], dict]:
    """Checks baseline ZIP datasets, and that no entry falls into two datasets."""
    problems: list[str] = []
    entries = [entry for entry in registry["datasets"] if entry["location"] == "baseline_zip"]
    rows: dict[str, list] = {entry["id"]: [] for entry in entries}
    assigned = 0
    with zipfile.ZipFile(zip_path) as archive:
        for info in archive.infolist():
            if info.filename.endswith("/"):
                continue
            relative = info.filename[len(ZIP_ROOT):]
            owners = [entry for entry in entries if _matches(entry, relative)]
            if len(owners) > 1:
                problems.append(f"entry falls into {len(owners)} datasets")
            if owners:
                assigned += 1
                digest = hashlib.sha256(archive.read(info.filename)).hexdigest()
                rows[owners[0]["id"]].append((relative, digest, info.file_size))
    for entry in entries:
        _check_members(entry, rows[entry["id"]], problems)
    return problems, {"zip_datasets": len(entries), "zip_files_assigned": assigned}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--verify-zip")
    args = parser.parse_args()
    registry = json.loads((FOLDER / "registry.json").read_text(encoding="utf-8"))
    problems = validate_entries(registry)
    problems += verify_disk(registry)
    extra = {}
    if args.verify_zip:
        zip_problems, extra = verify_zip(registry, Path(args.verify_zip))
        problems += zip_problems
    print(f"datasets: {len(registry['datasets'])}")
    for key, value in extra.items():
        print(f"{key}: {value}")
    for problem in problems:
        print(f"FAIL  {problem}")
    print("OVERALL " + ("FAIL" if problems else "PASS"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
