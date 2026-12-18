"""Builds D_TRACEABILITY_MATRIX and E_DEFECT_REGISTER (.csv and .md) for the 21 Nov 2026 closure.

Input: the audit registers (audit_2026-11-21/B_TRACEABILITY_MATRIX.csv, C_DEFECT_REGISTER.csv), unchanged.
Every requirement and defect keeps its ID and its audit columns; the closure adds columns. Run:
    python -I docs/clinical_network/closure_2026-11-21/tools/closure_registers.py docs/clinical_network
"""
import csv
import sys
from pathlib import Path

CN = Path(sys.argv[1])
AUDIT = CN / "audit_2026-11-21"
OUT = CN / "closure_2026-11-21"
T = "tests/clinical_network/test_closure_2026_11_21.py"
SQL_PENDING = "SQL Server validation pending (NOT EXECUTED)"

CATEGORIES = {
    1: "Safe code fix", 2: "Additive improvement", 3: "Owner decision", 4: "Clinical/business policy decision",
    5: "External contract", 6: "Infrastructure", 7: "Must remain for SQL Server validation",
}

# requirement id -> (closure change, closure test evidence, closure final status)
REQ = {
    "A-2": ("Provider-settings API now tested: tenant scope and permission", f"{T}::test_provider_settings_are_tenant_scoped_and_permissioned",
            "IMPLEMENTED / NOT FULLY VERIFIED (" + SQL_PENDING + ")"),
    "A-3": ("Doctor specialties API: GET/PUT /api/v1/doctors/{doctor_id}/specialties (provider-scoped, provider-settings permission, active same-provider specialties)",
            f"{T}::test_doctor_specialties_are_provider_scoped", "IMPLEMENTED / NOT FULLY VERIFIED (" + SQL_PENDING + ")"),
    "B-3": ("D-32 FIXED: revocation check fails closed when the production repository has no session", f"{T}::test_d32_the_production_repository_must_carry_a_session",
            "IMPLEMENTED / NOT FULLY VERIFIED (" + SQL_PENDING + ")"),
    "B-4": ("No change: D-31 needs owner decision OD-CN-18 (no data-model change without it)", "", None),
    "B-6": ("Emergency-contact API (patient self-service): GET/POST /patients/me/emergency-contacts, DELETE …/{contact_id}; encrypted phone, masked output, max 5. Staff view: OD-CN-21",
            f"{T}::test_emergency_contacts_are_self_service_masked_encrypted_and_isolated", "IMPLEMENTED / NOT FULLY VERIFIED (staff view: OD-CN-21; " + SQL_PENDING + ")"),
    "B-10": ("No change: D-28 behaviour preserved pending OD-CN-05", "", None),
    "C-1": ("Tenant scope tested. Linking types to bookings needs contract decision OD-CN-22 (three consumers)", f"{T}::test_appointment_types_are_tenant_scoped",
            "IMPLEMENTED / NOT FULLY VERIFIED (not linked to appointments: OD-CN-22)"),
    "C-2": ("Coded cancellation reason: optional reason_code on staff cancel, validated (422 INVALID_CANCELLATION_REASON), stored in appointments.cancellation_reason_code (migration o8c0e2a4b6d7, FK + CHECK)",
            f"{T}::test_cancellation_code_migration_matches_the_model, ::test_cancellation_code_is_validated_and_written, ::test_check_constraint_keeps_codes_on_cancelled_rows_only",
            "IMPLEMENTED / NOT FULLY VERIFIED (" + SQL_PENDING + ")"),
    "D-7": ("D-27 FIXED: download links re-authorized at use (session, membership, identity, access)", f"{T}::test_d27_a_patient_link_dies_with_the_session, ::test_d27_a_staff_link_dies_with_the_membership, ::test_d27_a_patient_link_dies_when_identity_is_withdrawn",
            "IMPLEMENTED / NOT FULLY VERIFIED (" + SQL_PENDING + ")"),
    "F-5": ("Radiology order → study → report → review → release → patient tested end to end", f"{T}::test_radiology_order_to_patient_release_end_to_end",
            "IMPLEMENTED / NOT FULLY VERIFIED (" + SQL_PENDING + ")"),
    "5.1-f": ("D-33 FIXED: legacy diagnostics result persistence goes through the engine. Still PARTIAL because of NC-1/2/5/7 and D-31",
              f"{T}::test_d33_result_writes_go_through_the_engine, ::test_d33_adapters_authorize_before_writing_and_routes_bind_the_authorizer", "PARTIAL (NC-1, NC-2, NC-5, NC-7, D-31: owner decisions)"),
    "5.2-a": ("D-32 FIXED", f"{T}::test_d32_the_production_repository_must_carry_a_session", None),
    "5.5-a": ("Diagnostics job-status route tested (tenant scope)", f"{T}::test_diagnostics_job_status_is_tenant_scoped",
              "IMPLEMENTED / NOT FULLY VERIFIED (" + SQL_PENDING + ")"),
    "5.5-d": ("D-27 FIXED (re-authorization at download)", f"{T}::test_d27_*", None),
    "5.8": ("D-34 stays open: needs clinical/FHIR matching rule OD-CN-24", "", None),
    "5.9-e": ("Full OpenAPI (238 operations), generated endpoint inventory and environment reference added", "docs/openapi_full.json; docs/API_ENDPOINT_INVENTORY.md", None),
    "6-SQL": ("Scratch-guard refusals now tested offline without connecting; closure revision added to the SQL Server package (docs/SQLSERVER_VALIDATION_HANDOVER.md)",
              f"{T}::test_the_sql_server_scratch_guard_refuses_before_connecting (5 cases), ::test_the_sql_server_tests_skip_without_a_scratch_url", None),
    "NC-1": ("No change: owner decision OD-CN-13", "", None),
    "NC-2": ("No change: OD-CN-01, OQ-B2, D-31", "", None),
    "NC-5": ("No change: owner decision OD-CN-14", "", None),
    "NC-7": ("No change: owner decision OD-CN-15", "", None),
}

