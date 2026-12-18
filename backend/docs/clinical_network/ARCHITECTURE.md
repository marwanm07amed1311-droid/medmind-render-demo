# MedMind clinical network — architecture (P0.1 to P1)

Status: implemented 2026-11-21 on top of the 2026-11-18 handover. Verified offline only
(in-memory SQLite, real routers/services/JWTs). **Not yet verified on SQL Server** — see
`SQLSERVER_VERIFICATION.md`.

## 1. Where the new code sits

The extension follows the existing layering (router → service → repository/ORM) and reuses
the existing building blocks: `get_current_staff` / `get_authorized_staff` (staff token,
`X-Tenant-ID`, membership), `PatientIdentityProtector`, bcrypt password hashing, the login
throttle, `StaffAuditLog`, the composite-FK pattern of `ehr_encounters`, the n8n webhook
mechanism and the offline test guard. No parallel backend was created; all new routers are
mounted by `app/main.py` through one list, `app/api/clinical_network.py`.

| Concern | Module(s) |
|---|---|
| Central authorization engine | `app/security/authorization.py` (`authorize()`, `AuthorizationEngine.require()`) |
| Database-backed RBAC | `app/security/permissions.py`, `permission_deps.py`, `rbac_catalog.py` |
| Branch scope (NC-2) | `app/security/branch_scope.py` |
| Tokens, key rotation, sessions, MFA | `app/security/tokens.py`, `totp.py`, `app/services/session_service.py`, `mfa_service.py` |
| Patient identity and portal | `app/services/patient_account_service.py`, `patient_portal_service.py`, `app/security/patient_auth.py` |
| Consent, grants, break-glass, invitations | `app/services/access_control_service.py` |
| Orders and referrals | `app/services/clinical_order_service.py` |
| Report lifecycle and release | `app/services/diagnostic_report_service.py`, `medical_document_service.py`, `document_storage.py` |
| Outbox / inbox / notifications | `app/services/outbox.py`, `event_pipeline.py`, `app/integrations/notification_channels.py` |
| Background jobs and worker | `app/services/background_jobs.py`, `app/workers/run.py` |
| SOAP pipeline, longitudinal EHR | `app/services/consultation_service.py` |
| AI boundary | `app/security/ai_boundaries.py` (+ `CK_clinical_ai_audit_events_never_signs`) |
| Audit (all actors, hash chain) | `app/services/audit_writer.py`, `app/models/guards.py` |
| FHIR R4 | `app/api/routers/fhir.py` |
| Compliance | `app/services/compliance_service.py` |
| Operations | `app/core/metrics.py`, `structured_logging.py`, `app/security/security_event_store.py`, `app/api/routers/operations.py` |

## 2. Authorization engine

`authorize(actor, patient, resource, purpose)` is the single policy decision for clinical
data. Order of checks (first failure denies; default deny):

