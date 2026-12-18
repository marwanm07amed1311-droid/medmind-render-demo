# Owner decisions required (clinical network, 2026-11-21)

No clinical, legal or business policy was chosen silently. Where the code needed a value to
run, it uses a **configurable, documented, conservative default** and this table records the
decision that remains the owner's. Earlier open items (Q-A1..Q-A5, CD-4, I-1..I-9, WP-0 §9)
in `04_PROJECT_DOCUMENTATION/OWNER_DECISIONS_AND_OPEN_ISSUES.md` remain open unless closed below.

| ID | Decision needed | Current default (setting) | Why it matters | Blocks |
|---|---|---|---|---|
| OD-CN-01 | Transition for receptionists / lab staff **without** branch assignments (WP-0 §9) | `STAFF_BRANCH_SCOPE_MODE=legacy_unassigned` (unassigned staff keep provider-wide reads; assigned staff are always restricted) | `assigned_only` closes NC-2 completely but locks out unassigned staff until assigned | Full closure of NC-2 |
| OD-CN-02 | When MFA becomes mandatory for provider_admin, doctor, lab_staff, Super Admin | `MFA_ENFORCEMENT=enrolled` | `required` blocks these roles until they enroll | Gap 5.2 MFA "required" |
| OD-CN-03 | Portal identity proofing: is a code sent to the phone **already on the record** + national ID sufficient? (Q4 rejected NID+phone for AI voice) | `PATIENT_IDENTITY_OTP_COUNTS_AS_VERIFIED=false` → in-person check by front desk | Determines how patients reach `identity_verified` | Self-service portal onboarding |
| OD-CN-04 | Self-registration of people unknown to the network | Not implemented: accounts only for existing patient records | Global identity creation authority (WP-0 §9) | Portal for new patients |
| OD-CN-05 | Break-glass: who may invoke, duration, scope, review SLA | doctors only (`break_glass.invoke`), `BREAK_GLASS_MINUTES=60`, `BREAK_GLASS_SCOPE=history_only`, review by provider_admin (not self) | Clinical/legal emergency-access policy | — (feature works with defaults) |
| OD-CN-06 | Who is a "qualified reviewer" for diagnostic reports, and four-eyes rule | Nobody until a provider_admin assigns `diagnostic_reviewer`; `REPORT_RELEASE_REQUIRES_DISTINCT_REVIEWER=true` | Clinical governance per lab | — |
| OD-CN-07 | Ordering provider's access period to a released partner report | `REFERRAL_REPORT_GRANT_DAYS=365`, ends earlier if sharing consent is withdrawn | Data-sharing duration | — |
| OD-CN-08 | Private object store for documents (S3-compatible / Azure Blob / on-prem) and key vault | Local private directory (`MEDICAL_STORAGE_DIR`); keys from settings | G6 "private object storage", key vault | Gap 5.5 storage move |
| OD-CN-09 | Malware scanner deployment | `MALWARE_SCAN_MODE` must be `clamd` outside development; `not_scanned` files are releasable only with `APP_ENV=development` | G6 scanning | Production release of documents |
| OD-CN-10 | Default role → permission matrix (`role_permissions` seed) | Mirrors existing hard-coded checks; doctors and provider admins may create grants **only with recorded patient consent** | Data, changeable without code | — |
| OD-CN-11 | Egyptian legal review: retention periods, data-subject request deadlines, cross-border/identity rules | Retention policies stay `pending_legal_review`; enforcement impossible until `approved`; DSR due date 30 days (operational target only) | Legal compliance | Retention enforcement |
| OD-CN-12 | Patient-level external notification consent model | External channels need patient opt-in + verified contact; a revoked `report_notification` consent at the releasing provider blocks them; in-app always | Consent semantics | — |
| OD-CN-13 | NC-1 definitions of "own patients" (doctors) and "diagnostic patients" (lab staff) for National-ID lookup | Unchanged (blocked, WP-2b) | NC-1 | NC-1 |
| OD-CN-14 | NC-5 phone visibility per role (I-9) | Unchanged (blocked, WP-2c) | NC-5 | NC-5 |
| OD-CN-15 | NC-7 explicit branch registration before removing booking auto-creation (I-1) | Unchanged (blocked, WP-8) | NC-7 | NC-7 |
| OD-CN-16 | SQL Server scratch database authorization (WP-10) and isolation route (Q-A1) | Integration tests prepared, NOT EXECUTED | Definition of done (section 9) | All SQL Server verification |
| OD-CN-17 | Confirm CD-1..CD-6 verbatim (B-0); CD-1 Option B was implemented as recorded | — | Record integrity | — |
| OD-CN-18 | (audit D-31) Which branch performs a lab/radiology order, and when it is set, so WP-0 §1 "lab_staff: diagnostic services at assigned branches" can be enforced | No branch on orders/reports; lab staff see the provider's diagnostic work | Branch isolation inside multi-branch labs | Full §1 for lab staff |
| OD-CN-19 | (audit D-17) Push notifications: device-token registry and provider | Push preference stored but **not dispatched** | Push channel of 5.7 / scenario 12 | Push delivery |
| OD-CN-20 | (audit) Engineering defaults introduced by the remediation; adjust if needed (not policy) | `VERIFICATION_RESEND_COOLDOWN_SECONDS=60`, `STALE_JOB_SECONDS=900`, `MFA_REQUIRED_ROLES` now includes `super_admin` (OD-CN-02 lists Super Admin) | Anti-abuse and recovery timing | — |
| OD-CN-21 | (closure 21 Nov) May staff see a patient's emergency contacts, which roles, and is access audited/break-glass only? | Patient self-service only (`/api/v1/patients/me/emergency-contacts`); **no staff endpoint**; phones encrypted, masked on output | Contact data of third parties; emergency workflow | Staff view of emergency contacts |
| OD-CN-22 | (closure 21 Nov) Appointment types on bookings: which channels (portal, staff, AI voice) choose a type, and the rule linking a type to services/slots/duration | Types are managed and listed (`/api/v1/appointment-types`) but **not attached to bookings**; booking contracts unchanged | Changes the booking contract of three consumers (portal, staff UI, voice/MCP) | Appointment-type integration in booking |
| OD-CN-23 | (closure, D-26) Owner/data-governance approval to extend the registered synthetic dataset (new revision, regenerated files) to the clinical-network tables, and the rules for synthetic clinical content | Dataset unchanged at its pinned revision; clinical tables excluded by design (`test_clinical_tables_are_not_generated`); new domains tested with in-memory fixtures | Synthetic clinical data must never be mistakable for real records | D-26 |
| OD-CN-24 | (closure, D-34) Clinical/FHIR rule for matching a result across report revisions (same analyte code? same position? manual link?) | FHIR Observation id = report-revision-position; DiagnosticReport ids stable with `meta.versionId` | Wrong matching would link different analytes | D-34 |

