# API reference — clinical network (P0.1 to P1)

All paths are under `/api/v1` and listed below from the code (145 operations: 139 delivered, +1 audit remediation `GET /patients/me/notes/{note_id}`, +5 engineering closure: emergency contacts ×3, doctor specialties ×2). The full
request/response schemas are in `openapi_clinical_network.json` (generated from the routers;
the live service also serves them at `/docs` and `/openapi.json`).

## Conventions

* **Staff calls** send `Authorization: Bearer <staff access token>` and `X-Tenant-ID: <tenant key>`;
  the tenant must be the token's own (otherwise 403 `STAFF_TENANT_MISMATCH`). Revoked tokens and
  sessions answer 401 `INVALID_ACCESS_TOKEN`. With `MFA_ENFORCEMENT=required`, required roles
  without a second factor get 403 `MFA_REQUIRED`.
* **Permissions** are data (`role_permissions`); a missing permission answers 403 `STAFF_PERMISSION_DENIED`.
* **Patient calls** send `Authorization: Bearer <patient access token>` (no tenant header).
* **Default deny / no leakage**: unauthorized and unknown patients or records answer the same
  404 (`PATIENT_NOT_FOUND`, `REPORT_NOT_FOUND`, …).
* **Errors** keep the project shape `{"detail": {"code": "...", "message": "..."}}`; FHIR routes
  answer `OperationOutcome` resources.
* **Pagination**: lists take `limit`/`offset` (portal timeline: `limit` ≤ 100, `offset` ≤ 10 000;
  staff lists are capped at 200 rows); FHIR searches take `_count` (≤ 100) and `_offset` and
  return a `Bundle` with `total` and a `next` link.
* **Rate limits**: staff login, MFA verification (per user) and the existing identity checks use the
  per-process `LoginThrottle` (429 + `Retry-After`); patient login locks the account after
  `PATIENT_LOGIN_MAX_FAILURES` (429 `LOGIN_TEMPORARILY_LOCKED`); verification codes allow 5 attempts
  and expire after `VERIFICATION_CODE_MINUTES`. Shared (multi-worker) rate limiting at the gateway
  remains an operational requirement (WP-0 §3).
* **Compatibility**: no existing route changed its contract except the owner-approved NC-3/NC-4
  directory rules (`GET /patients` now requires `q`; phone matches exactly). `POST /auth/login`
  gained optional fields; accounts with a confirmed authenticator receive 401 `MFA_REQUIRED` with
  an `mfa_token` and must call `POST /auth/mfa/verify`.

## Main error codes