1. authenticated actor → 2. tenant + active membership and account → 3. role may reach the
record category (`history`, `note`, `report`, `order`) → 4. branch scope → 5. patient
active / portal identity verified → 6. care relationship (encounter, confirmed appointment,
service request authored, encounter participant; or the performing provider's assigned order)
→ 7. active grant (`patient_access_grants`, `report_access_grants`) or break-glass → 8. grant
scope (`full_record`, `history_only`, `reports_only`), purpose and expiry → 9. the consent
behind the grant is still granted and within its validity → 10. provider status (own-provider
work: active, not suspended/archived; cross-provider: active **and** verified).

* Every denial answers the same `404 PATIENT_NOT_FOUND` as an unknown id.
* Cross-provider decisions (allowed or denied), break-glass use and patient self-access are
  written to the audit log with purpose, basis and grant id. Own-provider reads are audited
  by their routes, as before.
* Service identities (AI receptionist, voice, MCP, WhatsApp) get **no** clinical access
  (`AI_PATIENT_IDENTITY_MECHANISM_APPROVED` stays False).
* The existing staff EHR read path (`EHRRecordService`) now calls the engine in production
  wiring (`get_ehr_record_service`), preserving the previous 404 behaviour.
* Cross-provider reads are available only to doctors, only for released reports outside the
  owning provider, and (unless the grant names the doctor) only for doctors who have the patient
  in care at their own provider (least privilege).

## 3. Identity and sessions

* Staff login is unchanged for existing clients; it now also returns a rotating refresh token
  and a session id. `POST /auth/refresh` rotates; replaying a used token revokes the whole
  session. `POST /auth/logout` revokes the session and puts the access token's `jti` on the
  revocation list. Every staff, platform-admin and patient request checks both.
* MFA: TOTP (RFC 6238) with encrypted secrets and replay protection. `MFA_ENFORCEMENT=enrolled`
  (default, transitional) requires the second factor from accounts that enrolled;
  `required` blocks `MFA_REQUIRED_ROLES` and platform admins without MFA (owner decision OD-CN-02).
* JWT: HS256 remains supported; RS256/ES256 with `kid` and an overlap list of previous public
  keys enables rotation without logging users out.
* Patients: one portal account per existing patient record, national-ID login (stored only as
  the existing keyed hash), codes sent only to the phone number already on the record,
  enumeration-safe registration/reset answers, lockout after repeated failures.
  `identity_verified` needs an in-person check by front-desk staff unless the owner enables
  `PATIENT_IDENTITY_OTP_COUNTS_AS_VERIFIED` (OD-CN-03).

## 4. Hospital → laboratory workflow

```
doctor: POST /service-requests ──► POST /referrals ──checks──► referral(sent) + lab_order(received)
         (own encounter, care)        relationship(source→dest active, valid window)
                                      agreement(active, covers service, two-party activation)
                                      consent(cross_provider_sharing at source)
                                      both providers active + verified
lab:    POST /referrals/{id}/accept ─► lab's own patient profile (identity link, no chart access)
        POST /lab-orders/{id}/collect ─► specimen          (accession unique per lab)
        POST /lab-results ─► lab_report(manual_entry) + diagnostic_report(draft) rev 1
        POST /diagnostic-reports/{id}/submit
reviewer (diagnostic_reviewer role): /review approve|reject  ──►  /release
```

The lab sees only `patient_id`, display name, date of birth, gender, its own MRN, the
clinical question, priority and accession — never national ID, phone or the hospital's chart.

## 5. Release transaction and notifications

`DiagnosticReportService.release()` commits in **one** transaction: revision → released
(previous → superseded for an amendment), report status/version, review row, service event,
record release event, patient record index (previous entry no longer current), report access
grant for the ordering provider (only while the patient's sharing consent lasts), order and
referral completion, and the outbox event. Any failure rolls all of it back (acceptance test 7).

```
outbox_events ──publish_batch (UPDLOCK, READPAST)──► consumer "notifications"
     inbox_events UNIQUE(consumer, event)  → duplicate delivery ignored
     notification_jobs UNIQUE(dedupe_key = sha256(event|patient|channel|template))
        in_app always; sms/whatsapp/email/push only with opt-in + verified contact,
        never when report_notification consent was revoked
dispatch_due ─► gateway (n8n webhooks, signed) ─► sent | retry (exponential) | dead_letter
```

Messages are neutral templates (CHECK forbids `{` and `http`): “Your laboratory report is
ready. Sign in to MedMind to view it.” A failed notification never touches the report.
Inbound webhooks (`POST /webhooks/{source}`) require HMAC-SHA256 over `timestamp.body`,
a ±5-minute window and a unique `(source, external_event_id)`.

## 6. Clinical integrity and the AI boundary

* Released/superseded report revisions: trigger `TR_report_revisions_protect_released` + ORM guard.
* Signed notes: existing trigger kept; ORM guard mirrors it; append-only `clinical_note_versions`.
* `record_release_events`, `staff_audit_logs`: append-only triggers + ORM guard.
* Audit rows are hash-chained per provider at flush time (SQL Server: `sp_getapplock` +
  `UPDLOCK, HOLDLOCK` on the chain head); `GET /ops/audit-chain/verify` recomputes the chain.
* AI: release needs a human-entered revision (`lab_reports.source = manual_entry`), an approval
  by a qualified reviewer and, by default, a releaser who is not the author/submitter. Any sign
  or release request carrying a service credential is refused and recorded in
  `clinical_ai_audit_events` (whose CHECK makes an "allowed" sign/release impossible).
* SOAP drafts: every statement must cite transcript segments of the same consultation; an
  accepted draft becomes a **draft** note (`origin = ai_assisted`); only the treating doctor
  signs, through the existing sign endpoint.

## 7. Storage

Files are stored by `LocalPrivateStorage` under `MEDICAL_STORAGE_DIR` with server-generated keys,
SHA-256 in `medical_documents`, magic-byte type checks, ClamAV (`clamd`) scanning, identity
quarantine, and access only through signed URLs (default 300 s) bound to the document and
actor, with every download audited and the hash re-verified. Moving bytes to an external object
store needs an infrastructure decision (OD-CN-08); the backend interface is three methods.
