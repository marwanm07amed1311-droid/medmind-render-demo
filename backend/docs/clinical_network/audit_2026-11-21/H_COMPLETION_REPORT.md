# H. Updated completion report: clinical network after the independent audit (21 Nov 2026)

This report supersedes `docs/clinical_network/COMPLETION_REPORT.md` of the same day. Statuses follow the
audit vocabulary: VERIFIED, IMPLEMENTED / NOT FULLY VERIFIED (INFV), PARTIAL, MISSING, FAILED, BLOCKED.

## Readiness, in one paragraph

The P0.0–P1 implementation is substantively present and works end to end offline: hospital → lab → reviewer
→ patient portal, with the central authorization engine, transactional release, outbox and notifications, FHIR
and operations. The audit found **35 findings (5 High, 16 Medium, 13 Low, 1 closed as not a defect; no Critical)**.
**27 are fixed** (each with a regression test or a re-run), and 7 are open with reasons. The High findings were:

- unverified-portal data exposure and account squatting
- duplicate notifications and duplicate jobs under concurrent workers
- a migration step that would fail on SQL Server

**The system is not production-ready and is not complete.** Nothing has run on SQL Server; the Definition of Done
requires it, and it is the main outstanding risk. Several owner decisions and infrastructure items also remain open.

## Figures (independently recounted)

| Claim (21 Nov) | Recount | Verdict |
|---|---|---|
| 72 new tables / 119 total | 47 → 119, 72 new, none removed (ORM metadata of both trees) | Confirmed |
| 6 revisions, linear, single head | Alembic `ScriptDirectory`: head `n7b9d1f3a5c6`, 22 revisions in total, chain `g1b7…` → `h2c4…` → … → `n7b9…` | Confirmed |
| 12 existing tables extended | 12 tables altered (columns/constraints) + `ehr_encounters` (index only) = **13 existing tables touched** | Clarified (D-25) |
| 139 operations | 132 in the clinical-network registry + 7 `/auth` = 139. **Now 140** (+`GET /patients/me/notes/{id}`) | Confirmed / updated |
| 53 new application modules | 53 `.py` under `app/` (incl. `app/workers/__init__.py`) | Confirmed |
| 38 modified files | 38 (31 application/config, 6 tests, 1 guard). The audit modified more files; see the delivery folder diff | Confirmed (pre-audit) |
| 72 clinical tests pass; also on pins | 72/72 re-run | Confirmed |
| 2 555 / 227 / 163 / 0 new failures | 2 545 test cases + 10 subtests; 227 F; 163 E; 0 new failures | Confirmed with stated conventions (D-25) |

## After remediation

| Item | Value |
|---|---|
| Clinical-network suite | **100 passed / 0 failed** (sandbox libraries) and **100 / 0 on production pins** |
| Whole backend (offline, `--continue-on-collection-errors`) | 2 573 passed (+10 subtests), 227 failed, 163 errors, 6 skipped, 60 collection errors. All failures and errors pre-existing and identical to the original handover; **0 regressions** |
| SQL Server tests | 13 prepared (6 delivered + 7 new), **NOT EXECUTED** |
| Migrations on SQL Server | **NOT EXECUTED**. Offline render corrected (D-18, D-19) |
| Backup / restore | **NOT EXECUTED** (script prepared) |
| New audit tooling | `validate_target.sql`, `verify_schema_after_upgrade.sql`, hardened scratch guard |

## Status per phase (final)

| Phase | Before audit (claimed) | Audit finding | Final |
|---|---|---|---|
| P0.0 baseline, NC-3/4/6 | DONE (offline) | Owner decision verified in the handover; tests legitimate | INFV (SQL Server BLOCKED) |
| P0.1 identity, RBAC, sessions, MFA, consent, grants, engine | INFV | FAILED (portal D-01, D-02), PARTIAL (D-05 to D-10, D-12) | INFV |
| P0.2 catalog, agreements, orders, referrals | INFV | OK | INFV |
| P0.3 report review/release, documents | INFV | FAILED on SQL Server (D-18); concurrency (D-16) | INFV (SQL Server NOT EXECUTED) |
| P0.4 record index, portal, outbox, notifications | INFV | FAILED under concurrency (D-13 to D-15); D-04, D-17, D-23 | INFV |
| P0.5 clinical depth, SOAP | INFV | OK (D-04 portal side) | INFV; LLM generator BLOCKED (external contract) |
| P1 FHIR, compliance, operations | INFV / PARTIAL | FHIR JSON validity (D-20 to D-22); job races (D-14) | INFV / PARTIAL (legal, storage, key vault, clamd) |