## Non-conformances NC-1 .. NC-7

| NC | Status after this work | Evidence |
|---|---|---|
| NC-1 provider-wide National-ID lookup for doctors / lab staff | **BLOCKED** (definitions, OD-CN-13). New clinical reads all go through the engine | — |
| NC-2 receptionist branch scope | **PARTIAL**: `staff_branch_assignments`, assignment API, directory **and (audit D-11) appointment reads** filtered by assignments; engine step 4 follows the same mode (D-10); transition for unassigned staff = OD-CN-01; NID lookup scope for a patient not yet at the branch = OQ-B2 (open); lab orders carry no branch = OD-CN-18 | `test_receptionist_branch_scope_limits_the_directory`, `test_audit_remediation.py::test_d10_*`, `::test_d11_*` |
| NC-3 directory without a search term | **DONE** (`q` required, 422 otherwise) | `test_directory_lists_only_this_providers_patients` |
| NC-4 phone substring match | **DONE** (exact match after digit normalization, Arabic-Indic digits included) | `test_directory_phone_matches_exactly_never_by_substring` |
| NC-5 full phone exposed | **BLOCKED** (I-9, OD-CN-14). New tables store phones encrypted with masked display | — |
| NC-6 two inactive-branch codes | **DONE** per CD-1 Option B (canonical code at the service layer, legacy code kept on `POST /staff/appointments`) | `tests/clinical_network/test_p00_nonconformances.py`; existing `tests/stage0` / `tests/st01` inactive-branch suites pass |
| NC-7 booking auto-creates branch registration | **BLOCKED** (I-1, OD-CN-15) | — |