| Code | HTTP | Meaning |
|---|---|---|
| CONSENT_REQUIRED | 409 | No active cross-provider sharing consent at the source provider |
| NO_ACTIVE_RELATIONSHIP / NO_SERVICE_AGREEMENT | 403 | Referral to a provider without an active partnership / agreement for this service |
| DESTINATION_NOT_ELIGIBLE | 422 | Destination inactive, unverified, suspended or of the wrong type |
| NOT_THE_REQUESTING_DOCTOR | 403 | Only the doctor who wrote the service request can refer it |
| ENCOUNTER_NOT_FOUND | 404 | Encounter not of this patient at this provider |
| ACCESSION_EXISTS / BARCODE_EXISTS | 409 | Uniqueness per performing provider |
| REVISION_NOT_APPROVED / REVIEWER_MUST_DIFFER / HUMAN_CONTENT_REQUIRED | 409 / 403 / 409 | Release rules |
| DOCUMENT_NOT_RELEASABLE | 409 | An attached file is quarantined or not scanned clean |
| AI_IDENTITY_NOT_ALLOWED | 403 | A service identity tried to sign or release |
| IDENTITY_NOT_VERIFIED | 403 | Portal account not identity-verified for sharing management |
| INVALID_REFRESH_TOKEN | 401 | Unknown, expired, revoked or replayed refresh token |
| MFA_REQUIRED / MFA_CODE_INVALID | 401 / 403 | Second factor needed / wrong |
| WEBHOOK_SIGNATURE_INVALID | 401 | Bad HMAC, stale timestamp or unknown source |
| CONTACT_NOT_VERIFIED | 403 | Portal login with the right password before the phone code was confirmed (audit D-01) |
| CODE_INVALID | 400 | Wrong/expired code, or a code used with a password other than the one chosen at that registration (`/patient-auth/verify` now takes `password`, audit D-02) |
| IDENTITY_NOT_VERIFIED | 403 | Also returned by `/patients/me/notifications` until identity_verified; `/patients/me` returns no name, birth date or providers until then (D-01) |
| ROLE_NOT_ASSIGNABLE | 422 | diagnostic_reviewer can only be added to a doctor or lab_staff membership (D-05) |
| MFA_REQUIRED (platform admin) | 403 | `/admin/...` platform routes under MFA_ENFORCEMENT=required when `super_admin` is in MFA_REQUIRED_ROLES (D-09) |
| REPORT_CHANGED_CONCURRENTLY | 409 | A concurrent release/amendment of the same report won (D-16) |
| 422 on `PUT /staff/patients/{id}/consents/outbound_voice_call` | 422 | Outbound call consent stays on `PUT /staff/patients/{id}/call-consent`; `source` is always `staff` (D-08) |
| 404 on doctor grant/consent routes | 404 | A doctor without a care relationship to the patient (same answer as an unknown patient, D-06) |
| INVALID_CANCELLATION_REASON | 422 | `reason_code` on the staff cancel request is not an active code of `/appointment-cancellation-reasons` (closure) |
| EMERGENCY_CONTACT_LIMIT | 409 | A patient already has 5 emergency contacts (closure) |
| SPECIALTY_NOT_FOUND | 422 | `PUT /doctors/{id}/specialties` with an inactive or another provider's specialty (closure) |
| LINK_INVALID (early) | 404 | A download link whose actor lost access before expiry: revoked grant, withdrawn identity, deactivated membership, patient logout (closure, D-27) |

## Blueprint route mapping

The existing staff EHR routes keep their paths (`/staff/patients/{id}/medical-history`, `/visits`,
`/reports`, `/clinical-notes`); the new longitudinal routes follow the same pattern
(`/staff/patients/{id}/vitals|diagnoses|medication-orders|treatment-plans|history-entries`).
`POST /medical-reports/{id}/release` is the blueprint name of `POST /clinical-notes/{id}/release`.

## Endpoints

