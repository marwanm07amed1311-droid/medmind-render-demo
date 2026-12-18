# A. Independent engineering audit, verification and remediation: MedMind clinical network

**Date:** 21 Nov 2026 · **Subject:** delivery `MEDMIND_HANDOVER_2026-11-21_CLINICAL_NETWORK.zip` (implementation of
MedMind.docx, the gap analysis of 20 Nov 2026) · **Stance:** sceptical of the previous claims. The goal was to establish
real readiness, not to confirm the earlier work.

Companion deliverables: B traceability matrix · C defect register · D security audit · E test verification ·
F SQL Server verification package · G updated project ZIP · H updated completion report.

## 1. Baseline, integrity and inventory

| Check | Result |
|---|---|
| Specification | `MedMind.docx` re-uploaded; SHA-256 `d18de627…7deb7f9`, byte-identical to the version implemented. Re-read in full (sections 1–9) |
| Delivered ZIP | `f88a5633…a8bfbd0`, `unzip -t` clean, 1 555 files |
| Delivery manifests | `MODIFIED_FILES_PRE_POST_SHA256.csv` (38) + `NEW_FILES_SHA256.csv` (83): **121 / 121 hashes match** the packaged files |
| ZIP vs working copy | identical (`diff -r`, caches excluded) |
| ZIP vs original handover (18 Nov) | Outside `Backend`, the only differences are the env template (copied from `.env.example`), the added delivery folder, and the deliberately excluded `07_SECURE_PRIVATE_ASSETS/*.rar` (encrypted; never opened). `Database_latest` is unchanged and was not opened. One attempt to list the original `Database_latest` folder was blocked by the environment's own guard; no content was read |
| Git | **No Git history** in the handover. Baseline = the original handover tree + the delivered ZIP. No commit or push was made (not authorised) |
| Databases | **None accessed.** `MedMind_Booking_DB` never. `MedMind_Audit_Final2` not used: its identity and isolation could not be independently verified, and no SQL Server was reachable |

## 2. Recount of every numeric claim

| Claim | Method | Result |
|---|---|---|
| 72 new tables, 119 total | Imported `Base.metadata` from the original and the delivered tree | 47 → 119, +72, −0 · **confirmed** |
| 6 revisions, linear, single head | `alembic.script.ScriptDirectory` | head `n7b9d1f3a5c6`; `h2c4 ← g1b7`, each P-revision's parent is the previous one · **confirmed** |
| 12 extended tables | Existing tables named in ALTER/CREATE INDEX of the rendered upgrade SQL | 12 altered + `ehr_encounters` (index) = 13 touched · **clarified** |
| 139 operations | Counted routes of the registry + `/auth` | 132 + 7 = 139 · **confirmed**; 140 after remediation |
| 53 modules | Files only in the delivered `app/` | 53 · **confirmed** |
| 38 modified files | `diff -rq` against the original | 38 · **confirmed** |
| 72 clinical tests | Re-run | 72/72 · **confirmed** |
| Pinned-version results | Re-run in the pinned virtual environment (FastAPI 0.139.2, SQLAlchemy 2.0.51, Pydantic 2.13.4) | **confirmed** (100/100 after remediation) |
| 2 555 / 227 / 163 / 0 new failures | Re-ran original, delivered and remediated trees, compared by test id | 2 545 cases + 10 subtests; 227; 163; **0 regressions confirmed**. Conventions were unstated (D-25) |

## 3. Main findings (details: C)

| Severity | Count | Fixed | Open |
|---|---|---|---|
| Critical | 0 | — | — |
| High | 5 | 5 | 0 |
| Medium | 16 | 14 | 2 (D-31 blocked, D-33 partial) |
| Low | 13 | 8 | 5 (D-26, D-27, D-28, D-32, D-34; documented) |
| Not a defect | 1 | — | — |

The five High findings:

