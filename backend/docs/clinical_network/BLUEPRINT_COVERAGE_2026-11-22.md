# Blueprint coverage check, 22 Nov 2026

Source: `MedMind_Complete_Architecture_Unified_Patient_Record.pdf` (blueprint + 2 addenda) and
`MedMind.docx` / `MedMind_1.docx` (identical Gap Analysis). Evidence is offline (in-memory SQLite);
SQL Server, ClamAV, real notification providers and object storage were NOT executed.

## Added in this pass (code + tests in `tests/clinical_network/test_blueprint_contract.py`)

| Blueprint item | What was added |
|---|---|
| `POST /encounters`, `GET /encounters/{id}` | `EncounterService`. Doctor only, from the doctor's own non-cancelled appointment; one encounter per appointment; tenant-scoped read through the authorization engine. Walk-in encounters are NOT offered (open policy NC-1 / OD-CN-25). |
| `POST /lab-orders` | One call = service request + referral + performing lab's order. All referral checks still apply; a refused referral cancels the orphan request. |
| `POST /time-off` (+ `GET`, `DELETE`) | Doctor time off over the existing `doctor_schedule_exceptions` table, which had no API and was ignored. Slot generation now skips `unavailable` dates and uses `custom_hours`; free slots on the date are blocked; booked/held slots are never touched. |
| `GET/POST /patients/{id}/consents` | Provider-scoped list and record (same rules as the per-type staff route). |
| `POST /clinical-notes/{id}/sign` | Id-only form; looks the note up inside the caller's provider only. |
| `GET /patients/{id}/ehr|conditions|allergies|medications|encounters` | Same handlers and doctor/care-relationship checks as the `/staff/patients/...` routes. |
| `agent_execution_logs` table | Model, migration `p9d1f3b5c7e8`, `agent_execution_log.record()` (numeric metrics only, no PHI). Nothing calls `record()` yet: the AI service must call it. |
| `/fhir/...` at the root | FHIR router also mounted without `/api/v1` (blueprint: "versioned under /api/v1 except /fhir"). `/api/v1/fhir/...` is unchanged. |

Blueprint paths served by the same handler as an implemented route (same authorization):
`POST /lab-reports/{id}/release`, `GET /notifications`, `POST /users` (= staff invitation), `POST /providers`,
`POST /providers/{id}/branches`, `POST /schedules` (= working hours), `POST /diagnostics/lab/upload` and
`/radiology/upload` (= `/diagnostics/attachments`, gateway-service only, as before).

## Deliberately not added

* `POST /roles`, `POST /permissions`: permissions are enforced by code (`StaffWith("...")`) and roles are
  limited by a database CHECK, so a runtime-created role or permission could not grant or enforce anything.
  Roles/permissions stay seeded data; `GET` exists. Owner decision needed to change this.
* Table names that differ from the blueprint are reconciled, not duplicated (the blueprint says names are logical):
  `users`=`user_accounts`, `access_grants`=`patient_access_grants`, `encounters`=`ehr_encounters`,
  `provider_types`=`providers.org_type`, `user_provider_roles`=`provider_memberships`+`user_role_assignments`,
  `doctor_time_off`=`doctor_schedule_exceptions`, `notification_outbox`/`notification_deliveries`=
  `outbox_events`/`notification_delivery_logs`, `voice_calls`=`inbound_voice_calls`,
  `lab_result_items`=`lab_results` (one row per analyte), `service_agreements`=`provider_service_agreements`.

## Not testable here (not tested; no claim made)

SQL Server execution of all migrations and the new slot/time-off statements (`generate_slots` uses T-SQL, so its
time-off behaviour was tested against the real service with the T-SQL repository calls replaced by a recorder),
concurrent double-booking, backup/restore, row-level security, real WhatsApp/SMS/e-mail/push, ClamAV, private
object storage, the AI router (`medmind_ai` package absent), and `/ready`, `/health` on the full `app.main`
(needs LangChain packages). `docs/openapi_full.json` was NOT regenerated for the same reason.
