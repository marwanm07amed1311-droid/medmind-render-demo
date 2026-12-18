# Continuation prompt (paste into a new conversation with the latest project ZIP and this folder)

You are continuing the MedMind backend after the **engineering closure of 21 Nov 2026**
(status: ENGINEERING HANDOVER READY — SQL SERVER VALIDATION PENDING). Read, in this order:

1. `Backend/docs/TEAM_INTEGRATION_HANDOVER_GUIDE.md`
2. `Backend/docs/clinical_network/closure_2026-11-21/C_CLOSURE_REPORT.md` (authoritative status)
3. `closure_2026-11-21/E_DEFECT_REGISTER.md` (open: D-26, D-28, D-31, D-34; NC-1, NC-2, NC-5, NC-7)
4. `closure_2026-11-21/D_TRACEABILITY_MATRIX.md`
5. `OWNER_DECISIONS_REQUIRED.md` (OD-CN-01 to 24)
6. `Backend/docs/SQLSERVER_VALIDATION_HANDOVER.md`
7. `Backend/docs/REMAINING_INTEGRATION_DEPENDENCIES.md`

Do not redo completed phases. The Alembic head is `o8c0e2a4b6d7`. Never connect to `MedMind_Booking_DB`.
Use `MedMind_Audit_Final2` only after an independent identity and isolation check. Do not weaken the guards
(`app/core/db_target.py`, `migrations/env.py`, `tests/sqlserver/scratch_target.py`, `tools/test_guard`).

Baseline to preserve:

- Run from a folder named `Backend`: `python -I -B -m pytest -p no:cacheprovider -rfE --continue-on-collection-errors --junitxml=…`
- Offline whole suite: 2 594 passed (+10 subtests), 227 failed, 163 errors, 6 skipped, 60 collection errors. All failures and errors are environmental and identical to the 18 Nov handover.
- `tests/clinical_network`: 121 passed, on sandbox libraries and on the production pins.
- Compare runs by test id with `audit_2026-11-21/tools/junit_summary.py old.xml new.xml`, which normalises UUIDs.
- Preserve CRLF line endings of files that have them (D-35).
- After route changes regenerate `docs/openapi_full.json` and `docs/API_ENDPOINT_INVENTORY.md` (`scripts/docs/`).

Next work, in priority order:

1. If an authorized scratch SQL Server is available, execute `docs/SQLSERVER_VALIDATION_HANDOVER.md`
   (target validation, upgrades on empty and seeded copies, schema verification, 13 tests, downgrade checks,
   backup/restore), fill in its §11 log, then update D and C.
2. Apply owner decisions as they arrive: OD-CN-01 (`assigned_only`), OD-CN-02 (MFA required), OD-CN-05 (D-28),
   OD-CN-13/14/15 (NC-1/5/7), OD-CN-18 (D-31 performing branch), OD-CN-19 (push), OD-CN-21 (staff view of
   emergency contacts), OD-CN-22 (appointment types on bookings), OD-CN-23 (D-26 dataset), OD-CN-24 (D-34 FHIR matching).
3. External FHIR validator run; infrastructure items (OD-CN-08, OD-CN-09).
4. Integration hand-offs:
   - Aya: SOAP LLM generator, conversation_messages, agent_tool_calls
   - Esraa: diagnostic AI → `ai_lab_report_id` provenance; legacy persistence routes now require an engine-authorized staff caller (D-33)
   - Marwan: portal UI (`docs/API_INTEGRATION_CHECKLIST.md`); emergency contacts and cancellation codes are new
