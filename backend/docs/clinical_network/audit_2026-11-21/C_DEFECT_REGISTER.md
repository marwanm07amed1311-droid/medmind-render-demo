# C. Defect register — independent audit, 21 Nov 2026

Same content as `C_DEFECT_REGISTER.csv`. Severity: Critical / High / Medium / Low. "Offline" = in-memory SQLite
(foreign keys ON) through the real HTTP stack; SQL Server tests are prepared and NOT EXECUTED.

Totals: 5 High, 16 Medium, 13 Low, 0 Critical, 1 closed as not a defect. Fixed: 27; open: 7.

## D-01 — High — FIXED

- **Description:** Portal accounts that never confirmed the phone code could sign in; GET /patients/me returned name, date of birth and the list of providers; notifications were readable before identity verification.
- **Evidence:** patient_account_service.login had no identity-state check; patient_portal_service.me and notifications() had no gate.
- **Impact:** Anyone knowing a national ID and the phone number on record (no code needed) learned the patient's name, birth date and which providers (e.g. which specialist clinics) they attend.
- **Root cause:** Identity state was enforced only by the engine for record endpoints; account endpoints were treated as non-clinical.
- **Remediation:** Login refuses 'unverified' (403 CONTACT_NOT_VERIFIED, only after the correct password); get_current_patient refuses unverified tokens; /me returns no name/DOB/providers until identity_verified; notifications require identity_verified.
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d01_unverified_account_cannot_sign_in_or_use_a_token, ::test_d01_me_shows_no_record_data_until_identity_is_verified.

## D-02 — High — FIXED

- **Description:** Account squatting: a first registration by someone who knows national ID + phone blocked the real patient forever (re-registration silently ignored, password reset refused for unverified accounts).
- **Evidence:** register(): 'account exists -> GENERIC_ACCEPTED'; request_password_reset(): unverified -> no code.
- **Impact:** Denial of the portal to the real patient; combined with D-01, the squatter also had a session.
- **Root cause:** No recovery path for the unverified state; the code was not bound to the password chosen with it.
- **Remediation:** Re-registration of an unverified account replaces its password, voids open codes and sends a new code; /patient-auth/verify now requires the registration password; per-account resend cooldown (VERIFICATION_RESEND_COOLDOWN_SECONDS, default 60).
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d02_a_squatter_can_neither_block_nor_take_over_the_account, ::test_d02_codes_are_not_resent_within_the_cooldown.

## D-03 — Low — FIXED

- **Description:** Registration / password-reset oracle: a code-delivery failure after a national-ID+phone match answered 503, a non-match 202.
- **Evidence:** _send_code raised 503 only on the match path.
- **Impact:** Reveals that a national ID + phone pair is a MedMind patient when the SMS channel fails.
- **Root cause:** Error path not aligned with the generic answer.
- **Remediation:** Delivery failure after a match rolls back and answers the generic 202 (logged as an operations warning).
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d03_failed_delivery_after_a_match_answers_like_no_match.

## D-04 — Medium — FIXED

- **Description:** A clinician-released consultation note appeared on the patient timeline but no portal endpoint returned its content.
- **Evidence:** No /patients/me/notes route; release_note() writes patient_record_index entries of type clinical_note.
- **Impact:** P0.5 'release to the patient portal' was not usable by the patient.
- **Root cause:** Endpoint omitted.
- **Remediation:** GET /patients/me/notes/{note_id}: engine-authorized (patient actor, NOTE category, released only), audited, same 404 for unreleased/unknown/other patients.
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d04_patient_reads_a_released_note_and_nothing_else.

## D-05 — Low — FIXED

- **Description:** diagnostic_reviewer could be assigned to any membership (e.g. a receptionist). Candidate 'role escalation' was NOT reproducible: the API schema already limited role_code to diagnostic_reviewer, and engine step 3 denies receptionists clinical categories.
- **Evidence:** RbacService.assign had no membership-role check.
- **Impact:** Defence in depth only (no data exposure found).
- **Root cause:** Missing qualification rule.
- **Remediation:** ASSIGNABLE_ROLES: diagnostic_reviewer only for doctor / lab_staff memberships (422 ROLE_NOT_ASSIGNABLE).
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d05_reviewer_role_only_for_doctors_and_lab_staff.

## D-06 — Medium — FIXED

