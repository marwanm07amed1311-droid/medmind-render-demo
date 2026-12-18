# SQL Server validation handover (deliverable H)

**Status: PREPARED — NOT EXECUTED.** Nothing in this guide has been run. No SQL Server was reachable
from the engineering environment. `MedMind_Booking_DB` and `MedMind_Audit_Final2` were never accessed.
No migration, SQL script or SQL Server test has been executed. Statuses change only when the
recording log in section 11 is completed.

This guide extends `docs/clinical_network/audit_2026-11-21/F_SQLSERVER_VERIFICATION_PACKAGE.md`
with the closure revision `o8c0e2a4b6d7` (coded cancellation reasons). Where the two differ, this guide wins.

| Item | Value |
|---|---|
| Baseline revision (18 Nov delivery database) | `g1b7d4c9e2a8` |
| Clinical-network revision | `n7b9d1f3a5c6` |
| **Head (this delivery)** | **`o8c0e2a4b6d7`**, linear chain, 23 revisions |
| Reviewed SQL | `docs/clinical_network/sql/upgrade_g1b7d4c9e2a8_to_n7b9d1f3a5c6.sql`, `upgrade_n7b9d1f3a5c6_to_o8c0e2a4b6d7.sql` and the two matching `downgrade_*.sql` |
| Read-only checks | `scripts/sqlserver/validate_target.sql`, `scripts/sqlserver/verify_schema_after_upgrade.sql` |
| Writes (new database) | `scripts/sqlserver/verify_backup_restore.sql` |
| Integration tests | `tests/sqlserver/test_sqlserver_acceptance.py`: 13 tests |

## 1. Version and compatibility

- SQL Server **2016 SP1 or later**, database compatibility level **≥ 130**. The schema uses filtered unique
  indexes, `CREATE OR ALTER TRIGGER`, `DROP … IF EXISTS`, `THROW`, and `sp_getapplock`. `validate_target.sql` reports both values and fails below these minimums.
- Record whether `READ_COMMITTED_SNAPSHOT` is on (`validate_target.sql` reports it). The locking design works
  under both settings (see F §5, "Locking notes").
- Collation: record it. Codes such as cancellation reasons are compared as stored.

## 2. ODBC driver and Python dependencies

- **ODBC Driver 18 for SQL Server** on the machine that runs Alembic and the tests (`Get-OdbcDriver` on Windows,
  `odbcinst -q -d` on Linux). `DB_DRIVER` must match the installed driver name exactly.
- Python 3.11. `pip install -r requirements.txt` (pins Alembic 1.17.2, includes `pyodbc`, SQLAlchemy and pytest).
  `requirements-prod.txt` pins pyodbc 5.3.0 and SQLAlchemy 2.0.51 but **does not contain Alembic or pytest**.
- `sqlcmd` (for the `.sql` scripts, `-b` makes errors fail the command).

## 3. Create an isolated scratch database (owner approval required: OD-CN-16)

1. Use an instance with **no network route to production**.
2. Restore a copy of the agreed baseline under a **new** name, for example `MedMind_Scratch_WP10`. Do this twice for
   the two upgrade runs: an empty-data copy and a seeded copy (representative data: patients, lab reports, audit rows,
   appointments, including cancelled ones).
3. On the scratch database only: `CREATE TABLE dbo.medmind_scratch_marker (id INT);`
4. Two people confirm instance, database name and isolation route, and sign section 11.

Never use `MedMind_Booking_DB`. Do not use `MedMind_Audit_Final2` unless an independent isolation check is recorded
first (the test harness then also needs `MEDMIND_ALLOW_AUDIT_BASELINE=yes`).

## 4. Target validation (before anything else)

```
sqlcmd -S <scratch-server> -E -d MedMind_Scratch_WP10 -v Expected="MedMind_Scratch_WP10" -i scripts\sqlserver\validate_target.sql -b
```

Expected `state` column:

| `alembic_version` | `state` | Action |
|---|---|---|
| `g1b7d4c9e2a8` | ready for upgrade | continue |
| `n7b9d1f3a5c6` | at P1: run alembic upgrade head (closure revision) | continue (only `o8c0` will be applied) |
| `o8c0e2a4b6d7` | already at head | go to section 7 |
| anything else | UNEXPECTED: stop and investigate | **stop** |

