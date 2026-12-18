"""Generates C_DEFECT_REGISTER.{md,csv} and B_TRACEABILITY_MATRIX.{md,csv} (one source for both formats)."""
import csv
import sys
from pathlib import Path

OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
T = "tests/clinical_network/test_audit_remediation.py"

# ---------------------------------------------------------------------------------------------- defects
# ID, Severity, Status, Description, Evidence, Impact, Root cause, Remediation, Verification result
DEFECTS = [
    ("D-01", "High", "FIXED", "Portal accounts that never confirmed the phone code could sign in; GET /patients/me returned name, date of birth and the list of providers; notifications were readable before identity verification.",
     "patient_account_service.login had no identity-state check; patient_portal_service.me and notifications() had no gate.",
     "Anyone knowing a national ID and the phone number on record (no code needed) learned the patient's name, birth date and which providers (e.g. which specialist clinics) they attend.",
     "Identity state was enforced only by the engine for record endpoints; account endpoints were treated as non-clinical.",
     "Login refuses 'unverified' (403 CONTACT_NOT_VERIFIED, only after the correct password); get_current_patient refuses unverified tokens; /me returns no name/DOB/providers until identity_verified; notifications require identity_verified.",
     f"PASSED offline: {T}::test_d01_unverified_account_cannot_sign_in_or_use_a_token, ::test_d01_me_shows_no_record_data_until_identity_is_verified."),
    ("D-02", "High", "FIXED", "Account squatting: a first registration by someone who knows national ID + phone blocked the real patient forever (re-registration silently ignored, password reset refused for unverified accounts).",
     "register(): 'account exists -> GENERIC_ACCEPTED'; request_password_reset(): unverified -> no code.",
     "Denial of the portal to the real patient; combined with D-01, the squatter also had a session.",
     "No recovery path for the unverified state; the code was not bound to the password chosen with it.",
     "Re-registration of an unverified account replaces its password, voids open codes and sends a new code; /patient-auth/verify now requires the registration password; per-account resend cooldown (VERIFICATION_RESEND_COOLDOWN_SECONDS, default 60).",
     f"PASSED offline: {T}::test_d02_a_squatter_can_neither_block_nor_take_over_the_account, ::test_d02_codes_are_not_resent_within_the_cooldown."),
    ("D-03", "Low", "FIXED", "Registration / password-reset oracle: a code-delivery failure after a national-ID+phone match answered 503, a non-match 202.",
     "_send_code raised 503 only on the match path.", "Reveals that a national ID + phone pair is a MedMind patient when the SMS channel fails.",
     "Error path not aligned with the generic answer.", "Delivery failure after a match rolls back and answers the generic 202 (logged as an operations warning).",
     f"PASSED offline: {T}::test_d03_failed_delivery_after_a_match_answers_like_no_match."),
    ("D-04", "Medium", "FIXED", "A clinician-released consultation note appeared on the patient timeline but no portal endpoint returned its content.",
     "No /patients/me/notes route; release_note() writes patient_record_index entries of type clinical_note.",
     "P0.5 'release to the patient portal' was not usable by the patient.", "Endpoint omitted.",
     "GET /patients/me/notes/{note_id}: engine-authorized (patient actor, NOTE category, released only), audited, same 404 for unreleased/unknown/other patients.",
     f"PASSED offline: {T}::test_d04_patient_reads_a_released_note_and_nothing_else."),
    ("D-05", "Low", "FIXED", "diagnostic_reviewer could be assigned to any membership (e.g. a receptionist). Candidate 'role escalation' was NOT reproducible: the API schema already limited role_code to diagnostic_reviewer, and engine step 3 denies receptionists clinical categories.",
     "RbacService.assign had no membership-role check.", "Defence in depth only (no data exposure found).", "Missing qualification rule.",
     "ASSIGNABLE_ROLES: diagnostic_reviewer only for doctor / lab_staff memberships (422 ROLE_NOT_ASSIGNABLE).", f"PASSED offline: {T}::test_d05_reviewer_role_only_for_doctors_and_lab_staff."),
    ("D-06", "Medium", "FIXED", "A doctor could create or list cross-provider access grants, and set or read consents, for any patient of the provider without a care relationship (WP-0 §1: doctors act only for patients connected to their own cases).",
     "identity_access.create_access_grant / list_access_grants / set_consent / get_consent checked only the permission.",
     "Sharing of a record (with consent on file) decided by an unrelated clinician.", "Permission check without the engine's care-relationship step.",
     "_require_care_if_doctor(): engine.require(own provider, HISTORY, treatment) for doctors; provider_admin keeps provider-wide access (§1). Denials audited, same 404.",
     f"PASSED offline: {T}::test_d06_a_doctor_shares_only_patients_in_their_care, ::test_d08_..."),
    ("D-07", "Medium", "FIXED", "Accepting an invitation addressed to an existing account attached that account to the provider without checking its password.",
     "InvitationService.accept: existing user branch ignored the password.", "A leaked invitation token could add a membership to someone else's account.", "Missing proof of account ownership.",
     "Existing accounts must present their current password (400 INVITATION_INVALID otherwise).", f"PASSED offline: {T}::test_d07_an_existing_account_joins_a_provider_only_with_its_password."),
    ("D-08", "Medium", "FIXED", "Staff consent route accepted source='patient_app' (provenance spoofing) and consent_type outbound_voice_call (second write path bypassing the call-consent route and its rules).",
     "schemas.ConsentSet.source Literal['staff','patient_app']; route typed with ConsentType incl. outbound_voice_call.",
     "Legal provenance of consent could be falsified; call consent could be given validity fields the call service never reads.", "Over-broad schema.",
     "source is always 'staff'; StaffConsentType excludes outbound_voice_call (PUT /staff/patients/{id}/call-consent remains the only path).",
     f"PASSED offline: {T}::test_d08_staff_cannot_record_app_consent_or_bypass_the_call_consent_route."),
    ("D-09", "Medium", "FIXED", "MFA_ENFORCEMENT=required did not apply to platform-administrator routes.", "security/platform_admin.require_platform_admin had no MFA check.",
     "The most privileged access could run on a password only.", "MFA was wired only into the provider staff dependency.",
     "Platform routes require the MFA claim under 'required' when super_admin is in MFA_REQUIRED_ROLES (now in the default list, per OD-CN-02 which lists Super Admin).",
     f"PASSED offline: {T}::test_d09_platform_administration_needs_mfa_when_required."),
    ("D-10", "Medium", "FIXED", "Engine step 4 (branch scope) ignored STAFF_BRANCH_SCOPE_MODE=assigned_only: unassigned receptionists/lab staff passed.", "authorization._authorize_staff used assigned_branch_ids() with 'if branches and ...'.",
     "The fail-closed mode the owner can choose (OD-CN-01) would not have closed engine-checked paths.", "Rule duplicated instead of shared with the directory.",
     "Engine uses branch_scope.staff_branch_scope() (same rule as the directory).", f"PASSED offline: {T}::test_d10_engine_branch_check_follows_the_scope_mode."),
    ("D-11", "Medium", "FIXED (offline)", "NC-2: receptionist and lab-staff appointment reads were provider-wide even for staff with branch assignments.", "appointment_service._staff_read_scope; appointment_repository T-SQL had no branch filter.",
     "Branch isolation weaker than WP-0 §1 for assigned staff.", "NC-2 implemented only for the directory.",
     "Optional scope_branch_ids filter (expanding IN) in both scoped queries; applied for assigned receptionists/lab staff, and for unassigned ones under assigned_only. legacy_unassigned behaviour unchanged.",
     f"PASSED offline: {T}::test_d11_appointment_reads_follow_the_receptionists_branches (SQL composition + scope derivation); the T-SQL itself is NOT EXECUTED on SQL Server."),
    ("D-12", "Medium", "FIXED", "On a denial, AuthorizationEngine.require() committed the caller's session (to persist the denial audit row), committing any pending writes of the refused request.",
     "require() -> write_audit(commit=True) on the caller's session.", "A refused request could leave a partial write.", "Audit commit shared the business transaction.",
     "Denials roll the caller's transaction back before the audit row is written and committed.", f"PASSED offline: {T}::test_d12_a_denied_request_never_commits_the_callers_pending_writes."),
    ("D-13", "High", "FIXED (offline); SQL Server NOT EXECUTED", "Two notification dispatchers could both send the same job: candidates were read with UPDLOCK in a session that closed before processing, then each worker re-read 'pending' and wrote 'sending'.",
     "event_pipeline.dispatch_due read-check-write in separate sessions.", "Duplicate SMS/WhatsApp/e-mail to patients under concurrent workers.", "Lock released before the claim; no atomic claim.",
     "claim_notification_job(): one conditional UPDATE ... WHERE status IN ('pending','retry') committed at once; only rowcount 1 sends.",
     f"PASSED offline: {T}::test_d13_...; prepared tests/sqlserver::test_notification_and_job_claims_have_one_winner (NOT EXECUTED)."),
    ("D-14", "High", "FIXED (offline); SQL Server NOT EXECUTED", "Same race for background jobs (double execution).", "background_jobs.run_due.", "Duplicate periodic work (e.g. two dispatch runs).", "As D-13.",
     "claim_background_job(): conditional UPDATE to 'running'.", f"PASSED offline: {T}::test_d14_...; SQL Server test prepared (NOT EXECUTED)."),
    ("D-15", "Medium", "FIXED", "A worker crash left notifications in 'sending' and jobs in 'running' forever.", "No recovery path.", "Silent loss of patient notifications.", "Missing reclaim step.",
     "reclaim_stale_sending / reclaim_stale_running + periodic job 'jobs.reclaim_stale' (STALE_JOB_SECONDS, default 900). Delivery is at-least-once with the dedupe key as provider idempotency key.",
     f"PASSED offline: {T}::test_d15_work_abandoned_by_a_crashed_worker_is_retried."),
    ("D-16", "Medium", "FIXED (offline); SQL Server NOT EXECUTED", "Two concurrent releases (or amendments) of one report: the loser failed with an unhandled IntegrityError (HTTP 500). During remediation the audit also found that SQLAlchemy's SQL Server dialect silently ignores with_for_update(), so a FOR UPDATE lock would not have been taken.",
     "diagnostic_report_service.release/amend: no row lock; generic except re-raised.", "500 to a reviewer; risk of interleaved writes before the unique index fires.", "No serialization of report state transitions.",
     "locked_report_statement(): SELECT ... WITH (UPDLOCK, ROWLOCK) (explicit mssql hint, re-read with populate_existing) for release and amend; IntegrityError -> 409 REPORT_CHANGED_CONCURRENTLY.",
     f"PASSED offline: {T}::test_d16_a_losing_concurrent_release_answers_409_and_leaves_no_trace, ::test_d16_release_and_amend_lock_the_report_row_on_sql_server; prepared tests/sqlserver::test_concurrent_release_of_one_report_has_one_winner (NOT EXECUTED)."),
    ("D-17", "Low", "FIXED", "The push channel was queued with an empty destination (no device-token registry exists).", "event_pipeline.EXTERNAL_CHANNELS included 'push'; CHANNEL_CONTACT had no push entry.",
     "Failed or misdirected push jobs; acceptance scenario 12 wording ('no duplicate push') cannot be met literally.", "Channel enabled before its registry.",
     "Push removed from dispatched channels (preference still stored). A device registry is a new requirement (OD-CN-19).", f"PASSED offline: {T}::test_d17_push_is_never_queued_without_a_device_registry."),
    ("D-18", "High (SQL Server only)", "FIXED in migration; NOT EXECUTED on SQL Server", "P0.3 ran ALTER COLUMN lab_reports.diagnostic_attachment_id while FK_lab_reports_diagnostic_attachment still existed (same in downgrade). SQL Server refuses ALTER COLUMN on columns referenced by dependent objects (error 5074/4922 family); upgrade would stop mid-way.",
     "Rendered upgrade SQL line ~1404 (pre-fix).", "Production upgrade failure.", "Dependency analysis covered the UNIQUE constraint but not the FK.",
     "Drop FK before, re-create it unchanged after the ALTER (upgrade and downgrade), idempotent guards kept; offline SQL re-rendered.",
     f"PASSED offline (mutation-checked: fails on the pre-fix migration): {T}::test_no_alter_column_while_a_dependent_constraint_exists[upgrade|downgrade]; SQL Server test_altered_columns_kept_their_foreign_keys prepared (NOT EXECUTED)."),
    ("D-19", "Low", "FIXED", "National-ID copy into patient_identifiers had no NULL guards (columns are NOT NULL in the model; a drifted legacy database could still fail the INSERT).",
     "P0.1 INSERT ... SELECT.", "Upgrade failure on drifted data.", "Defensive check missing.", "WHERE hash/ciphertext/last4 IS NOT NULL.",
     f"PASSED offline (mutation-checked): {T}::test_national_id_copy_skips_incomplete_legacy_rows."),
    ("D-20", "Medium", "FIXED", "FHIR output contained JSON nulls (DocumentReference 'hash': null; Observation referenceRange low/high null when one bound is missing; valueQuantity unit null). FHIR JSON forbids null elements.",
     "routers/fhir.py _search().", "Strict FHIR clients/validators reject the resources.", "Optional values serialised as null.",
     "_observation_value/_reference_range helpers emit only present elements; hash removed.", f"PASSED offline: {T}::test_d20_fhir_observations_never_carry_null_elements (recursive null scan)."),
    ("D-21", "Low", "FIXED", "float() on a non-numeric stored value would raise (HTTP 500). Lab input is Decimal-validated, so not reachable from current entry paths (defensive).",
     "routers/fhir.py.", "Robustness only.", "Unchecked conversion.", "valueString fallback; reference text range.", f"PASSED offline: {T}::test_d21_d22_fhir_value_and_category_mapping_helpers."),
    ("D-22", "Low", "FIXED", "FHIR: patient DocumentReference pointed to a staff-only URL; Bundle next link not URL-encoded; allergen_type 'other' mapped to 'environment'.",
     "routers/fhir.py.", "Unusable links for patients; possible malformed links; wrong category.", "Mapping details.",
     "Portal URL for patient callers; urlencode; no category for 'other'.", f"PASSED offline: {T}::test_d20_... (portal URL used successfully), ::test_d21_d22_..."),
    ("D-23", "Medium", "FIXED", "correlation_id was never populated in audit rows or outbox events (gap analysis §6 requires a correlation id): correlation_id_var was never set.",
     "grep: no setter of correlation_id_var.", "Audit rows cannot be joined to request logs.", "Context variable declared but not wired.",
     "current_correlation_id(): explicit context value, else the X-Request-ID bound by RequestIdMiddleware.", f"PASSED offline: {T}::test_d23_audit_rows_carry_the_request_id."),
    ("D-24", "Medium (test evidence)", "FIXED", "The SQLite harness never enforced foreign keys (PRAGMA foreign_keys off), so composite tenant/patient FKs were declared but never exercised by any test.",
     "tests/weekly_sqlite.make_engine; no PRAGMA anywhere in tests.", "Previous claims of tenant-consistency enforcement had no runtime evidence.", "SQLite default.",
     "Clinical harness (tests/clinical_network/world.py) enables and asserts PRAGMA foreign_keys=ON; all clinical tests pass with it. Shared legacy harness unchanged (out of scope, recorded).",
     f"PASSED offline: {T}::test_sqlite_harness_enforces_composite_foreign_keys; whole clinical suite green with FKs on."),
    ("D-25", "Low (documentation)", "FIXED", "Completion-report figures not reproducible as stated: '12 extended tables' (12 altered + 1 index-only = 13 existing tables touched); '2 555 passed' counts 10 subtests (2 545 test cases); the full-suite command needs --continue-on-collection-errors (60 collection errors: torch, sentence_transformers, guarded app.db.session); 7 synthetic-dataset tests depend on the folder being named 'Backend'.",
     "Independent recount (this audit).", "Readers could not reproduce the numbers.", "Counting conventions not stated.", "Figures restated with their conventions in H_COMPLETION_REPORT.md and E_TEST_VERIFICATION_REPORT.md.", "Recounted programmatically (see A_INDEPENDENT_AUDIT_REPORT.md §2)."),
    ("D-26", "Low", "OPEN (documented)", "The synthetic dataset describes the schema at its own revision; the 72 new tables are not covered (test_synthetic_schema_dataset head assertion was adapted).",
     "tests/test_synthetic_schema_dataset.py diff.", "No synthetic data for the new tables.", "Dataset predates the clinical network.", "Extend the generator (future work).", "n/a"),
    ("D-27", "Low", "OPEN (accepted design, documented)", "A signed download URL stays valid for its lifetime (SIGNED_URL_SECONDS, default 300) even if the grant/consent is revoked meanwhile.",
     "medical_document_service.open_token verifies signature/expiry only.", "Up to 5 minutes of residual access.", "Stateless signed URLs.", "Keep TTL short; re-authorization on download would need actor binding (future work).", "Expiry tested (acceptance 09c)."),
    ("D-28", "Low", "OPEN (documented)", "Break-glass start answers 404 vs 201 depending on whether the patient id exists anywhere in the network.", "BreakGlassService.start.", "Existence probe for random UUIDs (impractical).", "Existence check before authorization.", "Owner decision on emergency scope (OD-CN-05).", "n/a"),
    ("D-29", "—", "NOT A DEFECT", "Candidate: trigger TR_report_revisions_protect_released compares columns with <> (NULL-unsafe). Every compared column is NOT NULL for released/superseded rows (CK_report_revisions_released) and lab_report_id uses ISNULL.", "Model + trigger review.", "None.", "—", "None.", "Closed by analysis."),
    ("D-30", "Medium (safety)", "FIXED", "The SQL Server scratch-target guard trusted the URL's database name and never checked DB_NAME() after connecting; odbc_connect URLs could hide the real database.",
     "tests/sqlserver/scratch_target.py.", "A misconfigured login/default database could run integration tests against a non-scratch (even protected) database.", "Pre-connect check only.",
     "odbc_connect refused; DB_NAME() verified on every new connection and once before tests; MedMind_Booking_DB always refused.", "Code review (SQL Server tests NOT EXECUTED)."),
    ("D-31", "Medium", "OPEN (BLOCKED: workflow/schema decision)", "WP-0 §1 lab_staff branch scope cannot apply to diagnostic orders/reports: lab_orders, radiology_orders and diagnostic_reports carry no branch.",
     "Models; engine step 4 needs ResourceRef.branch_id.", "Lab staff of a multi-branch lab see the provider's diagnostic work.", "Schema has no performing branch.", "Needs a performing_branch_id and a rule for when it is set (OD-CN-18).", "n/a"),
    ("D-32", "Low", "OPEN (documented)", "enforce_session_and_mfa finds the DB session via service.repository.session and silently skips revocation checks if it is absent (only test doubles today).", "app/api/dependencies.py.",
     "A refactor could silently disable token revocation.", "Duck-typed session lookup.", "Covered by end-to-end logout test (p01::test_logout_revokes_the_access_token); refactor to an explicit dependency later.", "Logout revocation PASSED offline."),
    ("D-34", "Low", "OPEN (documented)", "FHIR Observation ids are report-revision-position: stable for a given released revision, but an amendment publishes new ids and the previous ones disappear from search, so a FHIR client cannot correlate an amended result with its earlier version.",
     "routers/fhir.py Observation id f'{report.id}-{revision_no}-{index}'.", "Consumers see amendments as new observations.", "No stable analyte identity across revisions (results can be re-ordered or renamed).",
     "Introduce a stable per-result key carried across revisions, then id = report + key and meta.versionId = revision (needs a rule for matching results across revisions).", "Behaviour documented; DiagnosticReport ids are stable with meta.versionId (acceptance 14)."),
    ("D-35", "Low", "FIXED", "Line-ending churn: 8 pre-existing CRLF files (6 in the delivery, 2 more during this audit's first edits) were rewritten with LF endings, so every line appeared changed in diffs.",
     "grep -c CR: dependencies.py, routers/auth.py, models/__init__.py, appointment_repository.py, patient_repository.py, appointment_service.py, ehr_record_service.py, patient_service.py.",
     "Reviews of the delivered application diff were inflated and real changes hard to see.", "Text-mode rewrite by editing scripts.",
     "CRLF restored on all 8 files (content unchanged); diffs against the handover now show only real changes.", "py_compile OK; whole clinical suite re-run on the packaged tree (E, G verification)."),
    ("D-33", "Medium", "OPEN (PARTIAL by design)", "Existing diagnostics upload/persistence routes (app/api/routers/diagnostics.py) do not call authorize(); they keep role + own-provider checks.", "Router review.",
     "No care-relationship/branch rule on legacy AI-ingestion uploads.", "Out of the new code path; AI pipeline contract.", "Route through the engine with the AI pipeline owner (5.1-f).", "n/a"),
]