- **Description:** A doctor could create or list cross-provider access grants, and set or read consents, for any patient of the provider without a care relationship (WP-0 §1: doctors act only for patients connected to their own cases).
- **Evidence:** identity_access.create_access_grant / list_access_grants / set_consent / get_consent checked only the permission.
- **Impact:** Sharing of a record (with consent on file) decided by an unrelated clinician.
- **Root cause:** Permission check without the engine's care-relationship step.
- **Remediation:** _require_care_if_doctor(): engine.require(own provider, HISTORY, treatment) for doctors; provider_admin keeps provider-wide access (§1). Denials audited, same 404.
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d06_a_doctor_shares_only_patients_in_their_care, ::test_d08_...

## D-07 — Medium — FIXED

- **Description:** Accepting an invitation addressed to an existing account attached that account to the provider without checking its password.
- **Evidence:** InvitationService.accept: existing user branch ignored the password.
- **Impact:** A leaked invitation token could add a membership to someone else's account.
- **Root cause:** Missing proof of account ownership.
- **Remediation:** Existing accounts must present their current password (400 INVITATION_INVALID otherwise).
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d07_an_existing_account_joins_a_provider_only_with_its_password.

## D-08 — Medium — FIXED

- **Description:** Staff consent route accepted source='patient_app' (provenance spoofing) and consent_type outbound_voice_call (second write path bypassing the call-consent route and its rules).
- **Evidence:** schemas.ConsentSet.source Literal['staff','patient_app']; route typed with ConsentType incl. outbound_voice_call.
- **Impact:** Legal provenance of consent could be falsified; call consent could be given validity fields the call service never reads.
- **Root cause:** Over-broad schema.
- **Remediation:** source is always 'staff'; StaffConsentType excludes outbound_voice_call (PUT /staff/patients/{id}/call-consent remains the only path).
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d08_staff_cannot_record_app_consent_or_bypass_the_call_consent_route.

## D-09 — Medium — FIXED

- **Description:** MFA_ENFORCEMENT=required did not apply to platform-administrator routes.
- **Evidence:** security/platform_admin.require_platform_admin had no MFA check.
- **Impact:** The most privileged access could run on a password only.
- **Root cause:** MFA was wired only into the provider staff dependency.
- **Remediation:** Platform routes require the MFA claim under 'required' when super_admin is in MFA_REQUIRED_ROLES (now in the default list, per OD-CN-02 which lists Super Admin).
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d09_platform_administration_needs_mfa_when_required.

## D-10 — Medium — FIXED

- **Description:** Engine step 4 (branch scope) ignored STAFF_BRANCH_SCOPE_MODE=assigned_only: unassigned receptionists/lab staff passed.
- **Evidence:** authorization._authorize_staff used assigned_branch_ids() with 'if branches and ...'.
- **Impact:** The fail-closed mode the owner can choose (OD-CN-01) would not have closed engine-checked paths.
- **Root cause:** Rule duplicated instead of shared with the directory.
- **Remediation:** Engine uses branch_scope.staff_branch_scope() (same rule as the directory).
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d10_engine_branch_check_follows_the_scope_mode.

## D-11 — Medium — FIXED (offline)

- **Description:** NC-2: receptionist and lab-staff appointment reads were provider-wide even for staff with branch assignments.
- **Evidence:** appointment_service._staff_read_scope; appointment_repository T-SQL had no branch filter.
- **Impact:** Branch isolation weaker than WP-0 §1 for assigned staff.
- **Root cause:** NC-2 implemented only for the directory.
- **Remediation:** Optional scope_branch_ids filter (expanding IN) in both scoped queries; applied for assigned receptionists/lab staff, and for unassigned ones under assigned_only. legacy_unassigned behaviour unchanged.
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d11_appointment_reads_follow_the_receptionists_branches (SQL composition + scope derivation); the T-SQL itself is NOT EXECUTED on SQL Server.

## D-12 — Medium — FIXED

- **Description:** On a denial, AuthorizationEngine.require() committed the caller's session (to persist the denial audit row), committing any pending writes of the refused request.
- **Evidence:** require() -> write_audit(commit=True) on the caller's session.
- **Impact:** A refused request could leave a partial write.
- **Root cause:** Audit commit shared the business transaction.
- **Remediation:** Denials roll the caller's transaction back before the audit row is written and committed.
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d12_a_denied_request_never_commits_the_callers_pending_writes.

## D-13 — High — FIXED (offline); SQL Server NOT EXECUTED

- **Description:** Two notification dispatchers could both send the same job: candidates were read with UPDLOCK in a session that closed before processing, then each worker re-read 'pending' and wrote 'sending'.
- **Evidence:** event_pipeline.dispatch_due read-check-write in separate sessions.
- **Impact:** Duplicate SMS/WhatsApp/e-mail to patients under concurrent workers.
- **Root cause:** Lock released before the claim; no atomic claim.
- **Remediation:** claim_notification_job(): one conditional UPDATE ... WHERE status IN ('pending','retry') committed at once; only rowcount 1 sends.
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d13_...; prepared tests/sqlserver::test_notification_and_job_claims_have_one_winner (NOT EXECUTED).

