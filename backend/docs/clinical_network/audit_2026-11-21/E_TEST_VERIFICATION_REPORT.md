# E. Test verification report — independent audit, 21 Nov 2026

Every figure below comes from a run made during this audit and recorded as JUnit XML. Nothing was run
against any SQL Server database. `MedMind_Booking_DB` and `MedMind_Audit_Final2` were never
accessed, and neither was any other database: all database-backed tests used private in-memory SQLite.

## 1. Environment

| Item | Value |
|---|---|
| OS / Python | Linux 6.18, CPython 3.13.18 (sandbox); production pins in a separate virtual environment, CPython 3.13.18 |
| Sandbox libraries | FastAPI 0.165.0, SQLAlchemy 2.1.9, Pydantic 2.13.5, Alembic 1.17.2, pytest 9.1.1 |
| Production pins (`requirements-prod.txt`) | FastAPI 0.139.2, SQLAlchemy 2.0.51, Pydantic 2.13.4, Alembic 1.17.2 |
| Guard | `conftest.py` + `tools/test_guard` (offline mode: database drivers, PowerShell and held-out files blocked; 15 test files blocked) |
| Database | in-memory SQLite (`tests/weekly_sqlite.py`); clinical suite with `PRAGMA foreign_keys=ON` (new, D-24) |
| Not available | SQL Server, ClamAV daemon, SMS/WhatsApp/e-mail providers, external FHIR validator, `torch`, `sentence_transformers` |

## 2. Commands and results

All runs: `python -I -B -m pytest -p no:cacheprovider -rfE [--continue-on-collection-errors] --junitxml=...`
from a folder named `Backend`. The name matters: 7 synthetic-dataset tests read `../Backend/...`
paths (finding D-25).

| # | Run | Code | Collected | Passed | Failed | Errors | Skipped | Time |
|---|---|---|---|---|---|---|---|---|
| 1 | Clinical-network suite, before remediation | delivered ZIP | 72 | **72** | 0 | 0 | 0 | 190 s |
| 2 | Clinical-network suite, after remediation (sandbox libs) | remediated | 100 | **100** | 0 | 0 | 0 | 241 s |
| 3 | Clinical-network suite, after remediation, **production pins** | remediated | 100 | **100** | 0 | 0 | 0 | 240 s |
| 4 | Whole backend, original handover (18 Nov) | baseline | 2 878 ¹ | 2 472 | 227 | 163 | 6 | 215 s |
| 5 | Whole backend, delivered 21 Nov code | delivered ZIP | 2 951 ¹ | 2 545 | 227 | 163 | 6 | 444 s |
| 6 | Whole backend, after remediation | remediated | 2 979 ¹ | **2 573** | 227 | 163 | 6 | 510 s |

¹ Includes 10 passing subtests counted by pytest's summary line, plus the `--continue-on-collection-errors` run.
Each whole-backend run also reports **60 collection errors** that stop those modules from loading. They are
identical in all three runs: 29 `torch` and 18 `sentence_transformers` not installed; 11 + 1 `app.db.session` attributes
hidden by the offline guard; 1 `stage0_offline_plugin`.

**Comparison by test id** (`scripts`: `junit_summary.py`, UUID-normalised parameter ids):

- Original → remediated: **0 regressions** (no test that passed now fails), **0 new failing tests**, 0 tests removed.
- Original → delivered: 0 regressions. The audit's first run showed one regression and 7 extra failures. Both were
  artefacts of the audit's own copies, not of the code: stale bytecode written before a folder rename, and a folder not named
  `Backend`. A clean re-run (row 5) has none.
- New tests: +72 clinical (delivery), +28 audit-remediation tests, +1 legacy directory test (exact phone match).

### Reconciliation with the 21 Nov completion report

| Claim | Audit result |
|---|---|
| 72 clinical tests pass | **Confirmed** (row 1). |
| Same suite on production pins | **Confirmed** for the remediated suite (row 3). |
| 2 555 passed / 227 failed / 163 errors / 0 new failures | Numbers reproduce when the 10 passing subtests are included (2 545 test cases + 10 subtests = 2 555). **0 new failures confirmed.** The report did not state the subtest convention, the need for `--continue-on-collection-errors`, the 60 collection errors, or the folder-name dependence (D-25). |

### Nature of the 227 failures and 163 errors (pre-existing, identical in the original)

All 390 occur unchanged in the original handover. Grouped by cause (sample of the final `E` line per test):

- the offline guard refuses database access (`cannot import name 'settings'/'engine' from 'app.db.session'`, ST-01 `DatabaseSessionRefused`), for example in `test_staff_appointments.py`, `test_booking_service_auth.py`, `test_api_baseline.py`, `test_service_auth_defaults.py`;
- held-out `Database_latest` files are absent, by design (they must not be opened); for example `test_scratch_db_guard_offline.py`, `test_db_target_guard_offline.py`;
- `sentence_transformers` and `torch` are not installed.

The audit did not change any of these tests.

## 3. Modified legacy tests: were they weakened?

Diff against the original handover (`MEDMIND_CLINICAL_NETWORK_IMPLEMENTATION_2026-11-21/existing_tests_changes.diff` plus this audit):

