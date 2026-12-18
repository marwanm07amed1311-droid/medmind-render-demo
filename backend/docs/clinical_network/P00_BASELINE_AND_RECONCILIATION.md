# P0.0 — verified technical baseline and reconciliation (2026-11-21)

Labels: **[direct]** observed in this environment from source or by running code; **[report]**
taken from handover documents; **[rec]** recommendation.

## Environment assessment

| Item | Finding |
|---|---|
| Execution environment | Claude web sandbox (Linux, Python 3.13). No SQL Server, no ODBC server, no access to the owner's machine. **[direct]** |
| Databases touched | **None.** `MedMind_Booking_DB` and `MedMind_Audit_Final2` were never connected to; no SQL was executed anywhere. **[direct]** |
| Database guard | `app/core/db_target.py` and `migrations/env.py` refuse migrations without `APP_ENV=staging` and refuse `MedMind_Booking_DB`; unchanged. **[direct]** |
| Offline test guard | `conftest.py` + `tools/test_guard` blocks database drivers, ports, SQLite files and child tools; in-memory SQLite allowed. Kept; the new SQL Server test file was added to `BLOCKED_TESTS`. **[direct]** |
| Encrypted assets | `07_SECURE_PRIVATE_ASSETS/*.rar` and `Database_latest` were not opened (not needed, contain private material). **[direct]** |
| Library versions | Sandbox: FastAPI 0.165 / SQLAlchemy 2.1.9 / Pydantic 2.13.5. The new suite also passed on the production pins (FastAPI 0.139.2, SQLAlchemy 2.0.51, Pydantic 2.13.4) in a separate venv. **[direct]** |

## Migration chain

`alembic` ScriptDirectory (no DB): 16 revisions, linear, base `c2f41e7b9d30`, head `g1b7d4c9e2a8`. **[direct]**
The baseline revision `c2f41e7b9d30` is an empty stub for the pre-existing booking schema, so the
chain cannot build a database from empty; the live schema must be reconciled on a scratch copy. **[direct]**

## Schema reconciliation (ORM ↔ migrations ↔ live)

| Check | Result |
|---|---|
| Mapped tables before this work | **47** (the gap analysis said 51; it counted from a different parse) **[direct]** |
| ORM ↔ new migrations | Exact match for all 72 new tables and all added columns (`test_migration_alignment.py`) **[direct]** |
| ORM ↔ pre-existing migrations | Existing drift test `tests/test_ehr_clinical_models.py` extended to search later revisions; passes **[direct]** |
| ORM ↔ live SQL Server | **NOT VERIFIED** — needs the scratch database (WP-10). Every new `create_table` is idempotent and new constraints check for existence first, because the live schema may contain objects not in the migrations **[report → rec]** |
| T-SQL rendering | Offline `alembic upgrade --sql` renders all six revisions; `docs/clinical_network/sql/` **[direct]** |

## Test baseline (offline, before any change)

`python -I -B -m pytest -p no:cacheprovider -q --continue-on-collection-errors`:
2 878 tests — 2 482 passed, 227 failed, 163 errors, 6 skipped. **[direct]** All failures/errors are
environmental: missing `torch` / `sentence_transformers` (ML stack not installed), held-out
`Database_latest` scripts, the ST-01 harness refusing database sessions, `stage0_offline_plugin`
not on the path. The list is preserved and compared after every phase.

After this work: 2 951 tests — 2 555 passed, the **same** 227 failures + 163 errors, 6 skipped;
**0 new failures** (comparison normalized for random UUIDs in parametrized test ids). **[direct]**

## Authentication / authorization review (as found)

Staff: bcrypt, per-process login throttle, 15-minute HS256 JWT with `jti`, tenant from token checked
against `X-Tenant-ID`, membership re-validated per request, role checks; Super Admin by e-mail
allow-list; doctor care rule in `EHRRecordService`. Missing (now implemented): refresh/logout/
revocation, MFA, asymmetric keys, RBAC tables, branch scope, grant enforcement, patient identity. **[direct]**

## NC-1 .. NC-7

Closed where the policy was already approved (NC-3, NC-4, NC-6); NC-2 partially (mechanism + directory;
transition decision OD-CN-01); NC-1, NC-5, NC-7 remain blocked on owner definitions. Details:
`OWNER_DECISIONS_REQUIRED.md`.