## D-14 — High — FIXED (offline); SQL Server NOT EXECUTED

- **Description:** Same race for background jobs (double execution).
- **Evidence:** background_jobs.run_due.
- **Impact:** Duplicate periodic work (e.g. two dispatch runs).
- **Root cause:** As D-13.
- **Remediation:** claim_background_job(): conditional UPDATE to 'running'.
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d14_...; SQL Server test prepared (NOT EXECUTED).

## D-15 — Medium — FIXED

- **Description:** A worker crash left notifications in 'sending' and jobs in 'running' forever.
- **Evidence:** No recovery path.
- **Impact:** Silent loss of patient notifications.
- **Root cause:** Missing reclaim step.
- **Remediation:** reclaim_stale_sending / reclaim_stale_running + periodic job 'jobs.reclaim_stale' (STALE_JOB_SECONDS, default 900). Delivery is at-least-once with the dedupe key as provider idempotency key.
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d15_work_abandoned_by_a_crashed_worker_is_retried.

## D-16 — Medium — FIXED (offline); SQL Server NOT EXECUTED

- **Description:** Two concurrent releases (or amendments) of one report: the loser failed with an unhandled IntegrityError (HTTP 500). During remediation the audit also found that SQLAlchemy's SQL Server dialect silently ignores with_for_update(), so a FOR UPDATE lock would not have been taken.
- **Evidence:** diagnostic_report_service.release/amend: no row lock; generic except re-raised.
- **Impact:** 500 to a reviewer; risk of interleaved writes before the unique index fires.
- **Root cause:** No serialization of report state transitions.
- **Remediation:** locked_report_statement(): SELECT ... WITH (UPDLOCK, ROWLOCK) (explicit mssql hint, re-read with populate_existing) for release and amend; IntegrityError -> 409 REPORT_CHANGED_CONCURRENTLY.
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d16_a_losing_concurrent_release_answers_409_and_leaves_no_trace, ::test_d16_release_and_amend_lock_the_report_row_on_sql_server; prepared tests/sqlserver::test_concurrent_release_of_one_report_has_one_winner (NOT EXECUTED).

## D-17 — Low — FIXED

- **Description:** The push channel was queued with an empty destination (no device-token registry exists).
- **Evidence:** event_pipeline.EXTERNAL_CHANNELS included 'push'; CHANNEL_CONTACT had no push entry.
- **Impact:** Failed or misdirected push jobs; acceptance scenario 12 wording ('no duplicate push') cannot be met literally.
- **Root cause:** Channel enabled before its registry.
- **Remediation:** Push removed from dispatched channels (preference still stored). A device registry is a new requirement (OD-CN-19).
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d17_push_is_never_queued_without_a_device_registry.

## D-18 — High (SQL Server only) — FIXED in migration; NOT EXECUTED on SQL Server

- **Description:** P0.3 ran ALTER COLUMN lab_reports.diagnostic_attachment_id while FK_lab_reports_diagnostic_attachment still existed (same in downgrade). SQL Server refuses ALTER COLUMN on columns referenced by dependent objects (error 5074/4922 family); upgrade would stop mid-way.
- **Evidence:** Rendered upgrade SQL line ~1404 (pre-fix).
- **Impact:** Production upgrade failure.
- **Root cause:** Dependency analysis covered the UNIQUE constraint but not the FK.
- **Remediation:** Drop FK before, re-create it unchanged after the ALTER (upgrade and downgrade), idempotent guards kept; offline SQL re-rendered.
- **Verification result:** PASSED offline (mutation-checked: fails on the pre-fix migration): tests/clinical_network/test_audit_remediation.py::test_no_alter_column_while_a_dependent_constraint_exists[upgrade|downgrade]; SQL Server test_altered_columns_kept_their_foreign_keys prepared (NOT EXECUTED).

## D-19 — Low — FIXED

- **Description:** National-ID copy into patient_identifiers had no NULL guards (columns are NOT NULL in the model; a drifted legacy database could still fail the INSERT).
- **Evidence:** P0.1 INSERT ... SELECT.
- **Impact:** Upgrade failure on drifted data.
- **Root cause:** Defensive check missing.
- **Remediation:** WHERE hash/ciphertext/last4 IS NOT NULL.
- **Verification result:** PASSED offline (mutation-checked): tests/clinical_network/test_audit_remediation.py::test_national_id_copy_skips_incomplete_legacy_rows.

## D-20 — Medium — FIXED

