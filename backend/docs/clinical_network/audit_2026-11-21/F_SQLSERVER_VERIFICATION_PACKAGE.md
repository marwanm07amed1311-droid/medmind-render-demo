# F. SQL Server verification package — prepared, NOT EXECUTED

**Status:** nothing in this package has been run. No SQL Server was reachable from the audit environment.
`MedMind_Booking_DB` was never accessed. `MedMind_Audit_Final2` was not accessed either: its identity and
isolation could not be verified, so it was not used. Statuses of the 6 original SQL Server tests, the
migrations and backup/restore therefore stay **NOT EXECUTED**. The same applies to the 7 tests added by this audit.

## 0. Contents

| File | Purpose | Writes? |
|---|---|---|
| `scripts/sqlserver/validate_target.sql` (new) | Pre-flight checks: connected `DB_NAME()`, marker table, version ≥ 2016 SP1, compatibility ≥ 130, Alembic state, session count, row counts | Read-only |
| `docs/clinical_network/sql/upgrade_g1b7d4c9e2a8_to_n7b9d1f3a5c6.sql` | Reviewed upgrade script (offline render, corrected for D-18 and D-19) | DDL (review only) |
| `docs/clinical_network/sql/downgrade_n7b9d1f3a5c6_to_g1b7d4c9e2a8.sql` | Reviewed downgrade script; refuses lossy steps | DDL (review only) |
| `scripts/sqlserver/verify_schema_after_upgrade.sql` (new) | Checks each item and reports PASS/FAIL: 72 tables, trusted FKs/CHECKs, 5 triggers enabled, 5 filtered indexes, D-18 FK, national-ID copy, RBAC seed | Read-only |
| `tests/sqlserver/test_sqlserver_acceptance.py` | 13 integration tests (6 delivered + 7 added) | Writes test rows to the scratch DB |
| `tests/sqlserver/scratch_target.py` (hardened, D-30) | Refuses non-approved names, `odbc_connect` and `MedMind_Booking_DB`; re-checks `DB_NAME()` on **every** connection | — |
| `scripts/sqlserver/verify_backup_restore.sql` | COPY_ONLY backup with checksum, verify, restore under a new name, row-count and head comparison, `DBCC CHECKDB` | Creates a new database |

## 1. Prerequisites (owner approval required: OD-CN-16)

1. An **isolated** SQL Server 2016 SP1+ instance with no route to production. The scratch database is restored from the
   agreed baseline under a new name, for example `MedMind_Scratch_WP10`.
2. `CREATE TABLE dbo.medmind_scratch_marker (id INT);` run **on the scratch database only**.
3. Two people confirm the instance, the database name and the isolation route, and sign the log in section 8.

## 2. Target validation (before anything else)

```
sqlcmd -S <scratch-server> -E -d MedMind_Scratch_WP10 -v Expected="MedMind_Scratch_WP10" -i scripts\sqlserver\validate_target.sql -b
```
Expected: `alembic_version = g1b7d4c9e2a8` ("ready for upgrade"), no exception, and the result sets saved to the log.

## 3. Upgrade on an empty and on a seeded copy (Definition of Done §9)

Run the following steps twice: once on an empty-data restore and once on a seeded restore. The seeded restore is a
copy of the agreed baseline with representative data, including patients, lab reports and audit rows.

```
set APP_ENV=staging
set DB_NAME=MedMind_Scratch_WP10
alembic current                      # g1b7d4c9e2a8
alembic upgrade head                 # n7b9d1f3a5c6
sqlcmd ... -i scripts\sqlserver\verify_schema_after_upgrade.sql -b   # every row PASS
```
What this proves, and what the offline audit could not:

- D-18: `ALTER COLUMN lab_reports.diagnostic_attachment_id` succeeds, because its FK is dropped first and re-created after. The script checks that the FK exists again and is trusted.
- D-19: the national-ID copy completes on real data.
- All CHECK constraints are created **trusted** (`WITH CHECK`) on existing rows. An existing row that violates a new CHECK stops the upgrade; record any such row.

## 4. Downgrade safety

| Case | Command | Expected |
|---|---|---|
| Copy at head with **no** data created by the new features | `alembic downgrade g1b7d4c9e2a8` then `alembic upgrade head` | Both succeed; `verify_schema_after_upgrade.sql` PASS again |
| Copy with manual lab reports, or staff-audit rows with NULL user | `alembic downgrade g1b7d4c9e2a8` | **Refused** by `_refuse_if` with a clear message; schema unchanged |
| Downgrade of `lab_reports` | — | The FK is dropped and re-created around the ALTER back to NOT NULL (D-18, downgrade side) |

Never downgrade a database that holds production data. The downgrade path exists to prove reversibility on scratch copies.

## 5. Integration tests

```
set MEDMIND_SQLSERVER_SCRATCH_URL=mssql+pyodbc://@<server>/MedMind_Scratch_WP10?driver=ODBC+Driver+18+for+SQL+Server&trusted_connection=yes&TrustServerCertificate=yes
set MEDMIND_SQLSERVER_SCRATCH_APPROVED=MedMind_Scratch_WP10
python -I -B -m pytest -p no:cacheprovider --noconftest tests/sqlserver/test_sqlserver_acceptance.py -rA
```
Some tests skip with "NOT EXECUTED: …" until seed data exists. To create it, run the HTTP flows of
`tests/clinical_network/test_acceptance_scenarios.py` against an API instance pointed at the scratch database,
up to *approved* for `test_concurrent_release_of_one_report_has_one_winner` and up to *released* for the trigger tests.

