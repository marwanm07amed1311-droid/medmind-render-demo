# Database changes (P0.1 to P1)

Alembic chain (linear, single head; verified by `test_chain_is_linear_with_one_head`):

```
… → c3d9e6a2f8b1 → g1b7d4c9e2a8 (previous head)
  → h2c4e6a8b0d1  P0.1 identity, RBAC, sessions, MFA, branch scope, consent and grants
  → i3d5f7b9c1e2  P0.2 clinical orders and referrals
  → j4e6a8c0d2f3  P0.3 diagnostic report review and release
  → k5f7b9d1e3a4  P0.4 unified patient record, outbox/inbox, notifications, webhooks, background jobs
  → m6a8c0e2f4b5  P0.5 clinical depth and SOAP
  → n7b9d1f3a5c6  P1 interoperability, compliance and operations
  → o8c0e2a4b6d7  closure (21 Nov): appointments.cancellation_reason_code (head)
```

**Closure revision `o8c0e2a4b6d7`** (additive): nullable `appointments.cancellation_reason_code VARCHAR(40)`,
FK `FK_appointments_cancellation_reason` → `appointment_cancellation_reasons(code)`, CHECK
`CK_appointments_cancellation_code` (`cancellation_reason_code IS NULL OR status='cancelled'`). Idempotent upgrade;
the downgrade refuses while any appointment carries a code. SQL: `sql/upgrade_n7b9d1f3a5c6_to_o8c0e2a4b6d7.sql` and
`sql/downgrade_o8c0e2a4b6d7_to_n7b9d1f3a5c6.sql` (rendered offline, NOT EXECUTED). No new table: the count stays 119.

* 72 new tables (47 mapped before → 119). No existing table is dropped or recreated.
* Every `create_table` is idempotent (skipped when the table already exists) because the
  handover warns the live schema may contain objects that the migrations do not show.
* Rendered T-SQL (Alembic offline mode, no connection) is in `sql/`. It was **generated, not executed**.
* Model ↔ migration alignment is proven by `tests/clinical_network/test_migration_alignment.py`
  (types as compiled for SQL Server, nullability, FKs, CHECK/UNIQUE names, index filters).
* Long text is `NVARCHAR(max)`, binary is `VARBINARY(max)` (never NTEXT/IMAGE, which triggers cannot read).
* Timestamps are `DATETIMEOFFSET`, keys `UNIQUEIDENTIFIER DEFAULT NEWID()`, matching existing tables.

## New tables by phase

| Phase | Tables |
|---|---|
| P0.1 | patient_accounts, patient_contacts, patient_emergency_contacts, patient_identifiers, identity_verification_tokens, roles, permissions, role_permissions, user_role_assignments, user_sessions, refresh_tokens, revoked_access_tokens, user_mfa_factors, staff_branch_assignments, provider_invitations, break_glass_events |
| P0.2 | service_catalog, provider_service_agreements, provider_service_agreement_items, service_requests, referrals, lab_orders, lab_order_items, specimens, radiology_orders, radiology_studies |
| P0.3 | diagnostic_reports, report_revisions, report_reviews, report_access_grants, medical_documents, patient_identity_verifications, diagnostic_ai_reviews |
| P0.4 | service_events, record_release_events, patient_record_index, outbox_events, inbox_events, notification_templates, patient_notification_preferences, notification_jobs, notification_delivery_logs, webhook_receipts, background_jobs |
| P0.5 | appointment_types, appointment_cancellation_reasons, encounter_participants, medication_orders, vital_signs, diagnoses, treatment_plans, medical_history_entries, consultation_sessions, consultation_transcripts, transcript_segments, clinical_extractions, soap_note_drafts, clinical_note_versions, clinical_note_reviews, clinical_ai_audit_events |
| P1 | provider_settings, doctor_specialties, external_systems, external_identifiers, integration_credentials, fhir_resource_mappings, data_retention_policies, data_access_requests, security_events, conversation_messages, agent_tool_calls, inbound_voice_calls |

## Existing tables extended (additive)

(Audit 21 Nov: 12 tables altered + `ehr_encounters` index only = 13 existing tables touched. P0.3 now drops
`FK_lab_reports_diagnostic_attachment` before the ALTER COLUMN and re-creates it unchanged, upgrade and
downgrade, because SQL Server refuses ALTER COLUMN with a dependent constraint — finding D-18.)