- **Description:** FHIR output contained JSON nulls (DocumentReference 'hash': null; Observation referenceRange low/high null when one bound is missing; valueQuantity unit null). FHIR JSON forbids null elements.
- **Evidence:** routers/fhir.py _search().
- **Impact:** Strict FHIR clients/validators reject the resources.
- **Root cause:** Optional values serialised as null.
- **Remediation:** _observation_value/_reference_range helpers emit only present elements; hash removed.
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d20_fhir_observations_never_carry_null_elements (recursive null scan).

## D-21 — Low — FIXED

- **Description:** float() on a non-numeric stored value would raise (HTTP 500). Lab input is Decimal-validated, so not reachable from current entry paths (defensive).
- **Evidence:** routers/fhir.py.
- **Impact:** Robustness only.
- **Root cause:** Unchecked conversion.
- **Remediation:** valueString fallback; reference text range.
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d21_d22_fhir_value_and_category_mapping_helpers.

## D-22 — Low — FIXED

- **Description:** FHIR: patient DocumentReference pointed to a staff-only URL; Bundle next link not URL-encoded; allergen_type 'other' mapped to 'environment'.
- **Evidence:** routers/fhir.py.
- **Impact:** Unusable links for patients; possible malformed links; wrong category.
- **Root cause:** Mapping details.
- **Remediation:** Portal URL for patient callers; urlencode; no category for 'other'.
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d20_... (portal URL used successfully), ::test_d21_d22_...

## D-23 — Medium — FIXED

- **Description:** correlation_id was never populated in audit rows or outbox events (gap analysis §6 requires a correlation id): correlation_id_var was never set.
- **Evidence:** grep: no setter of correlation_id_var.
- **Impact:** Audit rows cannot be joined to request logs.
- **Root cause:** Context variable declared but not wired.
- **Remediation:** current_correlation_id(): explicit context value, else the X-Request-ID bound by RequestIdMiddleware.
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_d23_audit_rows_carry_the_request_id.

## D-24 — Medium (test evidence) — FIXED

- **Description:** The SQLite harness never enforced foreign keys (PRAGMA foreign_keys off), so composite tenant/patient FKs were declared but never exercised by any test.
- **Evidence:** tests/weekly_sqlite.make_engine; no PRAGMA anywhere in tests.
- **Impact:** Previous claims of tenant-consistency enforcement had no runtime evidence.
- **Root cause:** SQLite default.
- **Remediation:** Clinical harness (tests/clinical_network/world.py) enables and asserts PRAGMA foreign_keys=ON; all clinical tests pass with it. Shared legacy harness unchanged (out of scope, recorded).
- **Verification result:** PASSED offline: tests/clinical_network/test_audit_remediation.py::test_sqlite_harness_enforces_composite_foreign_keys; whole clinical suite green with FKs on.

## D-25 — Low (documentation) — FIXED

- **Description:** Completion-report figures not reproducible as stated: '12 extended tables' (12 altered + 1 index-only = 13 existing tables touched); '2 555 passed' counts 10 subtests (2 545 test cases); the full-suite command needs --continue-on-collection-errors (60 collection errors: torch, sentence_transformers, guarded app.db.session); 7 synthetic-dataset tests depend on the folder being named 'Backend'.
- **Evidence:** Independent recount (this audit).
- **Impact:** Readers could not reproduce the numbers.
- **Root cause:** Counting conventions not stated.
- **Remediation:** Figures restated with their conventions in H_COMPLETION_REPORT.md and E_TEST_VERIFICATION_REPORT.md.
- **Verification result:** Recounted programmatically (see A_INDEPENDENT_AUDIT_REPORT.md §2).

## D-26 — Low — OPEN (documented)

- **Description:** The synthetic dataset describes the schema at its own revision; the 72 new tables are not covered (test_synthetic_schema_dataset head assertion was adapted).
- **Evidence:** tests/test_synthetic_schema_dataset.py diff.
- **Impact:** No synthetic data for the new tables.
- **Root cause:** Dataset predates the clinical network.
- **Remediation:** Extend the generator (future work).
- **Verification result:** n/a

## D-27 — Low — OPEN (accepted design, documented)

- **Description:** A signed download URL stays valid for its lifetime (SIGNED_URL_SECONDS, default 300) even if the grant/consent is revoked meanwhile.
- **Evidence:** medical_document_service.open_token verifies signature/expiry only.
- **Impact:** Up to 5 minutes of residual access.
- **Root cause:** Stateless signed URLs.
- **Remediation:** Keep TTL short; re-authorization on download would need actor binding (future work).
- **Verification result:** Expiry tested (acceptance 09c).

