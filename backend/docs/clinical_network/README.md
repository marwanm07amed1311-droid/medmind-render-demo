# Clinical network — documentation index

| Document | Content |
|---|---|
| `COMPLETION_REPORT.md` | What was done, test results, incomplete items, risks, debt |
| `REQUIREMENTS_TRACEABILITY.md` | Every requirement of MedMind.docx → status, code, tests |
| `P00_BASELINE_AND_RECONCILIATION.md` | Environment, migration chain, schema reconciliation, test baseline |
| `ARCHITECTURE.md` | Authorization engine, identity, workflows, release transaction, outbox, AI boundary |
| `DATABASE.md` | Migrations, new/extended tables, constraints, indexes, triggers, seeds, downgrade policy |
| `API.md`, `openapi_clinical_network.json` | Endpoint reference, conventions, error codes |
| `OWNER_DECISIONS_REQUIRED.md` | Policy decisions left to the owner; NC-1..NC-7 status |
| `SQLSERVER_VERIFICATION.md` | How to verify on an isolated SQL Server scratch database (NOT EXECUTED) |
| `sql/` | T-SQL rendered offline from the migrations (review before running; not executed) |
| `CONTINUATION_PROMPT.md` | How to continue in a new session |
| `audit_2026-11-21/` | Independent audit (21 Nov): findings, defects, SQL Server package F |
| `closure_2026-11-21/` | **Engineering closure (21 Nov, current status)**: closure report, traceability, defects, tests, package validation |

Quick start (development):

```
pip install -r requirements.txt
# configure .env from .env.example (new keys at the end); APP_ENV=staging + DB_NAME for migrations
alembic upgrade head            # only on an approved scratch / staging database
python run_backend.py           # API
python -m app.workers.run       # outbox publisher, notification dispatcher, background jobs
python -I -B -m pytest -p no:cacheprovider tests/clinical_network   # offline suite
```

## Independent audit (21 Nov 2026)

`audit_2026-11-21/` holds the audit deliverables: A independent audit report, B traceability matrix
(md + csv), C defect register (md + csv), D security audit, E test verification, F SQL Server
verification package, H updated completion report. G is the project ZIP itself.
