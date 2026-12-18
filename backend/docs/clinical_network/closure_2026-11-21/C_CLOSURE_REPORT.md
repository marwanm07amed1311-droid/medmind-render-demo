# C. Engineering closure report — 21 Nov 2026

**Final status: ENGINEERING HANDOVER READY — SQL SERVER VALIDATION PENDING.**

This is not a production-readiness claim. SQL Server has not been validated: no migration, script or
SQL Server test was executed. No database was accessed (not `MedMind_Booking_DB`, not
`MedMind_Audit_Final2`, not any other). Offline tests ran on in-memory SQLite (results: F).

Starting point: the audited delivery of 21 Nov (`MEDMIND_HANDOVER_2026-11-21_CLINICAL_NETWORK_AUDITED`),
continued in place. Nothing was restarted, reverted or removed.

## 1. Summary

| Area | Result |
|---|---|
| Remaining APIs | Emergency contacts and doctor specialties **implemented**. Coded cancellation reasons **implemented** (additive migration `o8c0e2a4b6d7`). Appointment types on bookings **not implemented**: needs contract decision OD-CN-22 |
| Defects | D-27, D-32, D-33 **fixed** (offline, mutation-checked). D-26, D-28, D-31, D-34 **open with a recorded disposition** (owner, policy or clinical decisions OD-CN-05/18/23/24) |
| Non-conformances | NC-1, NC-5, NC-7 BLOCKED (owner decisions OD-CN-13/14/15). NC-2 PARTIAL |
| Tests | 21 new closure tests; clinical suite 121 passed on sandbox libraries and on production pins; full suite with 0 regressions against both baselines (F) |
| Integration docs | Integration guide, API checklist, environment configuration, local setup, remaining dependencies, team handover guide, full OpenAPI (238 operations), generated endpoint inventory and environment reference |
| SQL Server | Handover guide H updated for the new head; guards unchanged; status NOT EXECUTED |
| Package | One canonical folder and one ZIP; manifest regenerated last (I) |

## 2. Closure register (WP-A)

| Item | Disposition | Category | Evidence |
|---|---|---|---|
| Emergency Contacts API | **DONE.** Patient self-service: `GET`/`POST /api/v1/patients/me/emergency-contacts`, `DELETE …/{contact_id}`. Identity-verified patients only (403 `IDENTITY_NOT_VERIFIED`); phone normalized (422 `INVALID_PHONE`), stored encrypted with a masked copy, output masked; max 5 (409 `EMERGENCY_CONTACT_LIMIT`); other patients' ids answer 404; audited. Staff visibility not built: OD-CN-21 | 2 | `test_emergency_contacts_are_self_service_masked_encrypted_and_isolated` |
| Doctor Specialties API | **DONE.** `GET /api/v1/doctors/{doctor_id}/specialties` (staff of the provider) and `PUT` (provider-settings permission; active same-provider specialties only, 422 `SPECIALTY_NOT_FOUND`; primary specialty unchanged; replace semantics; audited) | 2 | `test_doctor_specialties_are_provider_scoped` |
| Appointment Types in booking | **NOT DONE (decision).** Which channels choose a type and how a type maps to services, slots and duration is undefined, and a change touches the booking contracts of portal, staff UI and voice/MCP. Recorded as OD-CN-22. Types stay manageable and listable; tenant scope now tested | 3, 5 | `test_appointment_types_are_tenant_scoped` |
| Coded cancellation reasons | **DONE.** Optional `reason_code` on `POST /api/v1/staff/appointments/{appointment_reference}/cancel`, validated against active codes (422 `INVALID_CANCELLATION_REASON`), written in the same UPDATE as the status; response field `cancellation_reason_code`. Migration `o8c0e2a4b6d7`: nullable column, FK, CHECK; idempotent; downgrade refuses while codes exist | 2 | `test_cancellation_code_*`, `test_check_constraint_keeps_codes_on_cancelled_rows_only`, migration alignment |
| D-33 legacy diagnostics through the engine | **DONE** (see E) | 1 | `test_d33_*` |
| Radiology end-to-end test | **DONE**: CXR order → study → report → review → release → patient | — | `test_radiology_order_to_patient_release_end_to_end` |
| Diagnostics jobs test | **DONE**: job status tenant scope | — | `test_diagnostics_job_status_is_tenant_scoped` |
| Provider settings test | **DONE**: tenant scope and permission | — | `test_provider_settings_are_tenant_scoped_and_permissioned` |
| Negative authorization | **DONE** within the tests above (other provider, other patient, missing permission, unverified identity, revoked session/membership) | — | closure tests |
| Tenant/branch isolation | **DONE** offline for the new endpoints; SQL Server FK-level isolation remains test 13 of H (NOT EXECUTED) | 7 | closure tests; H §8 |
| Errors and retries | Error codes of the new endpoints documented and tested; retry rules in the integration guide/checklist. Outbox/notification retry behaviour unchanged (audit tests) | — | `INTEGRATION_GUIDE.md` §3, checklist D |
| Regression | Full suite compared by test id with the 18 Nov baseline and the audited delivery: 0 regressions | — | F |
| SQL Server guard | Refusals tested offline without creating an engine (5 cases) and skip without a URL | 7 | `test_the_sql_server_scratch_guard_*` |
| D-26 synthetic dataset | **OPEN**: owner/data-governance decision OD-CN-23 | 3, 4 | E |
| Repository layer | **Assessed, not refactored.** Repositories mix raw T-SQL (booking, locking hints) and ORM. A broad refactor would touch the locking paths SQL Server has not yet validated; the gain does not justify that risk now. The closure changes follow the existing pattern (raw UPDATE in `appointment_repository`, ORM in new services) | — | — |

