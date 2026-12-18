# MedMind backend: integration guide (frontend and other components)

Status: **ENGINEERING HANDOVER READY — SQL SERVER VALIDATION PENDING** (21 Nov 2026).
This guide describes the code as delivered. The authoritative contracts are:

- `docs/openapi_full.json`: the full API, 238 operations. It is generated from the routers by `scripts/docs/generate_full_openapi.py`.
- `docs/API_ENDPOINT_INVENTORY.md`: one line per operation, with the token type, `X-Tenant-ID`, `Idempotency-Key` and paging. Generated.
- `docs/clinical_network/API.md` and `docs/clinical_network/openapi_clinical_network.json`: the 145 clinical-network operations, with error codes.

Every example below uses field names copied from these schemas. When this guide and the OpenAPI disagree, the OpenAPI wins.

## 1. Base URL, versioning, headers

| Item | Value |
|---|---|
| Base path | `/api/v1` for every business route. `/health/live` (liveness, no database), `/health` and `/api/v1/health` (database readiness, no details), `/docs` (Swagger), `/openapi.json` |
| Tenant | `X-Tenant-ID: <provider tenant_key>` on every provider-scoped route (162 operations). Staff tokens are bound to one provider; a token used with another tenant is refused (403 `STAFF_TENANT_MISMATCH`) |
| Authentication | `Authorization: Bearer <access_token>`. The token type each operation needs (staff, patient, platform admin, service, none) is listed in `docs/API_ENDPOINT_INVENTORY.md`, read from the route dependencies |
| Request id | Send `X-Request-ID` (1–64 chars: letters, digits, `.`, `_`, `-`) or receive a generated one. It is echoed on every response and stored as `correlation_id` in audit rows and outbox events |
| Idempotency | `Idempotency-Key` on 9 booking-type writes (see inventory). Retrying with the same key returns the first result |
| Service calls | Gateway/AI/MCP components use `X-MedMind-Service-Token` (22 operations), not browser tokens. Never expose service tokens to a browser |
| CORS | `CORS_ALLOWED_ORIGINS` is empty by default, which allows **no** browser origin. Set the exact frontend origins (no wildcard; a wildcard stops startup). Default allowed headers: `Authorization, Content-Type, X-Tenant-ID, Idempotency-Key, X-Request-ID`. `CORS_ALLOW_CREDENTIALS=false` |

## 2. Authentication flows

### 2.1 Staff (provider users)

1. `POST /api/v1/auth/login` with `{"email", "password"}` and `X-Tenant-ID`. The response is `StaffLoginResponse`:
   - `access_token`, `token_type`, `expires_in`
   - `user_id`, `membership_id`, `provider_id`, `role`
   - `refresh_token`, `refresh_expires_in`, `session_id`
   - `mfa_verified`, `mfa_enrollment_required`
2. If MFA applies, login answers **401** with `detail.code = "MFA_REQUIRED"` and a short-lived `detail.mfa_token`. Then:
   - Call `POST /api/v1/auth/mfa/verify` with `{"mfa_token", "code"}` (TOTP, 6 digits). The response has the same shape as login.
   - When `MFA_ENFORCEMENT=required` and the role is listed in `MFA_REQUIRED_ROLES` but the user has not enrolled, the response has `mfa_enrollment_required: true`. Enrol with `POST /auth/mfa/totp/enroll` followed by `POST /auth/mfa/totp/confirm`.
3. Access tokens last `JWT_ACCESS_TOKEN_MINUTES` (default 15). Refresh with `POST /api/v1/auth/refresh` `{"refresh_token"}`. Refresh tokens **rotate**: replaying an old one revokes the whole session.
4. `POST /api/v1/auth/logout` revokes the session and the token immediately. `GET /api/v1/auth/me` returns `user_id`, `membership_id`, `provider_id`, `role` and `doctor_id`.

Staff roles (membership role): `provider_admin`, `doctor`, `receptionist`, `lab_staff`. `diagnostic_reviewer` is an additional qualification, given only to doctor or lab_staff memberships.