# defect id -> (category numbers, closure disposition, closure status, closure evidence)
DEF = {
    "D-26": ((3, 4), "Extending the registered synthetic dataset changes a pinned, registered artefact and needs rules for synthetic clinical content. Clinical tables are excluded by design (test_clinical_tables_are_not_generated). The new domains are covered by in-memory synthetic fixtures. Owner/data-governance decision OD-CN-23.",
             "OPEN (owner decision OD-CN-23)", "tests/test_synthetic_schema_dataset.py unchanged in intent; head assertion updated to o8c0e2a4b6d7"),
    "D-27": ((1,), "Download tokens now carry the session id and token id; open_token re-authorizes the actor (patient session active and identity verified, portal access rule; staff membership active and engine/report access). Any failure answers 404 LINK_INVALID. Token lifetime unchanged.",
             "FIXED (offline)", f"PASSED offline: {T}::test_d27_a_patient_link_dies_with_the_session, ::test_d27_a_staff_link_dies_with_the_membership, ::test_d27_a_patient_link_dies_when_identity_is_withdrawn (mutation-checked: fail without the fix)"),
    "D-28": ((4,), "Behaviour preserved as instructed. The 404/201 difference depends on the emergency scope (OD-CN-05); changing it before that decision would change break-glass semantics.",
             "OPEN (policy decision OD-CN-05; behaviour preserved)", "Existing break-glass tests unchanged and passing"),
    "D-31": ((3, 4), "Not implemented: a performing-branch column and the rule for setting it are an owner/workflow decision (OD-CN-18). No data-model change made.",
             "OPEN (BLOCKED: owner decision OD-CN-18)", "—"),
    "D-32": ((1,), "staff_access_session(): a production AuthRepository without a SQLAlchemy session raises instead of silently skipping revocation. Test doubles keep working.",
             "FIXED (offline)", f"PASSED offline: {T}::test_d32_the_production_repository_must_carry_a_session; p01::test_logout_revokes_the_access_token still PASSED"),
    "D-33": ((1, 5), "DiagnosticResultWriteAuthorizer: the pathology/radiology persistence routes run engine.require (REPORT category, purpose lab_processing for lab staff, treatment otherwise) for the attachment's patient before any write. The AI chat path (service identity) is unchanged. Contract note for the AI pipeline owner: callers without a care relationship are now refused.",
             "FIXED (offline)", f"PASSED offline: {T}::test_d33_result_writes_go_through_the_engine, ::test_d33_adapters_authorize_before_writing_and_routes_bind_the_authorizer (mutation-checked)"),
    "D-34": ((4,), "No reliable rule exists to match a result across revisions (results can be re-ordered or renamed). Inventing one could link different analytes. Clinical/FHIR decision OD-CN-24.",
             "OPEN (clinical/FHIR decision OD-CN-24)", "DiagnosticReport ids stable with meta.versionId (acceptance 14)"),
    "D-30": ((7,), "Guard unchanged; now also tested offline (refusals before any engine is created).", "FIXED (offline guard tests); SQL Server run NOT EXECUTED",
             f"PASSED offline: {T}::test_the_sql_server_scratch_guard_refuses_before_connecting (5 cases)"),
    "D-18": ((7,), "Unchanged; only SQL Server can prove the ALTER sequence.", None, "NOT EXECUTED on SQL Server"),
}

NC = [
    ("NC-1", "Doctors/lab staff provider-wide National-ID lookup", (3, 4), "BLOCKED (owner decision OD-CN-13)", "'Own patients' / 'diagnostic patients' definitions not given; not invented."),
    ("NC-2", "Receptionist limited to assigned branches", (3,), "PARTIAL (OD-CN-01, OQ-B2, D-31)", "Directory and appointment reads scoped; transition mode and NID lookup scope are owner decisions."),
    ("NC-5", "Phone masked/minimized", (3, 4), "BLOCKED (owner decision OD-CN-14)", "Visibility per role not given; new tables store phones encrypted and masked."),
    ("NC-7", "Booking must not create a branch registration", (3, 5), "BLOCKED (owner decision OD-CN-15)", "Needs explicit branch registration first; would change booking contracts of portal, staff UI and voice/MCP."),
]


