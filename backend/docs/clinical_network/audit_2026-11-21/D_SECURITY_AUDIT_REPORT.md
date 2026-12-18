# D. Security audit report — independent audit, 21 Nov 2026

Scope: the clinical-network code delivered on 21 Nov 2026 (P0.1–P1) and its integration points with the
existing backend. Method: source review of every new module and every modified file, then an attempt to
reproduce each suspected weakness as a failing test. Every confirmed weakness was fixed with a regression test
(defect register C). This is not a penetration test of a running deployment, and no infrastructure was assessed.

## 1. The authorization engine (`app/security/authorization.py`)

| Check (spec 5.1 order) | Implementation | Audit result |
|---|---|---|
| 1 authenticated actor | user, membership and provider present; patient account id; service identity → deny | OK |
| 2 tenant + membership | membership joined to an active user; role must equal the token's membership role | OK |
| 3 role | `ROLE_CATEGORIES`: receptionist and provider_admin get no clinical category | OK (also neutralises D-05) |
| 4 branch scope | Before: own rule, ignored `assigned_only` (**D-10**). Now `staff_branch_scope()`, the same rule as the directory | FIXED. Applies only when the caller supplies `branch_id`. Diagnostic orders and reports have no branch (**D-31**, open) |
| 5 patient identity state | patient active; portal account must be `identity_verified` | OK for record endpoints. Account endpoints leaked before identity verification (**D-01**, fixed) |
| 6 care relationship | encounter / confirmed or completed appointment / service request / encounter participant | Same appointment rule as the pre-existing EHR rule (confirmed, completed). Adds service request and participant (spec C-3). §9 leaves the exact definition open; the existing rule is kept |
| 7–9 grant, scope, purpose, expiry, consent | patient grant or report grant; consent re-validated on each read | OK; withdrawal revokes dependent grants |
| 10 provider status | own work needs a non-suspended provider; sharing needs an active, verified one | OK |
| default deny / same 404 | `not_found()` for all denials | OK |
| audit | cross-provider, patient, break-glass and denials | Denial audit committed the caller's pending work (**D-12**, fixed: rollback first) |

## 2. Use of `authorize()` on sensitive routes

| Surface | Engine used? | Notes |
|---|---|---|
| New clinical routes (orders, referrals, lab, reports, documents, consultations, SOAP, EHR depth, FHIR, shared records) | Yes | `require()` with purpose; FHIR filters with `authorize()` and audits with `require()` |
| Existing staff EHR reads (`staff_ehr.py`) | Yes (in addition to the original doctor rule) | `EHRRecordService._engine_check` |
| Report downloads: staff `GET /medical-documents/{id}/download-url` | Yes | via `read_for_staff()` |
| Report downloads: patient | Yes | `document_for_download()` → engine; signed URL 300 s (residual window **D-27**) |
| Patient portal (`/patients/me/*`) | Yes for record data | `/me` and notifications are now gated on identity (**D-01**). Notes endpoint added (**D-04**) |
| Access grants / consents (staff) | Now yes for doctors (**D-06**) | provider_admin is provider-wide by WP-0 §1 |
| Existing appointment reads | No (role scope) | Branch scope added for assigned receptionists and lab staff (**D-11**). Doctors limited to their own appointments, as before |
| Existing diagnostics upload / persistence (`diagnostics.py`) | **No** | Role + own provider + gateway identity (**D-33**, PARTIAL, documented) |
| Existing staff NID lookup | No | NC-1 BLOCKED (WP-0 §9) |

## 3. Identity and sessions

- Staff: refresh rotation with reuse detection, `jti` revocation list and session revocation on logout are verified end to end.
  The revocation check depends on a duck-typed session lookup (**D-32**, Low, documented).
- MFA: TOTP secrets are encrypted. `MFA_ENFORCEMENT=required` now also covers platform administrators (**D-09**), and
  `super_admin` is in the default required list. The enforcement level remains an owner decision (OD-CN-02).