1. **D-01** Unverified portal accounts could sign in and read the patient's name, birth date and providers.
2. **D-02** Patient portal accounts could be squatted.
3. **D-13 / D-14** Notification jobs and background jobs could be executed twice by concurrent workers.
4. **D-18** The P0.3 migration would stop on SQL Server: ALTER COLUMN with a dependent foreign key.

A further finding emerged during remediation: SQLAlchemy's SQL Server dialect silently drops `with_for_update()`.
Every lock in the new code is now an explicit table hint, and a test proves it compiles (D-16).

Candidate defects that the audit **disproved**:

- Composite foreign keys without a matching key: all 259 FKs are valid, now enforced by a permanent test.
- A failing P0.1 `ALTER COLUMN` on `staff_audit_logs`: no FK; the index is dropped and recreated.
- Role escalation through role assignment: the API schema already restricted it.
- FHIR gender, clinicalStatus and MedicationRequest mappings: correct.
- A trigger NULL-comparison gap: columns constrained NOT NULL.

## 4. Database and migrations

- **ORM ↔ migration alignment:** exact for the 72 tables: columns, types, nullability, FKs, CHECKs, UNIQUEs and filtered indexes (`test_migration_alignment.py`, reviewed and kept).
- **FK targets:** 259/259 reference a PK, UNIQUE constraint or unfiltered unique index (new permanent test).
- **ALTER COLUMN safety:** a new test parses the rendered upgrade and downgrade SQL and requires every dependent object to be dropped before the ALTER and the FK re-created after. It fails on the delivered migration (mutation-checked) and passes on the fix.
- **Downgrade:** lossy steps are refused by `_refuse_if` (manual lab reports, non-staff audit rows, and so on). Idempotent existence guards allow re-runs after a partial failure.
- **SQL Server compatibility:**
  - NTEXT is avoided, so triggers can read `inserted`/`deleted`.
  - `CREATE OR ALTER` / `DROP … IF EXISTS` / `THROW` require SQL Server 2016 SP1+. The new pre-flight script checks this.
  - Filtered indexes carry both `mssql_where` and `sqlite_where`.
- **Test evidence quality:** SQLite never enforced foreign keys before the audit (D-24). The clinical suite now runs with them on, and a test proves a cross-tenant row is refused.

## 5. Security (details: D)

- `authorize()` is used on every new clinical route, the existing staff EHR reads, staff and patient document downloads and the portal.
- The audit fixed the engine's branch mode (D-10), denial-commit side effect (D-12), doctor care rule on grants and consents (D-06), consent provenance (D-08), invitation ownership (D-07), platform-admin MFA (D-09) and correlation ids (D-23).
- Appointment reads are now branch-scoped for assigned staff (D-11).
- Legacy diagnostics upload still does not call the engine (D-33, documented).
- No secrets or private keys are in the tree; the encrypted archive was excluded and not opened.

## 6. Clinical workflow audit (P0.2 → P1)

| Workflow | Checked | Result |
|---|---|---|
| Orders and referrals (P0.2) | relationship + agreement + consent checks, wrong patient or encounter, suspended providers, minimum data for labs, accession uniqueness | OK (acceptance 4, 5) |
| Results, review and release (P0.3) | human content only, four-eyes rule, quarantine gate, single-transaction release with outbox, amendment versioning, immutability (trigger + ORM) | OK. Concurrency fixed (D-16). SQL Server migration fixed (D-18) |
| Record index, portal and notifications (P0.4) | own released records only, identity-verified gating, neutral templates, verified contacts, dedupe, retry and dead letter | Portal leaks fixed (D-01 to D-04); queue races fixed (D-13 to D-15); push disabled (D-17) |
| Clinical depth and SOAP (P0.5) | care-scoped entries, evidence-linked SOAP, AI never signs, note versions append-only, release to portal | OK; patient read of released notes added (D-04) |
| FHIR, compliance and operations (P1) | engine-scoped FHIR, no blanket search, OperationOutcome, versionId, paging; DSR and legal gate; jobs; audit-chain verify | JSON validity fixed (D-20 to D-22). **Observation ids** are stable per released revision but change on amendment (D-34, open). DiagnosticReport ids are stable with `meta.versionId` |

