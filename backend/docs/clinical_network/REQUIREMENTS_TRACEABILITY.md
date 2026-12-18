# Requirements traceability — MedMind.docx (20 Nov 2026) → implementation (21 Nov 2026)

> **Superseded by the independent audit:** `audit_2026-11-21/B_TRACEABILITY_MATRIX.md` (+ `.csv`) has the
> complete matrix with original, previously claimed, audited and final statuses. This file is kept as delivered.

Statuses (as defined by the work order): **DONE** implemented and verified · **IMPLEMENTED / NOT
FULLY VERIFIED** code exists, verified offline (in-memory SQLite, real HTTP stack) but SQL Server
verification is still required by the Definition of Done · **PARTIAL** · **BLOCKED** · **NOT IMPLEMENTED**.
Abbreviation: **INFV** = IMPLEMENTED / NOT FULLY VERIFIED. Test files are under `tests/clinical_network/`
(`p01` = test_p01_identity_authorization.py, `acc` = test_acceptance_scenarios.py, `p05` =
test_p05_p1_clinical_interop_ops.py, `mig` = test_migration_alignment.py, `p00` = test_p00_nonconformances.py).

## 4.1 Tenants, facilities, workforce

| ID | Requirement | Before | Status | Evidence | Verification / remaining |
|---|---|---|---|---|---|
| A-1 | Provider status lifecycle with history | PARTIAL | INFV | `providers.lifecycle_status`, `provider_status_history.from/to_status`, `admin_provider_service.set_active` | p01 engine tests; acc 15 (activate); SQL Server pending |
| A-2 | provider_settings key/value | PARTIAL | INFV | `ProviderSetting`, `GET/PUT /provider-settings` | mig; runtime smoke via OpenAPI only — add an API test (debt) |
| A-3 | provider_specialties / doctor_specialties | MISSING | PARTIAL | `doctor_specialties` table; no API, provider-level specialties already modelled by `specialties.provider_id` | API for doctor specialties not built |
| A-4 | provider_relationships: source/target, validity, pending/suspended | PARTIAL | INFV | columns + CHECK; names kept for API compatibility (documented) | referral checks honour validity (`relationship_active`) |
| A-5 | provider_service_agreements (allowed services, status, validity) | MISSING | INFV | `provider_service_agreements` + typed `…_items`; two-party activation | acc 04, 04b |
| A-6 | provider_invitations with hashed, expiring token | MISSING | INFV | `provider_invitations`, `POST /admin/providers/{id}/invitations`, `/staff/invitations`, `/invitations/accept` | p01 invitation test; acc 15 |
| A-7 | provider_services availability/status | PARTIAL | PARTIAL | `services.is_active` (existing) + `service_catalog_id` mapping | per-provider availability calendar not added |

## 4.2 Identity, patients, consent

| ID | Requirement | Before | Status | Evidence | Verification / remaining |
|---|---|---|---|---|---|
| B-1 | Patient accounts with verified contact and identity state | PARTIAL | INFV | `patient_accounts`, `patient_contacts`, `/patient-auth/*` | p01 patient tests; OD-CN-03/04 |
| B-2 | roles, permissions, role_permissions, user_role_assignments (seeded incl. super_admin, patient) | MISSING | INFV | tables + seed + `permissions.py`, `/roles`, `/permissions`, `/users`, role assignments | p01 RBAC; mig seed consistency |
| B-3 | user_sessions, refresh tokens (rotation, revocation, expiry) | MISSING | INFV | `session_service.py`, `/auth/refresh`, `/auth/logout`, revocation list | p01 refresh/logout tests |
| B-4 | staff_branch_assignments | MISSING | INFV | table, `PUT /staff/memberships/{id}/branches`, `branch_scope.py`, engine step 4 | p01 branch test; OD-CN-01 |
| B-5 | patient_identifiers with encrypted value and blind index | PARTIAL | INFV | `patient_identifiers` + national-ID copy in migration | mig |
| B-6 | patient_contacts, patient_emergency_contacts | MISSING | PARTIAL | both tables; contacts API (`/patients/me/contacts`); emergency contacts have no API | emergency-contact API not built |
| B-7 | patient_identity_links / verifications, quarantine | MISSING | INFV | `patient_identity_verifications`, document quarantine + resolve | acc 06c |
| B-8 | Generalized consent (purpose, scope, validity, new types) | PARTIAL | INFV | `patient_consents` extension, staff + patient consent APIs, grant revocation on withdrawal | p01, acc 04/10b |
| B-9 | access_grants: purpose, consent FK, grantee user, enforcement | PARTIAL | INFV | grant API + engine | p01, acc 10 |
| B-10 | break_glass_events: reason, expiry, review | MISSING | INFV | `/break-glass*`, engine basis `break_glass` | p01 break-glass tests; OD-CN-05 |