- Patient portal: national ID + password; codes are sent only to the phone on record and stored hashed.
  - Before the audit, the unverified state could sign in and read profile data (**D-01**).
  - Before the audit, accounts could be squatted (**D-02**).
  - Before the audit, a delivery failure revealed a match (**D-03**).
  - All three are fixed. A per-account resend cooldown was added.
- Invitations: hashed, single-use and expiring. Existing accounts must now present their password (**D-07**).
- RBAC: the reviewer qualification is limited to doctor and lab_staff (**D-05**). The API never allowed other role codes.

## 4. Data protection

- New tables store phones and identifiers as ciphertext, blind index and masked display. Legacy phone exposure remains (NC-5 BLOCKED).
- Notifications are neutral: templates are CHECK-constrained against placeholders and links, and are only sent to verified
  contacts. Push is no longer dispatched without a device registry (**D-17**).
- Audit rows contain codes and identifiers only. `correlation_id` is now populated from `X-Request-ID` (**D-23**).
- Staff can no longer record consent provenance as `patient_app` (**D-08**).
- Secrets scan of the delivered tree: no private keys and no real credentials. `.env.example` holds placeholders only.
  No `.env` file is packaged. The encrypted `07_SECURE_PRIVATE_ASSETS/*.rar` is excluded and was not opened.
  `Database_latest` was not opened by the audit.

## 5. AI boundaries

- A service identity cannot sign notes, release reports or release notes (`reject_service_signing/release`; acceptance 11).
- Diagnostic AI output (`lab_reports.source='ai_extraction'`) can never be released. Only `manual_entry` content is
  releasable (acceptance 11b).
- The SOAP pipeline creates drafts with evidence links only. `CK_clinical_ai_audit_events_never_signs` guards this at the database.
- The engine denies service identities any clinical access (`SERVICE_IDENTITY_NO_CLINICAL_ACCESS`).

## 6. Concurrency and integrity

- Notification and background-job claims were racy (**D-13**, **D-14**, High). They are now atomic conditional UPDATEs,
  with recovery of abandoned work (**D-15**).
- Report release and amend are now serialised by an explicit `WITH (UPDLOCK, ROWLOCK)`. SQLAlchemy's mssql dialect drops
  `with_for_update()`, so the hint is needed. A losing concurrent release answers 409 (**D-16**).
- The audit chain uses `sp_getapplock` + `UPDLOCK, HOLDLOCK`, verified by code review. A SQL Server concurrency test is prepared (F).
- Database immutability uses 4 new triggers plus the existing signed-note trigger, mirrored by ORM guards.

## 7. Database and migrations

- All 259 foreign keys reference a primary key, a UNIQUE constraint or an unfiltered unique index, as SQL Server requires.
  A permanent test enforces this.
- The P0.3 `ALTER COLUMN` would have failed on SQL Server with a dependent FK (**D-18**, High). This is fixed in upgrade and
  downgrade and mutation-checked offline.
- The SQL Server test harness could have connected somewhere other than the approved scratch database (**D-30**). It now
  re-checks `DB_NAME()` on every connection.
- Composite tenant FKs are now exercised by the test suite (SQLite FKs on, **D-24**). Before the audit they were declared only.

## 8. Residual risks (open)

| Risk | Defect / decision | Severity |
|---|---|---|
| Nothing proven on SQL Server (locks, triggers, filtered indexes, upgrade, restore) | F, OD-CN-16 | High until executed |
| Lab staff see all diagnostic work of a multi-branch lab | D-31 / OD-CN-18 | Medium |
| Legacy diagnostics upload not engine-routed | D-33 | Medium |
| NC-1, NC-5, NC-7 open (owner definitions pending) | WP-0 §9 | Medium |
| Signed URL valid ≤ 300 s after revocation | D-27 | Low |
| FHIR consumers cannot correlate amended observations (integrity of downstream copies) | D-34 | Low |
| External immutable audit sink, key vault, object storage, real ClamAV | OD-CN-08 | Medium (production prerequisite) |
| General per-endpoint rate limiting at the gateway | 5.2-g | Medium (infrastructure) |