The script also fails when `DB_NAME()` differs from `Expected`, when the marker table is missing, or when the version
or compatibility level is too low. Save all result sets.

## 5. Connection configuration

Alembic and the API read the `DB_*` settings (`docs/ENVIRONMENT_CONFIGURATION.md`). In the shell that runs Alembic:

```
set APP_ENV=staging
set DB_SERVER=<scratch-server>
set DB_NAME=MedMind_Scratch_WP10
set DB_DRIVER=ODBC Driver 18 for SQL Server
python -m app.core.preflight
```

Guards that must stay in place (do not edit them to make a step pass):

- `migrations/env.py` → `ensure_safe_migration_target`: refuses unless `APP_ENV=staging` is in the **process**
  environment (a `.env` file cannot select it) and `DB_NAME` is explicit, non-empty, not `MedMind_Booking_DB` (any
  case), not the `.env.example` placeholder and free of `; = { }`.
- `tests/sqlserver/scratch_target.py`: refuses `odbc_connect` URLs, non-`mssql` URLs, names not listed in
  `MEDMIND_SQLSERVER_SCRATCH_APPROVED`, `MedMind_Booking_DB`, and `MedMind_Audit_Final2` without its flag; re-checks
  `SELECT DB_NAME()` on every connection and requires the marker table. These refusals are covered offline by
  `tests/clinical_network/test_closure_2026_11_21.py::test_the_sql_server_scratch_guard_refuses_before_connecting` (5 cases).
- `tools/test_guard` blocks `tests/sqlserver` in every offline run.

Note: the Alembic guard does not know about `MedMind_Audit_Final2`. Its protection is the approval process of section 3.

## 6. Apply the Alembic migrations

Review the four `.sql` files first. Then, on the **empty** copy:

```
alembic current            # g1b7d4c9e2a8
alembic upgrade head       # → o8c0e2a4b6d7
alembic current            # o8c0e2a4b6d7 (head)
```

Repeat on the **seeded** copy. Any existing row that violates a new CHECK stops the upgrade: record it, do not
disable the constraint. The closure revision only adds a nullable column, a FK to
`appointment_cancellation_reasons(code)` and the CHECK `cancellation_reason_code IS NULL OR status='cancelled'`,
so existing appointments cannot violate it.

## 7. Schema verification

```
sqlcmd -S <scratch-server> -E -d MedMind_Scratch_WP10 -i scripts\sqlserver\verify_schema_after_upgrade.sql -b
```

Every row must be `PASS`. It checks: head `o8c0e2a4b6d7`; the 72 clinical-network tables; all FKs and CHECKs trusted;
5 triggers enabled; 5 filtered indexes; the D-18 FK; the national-ID copy; **7b: the cancellation-reason column, FK
and CHECK**; RBAC seed counts.

## 8. Run the 13 SQL Server tests

```
set MEDMIND_SQLSERVER_SCRATCH_URL=mssql+pyodbc://@<scratch-server>/MedMind_Scratch_WP10?driver=ODBC+Driver+18+for+SQL+Server&trusted_connection=yes&TrustServerCertificate=yes
set MEDMIND_SQLSERVER_SCRATCH_APPROVED=MedMind_Scratch_WP10
python -I -B -m pytest -p no:cacheprovider --noconftest tests/sqlserver/test_sqlserver_acceptance.py -rA --junitxml=sqlserver_results.xml
```

`--noconftest` is required because the root `conftest.py` loads the offline guard, which blocks this directory by design.
Run it only against the approved scratch database. Without the URL every test skips with "NOT EXECUTED".