## 4.3 Booking and encounters

| ID | Requirement | Before | Status | Evidence | Verification / remaining |
|---|---|---|---|---|---|
| C-1 | appointment_types | MISSING | INFV | table, `GET/POST /appointment-types` | not yet linked to appointments (debt) |
| C-2 | appointment_cancellation_reasons | MISSING | PARTIAL | seeded table, `GET /appointment-cancellation-reasons` | cancel API still takes free text (contract change avoided) |
| C-3 | encounter_participants | MISSING | INFV | table, `POST /encounters/{id}/participants`, used by the care-relationship rule | p05 participant test |
| C-4 | Double booking proven on SQL Server | DONE (code) | BLOCKED | existing locking; `tests/sqlserver::test_03` prepared | NOT EXECUTED (OD-CN-16) |

## 4.4 Longitudinal EHR

| ID | Requirement | Before | Status | Evidence |
|---|---|---|---|---|
| D-1 | verification state / provenance on conditions, allergies, medications | DONE (partial) | INFV | `verification_status` columns |
| D-2 | medication_orders (draft/finalized/cancelled) | MISSING | INFV | `/staff/patients/{id}/medication-orders`, `/medication-orders/{id}/decision` (p05) |
| D-3 | vital_signs | MISSING | INFV | `/staff/patients/{id}/vitals`, FHIR Observation (p05, acc 14) |
| D-4 | diagnoses | MISSING | INFV | `/staff/patients/{id}/diagnoses` |
| D-5 | treatment_plans | MISSING | INFV | `/staff/patients/{id}/treatment-plans` |
| D-6 | medical_history_entries | MISSING | INFV | `/staff/patients/{id}/history-entries` |
| D-7 | medical_documents metadata | MISSING | INFV | `medical_documents`, upload/download (acc 06, 09c) |

## 4.5 Consultation and SOAP

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| E-1 | clinical_notes reviewed state, releasable flag, release decision | INFV | model + migration; `/clinical-notes/{id}/review`, `/release` (p05) |
| E-2 | consultation_sessions / transcripts / speaker-labelled segments | INFV | `/consultations`, `/consultations/{id}/transcript` (p05) |
| E-3 | clinical_extractions with model version and evidence links | INFV | `ExtractiveSoapGenerator`, `validate_statements` (p05) |
| E-4 | soap_note_drafts draft → under_review → accepted | INFV | `/soap-drafts/{id}/submit`, `/decision` (p05) |
| E-5 | clinical_note_versions (append-only) | INFV | versions on create/review/accept; trigger + ORM guard (p05) |
| E-6 | clinical_note_reviews | INFV | review rows incl. `signed`, `released` |
| E-7 | clinical_ai_audit_events proving AI never signed | INFV | CHECK `CK_clinical_ai_audit_events_never_signs`; acc 11 |
| E-8 | LLM-based SOAP generation (Aya contract) | PARTIAL | deterministic evidence-linked generator behind an interface; LLM adapter depends on Aya's contract |

## 4.6 Orders, laboratories, radiology; 4.6.1 unified record

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| F-1 | service_requests | INFV | `POST /service-requests` (acc 04) |
| F-2 | referrals (source/destination, authorization reference, status) | INFV | `/referrals*` (acc 04, 05) |
| F-3 | lab_orders, lab_order_items, accession unique per provider | INFV | acc 05b |
| F-4 | specimens | INFV | `/lab-orders/{id}/collect` |
| F-5 | radiology_orders, radiology_studies | INFV | `/radiology-orders/{id}/studies`, `/radiology-results` (no dedicated radiology end-to-end test yet — debt) |
| F-6 | lab_reports extension (order link, AI vs human, unique attachment) | INFV | `source`, `lab_order_id`, filtered index; lifecycle on `diagnostic_reports` (documented deviation: AI statuses kept) |
| F-7 | diagnostic_reports (unified, versioned, releasable) | INFV | acc 06, 13 |
| F-8 | diagnostic_ai_reviews; AI output separate from clinical result | INFV | `diagnostic_ai_reviews`, `/ai-review`, release requires `manual_entry` (acc 11b) |
| F-9 | report_access_grants, report_revisions | INFV | acc 10, 13 |
| F-10 | service_catalog | INFV | `/service-catalog` |
| F-11 | service_events | INFV | created on release (acc 06) |
| F-12 | record_release_events | INFV | append-only (acc 06, 13) |
| F-13 | patient_record_index (typed links, UNIQUE) | INFV | acc 06, 09, 13 |