| Table | Change | Data handling |
|---|---|---|
| providers | `lifecycle_status` + CHECK (draft, pending_verification, active, suspended, archived) | Backfilled from `is_active`/`verification_status`; activate/suspend keep it in sync |
| provider_status_history | `from_status`, `to_status` | NULL for old rows |
| provider_relationships | status CHECK adds pending/suspended; `valid_from`, `valid_to`; UNIQUE(id, provider_id, related_provider_id) as composite-FK target | Column names kept (`provider_id` = source, `related_provider_id` = target) to avoid a breaking API change |
| patient_consents | consent types cross_provider_sharing / report_notification / data_processing; `purpose`, `scope`, `valid_from`, `valid_to` | Existing rows keep `scope='provider'` |
| patient_access_grants | `purpose`, `consent_id` (FK), `grantee_user_id` (FK), `granted_by_user_id`, `granted_by_patient_account_id`, `revoked_by`, purpose CHECK | Existing rows default purpose `treatment` |
| staff_audit_logs | `actor_type`, `patient_account_id`, `service_name`, `purpose`, `branch_id`, `correlation_id`, `reason_code`, `access_basis`, `grant_id`, `chain_seq`, `prev_hash`, `row_hash`; `user_id`/`membership_id` become NULLable for non-staff actors (CHECK keeps them mandatory for staff) | Index `ix_staff_audit_logs_user_created` dropped/recreated around the ALTER; legacy rows unchained (reported by the verifier) |
| services | `service_catalog_id` FK | NULL until mapped |
| lab_reports | `source` (ai_extraction/manual_entry), `lab_order_id` (composite FK to lab_orders), `entered_by_user_id`; `diagnostic_attachment_id` NULLable, UNIQUE constraint replaced by filtered UNIQUE index | Existing rows = `ai_extraction` (CHECK keeps the attachment mandatory for them) |
| clinical_notes | status adds `reviewed`; `origin`, `reviewed_at/by`, `patient_releasable`, `release_status`, `released_at/by` + CHECKs | Existing rows `origin='clinician'`, `not_released`; existing signed-note trigger unchanged |
| patient_conditions / allergies / medications | `verification_status` (nullable) + CHECK | NULL for old rows |
| ehr_encounters | index (patient_id, provider_id, started_at) | — |
| patient_identifiers | **copy** (not move) of every national ID hash/ciphertext/last4 | Idempotent INSERT … WHERE NOT EXISTS |

## Constraints and indexes from gap analysis 4.9

| Requirement | Implementation |
|---|---|
| UNIQUE(provider, accession) on lab orders | `UQ_lab_orders_provider_accession` + filtered `UX_lab_orders_provider_external_accession` |
| UNIQUE(dedupe_key) on notification jobs | `UQ_notification_jobs_dedupe_key` |
| UNIQUE(consumer_name, event_id) | `UQ_inbox_events_consumer_event` |
| diagnostic_reports(patient_id, released_at) | `IX_diagnostic_reports_patient_released` |
| referrals(destination_provider_id, status) | `IX_referrals_destination_status` |
| encounters(patient_id, provider_id, started_at) | `IX_ehr_encounters_patient_provider_started` |
| Same patient / provider / encounter across request, referral, order, report | Composite FKs: service_requests→(profile, encounter, doctor); referrals→service_requests(id, provider, patient); lab/radiology orders→referrals(id, destination, patient); specimens→lab_orders; diagnostic_reports→(profile, lab/radiology order, study, encounter); report_revisions/report_access_grants/record_release_events/patient_record_index→diagnostic_reports(id, provider, patient) |
| Typed references instead of polymorphic | patient_record_index / record_release_events carry `diagnostic_report_id` / `clinical_note_id` FKs with CHECKs that exactly one matches `resource_type` |
| Retention-safe released versions | released revisions immutable (trigger); `status='superseded'` instead of deletion; documents `superseded/archived` states |
| Row-level security (optional) | Not added (defense-in-depth option; recommendation in the completion report) |

Nullable keys under a uniqueness rule use **filtered** unique indexes (SQL Server treats NULLs as
equal in UNIQUE constraints): `UX_record_release_events_report_revision`,
`UX_record_release_events_note_revision`, `UX_lab_reports_diagnostic_attachment`,
`UX_background_jobs_dedupe`, `UX_specimens_provider_barcode`, `UX_user_role_assignments_active`,
`UX_report_access_grants_active`, `UX_user_mfa_factors_user_active`.

## Triggers

| Trigger | Purpose |
|---|---|
| `TR_report_revisions_protect_released` | Released/superseded content can never change; only released → superseded is allowed |
| `TR_record_release_events_append_only` | Release history is append-only |
| `TR_clinical_note_versions_append_only` | Note history is append-only |
| `TR_staff_audit_logs_append_only` | Audit rows are append-only (retention purges need a DBA-controlled, audited procedure) |
| `TR_clinical_notes_protect_signed` | Existing, unchanged |

## Seed data

Roles (super_admin, provider_admin, doctor, receptionist, lab_staff, diagnostic_reviewer, patient),
33 permissions and the role → permission map (deterministic UUIDv5 ids, `app/security/rbac_catalog.py`);
40 neutral notification templates (8 messages × 5 channels, `app/services/notification_catalog.py`);
6 coded appointment cancellation reasons.

## Downgrade

Every revision has a downgrade. Steps the old schema cannot represent are **refused** with an
explicit error instead of deleting data (non-staff audit rows, generalized consents, new
relationship states, manually entered lab reports, reviewed/released notes).

## Concurrency and locking

* Slot booking: unchanged (UPDLOCK/HOLDLOCK + `sp_getapplock`, `UX_appointments_active_slot`).
* Outbox, notification and background-job workers claim rows `WITH (UPDLOCK, READPAST, ROWLOCK)`.
* Audit chain head: `sp_getapplock('audit_chain:<provider>')` + `UPDLOCK, HOLDLOCK` per transaction.
* Deduplication relies on UNIQUE constraints (inbox, notification dedupe key, webhook receipts),
  not on read-then-write checks.