| Test | What it proves | Covers | Status |
|---|---|---|---|
| `test_migration_head_is_applied` | Head + 5 triggers present | migrations | NOT EXECUTED |
| `test_03_concurrent_slot_booking_has_one_winner` | Two concurrent bookings, one winner | scenario 3, C-4 | NOT EXECUTED |
| `test_released_revision_cannot_be_updated_by_sql` | Trigger blocks UPDATE of released content | F-9 | NOT EXECUTED |
| `test_audit_rows_are_append_only` | Trigger blocks DELETE of audit rows | H-1 | NOT EXECUTED |
| `test_filtered_unique_indexes_behave_on_sql_server` | 5 filtered unique indexes are filtered | 4.9 | NOT EXECUTED |
| `test_outbox_rows_are_claimed_once_by_concurrent_publishers` | UPDLOCK+READPAST never hands one row to two claimers | G-7 | NOT EXECUTED |
| **added** `test_connected_database_is_the_approved_scratch` | Connected DB is the approved scratch | D-30 | NOT EXECUTED |
| **added** `test_clinical_network_constraints_are_trusted_and_triggers_enabled` | No untrusted FK/CHECK, no disabled trigger | tenant isolation | NOT EXECUTED |
| **added** `test_altered_columns_kept_their_foreign_keys` | D-18 FK present, trusted; column nullable | D-18 | NOT EXECUTED |
| **added** `test_notification_and_job_claims_have_one_winner` | Two threads claim one notification job and one background job; exactly one wins each | D-13, D-14 | NOT EXECUTED |
| **added** `test_audit_chain_stays_valid_under_concurrent_writers` | 4 threads × 10 audit rows for one provider: `sp_getapplock` + `UPDLOCK, HOLDLOCK` give chain_seq 1..40, chain valid | H-1 locking | NOT EXECUTED |
| **added** `test_concurrent_release_of_one_report_has_one_winner` | Two reviewers release one approved revision: [200, 409], one release event | D-16 (`WITH (UPDLOCK, ROWLOCK)`) | NOT EXECUTED |
| **added** `test_composite_foreign_keys_refuse_cross_tenant_rows` | A service event pairing a patient with a provider they are not registered at is refused | tenant isolation | NOT EXECUTED |

### Locking notes the run should confirm

- **SQLAlchemy's SQL Server dialect ignores `with_for_update()`.** The audit found this while fixing D-16. Every row
  lock in this code is therefore an explicit table hint: the report release/amend `WITH (UPDLOCK, ROWLOCK)`, the queue
  candidates `WITH (UPDLOCK, READPAST, ROWLOCK)` and the audit chain head `WITH (UPDLOCK, HOLDLOCK)` under
  `sp_getapplock … @LockOwner = 'Transaction'`.
- Job claims do not depend on locks. They are a single conditional `UPDATE … WHERE status IN (…)` whose row count decides.
- Record whether READ_COMMITTED_SNAPSHOT is on (`validate_target.sql` reports it). The claims and hints above are
  correct under both settings; under RCSI, plain reads do not block.

## 6. Tenant isolation checks to run manually (after section 5)

1. `verify_schema_after_upgrade.sql` section 3: no untrusted constraints.
2. With two providers seeded, call the API as a doctor of provider B on provider A's patient. Expect 404, and an audit row with
   `outcome='denied'` and `reason_code` (`NO_ACTIVE_GRANT` / `NO_CARE_RELATIONSHIP`).
3. `test_composite_foreign_keys_refuse_cross_tenant_rows` (database-level guarantee).

## 7. Backup and restore (scenario 14, 5.9-c)

```
sqlcmd -S <scratch-server> -E -v SourceDb="MedMind_Scratch_WP10" RestoreDb="MedMind_Scratch_WP10_Restore" BackupFile="D:\scratch\wp10.bak" -i scripts\sqlserver\verify_backup_restore.sql -b
```
Afterwards, point an API instance at the restored copy and call `GET /api/v1/ops/audit-chain/verify` for each provider.
Expect `valid=true`. Legacy unchained rows are reported separately.

## 8. Recording template (fill in; do not change statuses without this record)

| Step | Date/time (UTC) | Operator / witness | Server / database (from `validate_target.sql`) | Result | Evidence file |
|---|---|---|---|---|---|
| Target validation | | | | | |
| Upgrade (empty) + schema verification | | | | | |
| Upgrade (seeded) + schema verification | | | | | |
| Downgrade refusal (seeded) | | | | | |
| Downgrade + re-upgrade (empty) | | | | | |
| `tests/sqlserver` (13 tests, `-rA` output) | | | | | |
| Backup / restore + audit-chain verify | | | | | |

Only after this log is complete may the corresponding rows of `B_TRACEABILITY_MATRIX` move from
IMPLEMENTED / NOT FULLY VERIFIED or BLOCKED to VERIFIED.