| Router | Method | Path | Authentication / authorization | Notes |
|---|---|---|---|---|
| auth | POST | `/api/v1/auth/login` | public / credential in body |  |
| auth | POST | `/api/v1/auth/mfa/verify` | `mfa_token` from login + TOTP code (throttled) |  |
| auth | POST | `/api/v1/auth/refresh` | refresh token in body (rotation, reuse revokes session) |  |
| auth | POST | `/api/v1/auth/logout` | staff bearer token (revocation checked; MFA not required here) |  |
| auth | POST | `/api/v1/auth/mfa/totp/enroll` | staff bearer token (revocation checked; MFA not required here) |  |
| auth | POST | `/api/v1/auth/mfa/totp/confirm` | staff bearer token (revocation checked; MFA not required here) |  |
| auth | GET | `/api/v1/auth/me` | staff token (permission checked inside) |  |
| patient_portal | GET | `/api/v1/patients/me` | patient token |  |
| patient_portal | GET | `/api/v1/patients/me/timeline` | patient token |  |
| patient_portal | GET | `/api/v1/patients/me/reports` | patient token |  |
| patient_portal | GET | `/api/v1/patients/me/reports/{report_id}` | patient token |  |
| patient_portal | GET | `/api/v1/patients/me/reports/{report_id}/documents/{document_id}/download-url` | patient token |  |
| patient_portal | GET | `/api/v1/patients/me/services/{event_id}` | patient token |  |
| patient_portal | GET | `/api/v1/patients/me/notes/{note_id}` | patient token (identity_verified; released, signed notes only) | audit D-04 |
| patient_portal | GET | `/api/v1/patients/me/emergency-contacts` | patient token (identity_verified) | closure |
| patient_portal | POST | `/api/v1/patients/me/emergency-contacts` | patient token (identity_verified); phone stored encrypted, returned masked; max 5 | closure |
| patient_portal | DELETE | `/api/v1/patients/me/emergency-contacts/{contact_id}` | patient token (identity_verified); own contacts only | closure |
| compliance | GET | `/api/v1/doctors/{doctor_id}/specialties` | staff of the doctor's provider | closure |
| compliance | PUT | `/api/v1/doctors/{doctor_id}/specialties` | `provider.settings.manage`; active specialties of the same provider | closure |
| patient_portal | GET | `/api/v1/patients/me/notifications` | patient token |  |
| patient_portal | GET | `/api/v1/patients/me/notification-preferences` | patient token |  |
| patient_portal | PATCH | `/api/v1/patients/me/notification-preferences` | patient token |  |
| patient_portal | GET | `/api/v1/patients/me/contacts` | patient token |  |
| patient_portal | POST | `/api/v1/patients/me/contacts` | patient token |  |
| patient_portal | POST | `/api/v1/patients/me/contacts/{contact_id}/verify` | patient token |  |
| patient_portal | GET | `/api/v1/patients/me/consents` | patient token |  |
| patient_portal | PUT | `/api/v1/patients/me/consents` | patient token |  |
| patient_portal | GET | `/api/v1/patients/me/access-grants` | patient token |  |
| patient_portal | POST | `/api/v1/patients/me/access-grants` | patient token |  |
| patient_portal | DELETE | `/api/v1/patients/me/access-grants/{grant_id}` | patient token |  |
| compliance | POST | `/api/v1/patients/me/data-requests` | patient token |  |
| compliance | GET | `/api/v1/patients/me/data-requests` | patient token |  |
| compliance | GET | `/api/v1/patients/me/export` | patient token |  |
| compliance | GET | `/api/v1/compliance/data-requests` | staff + permission `compliance.manage` |  |
| compliance | POST | `/api/v1/compliance/data-requests/{request_id}/status` | staff + permission `compliance.manage` |  |
| compliance | POST | `/api/v1/compliance/retention-policies` | platform admin (allow-list) |  |
| compliance | GET | `/api/v1/compliance/retention-policies` | platform admin (allow-list) |  |
| compliance | POST | `/api/v1/compliance/retention-policies/{policy_id}/legal-review` | platform admin (allow-list) |  |
| compliance | POST | `/api/v1/compliance/retention/evaluate` | platform admin (allow-list) |  |
| compliance | POST | `/api/v1/integrations/external-systems` | staff + permission `provider.settings.manage` |  |
| compliance | GET | `/api/v1/integrations/external-systems` | staff + permission `provider.settings.manage` |  |
| compliance | POST | `/api/v1/integrations/external-systems/{system_id}/credentials` | staff + permission `provider.settings.manage` |  |
| compliance | POST | `/api/v1/integrations/external-systems/{system_id}/identifiers` | staff + permission `provider.settings.manage` |  |
| compliance | GET | `/api/v1/provider-settings` | staff + permission `provider.settings.manage` |  |
| compliance | PUT | `/api/v1/provider-settings/{key}` | staff + permission `provider.settings.manage` |  |
| patient_portal | POST | `/api/v1/notifications/{notification_id}/read` | patient token |  |
| patient_portal | POST | `/api/v1/webhooks/{source}` | HMAC signature + timestamp + event id |  |
| patient_auth | POST | `/api/v1/patient-auth/register` | public / credential in body |  |
| patient_auth | POST | `/api/v1/patient-auth/verify` | public / credential in body |  |
| patient_auth | POST | `/api/v1/patient-auth/login` | public / credential in body |  |
| patient_auth | POST | `/api/v1/patient-auth/refresh` | refresh token in body (rotation, reuse revokes session) |  |
| patient_auth | POST | `/api/v1/patient-auth/logout` | patient token |  |
| patient_auth | POST | `/api/v1/patient-auth/password-reset/request` | public / credential in body |  |
| patient_auth | POST | `/api/v1/patient-auth/password-reset/confirm` | public / credential in body |  |
| identity_access | GET | `/api/v1/roles` | staff + permission `role.assign` |  |
| identity_access | GET | `/api/v1/permissions` | staff + permission `role.assign` |  |
| identity_access | GET | `/api/v1/users` | staff + permission `role.assign` |  |
| identity_access | POST | `/api/v1/users/{user_id}/role-assignments` | staff + permission `role.assign` |  |
| identity_access | DELETE | `/api/v1/role-assignments/{assignment_id}` | staff + permission `role.assign` |  |
| identity_access | POST | `/api/v1/staff/invitations` | staff + permission `staff.invite` |  |
| identity_access | DELETE | `/api/v1/staff/invitations/{invitation_id}` | staff + permission `staff.invite` |  |
| identity_access | POST | `/api/v1/admin/providers/{provider_id}/invitations` | platform admin (allow-list) |  |
| identity_access | POST | `/api/v1/invitations/accept` | public / credential in body |  |
| identity_access | PUT | `/api/v1/staff/memberships/{membership_id}/branches` | staff + permission `staff.branch_assign` |  |
| identity_access | PUT | `/api/v1/staff/patients/{patient_id}/consents/{consent_type}` | staff (role check) |  |
| identity_access | GET | `/api/v1/staff/patients/{patient_id}/consents/{consent_type}` | staff (role check) |  |
| identity_access | POST | `/api/v1/staff/patients/{patient_id}/portal-identity/verify` | staff (role check) |  |
| identity_access | POST | `/api/v1/patients/{patient_id}/access-grants` | staff + permission `access_grant.manage` |  |
| identity_access | GET | `/api/v1/patients/{patient_id}/access-grants` | staff + permission `access_grant.manage` |  |
| identity_access | DELETE | `/api/v1/access-grants/{grant_id}` | staff + permission `access_grant.manage` |  |
| identity_access | POST | `/api/v1/break-glass` | staff + permission `break_glass.invoke` |  |
| identity_access | POST | `/api/v1/break-glass/{event_id}/end` | staff + permission `break_glass.invoke` |  |
| identity_access | GET | `/api/v1/break-glass/reviews` | staff + permission `break_glass.review` |  |
| identity_access | POST | `/api/v1/break-glass/{event_id}/review` | staff + permission `break_glass.review` |  |
| clinical_orders | GET | `/api/v1/service-catalog` | staff token (permission checked inside) |  |
| clinical_orders | POST | `/api/v1/service-catalog` | platform admin (allow-list) |  |
| clinical_orders | POST | `/api/v1/service-agreements` | staff + permission `service_agreement.manage` |  |
| clinical_orders | GET | `/api/v1/service-agreements` | staff + permission `service_agreement.manage` |  |
| clinical_orders | POST | `/api/v1/service-agreements/{agreement_id}/status` | staff + permission `service_agreement.manage` |  |
| clinical_orders | POST | `/api/v1/service-requests` | staff + permission `service_request.create` |  |
| clinical_orders | POST | `/api/v1/referrals` | staff + permission `referral.create` |  |
| clinical_orders | GET | `/api/v1/referrals` | staff token (permission checked inside) |  |
| clinical_orders | GET | `/api/v1/referrals/{referral_id}` | staff token (permission checked inside) |  |
| clinical_orders | POST | `/api/v1/referrals/{referral_id}/accept` | staff + permission `referral.receive` |  |
| clinical_orders | POST | `/api/v1/referrals/{referral_id}/reject` | staff + permission `referral.receive` |  |
| clinical_orders | GET | `/api/v1/lab-orders` | staff + permission `lab_order.process` |  |
| clinical_orders | GET | `/api/v1/lab-orders/{order_id}` | staff + permission `lab_order.process` |  |
| clinical_orders | PUT | `/api/v1/lab-orders/{order_id}/external-accession` | staff + permission `lab_order.process` |  |
| clinical_orders | POST | `/api/v1/lab-orders/{order_id}/collect` | staff + permission `specimen.collect` |  |
| clinical_orders | POST | `/api/v1/lab-results` | staff + permission `lab_result.enter` |  |
| clinical_orders | POST | `/api/v1/radiology-orders/{order_id}/studies` | staff + permission `lab_order.process` |  |
| clinical_orders | POST | `/api/v1/radiology-results` | staff + permission `lab_result.enter` |  |
| diagnostic_reports | GET | `/api/v1/diagnostic-reports/{report_id}` | staff + permission `diagnostic_report.read` |  |
| diagnostic_reports | GET | `/api/v1/diagnostic-reports/{report_id}/revisions` | staff + permission `diagnostic_report.read` |  |
| diagnostic_reports | POST | `/api/v1/diagnostic-reports/{report_id}/submit` | staff + permission `diagnostic_report.submit` |  |
| diagnostic_reports | POST | `/api/v1/diagnostic-reports/{report_id}/review` | staff + permission `diagnostic_report.review` |  |
| diagnostic_reports | POST | `/api/v1/diagnostic-reports/{report_id}/release` | staff + permission `diagnostic_report.release` |  |
| diagnostic_reports | POST | `/api/v1/diagnostic-reports/{report_id}/amend` | staff + permission `diagnostic_report.amend` |  |
| diagnostic_reports | POST | `/api/v1/diagnostic-reports/{report_id}/ai-review` | staff + permission `diagnostic_report.submit` |  |
| diagnostic_reports | POST | `/api/v1/diagnostic-reports/{report_id}/documents` | staff + permission `lab_result.enter` |  |
| diagnostic_reports | GET | `/api/v1/medical-documents/{document_id}/download-url` | staff + permission `diagnostic_report.read` |  |
| diagnostic_reports | POST | `/api/v1/medical-documents/{document_id}/resolve-quarantine` | staff + permission `diagnostic_report.review` |  |
| diagnostic_reports | GET | `/api/v1/files/{token}` | signed short-lived URL |  |
| diagnostic_reports | GET | `/api/v1/diagnostics/jobs/{attachment_id}` | staff + permission `diagnostic_report.read` |  |
| diagnostic_reports | GET | `/api/v1/providers/{owner_provider_id}/shared-records/{patient_id}` | staff token (permission checked inside) | What another provider holds for this patient, limited to the scope of an active grant (default deny) |
| clinical_depth | POST | `/api/v1/staff/patients/{patient_id}/vitals` | staff + permission `patient.chart.write` |  |
| clinical_depth | GET | `/api/v1/staff/patients/{patient_id}/vitals` | staff + permission `patient.chart.read` |  |
| clinical_depth | POST | `/api/v1/staff/patients/{patient_id}/diagnoses` | staff + permission `patient.chart.write` |  |
| clinical_depth | GET | `/api/v1/staff/patients/{patient_id}/diagnoses` | staff + permission `patient.chart.read` |  |
| clinical_depth | POST | `/api/v1/staff/patients/{patient_id}/medication-orders` | staff + permission `patient.chart.write` |  |
| clinical_depth | GET | `/api/v1/staff/patients/{patient_id}/medication-orders` | staff + permission `patient.chart.read` |  |
| clinical_depth | POST | `/api/v1/staff/patients/{patient_id}/treatment-plans` | staff + permission `patient.chart.write` |  |
| clinical_depth | GET | `/api/v1/staff/patients/{patient_id}/treatment-plans` | staff + permission `patient.chart.read` |  |
| clinical_depth | POST | `/api/v1/staff/patients/{patient_id}/history-entries` | staff + permission `patient.chart.write` |  |
| clinical_depth | GET | `/api/v1/staff/patients/{patient_id}/history-entries` | staff + permission `patient.chart.read` |  |
| clinical_depth | POST | `/api/v1/medication-orders/{order_id}/decision` | staff + permission `patient.chart.write` |  |
| clinical_depth | POST | `/api/v1/encounters/{encounter_id}/participants` | staff + permission `patient.chart.write` |  |
| clinical_depth | GET | `/api/v1/appointment-types` | staff token (permission checked inside) |  |
| clinical_depth | POST | `/api/v1/appointment-types` | staff + permission `provider.settings.manage` |  |
| clinical_depth | GET | `/api/v1/appointment-cancellation-reasons` | staff token (permission checked inside) |  |
| clinical_depth | POST | `/api/v1/consultations` | staff + permission `consultation.manage` |  |
| clinical_depth | POST | `/api/v1/consultations/{consultation_id}/transcript` | staff + permission `consultation.manage` |  |
| clinical_depth | POST | `/api/v1/consultations/{consultation_id}/generate-soap` | staff + permission `consultation.manage` |  |
| clinical_depth | GET | `/api/v1/soap-drafts/{draft_id}/evidence` | staff + permission `soap.review` |  |
| clinical_depth | POST | `/api/v1/soap-drafts/{draft_id}/submit` | staff + permission `soap.review` |  |
| clinical_depth | POST | `/api/v1/soap-drafts/{draft_id}/decision` | staff + permission `soap.review` |  |
| clinical_depth | POST | `/api/v1/clinical-notes/{note_id}/review` | staff + permission `clinical_note.write` |  |
| clinical_depth | POST | `/api/v1/clinical-notes/{note_id}/release` | staff + permission `clinical_note.release` |  |
| clinical_depth | POST | `/api/v1/medical-reports/{note_id}/release` | staff + permission `clinical_note.release` | Blueprint name for the clinician-approved patient report publication. |
| fhir | GET | `/api/v1/fhir/metadata` | public / credential in body |  |
| fhir | GET | `/api/v1/fhir/Patient/{patient_id}` | FHIR: staff (`fhir.read`) or patient token |  |
| fhir | GET | `/api/v1/fhir/Encounter/{encounter_id}` | FHIR: staff (`fhir.read`) or patient token |  |
| fhir | GET | `/api/v1/fhir/Observation` | FHIR: staff (`fhir.read`) or patient token |  |
| fhir | GET | `/api/v1/fhir/DiagnosticReport` | FHIR: staff (`fhir.read`) or patient token |  |
| fhir | GET | `/api/v1/fhir/DocumentReference` | FHIR: staff (`fhir.read`) or patient token |  |
| fhir | GET | `/api/v1/fhir/Condition` | FHIR: staff (`fhir.read`) or patient token |  |
| fhir | GET | `/api/v1/fhir/AllergyIntolerance` | FHIR: staff (`fhir.read`) or patient token |  |
| fhir | GET | `/api/v1/fhir/MedicationRequest` | FHIR: staff (`fhir.read`) or patient token |  |
| fhir | GET | `/api/v1/fhir/Specimen` | FHIR: staff (`fhir.read`) or patient token |  |
| operations | GET | `/api/v1/analytics/latency` | staff + permission `ops.monitor` |  |
| operations | GET | `/api/v1/ops/metrics` | staff + permission `ops.monitor` |  |
| operations | GET | `/api/v1/ops/queues` | staff + permission `ops.monitor` |  |
| operations | GET | `/api/v1/ops/dead-letters` | staff + permission `ops.monitor` |  |
| operations | POST | `/api/v1/ops/notifications/{job_id}/requeue` | staff + permission `ops.monitor` |  |
| operations | GET | `/api/v1/ops/audit-chain/verify` | staff + permission `audit.read` |  |