## 4.7 Messaging, events, notifications; 4.8 integrations, compliance, operations

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| G-1 | conversation_messages | PARTIAL | table only; AI agent (Aya) does not write it yet |
| G-2 | inbound voice calls | PARTIAL | `inbound_voice_calls` table; voice gateway integration pending |
| G-3 | agent_tool_calls | PARTIAL | table only; agent instrumentation pending |
| G-4 | patient communication preferences per channel | INFV | `patient_notification_preferences`, `PATCH /patients/me/notification-preferences` (acc 08) |
| G-5 | notification_templates (neutral) | INFV | seeded; CHECK forbids placeholders/links (acc 08) |
| G-6 | notification_jobs (UNIQUE dedupe_key), delivery logs | INFV | acc 07, 12 |
| G-7 | outbox_events in release transaction | INFV | acc 07 (failure injection rolls everything back) |
| G-8 | inbox_events UNIQUE(consumer, event) | INFV | acc 07 |
| G-9 | webhook_receipts, signed inbound webhooks, replay protection | INFV | p05 webhook test |
| H-1 | audit_logs WP-3 columns, every clinical read, tamper-evident | INFV | `staff_audit_logs` extension, hash chain, triggers (p01, acc 14); external immutable sink = PARTIAL (OD-CN-08) |
| H-2 | security_events persisted | INFV | `security_events` + logging handler (p05) |
| H-3 | external_systems / identifiers / integration_credentials (references only) | INFV | p05 credential test |
| H-4 | fhir_resource_mappings | INFV | `meta.versionId` (acc 14) |
| H-5 | data_retention_policies, data_access_requests | INFV | legal gate, DSR, export (p05); legal content BLOCKED (OD-CN-11) |
| H-6 | background_jobs | INFV | p05 retry/dead-letter |

## 4.9 Constraints and indexes — see `DATABASE.md` (all INFV; alignment proven by `mig`; SQL Server behaviour NOT EXECUTED). Row-level security: NOT IMPLEMENTED (optional).

## 5 Backend and API