Platform administrators (`/api/v1/admin/...` provider management) are configured through `PLATFORM_ADMIN_EMAILS`, and need MFA under `MFA_ENFORCEMENT=required`.

### 2.2 Patients (portal)

1. `POST /api/v1/patient-auth/register` with `{"national_id", "phone", "password"}`.
   - The answer is **always** `202 {"status", "message"}`, whether or not the person matched, so it cannot be used to probe.
   - A 6-digit code is sent **only to the phone already on record**.
2. `POST /api/v1/patient-auth/verify` with `{"national_id", "code", "password"}`.
   - The password must be the one chosen at that registration.
   - The response is the account state.
   - Registering again before verifying replaces the password and sends a new code, with a resend cooldown.
3. `POST /api/v1/patient-auth/login` with `{"national_id", "password"}`. The response is `PatientTokenResponse`: `access_token`, `token_type`, `expires_in`, `refresh_token`, `refresh_expires_in`, `identity_state`.
   - **403 `CONTACT_NOT_VERIFIED`** if step 2 was not completed.
   - Use `POST /patient-auth/refresh` to refresh and `POST /patient-auth/logout` to sign out.
4. `identity_state` drives the UI:
   - `contact_verified`: the account works, but record data is hidden. `GET /patients/me` returns `display_name: null`, `date_of_birth: null` and `providers: []`; notifications answer 403 `IDENTITY_NOT_VERIFIED`.
   - `identity_verified`: the full portal. It is reached through staff identity verification at the provider (`POST /api/v1/staff/patients/{id}/portal-identity/verify`), unless `PATIENT_IDENTITY_OTP_COUNTS_AS_VERIFIED=true`.
5. Password reset: `POST /patient-auth/password-reset/request` (always 202), then `/password-reset/confirm`.

## 3. Error handling

Read `code` at the top level first, then `detail.code`.

| Situation | Status | Body |
|---|---|---|
| Request validation | 422 | `{"code": "VALIDATION_ERROR", "message", "fields": [{"field", "code", "message"}]}`. Submitted values are never echoed |
| Business rule | 4xx | `{"detail": {"code": "...", "message": "..."}}`, e.g. `REPORT_CHANGED_CONCURRENTLY` (409), `INVALID_CANCELLATION_REASON` (422) |
| Not found **or not authorized** to see it | 404 | Same answer for both, so resource existence never leaks. Do not show "access denied" for 404 |
| Missing or invalid token | 401 | `detail.code`, e.g. `INVALID_ACCESS_TOKEN`, `PATIENT_AUTH_REQUIRED`, `MFA_REQUIRED` (with `mfa_token`) |
| Wrong role or permission | 403 | `detail.code`, e.g. `STAFF_PERMISSION_DENIED`, `IDENTITY_NOT_VERIFIED`, `MFA_REQUIRED` |
| Database unavailable | 503 | `{"detail": {"code": "DATABASE_ERROR", ...}}` |
| Unexpected | 500 | `{"code": "INTERNAL_ERROR", "message"}`. Quote the `X-Request-ID` header when reporting it |

The clinical-network error codes are listed in `docs/clinical_network/API.md`.

## 4. Main API groups

The full list is in `docs/API_ENDPOINT_INVENTORY.md`.