## D-28 — Low — OPEN (documented)

- **Description:** Break-glass start answers 404 vs 201 depending on whether the patient id exists anywhere in the network.
- **Evidence:** BreakGlassService.start.
- **Impact:** Existence probe for random UUIDs (impractical).
- **Root cause:** Existence check before authorization.
- **Remediation:** Owner decision on emergency scope (OD-CN-05).
- **Verification result:** n/a

## D-29 — — — NOT A DEFECT

- **Description:** Candidate: trigger TR_report_revisions_protect_released compares columns with <> (NULL-unsafe). Every compared column is NOT NULL for released/superseded rows (CK_report_revisions_released) and lab_report_id uses ISNULL.
- **Evidence:** Model + trigger review.
- **Impact:** None.
- **Root cause:** —
- **Remediation:** None.
- **Verification result:** Closed by analysis.

## D-30 — Medium (safety) — FIXED

- **Description:** The SQL Server scratch-target guard trusted the URL's database name and never checked DB_NAME() after connecting; odbc_connect URLs could hide the real database.
- **Evidence:** tests/sqlserver/scratch_target.py.
- **Impact:** A misconfigured login/default database could run integration tests against a non-scratch (even protected) database.
- **Root cause:** Pre-connect check only.
- **Remediation:** odbc_connect refused; DB_NAME() verified on every new connection and once before tests; MedMind_Booking_DB always refused.
- **Verification result:** Code review (SQL Server tests NOT EXECUTED).

## D-31 — Medium — OPEN (BLOCKED: workflow/schema decision)

- **Description:** WP-0 §1 lab_staff branch scope cannot apply to diagnostic orders/reports: lab_orders, radiology_orders and diagnostic_reports carry no branch.
- **Evidence:** Models; engine step 4 needs ResourceRef.branch_id.
- **Impact:** Lab staff of a multi-branch lab see the provider's diagnostic work.
- **Root cause:** Schema has no performing branch.
- **Remediation:** Needs a performing_branch_id and a rule for when it is set (OD-CN-18).
- **Verification result:** n/a

## D-32 — Low — OPEN (documented)

- **Description:** enforce_session_and_mfa finds the DB session via service.repository.session and silently skips revocation checks if it is absent (only test doubles today).
- **Evidence:** app/api/dependencies.py.
- **Impact:** A refactor could silently disable token revocation.
- **Root cause:** Duck-typed session lookup.
- **Remediation:** Covered by end-to-end logout test (p01::test_logout_revokes_the_access_token); refactor to an explicit dependency later.
- **Verification result:** Logout revocation PASSED offline.

## D-34 — Low — OPEN (documented)

- **Description:** FHIR Observation ids are report-revision-position: stable for a given released revision, but an amendment publishes new ids and the previous ones disappear from search, so a FHIR client cannot correlate an amended result with its earlier version.
- **Evidence:** routers/fhir.py Observation id f'{report.id}-{revision_no}-{index}'.
- **Impact:** Consumers see amendments as new observations.
- **Root cause:** No stable analyte identity across revisions (results can be re-ordered or renamed).
- **Remediation:** Introduce a stable per-result key carried across revisions, then id = report + key and meta.versionId = revision (needs a rule for matching results across revisions).
- **Verification result:** Behaviour documented; DiagnosticReport ids are stable with meta.versionId (acceptance 14).

## D-35 — Low — FIXED

- **Description:** Line-ending churn: 8 pre-existing CRLF files (6 in the delivery, 2 more during this audit's first edits) were rewritten with LF endings, so every line appeared changed in diffs.
- **Evidence:** grep -c CR: dependencies.py, routers/auth.py, models/__init__.py, appointment_repository.py, patient_repository.py, appointment_service.py, ehr_record_service.py, patient_service.py.
- **Impact:** Reviews of the delivered application diff were inflated and real changes hard to see.
- **Root cause:** Text-mode rewrite by editing scripts.
- **Remediation:** CRLF restored on all 8 files (content unchanged); diffs against the handover now show only real changes.
- **Verification result:** py_compile OK; whole clinical suite re-run on the packaged tree (E, G verification).

## D-33 — Medium — OPEN (PARTIAL by design)

- **Description:** Existing diagnostics upload/persistence routes (app/api/routers/diagnostics.py) do not call authorize(); they keep role + own-provider checks.
- **Evidence:** Router review.
- **Impact:** No care-relationship/branch rule on legacy AI-ingestion uploads.
- **Root cause:** Out of the new code path; AI pipeline contract.
- **Remediation:** Route through the engine with the AI pipeline owner (5.1-f).
- **Verification result:** n/a