| ID | Requirement | Status | Evidence |
|---|---|---|---|
| 5.1-a | `authorize(actor, patient, resource, purpose)`, 10 ordered checks, default deny, same 404 | INFV | `app/security/authorization.py`; p01 |
| 5.1-b | Grant API `POST/GET /patients/{id}/access-grants`, `DELETE /access-grants/{id}`, patient self-service | INFV | p01; `/patients/me/access-grants` |
| 5.1-c | Scopes full_record / history_only / reports_only enforced | INFV | p01 scope test |
| 5.1-d | Audit row for every cross-provider read with purpose | INFV | p01, acc 10 |
| 5.1-e | Break-glass | INFV | p01 |
| 5.1-f | Engine integrated into every clinical read/write | PARTIAL | all new endpoints + existing staff EHR reads; existing diagnostics upload/persistence routes and appointment reads still use their own provider filters |
| 5.2-a | `/auth/refresh`, `/auth/logout`, revocation | INFV | p01 |
| 5.2-b | MFA for provider_admin, doctor, lab_staff, Super Admin | INFV | p01 (enforcement level = OD-CN-02) |
| 5.2-c | Patient registration, login, verification, password reset | INFV | p01 |
| 5.2-d | `/users`, `/roles`, `/permissions` | INFV | p01 (POST /users = invitation flow) |
| 5.2-e | Invitations with expiring token | INFV | p01, acc 15 |
| 5.2-f | Asymmetric JWT with rotation | INFV | p01 ES256 rotation test |
| 5.2-g | Per-endpoint rate limits beyond login | PARTIAL | MFA verify + patient login + code attempts throttled; general per-endpoint limits belong at the gateway (shared state) |
| 5.3 | Patient portal APIs (all seven + grants/consents + downloads) | INFV | acc 08, 09, 09b, 09c |
| 5.4 | Referral and lab workflow endpoints incl. `/shared-records`, `/medical-reports/{id}/release` | INFV | acc 04–06, 10; p05 |
| 5.4-s | Suspended providers cannot create orders (checked every call) | INFV | acc 04 |
| 5.5-a | `GET /diagnostics/jobs/{id}`, `GET /diagnostic-reports/{id}` | INFV | report: acc; jobs: code only (no test — debt) |
| 5.5-b | Private object storage | PARTIAL | private local storage + interface; external store OD-CN-08 |
| 5.5-c | Malware scanning, quarantine | INFV | clamd INSTREAM client (not exercised against a real clamd), quarantine (acc 06c) |
| 5.5-d | Short-lived authenticated URLs, audited reads | INFV | acc 09c |
| 5.5-e | AI output never released without human review | INFV | acc 11b |
| 5.6 | Consultation & SOAP APIs, service identity cannot sign, versioned notes | INFV | p05, acc 11 |
| 5.7 | Outbox, worker, inbox, dedupe, channels (n8n reuse), backoff, dead letter, neutral text, failure isolation, signed webhooks | INFV | acc 07, 08, 12; p05 |
| 5.8 | FHIR R4 MVP (metadata, Patient, Encounter, Observation, DiagnosticReport, DocumentReference + Specimen, MedicationRequest, Condition, AllergyIntolerance; OperationOutcome, paging, versioning, engine, no blanket search) | INFV | acc 14 (not validated with an external FHIR validator — debt) |
| 5.9-a | `GET /analytics/latency` | INFV | p05 |
| 5.9-b | Background jobs, PHI-free structured logging, metrics, alerts | INFV | p05; alerts are surfaced by `/ops/queues` (paging/alert routing = ops tooling) |
| 5.9-c | Tested backup and restore | BLOCKED | script prepared, NOT EXECUTED |
| 5.9-d | Retention policy engine | PARTIAL | report-first evaluator; enforcement gated on legal approval |
| 5.9-e | Route naming / OpenAPI mapping, documented contracts | INFV | `API.md`, `openapi_clinical_network.json` |

## 7 Acceptance tests (offline evidence; SQL Server re-run required)

| # | Scenario | Offline (SQLite) | SQL Server |
|---|---|---|---|
| 1 | Two hospitals, two labs, isolated users | PASSED `test_01` | NOT EXECUTED |
| 2 | Identity linking grants no chart access | PASSED `test_02` | NOT EXECUTED |
| 3 | Concurrent booking without double booking | declaration check PASSED `test_03`; real concurrency only on SQL Server | NOT EXECUTED |
| 4 | Referral accepted; invalid pairings rejected | PASSED `test_04`, `test_04b` | NOT EXECUTED |
| 5 | Lab minimum data | PASSED `test_05`, `test_05b` | NOT EXECUTED |
| 6 | Upload, review, release, provenance | PASSED `test_06`, `06b`, `06c` | NOT EXECUTED |
| 7 | Atomic outbox, one notification despite duplicates | PASSED `test_07` | NOT EXECUTED |
| 8 | Notification privacy and preferences | PASSED `test_08`, `08b` | NOT EXECUTED |
| 9 | Patient portal authorization | PASSED `test_09`, `09b`, `09c` | NOT EXECUTED |
| 10 | Ordering doctor via valid grant only | PASSED `test_10`, `10b` | NOT EXECUTED |
| 11 | Diagnostic AI cannot release; clinical AI cannot sign | PASSED `test_11`, `11b` | NOT EXECUTED |
| 12 | Retries, dead letter, no duplicate push | PASSED `test_12` | NOT EXECUTED |
| 13 | Amendment keeps versions and notifies | PASSED `test_13` | NOT EXECUTED |
| 14 | Audit coverage, FHIR scope, backup and restore | audit + FHIR PASSED `test_14`; backup/restore NOT EXECUTED | NOT EXECUTED |
| 15 | New lab onboards and releases without code/schema change | PASSED `test_15` | NOT EXECUTED |

## 8 Phases and NC items — see `COMPLETION_REPORT.md` and `OWNER_DECISIONS_REQUIRED.md`.
