# F. Final test verification report — engineering closure, 21 Nov 2026

Every figure comes from a run made during the closure and recorded as JUnit XML (the XML files are in the
closure delivery folder, `test_results/`). Offline runs, SQL Server tests and external integrations are
reported separately. **No database server was contacted.** All database-backed tests used private
in-memory SQLite.

## 1. Environment

| Item | Value |
|---|---|
| OS / Python | Linux, CPython 3.13.18 (both environments) |
| Sandbox libraries | FastAPI 0.165.0, SQLAlchemy 2.1.9, Pydantic 2.13.5, Alembic 1.17.2, pytest 9.1.1 |
| Production pins (`requirements-prod.txt`, separate virtual environment) | FastAPI 0.139.2, SQLAlchemy 2.0.51, Pydantic 2.13.4, Alembic 1.17.2 (from `requirements.txt`) |
| Guard | root `conftest.py` + `tools/test_guard` (offline mode; 13 files blocked, including `tests/sqlserver/test_sqlserver_acceptance.py`; 2 more blocked while the held-out `Database_latest` files are absent) |
| Not available | SQL Server, ClamAV, SMS/WhatsApp/e-mail providers, external FHIR validator, `torch`, `sentence_transformers` |
| Source | clean copies of the final tree (no `__pycache__`) in folders named `Backend` |

## 2. Offline results

Command form: `python -I -B -m pytest -p no:cacheprovider -rfE [--continue-on-collection-errors] --junitxml=<file>`
(run from the folder `Backend`; `pytest.ini` already adds `-q`).

| # | Run | Command target | Collected | Passed | Failed | Errors | Skipped | Collection errors | Time |
|---|---|---|---|---|---|---|---|---|---|
| 1 | Clinical-network suite, sandbox libraries | `tests/clinical_network` | 121 | **121** | 0 | 0 | 0 | 0 | 317 s |
| 2 | Clinical-network suite, **production pins** | `tests/clinical_network` | 121 | **121** | 0 | 0 | 0 | 0 | 326 s |
| 3 | Whole backend, sandbox libraries | all, `--continue-on-collection-errors` | 2 990 cases ¹ | **2 594** | 227 | 163 | 6 | 60 | 630 s |

¹ The pytest summary line also counts 10 passing subtests (3 000 in the JUnit `tests` attribute).

