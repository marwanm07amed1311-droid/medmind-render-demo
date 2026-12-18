# API integration checklist

Use one copy per consuming component (staff web app, patient portal, voice gateway / MCP, AI diagnostics
pipeline, notification receiver). Each line points to the place where the answer is defined. Tick it
only after it has been tested against a running backend that uses a **scratch or integration database**,
never `MedMind_Booking_DB`.

Component: ____________  Owner: ____________  Backend build: `o8c0e2a4b6d7` (Alembic head)  Date: ________

## A. Contract

- [ ] Client generated from, or checked against, `docs/openapi_full.json` (238 operations). The clinical-network subset is `docs/clinical_network/openapi_clinical_network.json` (145).
- [ ] Every operation the component calls is listed, with its token type, in `docs/API_ENDPOINT_INVENTORY.md`.
- [ ] Unknown response fields are ignored. Closure additions: `cancellation_reason_code` in the cancel response.
- [ ] Optional request fields are sent only when needed (`reason_code` on `POST /api/v1/staff/appointments/{appointment_reference}/cancel`; codes from `GET /api/v1/appointment-cancellation-reasons`).

## B. Headers and environment

- [ ] `X-Tenant-ID` sent on every provider-scoped route (inventory column).
- [ ] `X-Request-ID` sent or read back; logged by the client for support.
- [ ] `Idempotency-Key` sent on the booking writes that accept it; retries reuse the same key.
- [ ] Browser origin added to `CORS_ALLOWED_ORIGINS` (exact origin, no wildcard).
- [ ] Service components use `X-MedMind-Service-Token`; `python -m app.core.preflight` reports the tokens as matched and distinct.

## C. Authentication

- [ ] Staff: login → (MFA `401 MFA_REQUIRED` → `/auth/mfa/verify`) → refresh rotation → logout. Tested with an expired access token (15 minutes default).
- [ ] Replaying an old refresh token revokes the session: the client sends the user back to login.
- [ ] Patient: register (always 202) → verify → login; `403 CONTACT_NOT_VERIFIED` handled.
- [ ] Patient UI follows `identity_state` (`contact_verified` hides record data; `identity_verified` shows the full portal).
- [ ] After logout, previously issued download links stop working (`404 LINK_INVALID`, D-27).

## D. Errors

- [ ] 422 `VALIDATION_ERROR` mapped per `fields[]`.
- [ ] Business errors read `detail.code` (list in `docs/clinical_network/API.md`).
- [ ] 404 is shown as "not found", never as "access denied" (the API does not reveal existence).
- [ ] 403 `STAFF_PERMISSION_DENIED`, `STAFF_TENANT_MISMATCH`, `IDENTITY_NOT_VERIFIED` handled.
- [ ] 409 conflicts (for example `REPORT_CHANGED_CONCURRENTLY`, `EMERGENCY_CONTACT_LIMIT`) prompt a reload, not a blind retry.
- [ ] 503 and 500: retried with backoff only for idempotent calls; `X-Request-ID` shown to the user for support.

## E. Paging and files

- [ ] List routes use `limit`/`offset`; FHIR uses `_count`/`_offset` and follows `next`.
- [ ] Downloads: get a signed URL, then fetch it within `SIGNED_URL_SECONDS` (300 by default). Never cache or share the URL.
- [ ] Uploads respect the documented size and type limits; `not_scanned` files cannot be released outside development.

## F. Feature-specific checks

- [ ] Appointment cancellation with an invalid code → 422 `INVALID_CANCELLATION_REASON`.
- [ ] Emergency contacts (portal): list, add (max 5), delete; the phone is shown masked only.
- [ ] Doctor specialties: `PUT /api/v1/doctors/{doctor_id}/specialties` needs the provider-settings permission; unknown or other-provider specialties → 422 `SPECIALTY_NOT_FOUND`.
- [ ] AI diagnostics pipeline: the result-persistence routes are called with a staff token of someone who may write results for that patient (D-33); a denied call returns 404/403 and writes nothing.
- [ ] Notification receiver verifies the webhook signature (`NOTIFICATION_WEBHOOK_SECRET`) and posts delivery callbacks signed with its entry in `INBOUND_WEBHOOK_SECRETS`.

## G. Not available yet (do not build against)

- [ ] Understood: appointment types are not attached to bookings (OD-CN-22).
- [ ] Understood: there is no staff view of emergency contacts (OD-CN-21).
- [ ] Understood: push notifications are not dispatched (OD-CN-19).
- [ ] Understood: FHIR Observation ids change on amendment (D-34).
- [ ] Understood: SQL Server behaviour is not yet validated (`docs/SQLSERVER_VALIDATION_HANDOVER.md`).

Signed off by: ____________ (component)  ____________ (backend)