def write_defects():
    header = ["ID", "Severity", "Status", "Description", "Evidence", "Impact", "Root cause", "Remediation", "Verification result"]
    with (OUT / "C_DEFECT_REGISTER.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(DEFECTS)
    lines = [
        "# C. Defect register — independent audit, 21 Nov 2026",
        "",
        "Same content as `C_DEFECT_REGISTER.csv`. Severity: Critical / High / Medium / Low. \"Offline\" = in-memory SQLite",
        "(foreign keys ON) through the real HTTP stack; SQL Server tests are prepared and NOT EXECUTED.",
        "",
        f"Totals: {sum(1 for d in DEFECTS if d[1].startswith('High'))} High, {sum(1 for d in DEFECTS if d[1].startswith('Medium'))} Medium, "
        f"{sum(1 for d in DEFECTS if d[1].startswith('Low'))} Low, 0 Critical, 1 closed as not a defect. "
        f"Fixed: {sum(1 for d in DEFECTS if d[2].startswith('FIXED'))}; open: {sum(1 for d in DEFECTS if d[2].startswith('OPEN'))}.",
        "",
    ]
    for d in DEFECTS:
        lines += [f"## {d[0]} — {d[1]} — {d[2]}", ""]
        for label, value in zip(header[3:], d[3:]):
            lines.append(f"- **{label}:** {value}")
        lines.append("")
    (OUT / "C_DEFECT_REGISTER.md").write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------------------------- traceability
INFV = "IMPLEMENTED / NOT FULLY VERIFIED"
SQ = "SQL Server execution NOT EXECUTED"
acc = "tests/clinical_network/test_acceptance_scenarios.py"
p01 = "tests/clinical_network/test_p01_identity_authorization.py"
p05 = "tests/clinical_network/test_p05_p1_clinical_interop_ops.py"
mig = "tests/clinical_network/test_migration_alignment.py"
aud = T

# ID, requirement, original (spec), previous claim, actual audit status (before remediation), source evidence,
# integration evidence, test evidence, defects, remediation, final status
R = [
    # 4.1
    ("A-1", "Provider status lifecycle (draft, pending_verification, active, suspended, archived) with history", "PARTIAL", "INFV", INFV, "providers.lifecycle_status + CK; provider_status_history from/to_status; admin_provider_service", "engine step 10 uses lifecycle", f"{p01}; {acc}::test_15", "", "", INFV),
    ("A-2", "provider_settings key/value", "PARTIAL", "INFV", INFV, "ProviderSetting; GET/PUT /provider-settings", "compliance router", f"{mig} only (no API test)", "", "", INFV + " (API untested)"),
    ("A-3", "provider_specialties / doctor_specialties", "MISSING", "PARTIAL", "PARTIAL", "doctor_specialties table", "none (no API)", mig, "", "", "PARTIAL"),
    ("A-4", "provider_relationships source/target, validity, pending/suspended", "PARTIAL", "INFV", INFV, "provider_admin model + CK + UQ(id, source, target)", "relationship_active() used by referrals", f"{acc}::test_04", "", "", INFV),
    ("A-5", "provider_service_agreements (+items, status, validity)", "MISSING", "INFV", INFV, "clinical_orders models", "referral checks", f"{acc}::test_04, 04b", "", "", INFV),
    ("A-6", "provider_invitations hashed expiring token", "MISSING", "INFV", "FAILED (D-07)", "identity models; InvitationService", "identity_access router", f"{p01}; {acc}::test_15; {aud}::test_d07", "D-07", "password check for existing accounts", INFV),
    ("A-7", "provider_services availability/status", "PARTIAL", "PARTIAL", "PARTIAL", "services.is_active + service_catalog_id", "—", mig, "", "", "PARTIAL"),
    # 4.2
    ("B-1", "Patient accounts with verified contact and identity state", "PARTIAL", "INFV", "FAILED (D-01, D-02, D-03)", "patient_accounts, patient_contacts, patient_account_service", "/patient-auth/*, CurrentPatient", f"{p01}; {acc}::test_09b; {aud}::test_d01..d03", "D-01, D-02, D-03", "login/session gating, re-registration, oracle removal", INFV),
    ("B-2", "roles, permissions, role_permissions, user_role_assignments (seeded)", "MISSING", "INFV", "PARTIAL (D-05)", "rbac_catalog, permissions.py", "StaffWith dependencies", f"{p01}; {mig}::test_seed_data_matches_runtime_catalogs; {aud}::test_d05", "D-05", "assignability rule", INFV),
    ("B-3", "user sessions, refresh rotation, revocation, expiry", "MISSING", "INFV", INFV, "session_service", "/auth/refresh, /auth/logout, enforce_session_and_mfa", p01, "D-32 (Low, open)", "", INFV),
    ("B-4", "staff_branch_assignments", "MISSING", "INFV", "PARTIAL (D-10)", "StaffBranchAssignment; branch_scope", "directory, engine step 4, appointments (new)", f"{p01}; {aud}::test_d10, test_d11", "D-10, D-11, D-31", "engine mode; appointment scope", INFV + " (lab orders: D-31 open)"),
    ("B-5", "patient_identifiers encrypted + blind index", "PARTIAL", "INFV", "PARTIAL (D-19)", "PatientIdentifier; P0.1 copy", "—", f"{mig}; {aud}::test_national_id_copy_skips_incomplete_legacy_rows", "D-19", "NULL guards", INFV),
    ("B-6", "patient_contacts, patient_emergency_contacts", "MISSING", "PARTIAL", "PARTIAL", "both tables; contacts API", "/patients/me/contacts", f"{p01}", "", "", "PARTIAL (emergency-contact API missing)"),
    ("B-7", "identity links/verifications, quarantine", "MISSING", "INFV", INFV, "patient_identity_verifications; document quarantine", "medical documents", f"{acc}::test_06c", "", "", INFV),
    ("B-8", "Generalized consent (purpose, scope, validity, types)", "PARTIAL", "INFV", "FAILED (D-08)", "patient_consent extension; ConsentService", "staff + portal consent routes; grant revocation on withdrawal", f"{p01}; {acc}::test_10b; {aud}::test_d08", "D-06, D-08", "source forced, types limited, care rule", INFV),
    ("B-9", "access_grants purpose, consent FK, grantee user, enforcement", "PARTIAL", "INFV", "PARTIAL (D-06)", "patient_access_grant extension; AccessGrantService", "engine steps 7-9", f"{p01}; {acc}::test_10; {aud}::test_d06", "D-06", "doctor care rule", INFV),
    ("B-10", "break_glass_events reason, expiry, review", "MISSING", "INFV", INFV, "BreakGlassService", "engine basis break_glass", p01, "D-28 (Low, open)", "", INFV),
    # 4.3
    ("C-1", "appointment_types", "MISSING", "INFV", INFV, "AppointmentType", "GET/POST /appointment-types", "code only", "", "", INFV + " (not linked to appointments)"),
    ("C-2", "appointment_cancellation_reasons", "MISSING", "PARTIAL", "PARTIAL", "seeded table", "GET route only", mig, "", "", "PARTIAL"),
    ("C-3", "encounter_participants", "MISSING", "INFV", INFV, "EncounterParticipant", "care-relationship rule", f"{p05}::test_encounter_participant_gains_care_relationship", "", "", INFV),
    ("C-4", "No double booking proven on SQL Server", "DONE (code)", "BLOCKED", "BLOCKED", "UX_appointments_active_slot (filtered)", "existing booking locking", f"{acc}::test_03 (declaration); tests/sqlserver::test_03 NOT EXECUTED", "", "", "BLOCKED (" + SQ + ")"),
    # 4.4
    ("D-1", "verification state/provenance on conditions, allergies, medications", "PARTIAL", "INFV", INFV, "verification_status columns + CK", "—", mig, "", "", INFV),
    ("D-2", "medication_orders", "MISSING", "INFV", INFV, "MedicationOrder", "/staff/patients/{id}/medication-orders", p05, "", "", INFV),
    ("D-3", "vital_signs", "MISSING", "INFV", INFV, "VitalSign", "vitals route; FHIR Observation", f"{p05}; {acc}::test_14", "D-20", "FHIR value mapping", INFV),
    ("D-4", "diagnoses", "MISSING", "INFV", INFV, "Diagnosis", "route", p05, "", "", INFV),
    ("D-5", "treatment_plans", "MISSING", "INFV", INFV, "TreatmentPlan", "route", "registration only (no dedicated test)", "", "", INFV),
    ("D-6", "medical_history_entries", "MISSING", "INFV", INFV, "MedicalHistoryEntry", "route", "registration only (no dedicated test)", "", "", INFV),
    ("D-7", "medical_documents metadata", "MISSING", "INFV", INFV, "MedicalDocument", "upload/download, signed URLs", f"{acc}::test_06, 09c", "D-27 (Low, open)", "", INFV),
    # 4.5
    ("E-1", "clinical_notes reviewed state, releasable flag, release", "PARTIAL", "INFV", "PARTIAL (D-04)", "clinical_note extension", "/clinical-notes/{id}/review, /medical-reports/{id}/release", f"{p05}; {aud}::test_d04", "D-04", "portal note endpoint", INFV),
    ("E-2", "consultation sessions, transcripts, speaker segments", "MISSING", "INFV", INFV, "clinical_depth models", "/consultations*", p05, "", "", INFV),
    ("E-3", "clinical_extractions with model version and evidence", "MISSING", "INFV", INFV, "ExtractiveSoapGenerator, validate_statements", "generate-soap", p05, "", "", INFV),
    ("E-4", "soap_note_drafts lifecycle", "MISSING", "INFV", INFV, "SoapNoteDraft", "/soap-drafts/*", p05, "", "", INFV),
    ("E-5", "clinical_note_versions append-only", "MISSING", "INFV", INFV, "ORM guard + TR_clinical_note_versions_append_only", "note create/review/accept", p05, "", "", INFV + " (trigger: " + SQ + ")"),
    ("E-6", "clinical_note_reviews", "MISSING", "INFV", INFV, "ClinicalNoteReview", "review/sign/release", p05, "", "", INFV),
    ("E-7", "clinical_ai_audit_events (AI never signs)", "MISSING", "INFV", INFV, "CK_clinical_ai_audit_events_never_signs; ai_boundaries", "service-identity rejection", f"{acc}::test_11", "", "", INFV),
    ("E-8", "LLM SOAP generation", "MISSING", "PARTIAL", "PARTIAL", "deterministic extractive generator behind interface", "—", p05, "", "", "BLOCKED (LLM contract, external)"),
    # 4.6
    ("F-1", "service_requests", "MISSING", "INFV", INFV, "ServiceRequest", "POST /service-requests", f"{acc}::test_04", "", "", INFV),
    ("F-2", "referrals", "MISSING", "INFV", INFV, "Referral", "/referrals*", f"{acc}::test_04, 05", "", "", INFV),
    ("F-3", "lab_orders, items, accession unique per provider", "MISSING", "INFV", INFV, "LabOrder; UQ/UX accession", "lab routes", f"{acc}::test_05b", "", "", INFV),
    ("F-4", "specimens", "MISSING", "INFV", INFV, "Specimen", "collect", f"{acc}::test_05", "", "", INFV),
    ("F-5", "radiology_orders, radiology_studies", "MISSING", "INFV", INFV, "Radiology models", "radiology routes", "no radiology end-to-end test", "", "", INFV + " (radiology E2E untested)"),
    ("F-6", "lab_reports extension (order link, AI vs human, unique attachment)", "PARTIAL", "INFV", "FAILED on SQL Server (D-18)", "LabReport; P0.3 migration", "release requires manual_entry", f"{mig}; {aud}::test_no_alter_column_while_a_dependent_constraint_exists", "D-18", "FK drop/re-create around ALTER COLUMN", INFV + " (" + SQ + ")"),
    ("F-7", "diagnostic_reports unified, versioned, releasable", "MISSING", "INFV", "PARTIAL (D-16)", "DiagnosticReport, ReportRevision", "release/amend in one transaction", f"{acc}::test_06, 13; {aud}::test_d16 x2", "D-16", "row lock + 409", INFV),
    ("F-8", "diagnostic_ai_reviews; AI output separate", "MISSING", "INFV", INFV, "DiagnosticAIReview", "release requires human content", f"{acc}::test_11b", "", "", INFV),
    ("F-9", "report_access_grants, report_revisions", "MISSING", "INFV", INFV, "ReportAccessGrant; TR_report_revisions_protect_released", "engine report grant", f"{acc}::test_10, 13", "D-29 (not a defect)", "", INFV),
    ("F-10", "service_catalog", "MISSING", "INFV", INFV, "ServiceCatalog", "/service-catalog", f"{acc} fixture", "", "", INFV),
    ("F-11", "service_events", "MISSING", "INFV", INFV, "ServiceEvent (composite FK to profiles)", "created on release", f"{acc}::test_06; {aud}::test_sqlite_harness_enforces_composite_foreign_keys", "D-24", "FKs enforced in tests", INFV),
    ("F-12", "record_release_events append-only", "MISSING", "INFV", INFV, "RecordReleaseEvent; trigger; ORM guard", "release", f"{acc}::test_06, 13", "", "", INFV),
    ("F-13", "patient_record_index", "MISSING", "INFV", INFV, "PatientRecordIndex", "timeline", f"{acc}::test_06, 09", "", "", INFV),
    # 4.7 / 4.8
    ("G-1", "conversation_messages", "MISSING", "PARTIAL", "PARTIAL", "table only", "none", mig, "", "", "PARTIAL"),
    ("G-2", "inbound voice calls", "MISSING", "PARTIAL", "PARTIAL", "table only", "none", mig, "", "", "PARTIAL"),
    ("G-3", "agent_tool_calls", "MISSING", "PARTIAL", "PARTIAL", "table only", "none", mig, "", "", "PARTIAL"),
    ("G-4", "communication preferences per channel", "PARTIAL", "INFV", "PARTIAL (D-17)", "PatientNotificationPreference", "PATCH preferences", f"{acc}::test_08; {aud}::test_d17", "D-17", "push not dispatched", INFV + " (push needs device registry)"),
    ("G-5", "neutral notification templates", "MISSING", "INFV", INFV, "NotificationTemplate + CK", "seeded", f"{acc}::test_08", "", "", INFV),
    ("G-6", "notification_jobs (UNIQUE dedupe), delivery logs", "MISSING", "INFV", "FAILED under concurrency (D-13, D-15)", "NotificationJob", "dispatch_due", f"{acc}::test_07, 12; {aud}::test_d13, d15", "D-13, D-15", "atomic claim, reclaim", INFV + " (" + SQ + ")"),
    ("G-7", "outbox in the release transaction", "MISSING", "INFV", INFV, "OutboxEvent; add_outbox_event", "release", f"{acc}::test_07", "D-23", "correlation id", INFV),
    ("G-8", "inbox UNIQUE(consumer, event)", "MISSING", "INFV", INFV, "InboxEvent", "consume()", f"{acc}::test_07", "", "", INFV),
    ("G-9", "webhook receipts, signed inbound webhooks", "MISSING", "INFV", INFV, "WebhookReceipt; verify_webhook_signature", "/webhooks/{source}", p05, "", "", INFV),
    ("H-1", "audit purpose, correlation id, every clinical read, tamper evidence", "PARTIAL", "INFV", "PARTIAL (D-23, D-12)", "staff_audit_log extension; guards hash chain; trigger", "engine audit; routes", f"{p01}; {acc}::test_14; {aud}::test_d12, d23", "D-12, D-23", "rollback before denial audit; correlation id", INFV + " (chain concurrency: " + SQ + "; external immutable sink OD-CN-08)"),
    ("H-2", "security_events persisted", "MISSING", "INFV", INFV, "SecurityEvent; security_event_store", "logging handler", p05, "", "", INFV),
    ("H-3", "external systems/identifiers/credentials (references only)", "MISSING", "INFV", INFV, "compliance models; secret_ref CK", "integrations routes", p05, "", "", INFV),
    ("H-4", "fhir_resource_mappings", "MISSING", "INFV", INFV, "FhirResourceMapping", "meta.versionId", f"{acc}::test_14", "", "", INFV),
    ("H-5", "retention policies, data access requests", "MISSING", "INFV", INFV, "compliance models; legal gate CK", "compliance routes", p05, "", "", INFV + " (legal content BLOCKED OD-CN-11)"),
    ("H-6", "background_jobs", "MISSING", "INFV", "FAILED under concurrency (D-14, D-15)", "BackgroundJob; background_jobs.py", "workers/run.py", f"{p05}; {aud}::test_d14, d15", "D-14, D-15", "atomic claim, reclaim", INFV + " (" + SQ + ")"),
    ("4.9", "Constraints and indexes (UNIQUE accession, dedupe, consumer/event, indexes)", "MISSING", "INFV", "PARTIAL (D-18 SQL Server)", "models + migrations", "—", f"{mig}::test_gap_analysis_4_9_constraints_are_present; {aud}::test_every_foreign_key_targets_a_primary_or_unique_key", "D-18", "FK handling", INFV + " (" + SQ + "); RLS NOT IMPLEMENTED (optional)"),
    # 5.x
    ("5.1-a", "authorize(actor, patient, resource, purpose): ordered checks, default deny, same 404", "PARTIAL", "INFV", "PARTIAL (D-10, D-12)", "security/authorization.py", "all new routes", f"{p01}; {aud}::test_d10, d12", "D-10, D-12", "branch mode; denial rollback", INFV),
    ("5.1-b", "Grant API + patient self-service", "MISSING", "INFV", "PARTIAL (D-06)", "identity_access, patient_portal routers", "—", f"{p01}; {aud}::test_d06", "D-06", "doctor care rule", INFV),
    ("5.1-c", "Scopes enforced", "MISSING", "INFV", INFV, "SCOPE_COVERS", "engine", p01, "", "", INFV),
    ("5.1-d", "Audit row for every cross-provider read with purpose", "MISSING", "INFV", INFV, "engine.require audit", "—", f"{p01}; {acc}::test_10", "", "", INFV),
    ("5.1-e", "Break-glass with reason, short expiry, review", "MISSING", "INFV", INFV, "BreakGlassService", "—", p01, "D-28", "", INFV),
    ("5.1-f", "Engine on every clinical read/write; close NC-1..NC-7", "MISSING", "PARTIAL", "PARTIAL", "new routes + staff EHR reads", "legacy diagnostics upload and appointment reads not engine-routed", f"{p01}; {aud}::test_d11", "D-11, D-31, D-33", "appointment branch scope", "PARTIAL (see NC rows)"),
    ("5.2-a", "refresh, logout, revocation", "MISSING", "INFV", INFV, "auth router", "—", p01, "D-32", "", INFV),
    ("5.2-b", "MFA for provider_admin, doctor, lab_staff, Super Admin", "MISSING", "INFV", "PARTIAL (D-09)", "totp, mfa_service", "staff + platform dependencies", f"{p01}; {aud}::test_d09", "D-09", "platform MFA", INFV + " (enforcement level OD-CN-02)"),
    ("5.2-c", "Patient registration, login, verification, reset", "MISSING", "INFV", "FAILED (D-01..D-03)", "patient_account_service", "/patient-auth/*", f"{p01}; {aud}::test_d01..d03", "D-01, D-02, D-03", "see defects", INFV),
    ("5.2-d", "/users, /roles, /permissions", "MISSING", "INFV", INFV, "identity_access", "—", p01, "D-05", "", INFV),
    ("5.2-e", "Invitations with expiring token", "MISSING", "INFV", "PARTIAL (D-07)", "InvitationService", "—", f"{p01}; {aud}::test_d07", "D-07", "", INFV),
    ("5.2-f", "Asymmetric JWT with key rotation", "MISSING", "INFV", "VERIFIED", "security/tokens.py", "—", f"{p01} ES256 rotation", "", "", "VERIFIED (no database involved)"),
    ("5.2-g", "Rate limits beyond login", "PARTIAL", "PARTIAL", "PARTIAL", "MFA verify, patient login, code attempts, resend cooldown (new)", "—", f"{p01}; {aud}::test_d02_codes_are_not_resent_within_the_cooldown", "", "", "PARTIAL (gateway-level limits: infrastructure)"),
    ("5.3", "Patient portal APIs + consent/grant management + downloads", "MISSING", "INFV", "FAILED (D-01, D-04)", "patient_portal router/service", "engine patient actor", f"{acc}::test_08, 09, 09b, 09c; {aud}::test_d01, d04", "D-01, D-04", "gating; notes endpoint", INFV),
    ("5.4", "Referral/lab workflow, shared records, medical-report release", "MISSING", "INFV", INFV, "clinical_orders, diagnostic_reports routers", "engine", f"{acc}::test_04-06, 10; {p05}", "", "", INFV),
    ("5.4-s", "Suspended providers cannot order", "MISSING", "INFV", INFV, "provider status checks", "—", f"{acc}::test_04", "", "", INFV),
    ("5.5-a", "GET /diagnostics/jobs/{id}, GET /diagnostic-reports/{id}", "MISSING", "INFV", INFV, "diagnostic_reports router", "—", f"{acc} (report); jobs: none", "", "", INFV + " (jobs route untested)"),
    ("5.5-b", "Private object storage", "MISSING", "PARTIAL", "PARTIAL", "document_storage local private store + interface", "—", f"{acc}::test_09c", "", "", "BLOCKED (external store OD-CN-08)"),
    ("5.5-c", "Malware scanning, quarantine", "MISSING", "INFV", INFV, "ClamAV INSTREAM client; quarantine", "release gate", f"{acc}::test_06c", "", "", INFV + " (no real clamd)"),
    ("5.5-d", "Short-lived authenticated URLs, audited reads", "MISSING", "INFV", INFV, "signing.py; medical_document_service", "portal + staff routes", f"{acc}::test_09c", "D-27", "", INFV),
    ("5.5-e", "AI output never released without human review", "MISSING", "INFV", INFV, "release requires manual_entry", "—", f"{acc}::test_11b", "", "", INFV),
    ("5.6", "Consultation & SOAP APIs; service identity cannot sign", "MISSING", "INFV", INFV, "consultation_service; ai_boundaries", "—", f"{p05}; {acc}::test_11", "", "", INFV),
    ("5.7", "Outbox, worker, inbox, dedupe, channels, backoff, dead letter, neutral text, signed webhooks", "MISSING", "INFV", "FAILED under concurrency (D-13..D-15, D-17)", "event_pipeline, background_jobs, workers/run.py", "—", f"{acc}::test_07, 08, 12; {aud}::test_d13-d17", "D-13, D-14, D-15, D-17", "atomic claims; reclaim; push off", INFV + " (" + SQ + ")"),
    ("5.8", "FHIR R4 MVP read-only", "MISSING", "INFV", "PARTIAL (D-20..D-22, D-34)", "routers/fhir.py", "engine", f"{acc}::test_14; {aud}::test_d20, d21_d22", "D-20, D-21, D-22, D-34", "valid JSON, links, categories", INFV + " (no external FHIR validator run)"),
    ("5.9-a", "GET /analytics/latency", "MISSING", "INFV", INFV, "core/metrics.py", "middleware", p05, "", "", INFV),
    ("5.9-b", "Background jobs, PHI-free logging, metrics, alerts", "MISSING", "INFV", "PARTIAL (D-14, D-15)", "background_jobs, structured_logging", "/ops/*", f"{p05}; {aud}::test_d14, d15", "D-14, D-15", "", INFV),
    ("5.9-c", "Tested backup and restore", "MISSING", "BLOCKED", "BLOCKED", "scripts/sqlserver/verify_backup_restore.sql", "—", "NOT EXECUTED", "", "", "BLOCKED (" + SQ + ")"),
    ("5.9-d", "Retention policy engine", "MISSING", "PARTIAL", "PARTIAL", "evaluate_retention (report-first)", "job retention.evaluate", p05, "", "", "BLOCKED (legal review OD-CN-11)"),
    ("5.9-e", "Route naming / documented contracts", "PARTIAL", "INFV", "VERIFIED", "API.md (140 ops), openapi_clinical_network.json (regenerated)", "—", "scripts: count of 140 operations reproduced from routers", "", "OpenAPI regenerated", "VERIFIED"),
    # 6
    ("6-SQL", "SQL Server: FKs/CHECKs/isolation tested on SQL Server", "MISSING", "BLOCKED", "BLOCKED", "tests/sqlserver (13 tests), SQL scripts", "—", "NOT EXECUTED", "D-18, D-30", "guard hardened; new tests", "BLOCKED (no authorized scratch database)"),
    ("6-KEY", "Field-level protection, key vault, rotation", "PARTIAL", "PARTIAL", "PARTIAL", "field_protection (Fernet, rotation lists)", "contacts, identifiers, MFA secrets", p01, "", "", "BLOCKED (key vault OD-CN-08)"),
    # NC
    ("NC-1", "Doctors/lab staff no unrestricted provider-wide NID lookup", "PRESENT", "BLOCKED", "BLOCKED", "staff_patients lookup unchanged", "—", "—", "", "", "BLOCKED (WP-0 §9: 'own patients' definition open)"),
    ("NC-2", "Receptionist limited to assigned branches", "PRESENT", "PARTIAL", "PARTIAL", "directory + (new) appointment reads branch-scoped", "engine step 4", f"{p01}; {aud}::test_d11", "D-10, D-11, D-31", "appointments scoped", "PARTIAL (NID lookup: OQ-B2 open; transition OD-CN-01; lab orders D-31)"),
    ("NC-3", "No directory without a search term", "PRESENT", "DONE", INFV, "patient_access q required", "—", "tests/test_weekly_patients_and_analytics.py", "", "", INFV + " (offline verified; owner decision 2026-11-13 confirmed)"),
    ("NC-4", "Exact phone match", "PRESENT", "DONE", INFV, "patient_repository normalize_phone_digits", "—", "tests/test_weekly_patients_and_analytics.py::test_directory_phone_matches_exactly_never_by_substring", "", "", INFV),
    ("NC-5", "Phone masked/minimized", "PRESENT", "BLOCKED", "BLOCKED", "new tables mask phones; legacy schemas unchanged", "—", "—", "", "", "BLOCKED (WP-0 §9: exact visibility rules open)"),
    ("NC-6", "One service-layer code for inactive branch registration", "PRESENT", "DONE", INFV, "patient_branch_profile_service + CD-1 shim", "staff_appointments", "test_p00_nonconformances.py", "", "", INFV),
    ("NC-7", "Booking must not create a branch registration", "PRESENT", "BLOCKED", "BLOCKED", "unchanged", "—", "—", "", "", "BLOCKED (I-1: explicit branch registration WP-8 first)"),
]
ACC = [
    ("AT-1", "Two hospitals, two labs, isolated users", "test_01"), ("AT-2", "Identity linking grants no chart access", "test_02"),
    ("AT-3", "Concurrent booking without double booking", "test_03 (declaration only; concurrency = tests/sqlserver::test_03 NOT EXECUTED)"),
    ("AT-4", "Referral accepted; invalid pairings rejected", "test_04, 04b"), ("AT-5", "Lab minimum data", "test_05, 05b"),
    ("AT-6", "Upload, review, release, provenance", "test_06, 06b, 06c"), ("AT-7", "Atomic outbox, one notification despite duplicates", "test_07; audit test_d13"),
    ("AT-8", "Notification privacy and preferences", "test_08, 08b"), ("AT-9", "Patient portal authorization", "test_09, 09b, 09c; audit test_d01, d02, d04"),
    ("AT-10", "Ordering doctor via valid grant only", "test_10, 10b; audit test_d06"), ("AT-11", "Diagnostic AI cannot release; clinical AI cannot sign", "test_11, 11b"),
    ("AT-12", "Retries, dead letter, no duplicates", "test_12 (SMS; push not dispatched, D-17); audit test_d13-d15"), ("AT-13", "Amendment keeps versions and notifies", "test_13; audit test_d16"),
    ("AT-14", "Audit coverage, FHIR scope, backup/restore", "test_14; audit test_d20, d23; backup/restore NOT EXECUTED"),
    ("AT-15", "New lab onboards and releases without code or schema change", "test_15"),
]
for aid, name, tests in ACC:
    status = "BLOCKED (" + SQ + ")" if aid in ("AT-3",) else (INFV + " (backup/restore NOT EXECUTED)" if aid == "AT-14" else INFV)
    R.append((aid, "Acceptance test: " + name, "MISSING", INFV if aid != "AT-3" else "INFV (declaration)", INFV if aid != "AT-3" else "PARTIAL",
              "scenario code paths", "real HTTP stack, SQLite FKs on", f"{acc}::{tests}", "", "", status))


def write_matrix():
    header = ["Requirement ID", "Original requirement", "Original status", "Previous claimed status", "Actual audit status",
              "Source evidence", "Integration evidence", "Test evidence", "Identified defects", "Remediation", "Final status"]
    with (OUT / "B_TRACEABILITY_MATRIX.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(R)
    counts = {}
    for r in R:
        key = r[10].split(" (")[0]
        counts[key] = counts.get(key, 0) + 1
    lines = [
        "# B. Complete traceability matrix — MedMind.docx (20 Nov 2026) → code after the independent audit (21 Nov 2026)",
        "",
        "Columns as required by the audit brief; the same rows are in `B_TRACEABILITY_MATRIX.csv`. \"Previous claimed status\"",
        "is the 21 Nov delivery's claim (INFV = IMPLEMENTED / NOT FULLY VERIFIED). \"Actual audit status\" is what the",
        "audit found BEFORE remediation; \"Final status\" is after remediation. VERIFIED is used only where no database",
        "behaviour is involved; every database-dependent item stays IMPLEMENTED / NOT FULLY VERIFIED until the SQL Server",
        "package (F) is executed on an authorized scratch database (Definition of Done, gap analysis §9).",
        "",
        "Final status counts: " + ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())) + f" (total {len(R)} rows).",
        "",
        "| " + " | ".join(header) + " |",
        "|" + "---|" * len(header),
    ]
    for r in R:
        lines.append("| " + " | ".join(str(c).replace("|", "/") for c in r) + " |")
    (OUT / "B_TRACEABILITY_MATRIX.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


write_defects()
write_matrix()
print("defects", len(DEFECTS), "rows", len(R))
