# SQL Server verification — prepared, NOT EXECUTED

> **Superseded by the 21 Nov closure:** the current procedure, including the closure revision
> `o8c0e2a4b6d7` (head), is `docs/SQLSERVER_VALIDATION_HANDOVER.md`. The revisions quoted below
> (`n7b9d1f3a5c6` as head) are historical.

> **Updated by the 21 Nov 2026 audit:** the complete, current procedure is
> `audit_2026-11-21/F_SQLSERVER_VERIFICATION_PACKAGE.md` (pre-flight `validate_target.sql`,
> `verify_schema_after_upgrade.sql`, 13 integration tests incl. 7 new ones, recording log). The steps
> below remain valid; run `validate_target.sql` before step 2.

No SQL Server was reachable from the implementation environment (Claude web sandbox). Nothing
was executed against any database: not `MedMind_Booking_DB` (protected, never), not
`MedMind_Audit_Final2`, not a scratch database. Everything below is prepared for the owner's
authorized, isolated scratch environment (handover WP-10, Q-A1).

## 1. Prepare an isolated scratch database

1. Restore a copy of the agreed baseline into a NEW database, e.g. `MedMind_Scratch_WP10`, on an
   instance with no network route to production.
2. Create the marker table the tests require: `CREATE TABLE dbo.medmind_scratch_marker (id INT);`
3. Confirm the target with two people (instance, database name, isolation route).

## 2. Apply the migrations

```
set APP_ENV=staging
set DB_NAME=MedMind_Scratch_WP10
alembic current                # expect g1b7d4c9e2a8
alembic upgrade head           # to n7b9d1f3a5c6
alembic downgrade g1b7d4c9e2a8 # on an empty-data copy: proves reversibility
alembic upgrade head
```

`migrations/env.py` refuses to run without `APP_ENV=staging` in the process environment and
refuses `MedMind_Booking_DB`. Review `docs/clinical_network/sql/upgrade_*.sql` before running.

## 3. Run the SQL Server tests

```
set MEDMIND_SQLSERVER_SCRATCH_URL=mssql+pyodbc://@<server>/MedMind_Scratch_WP10?driver=ODBC+Driver+18+for+SQL+Server&trusted_connection=yes&TrustServerCertificate=yes
set MEDMIND_SQLSERVER_SCRATCH_APPROVED=MedMind_Scratch_WP10
python -I -B -m pytest -p no:cacheprovider --noconftest tests/sqlserver/test_sqlserver_acceptance.py
```

(`--noconftest` is needed because the offline guard deliberately blocks database tests; run this
only on the approved scratch environment.) Then run the API against the scratch database and
execute the HTTP acceptance flows of `tests/clinical_network/test_acceptance_scenarios.py`
(they use the same endpoints) to populate released reports, after which the trigger tests stop skipping.

| Check | Test | Status |
|---|---|---|
| Migration head, triggers present | `test_migration_head_is_applied` | NOT EXECUTED |
| Scenario 3 concurrent booking, one winner | `test_03_concurrent_slot_booking_has_one_winner` | NOT EXECUTED |
| Released revision immutable at SQL level | `test_released_revision_cannot_be_updated_by_sql` | NOT EXECUTED |
| Audit rows append-only at SQL level | `test_audit_rows_are_append_only` | NOT EXECUTED |
| Filtered unique indexes | `test_filtered_unique_indexes_behave_on_sql_server` | NOT EXECUTED |
| Outbox claimed once by concurrent publishers | `test_outbox_rows_are_claimed_once_by_concurrent_publishers` | NOT EXECUTED |
| Backup / restore | `scripts/sqlserver/verify_backup_restore.sql` | NOT EXECUTED |

## 4. Backup and restore

`scripts/sqlserver/verify_backup_restore.sql` takes a COPY_ONLY backup with checksum, verifies it,
restores it under a new name, compares row counts of the clinical tables and the Alembic head,
runs `DBCC CHECKDB`, and refuses the protected database name. Afterwards point an API instance at the
restored copy and call `GET /api/v1/ops/audit-chain/verify` per provider.