| # | Test | Proves |
|---|---|---|
| 1 | `test_migration_head_is_applied` | head `o8c0e2a4b6d7` and triggers present |
| 2 | `test_03_concurrent_slot_booking_has_one_winner` | one winner for a contested slot |
| 3 | `test_released_revision_cannot_be_updated_by_sql` | released report content is immutable (trigger) |
| 4 | `test_audit_rows_are_append_only` | audit rows cannot be deleted (trigger) |
| 5 | `test_filtered_unique_indexes_behave_on_sql_server` | filtered unique indexes |
| 6 | `test_outbox_rows_are_claimed_once_by_concurrent_publishers` | `UPDLOCK, READPAST` claims |
| 7 | `test_connected_database_is_the_approved_scratch` | connected database is the approved one |
| 8 | `test_clinical_network_constraints_are_trusted_and_triggers_enabled` | no untrusted constraint, no disabled trigger |
| 9 | `test_altered_columns_kept_their_foreign_keys` | D-18 |
| 10 | `test_notification_and_job_claims_have_one_winner` | D-13, D-14 |
| 11 | `test_audit_chain_stays_valid_under_concurrent_writers` | `sp_getapplock` chain under concurrency |
| 12 | `test_concurrent_release_of_one_report_has_one_winner` | D-16 |
| 13 | `test_composite_foreign_keys_refuse_cross_tenant_rows` | tenant isolation at FK level |

Some tests skip until seed data exists (released reports, approved revisions). Create it with the HTTP flows of
`tests/clinical_network/test_acceptance_scenarios.py` run against an API pointed at the scratch database.
A skipped test is recorded as SKIPPED, not PASSED.

The closure revision has no dedicated SQL Server test. It is covered by test 1 (head), section 7 row 7b, and the
offline tests `test_cancellation_code_migration_matches_the_model`, `test_cancellation_code_is_validated_and_written` and `test_check_constraint_keeps_codes_on_cancelled_rows_only` in
`test_closure_2026_11_21.py`. After seeding, also cancel one booking with a `reason_code` via
`POST /api/v1/staff/appointments/{appointment_reference}/cancel` and confirm the column is set.

## 9. Upgrade and downgrade safety

| Case | Command | Expected |
|---|---|---|
| Empty copy at head | `alembic downgrade n7b9d1f3a5c6` then `alembic upgrade head` | Both succeed, section 7 PASS again |
| Copy with appointments that carry a `cancellation_reason_code` | `alembic downgrade n7b9d1f3a5c6` | **Refused** by `_refuse_if` (codes would be lost); schema unchanged |
| Empty copy | `alembic downgrade g1b7d4c9e2a8` then `alembic upgrade head` | Both succeed |
| Seeded copy with manual lab reports or staff-audit rows with NULL user | `alembic downgrade g1b7d4c9e2a8` | **Refused**, schema unchanged |

Never downgrade a database that holds production data.

## 10. Backup/restore verification

```
sqlcmd -S <scratch-server> -E -v SourceDb="MedMind_Scratch_WP10" RestoreDb="MedMind_Scratch_WP10_Restore" BackupFile="D:\scratch\wp10.bak" -i scripts\sqlserver\verify_backup_restore.sql -b
```

COPY_ONLY backup with checksum, `RESTORE VERIFYONLY`, restore under the new name, row-count and Alembic-head comparison,
`DBCC CHECKDB`. Then point an API instance at the restored copy and call `GET /api/v1/ops/audit-chain/verify` for each
provider: expect `valid=true` (legacy unchained rows are reported separately).

## 11. Recording results

Store the evidence (sqlcmd output, `sqlserver_results.xml`, `alembic current` output) next to this log.

| Step | Date/time (UTC) | Operator / witness | Server / database (from `validate_target.sql`) | Result | Evidence file |
|---|---|---|---|---|---|
| Target validation (§4) | | | | | |
| Upgrade empty copy + schema verification (§6–7) | | | | | |
| Upgrade seeded copy + schema verification (§6–7) | | | | | |
| 13 SQL Server tests (§8): passed / failed / skipped | | | | | |
| Closure revision manual cancel check (§8) | | | | | |
| Downgrade refusals (§9) | | | | | |
| Downgrade + re-upgrade, empty copy (§9) | | | | | |
| Backup/restore + audit-chain verify (§10) | | | | | |

Only after this log is complete may the matching rows of the traceability matrix
(`docs/clinical_network/closure_2026-11-21/D_TRACEABILITY_MATRIX.csv`) move to VERIFIED. A failed step is
recorded as failed and becomes a new defect; the scripts and tests are not edited to make it pass.