| File | Change | Verdict |
|---|---|---|
| `test_doctor_verification.py` | Head assertion moved to `n7b9d1f3a5c6`; adds `h2c4…` → `g1b7…` link | Not weakened (stronger chain check) |
| `test_ehr_clinical_models.py` | Drift search also reads later revisions | Slightly broader text search. Compensated by `test_migration_alignment.py` (exact ORM ↔ migration comparison) and the new FK/ALTER tests |
| `test_lab_report_model.py` | Attachment nullable; UNIQUE constraint → filtered unique index | Intended P0.3 change. The new assertion checks uniqueness **and** the filter |
| `test_staff_audit_model.py` | Expected column set extended | Not weakened |
| `test_synthetic_schema_dataset.py` | Head ≠ dataset revision accepted | Reflects that the dataset lags the schema (open item **D-26**), not a weakening of a control |
| `test_weekly_patients_and_analytics.py` | Directory needs `q`; exact phone match; new test | Implements owner decision WP-0 §2 (verified in `05_HISTORY/Decisions/…/WP0_OWNER_DECISION_RECORD.md`) |
| `tools/test_guard/medmind_test_guard.py` | Blocks `tests/sqlserver/…` | Safety: keeps database tests out of offline runs |
| Clinical tests (this audit) | `/patient-auth/verify` calls now send the registration password; the helper asserts the verify call succeeds | API contract change (D-02). Stricter, not weaker |

## 4. Acceptance tests (gap analysis §7): offline evidence

| # | Test(s) | Assertions checked by the audit | Offline | SQL Server |
|---|---|---|---|---|
| 1 | `test_01` | Other lab gets 404 for order and report; other hospital gets 404 for the chart | PASSED | NOT EXECUTED |
| 2 | `test_02` | Identity linking alone gives no chart access | PASSED | NOT EXECUTED |
| 3 | `test_03` | **Declaration only**: filtered unique index on the slot | PASSED (weak) | NOT EXECUTED (`tests/sqlserver::test_03`) |
| 4 | `test_04`, `04b` | Valid referral accepted; unapproved pair, wrong patient, mismatched encounter and self-activation rejected | PASSED | NOT EXECUTED |
| 5 | `test_05`, `05b` | Lab sees only its order and minimum data; accession unique per lab | PASSED | NOT EXECUTED |
| 6 | `test_06`, `06b`, `06c` | Release provenance; author cannot release; quarantined document blocks release | PASSED | NOT EXECUTED |
| 7 | `test_07` + audit `d13` | Failure injection rolls back everything; duplicate delivery harmless; one claim per job | PASSED | NOT EXECUTED |
| 8 | `test_08`, `08b` | Neutral text (no value, name, ID or link); unverified e-mail never used; revoked consent leaves only the inbox | PASSED | NOT EXECUTED |
| 9 | `test_09`, `09b`, `09c` + audit `d01`, `d02`, `d04` | Own released record only; unverified identity sees nothing; signed URL expiry and tamper; **squatting and pre-verification leaks closed** | PASSED | NOT EXECUTED |
| 10 | `test_10`, `10b` + audit `d06` | Ordering doctor needs a grant and care; expiry and withdrawal end access; unrelated doctor 404 | PASSED | NOT EXECUTED |
| 11 | `test_11`, `11b` | Service identity cannot sign or release; AI extraction alone never released | PASSED | NOT EXECUTED |
| 12 | `test_12` + audit `d13`–`d15` | Retry, dead letter, exactly one message. Push is no longer dispatched (D-17): the scenario's "no duplicate push" is met for SMS only | PASSED | NOT EXECUTED |
| 13 | `test_13` + audit `d16` | Amendment keeps versions and notifies; concurrent release answers 409 | PASSED | NOT EXECUTED |
| 14 | `test_14` + audit `d20`, `d23` | Audit chain valid; FHIR scope; FHIR JSON without nulls; correlation id. **Backup/restore NOT EXECUTED** | PASSED (partial) | NOT EXECUTED |
| 15 | `test_15` | New lab onboards and releases with no code or schema change | PASSED | NOT EXECUTED |

## 5. Not executed / blocked

| Item | Status | Reason |
|---|---|---|
| `tests/sqlserver/test_sqlserver_acceptance.py` (13 tests: 6 delivered + 7 added by the audit) | NOT EXECUTED | No authorized, isolated SQL Server scratch database |
| `alembic upgrade` / `downgrade` on SQL Server | NOT EXECUTED | Same |
| `scripts/sqlserver/validate_target.sql`, `verify_schema_after_upgrade.sql`, `verify_backup_restore.sql` | NOT EXECUTED | Same |
| Real ClamAV, SMS/WhatsApp/e-mail delivery, external FHIR validator | NOT EXECUTED | Not available in the sandbox |
| 15 guard-blocked legacy test files | BLOCKED by design | Database integration, PowerShell or held-out data |

## 6. Static checks

- `pyflakes` on all 38 modified, 83 new and the audit's files. Remaining messages are false positives: fixture injection in the test module, and the `app.models.guards` import kept for its side effect. The unused imports in `test_doctor_verification.py` were there before.
- The offline Alembic chain renders upgrade and downgrade. The rendered SQL in `docs/clinical_network/sql/` matches a fresh render, apart from the transaction and `alembic_version` lines that the CLI adds.
- OpenAPI regenerated from the routers: 140 operations (139 delivered + 1 added).