def cats(c):
    return "; ".join(f"{n} {CATEGORIES[n]}" for n in c)


def md_table(header, rows):
    esc = lambda v: str(v).replace("|", "\\|").replace("\n", " ")
    lines = ["| " + " | ".join(header) + " |", "|" + "---|" * len(header)]
    lines += ["| " + " | ".join(esc(v) for v in r) + " |" for r in rows]
    return "\n".join(lines)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    reqs = list(csv.DictReader(open(AUDIT / "B_TRACEABILITY_MATRIX.csv", encoding="utf-8")))
    unknown = set(REQ) - {r["Requirement ID"] for r in reqs}
    assert not unknown, unknown
    header = list(reqs[0].keys())
    header[header.index("Final status")] = "Audit final status"
    header += ["Closure change (21 Nov)", "Closure test evidence", "Closure final status"]
    out = []
    for r in reqs:
        change, ev, status = REQ.get(r["Requirement ID"], ("No change", "", None))
        row = [r[k] for k in r] + [change, ev, status or r["Final status"]]
        out.append(row)
    with open(OUT / "D_TRACEABILITY_MATRIX.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(header); w.writerows(out)
    from collections import Counter
    before = Counter(r["Final status"].split(" (")[0] for r in reqs)
    after = Counter(row[-1].split(" (")[0] for row in out)
    changed = [row for row in out if row[0] in REQ]
    md = ["# D. Traceability matrix — engineering closure 21 Nov 2026", "",
          f"{len(out)} requirements, same IDs and audit columns as `audit_2026-11-21/B_TRACEABILITY_MATRIX`; the closure adds three columns.",
          "Generated by `tools/closure_registers.py` from the audit CSV. **No row is VERIFIED on the basis of SQL Server**: nothing has run there.", "",
          "| Final status | Audit | Closure |", "|---|---|---|"]
    for k in sorted(set(before) | set(after)):
        md.append(f"| {k} | {before.get(k, 0)} | {after.get(k, 0)} |")
    md += ["", "## Rows touched by the closure", "",
           md_table(["ID", "Requirement", "Audit final status", "Closure change", "Closure test evidence", "Closure final status"],
                    [[r[0], r[1], r[10], r[11], r[12], r[13]] for r in changed]),
           "", "## Complete matrix", "", md_table(["ID", "Requirement", "Audit final status", "Closure final status"], [[r[0], r[1], r[10], r[13]] for r in out])]
    (OUT / "D_TRACEABILITY_MATRIX.md").write_text("\n".join(md) + "\n", encoding="utf-8")

    defs = list(csv.DictReader(open(AUDIT / "C_DEFECT_REGISTER.csv", encoding="utf-8")))
    assert not set(DEF) - {d["ID"] for d in defs}
    dh = list(defs[0].keys())
    dh[dh.index("Status")] = "Audit status"
    dh += ["Closure category", "Closure disposition", "Closure status", "Closure evidence"]
    drows = []
    for d in defs:
        c, disp, st, ev = DEF.get(d["ID"], ((), "No change since the audit", None, ""))
        drows.append([d[k] for k in d] + [cats(c), disp, st or d["Status"], ev])
    with open(OUT / "E_DEFECT_REGISTER.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(dh); w.writerows(drows)
        w.writerow([]); w.writerow(["NC", "Non-conformance", "Closure category", "Closure status", "Reason"])
        for n in NC:
            w.writerow([n[0], n[1], cats(n[2]), n[3], n[4]])
    open_items = [r for r in drows if not r[-2].startswith(("FIXED", "NOT A DEFECT", "CLOSED"))]
    md = ["# E. Defect register — engineering closure 21 Nov 2026", "",
          f"{len(drows)} defects (IDs unchanged from `audit_2026-11-21/C_DEFECT_REGISTER`) and 4 open non-conformances.",
          "Categories: " + "; ".join(f"{k} {v}" for k, v in CATEGORIES.items()) + ".", "",
          "## Dispositions decided in the closure", "",
          md_table(["ID", "Severity", "Audit status", "Category", "Disposition", "Closure status", "Evidence"],
                   [[r[0], r[1], r[2], r[9], r[10], r[11], r[12]] for r in drows if r[0] in DEF]),
          "", "## Non-conformances", "", md_table(["NC", "Non-conformance", "Category", "Status", "Reason"], [[n[0], n[1], cats(n[2]), n[3], n[4]] for n in NC]),
          "", "## Every defect", "", md_table(["ID", "Severity", "Audit status", "Closure status"], [[r[0], r[1], r[2], r[11]] for r in drows]),
          "", f"Still open after the closure: {', '.join(r[0] for r in open_items) or 'none'}. None of them is a safe code fix without a decision."]
    (OUT / "E_DEFECT_REGISTER.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("requirements", len(out), dict(after)); print("defects", len(drows), "open", [r[0] for r in open_items])


main()