| Group | Paths (prefix `/api/v1`) | Token |
|---|---|---|
| Public catalog and search | `/providers`, `/public/providers`, `/search/*`, `/branches`, `/doctors`, `/services`, `/slots`, `/specialties` | none (tenant header where listed) |
| Booking | `/appointments*` (patient/AI channel, service token), `/staff/appointments*` (staff) | service / staff |
| Staff EHR | `/staff/patients/{id}/...` (conditions, allergies, medications, encounters, clinical notes) | staff (doctor rules apply) |
| Identity and access | `/users`, `/roles`, `/permissions`, `/staff/invitations`, `/invitations/accept`, `/staff/memberships/{id}/branches`, consents, `/patients/{id}/access-grants`, `/break-glass` | staff |
| Orders and referrals | `/service-catalog`, `/service-agreements`, `/service-requests`, `/referrals`, `/lab-orders`, `/radiology-orders`, `/lab-results`, `/radiology-results` | staff |
| Reports and documents | `/diagnostic-reports/*` (submit, review, release, amend, documents), `/medical-documents/*`, `/files/{token}` | staff; file link needs no token |
| Clinical depth | `/encounters`, `/medication-orders`, `/consultations`, `/soap-drafts`, `/clinical-notes/{id}/review`, `/medical-reports/{id}/release` | staff |
| Patient portal | `/patients/me`, and under it `/timeline`, `/reports`, `/reports/{id}`, `/notes/{id}`, `/services/{id}`, `/consents`, `/access-grants`, `/contacts`, `/emergency-contacts`, `/notification-preferences`, `/notifications`, `/data-requests`, `/export`; plus `POST /notifications/{id}/read` | patient |
| FHIR R4 (read-only) | `/fhir/metadata` (open), `/fhir/{Patient,Observation,DiagnosticReport,...}` | staff or patient |
| Provider configuration | `/provider-settings`, `/appointment-types`, `/appointment-cancellation-reasons`, `/doctors/{id}/specialties`, `/admin/*` | staff (provider_admin for writes) |
| Operations | `/ops/*`, `/analytics/latency`, `/audit-events` | staff (`ops.monitor` / `audit.read`) |

## 5. Request/response examples

These are real field names, taken from the schemas.

**Staff cancels an appointment with a coded reason** (closure addition; `reason_code` is optional):

```http
POST /api/v1/staff/appointments/{appointment_reference}/cancel
Authorization: Bearer <staff token>
X-Tenant-ID: hospital-001
Content-Type: application/json

{"reason": "Patient called", "reason_code": "PATIENT_REQUEST"}
```

The response is `AppointmentCancelResponse`: `appointment_reference`, `previous_status`, `status`, `slot_id`, `slot_status`, `cancelled_at`, `cancellation_reason`, `cancellation_reason_code`. Codes come from `GET /api/v1/appointment-cancellation-reasons`. An unknown or inactive code answers 422 `INVALID_CANCELLATION_REASON`. Check the exact cancel path for your route group in the inventory.

**Patient adds an emergency contact** (identity_verified only):

```http
POST /api/v1/patients/me/emergency-contacts
Authorization: Bearer <patient token>

{"full_name": "Next of kin", "relationship": "sibling", "phone": "01099988877"}
```

The response is 201 `{"id", "full_name", "relationship", "phone_masked", "created_at"}`. The full number is never returned. `GET` lists contacts and `DELETE /emergency-contacts/{id}` removes one; at most 5 per patient (409 `EMERGENCY_CONTACT_LIMIT`).

**Provider admin sets a doctor's additional specialties**:

```http
PUT /api/v1/doctors/{doctor_id}/specialties
Authorization: Bearer <provider_admin token>
X-Tenant-ID: hospital-001

{"specialty_ids": ["<specialty uuid>"]}
```

The response is `{"doctor_id", "primary_specialty_id", "additional": [{"specialty_id", "code", "name_en", "name_ar"}]}`. Any staff member of the provider can `GET` it.

## 6. Upload and download contract

- **Report documents:** `POST /api/v1/diagnostic-reports/{report_id}/documents`, `multipart/form-data`.
  - Fields: `file`; optional `document_type` (default `report_pdf`), `declared_national_id_last4`, `declared_date_of_birth`.
  - Files are scanned (ClamAV when `MALWARE_SCAN_MODE=clamd`).
  - A suspicious or mismatching file is quarantined and blocks release until a reviewer resolves it.