## What remains, and why

| Item | Status | Why | Owner / next action |
|---|---|---|---|
| All SQL Server verification (migrations empty + seeded, constraints, triggers, locks, concurrency, restore) | BLOCKED | No authorized, isolated scratch database | Owner OD-CN-16 → run package F and fill in its log |
| Acceptance 3 (concurrency) and 14 (backup/restore) | BLOCKED | Same | Same |
| NC-1, NC-5, NC-7 | BLOCKED | WP-0 §9 definitions missing | Owner OD-CN-13/14/15 |
| NC-2 | PARTIAL | Directory and appointments scoped. NID lookup (OQ-B2), unassigned-staff transition (OD-CN-01) and lab orders (OD-CN-18) remain | Owner, then development |
| D-31 lab branch scope | BLOCKED | No performing branch on orders | OD-CN-18 |
| D-33 legacy diagnostics upload not engine-routed | PARTIAL | AI pipeline contract | Development with the AI pipeline owner |
| Push notifications | PARTIAL | No device registry (D-17) | OD-CN-19 |
| Object storage, key vault, ClamAV, external immutable audit sink | PARTIAL / BLOCKED | Infrastructure | OD-CN-08/09 |
| Egyptian legal review (retention, DSR, consent wording) | BLOCKED | Legal | OD-CN-11 |
| Emergency-contact API, doctor-specialty API, appointment types on bookings, coded cancellation, provider-settings API test, radiology E2E test, diagnostics-jobs test | PARTIAL | Not built or not tested | Development (backlog) |
| External FHIR validator run | NOT EXECUTED | Not available offline | Development |
| FHIR Observation ids change on amendment (D-34) | OPEN | No stable per-result key across revisions | Development (needs a rule for matching results across revisions) |
| Synthetic dataset for new tables (D-26) | OPEN | Dataset predates the clinical network | Development |
| Repository layer for new domains | Technical debt | Services query the session directly | Development |

## Changes made by the audit (summary)

- **Application:**
  - `patient_account_service.py`, `security/patient_auth.py`, `patient_portal_service.py`, `routers/patient_portal.py`, `routers/patient_auth.py`
  - `security/authorization.py`, `routers/identity_access.py`, `access_control_service.py`, `security/platform_admin.py`
  - `appointment_repository.py`, `appointment_service.py`, `event_pipeline.py`, `background_jobs.py`
  - `diagnostic_report_service.py`, `routers/fhir.py`, `audit_writer.py`, `outbox.py`
  - `schemas/identity_access.py`, `core/config.py`, `.env.example`
- **Migrations:** P0.1 (NULL guards), P0.3 (FK drop/re-create in upgrade and downgrade); offline SQL re-rendered.
- **Line endings (D-35):** CRLF restored on 8 legacy files (6 from the delivery, 2 from this audit); content unchanged.
- **Tests:**
  - new `tests/clinical_network/test_audit_remediation.py` (28 tests)
  - `world.py` (SQLite FKs on)
  - 2 clinical test helpers (verify sends the password)
  - `tests/sqlserver/*` (guard hardened, 7 tests added)
- **Docs:** `docs/clinical_network/audit_2026-11-21/` (A–H), `API.md` and OpenAPI (140 ops), `OWNER_DECISIONS_REQUIRED.md` (OD-CN-18 to 20), `SQLSERVER_VERIFICATION.md`, `COMPLETION_REPORT.md` (superseded banner).
- **Not done (no authorization requested or needed):** no commit or push (no Git history in the handover; the delivered ZIP is the baseline); no database touched.