Static checks: `python -I -m compileall -q app migrations tests scripts/docs tools` → exit 0. `pyflakes app` →
18 messages, **identical** to the audited delivery (no new warning); the new scripts and services are clean
(the closure test file's only messages are the intended fixture re-imports, as in the audit tests).

## 3. Regression comparison (by test id, UUIDs normalised; `audit_2026-11-21/tools/junit_summary.py`)

| Baseline | Baseline totals | Regressions (passed → fail) | New failing tests | Removed tests |
|---|---|---|---|---|
| Original handover, 18 Nov (`orig_full.final.xml`) | 2 472 passed, 227 failed, 163 errors, 6 skipped | **0** | **0** | **0** |
| Audited delivery, 21 Nov (`post_full.xml`) | 2 573 passed, 227 failed, 163 errors, 6 skipped | **0** | **0** | **0** |
| Run 1 vs run 2 (sandbox vs pins) | 121 / 121 | 0 | 0 | 0 |

+21 passing tests versus the audited delivery: exactly the new `test_closure_2026_11_21.py`.

The 227 failures, 163 errors and 60 collection errors are the **same test ids and the same modules** as in both
baselines. They are environmental. Collection errors: 29 modules need `torch`, 18 need `sentence_transformers`,
12 import `app.db.session` attributes hidden by the offline guard, 1 needs `stage0_offline_plugin`. Failures
and errors: the offline guard refusing database access, the held-out `Database_latest` files being absent
by design, and the missing ML packages (audit report E §2). None of them is
caused by the closure, and none was reclassified, skipped or deleted.

## 4. Closure tests (`tests/clinical_network/test_closure_2026_11_21.py`, 21 tests, all PASSED offline)

| Test | Covers |
|---|---|
| `test_cancellation_code_migration_matches_the_model` | Migration `o8c0e2a4b6d7` column, FK, CHECK = model |
| `test_cancellation_code_is_validated_and_written` | Staff cancel with valid, unknown and inactive codes; response field; stored value |
| `test_check_constraint_keeps_codes_on_cancelled_rows_only` | CHECK text and behaviour |
| `test_emergency_contacts_are_self_service_masked_encrypted_and_isolated` | Masked output, encrypted storage, limit 5, other patient 404, unverified 403, no staff route |
| `test_doctor_specialties_are_provider_scoped` | Other provider 404, permission, unknown specialty 422 |
| `test_provider_settings_are_tenant_scoped_and_permissioned` | Tenant scope, permission |
| `test_appointment_types_are_tenant_scoped` | Tenant scope |
| `test_radiology_order_to_patient_release_end_to_end` | CXR order → study → report → review → release → patient |
| `test_diagnostics_job_status_is_tenant_scoped` | Job status across tenants |
| `test_d33_result_writes_go_through_the_engine` | D-33 authorizer (mutation-checked) |
| `test_d33_adapters_authorize_before_writing_and_routes_bind_the_authorizer` | Adapters refuse before any write; both routes bind the authorizer |
| `test_d27_a_patient_link_dies_with_the_session` | D-27 (mutation-checked) |
| `test_d27_a_staff_link_dies_with_the_membership` | D-27 |
| `test_d27_a_patient_link_dies_when_identity_is_withdrawn` | D-27 |
| `test_d32_the_production_repository_must_carry_a_session` | D-32 |
| `test_the_sql_server_scratch_guard_refuses_before_connecting` ×5 | Booking DB (even if "approved"), unapproved name, `odbc_connect`, SQLite URL, Audit_Final2 without its flag; asserts no engine is created |
| `test_the_sql_server_tests_skip_without_a_scratch_url` | Skip, "NOT EXECUTED" |

Mutation check: with the D-27 or D-33 fix removed, the corresponding tests fail; with the fix restored they pass.

## 5. Offline consistency checks (no database)

| Check | Result |
|---|---|
| Alembic chain linear, one head `o8c0e2a4b6d7`, parent `n7b9d1f3a5c6` | PASSED (`test_migration_alignment`, `test_doctor_verification`, `test_synthetic_schema_dataset`, `test_audit_remediation`) |
| Mapped tables | 119 (unchanged; the closure adds a column, no table) |
| FK targets | 260 FKs, 0 without a matching key |
| Rendered closure SQL = offline render of the migration (statements compared) | Identical, upgrade and downgrade |
| OpenAPI regenerated from the final tree | Identical to `docs/openapi_full.json` (238 operations, 208 paths) and to the clinical-network subset (145) |
| Endpoint inventory regenerated | Identical to `docs/API_ENDPOINT_INVENTORY.md` |

## 6. SQL Server tests — NOT EXECUTED

`tests/sqlserver/test_sqlserver_acceptance.py`: **13 tests, NOT EXECUTED.** No authorized scratch SQL Server was
available, and none was contacted. The offline guard blocks the file, as intended. The procedure is in
`docs/SQLSERVER_VALIDATION_HANDOVER.md`; their status can change only through its §11 log.

The same applies to migrations on SQL Server, `validate_target.sql`, `verify_schema_after_upgrade.sql`, the
downgrade checks and `verify_backup_restore.sql`: all **NOT EXECUTED**.

## 7. External integrations — NOT EXECUTED

Notification webhooks (SMS, WhatsApp, e-mail), ClamAV scanning, object storage, push delivery, FHIR validation
with an external validator, the AI/LLM services, the voice gateway and the MCP server against a running backend:
none was run. Their offline contract tests (doubles) are part of runs 1–3.