## 7. NC-1 … NC-7 re-verified against `WP0_OWNER_DECISION_RECORD.md` (13 Nov 2026)

| NC | Policy | Code now | Status |
|---|---|---|---|
| NC-1 | No unrestricted provider-wide lookup for doctors and lab staff | NID lookup unchanged | BLOCKED: §9 leaves "own patients" undefined (OD-CN-13) |
| NC-2 | Receptionist limited to assigned branches | Directory, appointments (new) and engine step 4 follow the assignments; transition mode configurable | PARTIAL: OD-CN-01, OQ-B2, OD-CN-18 |
| NC-3 | No directory without a term | `q` required (422) | INFV (offline verified) |
| NC-4 | Exact phone match | Normalised exact match, Arabic-Indic digits | INFV |
| NC-5 | Phone masked or minimized | New tables masked; legacy responses unchanged | BLOCKED: §9 visibility rules open (OD-CN-14) |
| NC-6 | One service-layer code | Unified; CD-1 Option B shim for the legacy route | INFV |
| NC-7 | Booking must not create a branch registration | Unchanged | BLOCKED: I-1 requires explicit registration (WP-8) first (OD-CN-15) |

## 8. Incomplete items, re-classified

Every item from the delivery's "incomplete" list was re-examined.

- **Safely achievable and now done:** D-04 portal notes, D-11 appointment branch scope, D-17 push, all fixes listed in C.
- **Blocked by owner, legal or infrastructure:** SQL Server verification (OD-CN-16); NC-1, NC-5 and NC-7; legal review; object storage, key vault and ClamAV; lab branch (OD-CN-18); push registry (OD-CN-19); the LLM SOAP generator (external contract).
- **Remaining development backlog (not attempted, to avoid contract changes without consumer inventory):**
  - APIs: emergency contacts, doctor specialties, appointment types on bookings, coded cancellation.
  - Repository extraction.
  - Engine routing of the legacy diagnostics upload.
  - Tests: radiology end-to-end, diagnostics jobs, provider settings.
  - External FHIR validator run.
  - Synthetic dataset for the new tables.

## 9. Tests (details: E)

| Suite | Result |
|---|---|
| Clinical suite before remediation | 72/72 |
| Clinical suite after remediation | **100/100**, also on production pins |
| Whole backend | 2 573 passed / 227 failed / 163 errors / 6 skipped. All failures and errors pre-existing (offline guard, held-out data, missing ML packages); **0 regressions** against the original handover |
| SQL Server | 13 tests prepared, NOT EXECUTED |
| Migrations, backup/restore | NOT EXECUTED |

## 10. Final quality gate

| Gate | Result |
|---|---|
| No weakened tests | Pass. Every legacy-test change is justified in E §3; audit changes only make tests stricter |
| Migrations consistent | Pass offline: single head, alignment exact, FK targets valid, ALTER ordering valid, rendered SQL = fresh render. **SQL Server: not executed** |
| No duplicates | Pass. No duplicate route (140 unique method+path); no duplicate revision; generated registers come from one source |
| No secrets | Pass. No private keys or credentials; env template has placeholders; rar excluded |
| Documentation matches reality | Pass after corrections (D-25). Superseded documents carry banners |
| Limitations explicit | Pass. See H "What remains" |
| "100% complete" | **Not claimed.** SQL Server verification (Definition of Done) and the owner decisions are outstanding |

## 11. Limitations of this audit

- **No SQL Server.** Every database-engine property is proven only by code review, offline rendering or SQLite. Examples: locking, triggers, filtered indexes, trusted constraints, upgrade on real data, restore.
- **No running deployment.** There was no penetration test, no load test and no infrastructure review.
- **Not exercised against real services:** external providers (SMS/WhatsApp/e-mail, ClamAV, FHIR validator).
- **Folder-name dependence.** Whole-suite results depend on the folder being named `Backend` (7 synthetic tests) and on held-out files being absent by design.
