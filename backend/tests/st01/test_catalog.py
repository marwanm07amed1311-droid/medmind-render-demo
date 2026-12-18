"""TEST-01 catalog: all 80 IDs are preserved, and none claims a result it can't have."""

import json
from pathlib import Path

from .conftest import st01
from .evidence import DIRECT

STAGE = "TEST-01 matrix integration"
CATALOG = json.loads((Path(__file__).parent / "test01_catalog.json").read_text(encoding="utf-8"))
NEW_ID_PREFIXES = ("ST-", "OD7-", "OD8-")


@st01("ST-T-01", STAGE, "test01_catalog.json", DIRECT, "All 80 TEST-01 IDs exist once, in run order")
def test_all_ids_are_preserved():
    ids = [row["id"] for row in CATALOG]

    assert len(ids) == 80
    assert len(set(ids)) == 80
    assert [row["order"] for row in CATALOG] == list(range(1, 81))


@st01("ST-T-02", STAGE, "test01_catalog.json", DIRECT, "No entry claims to have passed or been verified")
def test_no_entry_claims_a_result():
    allowed = {"NOT RUN — DATABASE EXECUTION NOT AUTHORIZED", "BLOCKED", "NOT APPLICABLE"}

    assert {row["verification"] for row in CATALOG} <= allowed


@st01("ST-T-03", STAGE, "test01_catalog.json", DIRECT, "Each dependency is a real ID that runs earlier")
def test_dependencies_are_valid():
    order = {row["id"]: row["order"] for row in CATALOG}

    for row in CATALOG:
        if row["depends"] != "None" and row["verification"].startswith("NOT RUN"):
            for dependency in row["depends"].split():
                assert order[dependency] < row["order"], row["id"]


@st01("ST-T-04", STAGE, "test01_catalog.json", DIRECT, "New harness IDs can't collide with TEST-01 IDs")
def test_new_ids_are_separate():
    assert not [row["id"] for row in CATALOG if row["id"].startswith(NEW_ID_PREFIXES)]


@st01("ST-T-05", STAGE, "test01_catalog.json", DIRECT, "The two approved decisions are mapped, and the resolved tenant conflict is visible")
def test_owner_decisions_are_represented():
    impact = {row["id"]: row["owner_decision_impact"] for row in CATALOG}

    assert "OD-7 APPROVED" in impact["D-02"]
    assert "OD-8 APPROVED" in impact["D-09"]
    assert "RESOLVED" in impact["D-10"]
    assert "RESOLVED" in impact["E-08"]