- **Getting a download link:** `GET /api/v1/medical-documents/{id}/download-url` (staff) or `GET /api/v1/patients/me/reports/{report_id}/documents/{document_id}/download-url` (patient).
  - Both return `{"url": "/api/v1/files/<token>", "expires_at": <epoch seconds>}`.
  - The link needs **no** Authorization header.
  - It expires after `SIGNED_URL_SECONDS` (default 300).
  - At download time it is re-authorized for the actor who obtained it. A revoked grant, withdrawn identity, deactivated membership or (patients) logged-out session ends the link early, answering 404 `LINK_INVALID`.
  - The response carries `Content-Disposition: attachment`, `Cache-Control: no-store` and `X-Content-Type-Options: nosniff`.
- **AI gateway uploads:** `POST /api/v1/diagnostics/attachments` (service token, chat session) are never bound to a patient (owner decision Q4).
- **Persisting AI-extracted results:** `POST /diagnostics/{pathology,radiology}-results` is staff-only. It now goes through the central authorization engine (audit D-33).

## 7. Pagination, filtering, sorting

- **Lists:** most lists take `limit` (15 operations) or `limit` + `offset` (6) as query parameters, with bounds declared in the OpenAPI.
- **FHIR searches:** use `_count` and `_offset` and return a Bundle with `total` and a `next` link.
- **No generic sort parameter.** Orders are fixed per route, usually newest first or by code.
- **Filters** are explicit query parameters per route, such as `status_filter`, `doctor_id`, `branch_id` and `day_of_week`.
- **The patient directory** needs a search term `q`; phone search is an exact match.

## 8. Notifications and background jobs

- **The API never sends messages inline.** It writes outbox events in the same transaction as the business change.
- **The worker does the delivery.** Run `python -m app.workers.run` (`--once` for a single pass). It:
  - publishes the outbox to consumers;
  - dispatches notification jobs with retry and backoff (`NOTIFICATION_MAX_ATTEMPTS`, `NOTIFICATION_BACKOFF_SECONDS`) and dead letters;
  - reclaims work abandoned by crashed workers (`STALE_JOB_SECONDS`).
- **Message text and destinations:**
  - Texts are neutral templates, with no values, names or links.
  - Only verified contacts are used.
  - SMS/WhatsApp/e-mail are delivered through webhooks configured in `NOTIFICATION_CHANNEL_WEBHOOKS` (e.g. n8n).
  - **Push is not dispatched** (no device registry, OD-CN-19).
- **The in-app inbox:** `GET /api/v1/patients/me/notifications` and `POST /api/v1/notifications/{notification_id}/read` (patient token).
- **Inbound delivery callbacks:** `POST /api/v1/webhooks/{source}`, signed with HMAC (`X-MedMind-Timestamp`, `X-MedMind-Signature`, `X-MedMind-Event-Id`; secrets in `INBOUND_WEBHOOK_SECRETS`).

## 9. Logging, correlation and health

- **Request log:** one `http_request` log line per request, with the request id and route template; no PHI. Structured JSON logging redacts PHI-like keys.
- **Access log:** Uvicorn's access log must stay off (`--no-access-log`; the provided scripts and Dockerfile do this).
- **Health:**
  - `/health/live`: process liveness.
  - `/health`: database reachability. It returns 503 `{"status": "unavailable", "database": "disconnected"}`.
- **Monitoring:** `GET /api/v1/ops/queues` and dead-letter endpoints (`ops.monitor`), `GET /api/v1/ops/audit-chain/verify`, and `GET /api/v1/analytics/latency`.

## 10. Known limitations

The full list is in `docs/REMAINING_INTEGRATION_DEPENDENCIES.md`.

- **SQL Server:** nothing has been executed on SQL Server yet (`docs/SQLSERVER_VALIDATION_HANDOVER.md`).
- **Open policies:** branch-scope rules for doctors' lookups (NC-1), phone visibility (NC-5) and booking-time branch registration (NC-7) await owner decisions.
- **Missing infrastructure:** private object storage beyond the local disk, a key vault, a ClamAV deployment, real SMS/WhatsApp/e-mail providers, a push device registry and an external FHIR validator.
- **Appointment types:** they can be created and listed, but they are not yet attached to bookings (contract decision OD-CN-22).
- **Emergency contacts:** patient self-service only; there is no staff endpoint until OD-CN-21 is decided.