## 3. Code changes (vs the audited delivery)

Application (14 files): `app/models/appointment.py`, `app/schemas/appointment.py`,
`app/repositories/appointment_repository.py`, `app/services/appointment_service.py`,
`app/services/emergency_contact_service.py` (new), `app/api/routers/patient_portal.py`,
`app/api/routers/compliance.py`, `app/services/diagnostic_write_authorization.py` (new),
`app/services/pathology_persistence_adapter.py`, `app/services/radiology_persistence_adapter.py`,
`app/api/routers/diagnostics.py`, `app/api/dependencies.py`, `app/security/signing.py`,
`app/services/medical_document_service.py`.

Migration: `migrations/versions/o8c0e2a4b6d7_closure_appointment_cancellation_code.py` (new head).

Tests: `tests/clinical_network/test_closure_2026_11_21.py` (new, 21 tests). Five existing tests had their
expected Alembic head moved from `n7b9d1f3a5c6` to `o8c0e2a4b6d7`; each now also asserts the new revision's
parent, so they are stricter, not weaker. No test was deleted, skipped or relaxed.

SQL: `scripts/sqlserver/validate_target.sql` (state for the new head), `verify_schema_after_upgrade.sql` (head and a
new check 7b), rendered `docs/clinical_network/sql/*o8c0e2a4b6d7*.sql`.

Full lists with SHA-256: `CLOSURE_CHANGES_VS_AUDITED_SHA256.csv` in the closure delivery folder, plus
`closure_vs_audited.diff`.

### Compatibility

- No endpoint removed or renamed; no request field made required; response fields only added.
- Stricter behaviour, by design: legacy diagnostics persistence refuses callers who fail the engine (D-33);
  download links stop working after logout, membership deactivation or identity withdrawal (D-27).
- The AI chat path (`/ai/chat`, service identity) is unchanged: the authorizer is bound only in the two
  staff persistence routes.

## 4. Defect and NC dispositions

See E for the full register. Category numbers: 1 safe code fix, 2 additive improvement, 3 owner decision,
4 clinical/business policy decision, 5 external contract, 6 infrastructure, 7 must remain for SQL Server validation.

| ID | Category | Closure status |
|---|---|---|
| D-26 | 3, 4 | OPEN: OD-CN-23 |
| D-27 | 1 | FIXED (offline) |
| D-28 | 4 | OPEN: behaviour preserved, OD-CN-05 |
| D-31 | 3, 4 | OPEN: OD-CN-18, no data-model change |
| D-32 | 1 | FIXED (offline) |
| D-33 | 1, 5 | FIXED (offline); AI pipeline owner informed through `REMAINING_INTEGRATION_DEPENDENCIES.md` |
| D-34 | 4 | OPEN: OD-CN-24, no invented matching |
| NC-1 | 3, 4 | BLOCKED: OD-CN-13 |
| NC-2 | 3 | PARTIAL: OD-CN-01 |
| NC-5 | 3, 4 | BLOCKED: OD-CN-14 |
| NC-7 | 3, 5 | BLOCKED: OD-CN-15 |

## 5. Acceptance criteria

| # | Criterion | Result |
|---|---|---|
| 1 | No database accessed, no SQL executed, no Alembic against a database | Met |
| 2 | Guards intact (`db_target`, `migrations/env.py`, `scratch_target`, `tools/test_guard`) | Met; refusals now also tested |
| 3 | No weakened, deleted or skipped tests | Met (§3) |
| 4 | Safe fixes implemented, the rest dispositioned with evidence | Met (§4, E) |
| 5 | No invented owner, clinical or business decisions | Met: OD-CN-21..24 recorded instead |
| 6 | Migrations consistent (single head, model = migration, rendered SQL) | Met offline (F) |
| 7 | Documentation matches code and OpenAPI | Met: endpoints, fields, settings and test names checked against the code |
| 8 | Requirement and defect IDs preserved | Met (D, E generated from the audit registers) |
| 9 | Offline tests run and recorded, 0 regressions | Met (F) |
| 10 | SQL Server work prepared and NOT EXECUTED | Met (H) |
| 11 | No secrets or real patient data in the package | Met (I secrets scan) |
| 12 | No production-readiness or SQL Server verification claim | Met |

## 6. What the team does next

1. SQL Server validation (H) on an approved scratch database (OD-CN-16).
2. Owner decisions OD-CN-01, 05, 13–15, 18, 21–24.
3. Component integration with `docs/API_INTEGRATION_CHECKLIST.md`.
4. Infrastructure: object storage and key vault (OD-CN-08), ClamAV (OD-CN-09), notification providers, push registry (OD-CN-19).
