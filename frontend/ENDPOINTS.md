# MedMind frontend: what each screen needs from the backend

> **Superseded by `openapi.json` (234 paths, 270 operations).** This file was written before the
> backend schema arrived, from the paths the frontend had guessed. It is kept only as a map of which
> screen reads what. The live contract is the schema; what is actually wired, and what is still demo,
> is in `RUN.md`.

Written for the backend owner. Every path below is taken from `src/services/*.js`, not invented.
Anything marked **GAP** has no route anywhere in the frontend yet: the screen still runs on the
bundled demo data, and the route name is for the two of you to agree.

Three states:

- **WIRED** - the screen calls the API today when the build has `VITE_USE_MOCK=false`.
- **DECLARED** - a service function with the path exists, but no screen calls it yet.
- **GAP** - no endpoint and no service function. Screen runs on demo data.

The client sends `Authorization: Bearer <token>` and `X-Tenant-ID: <tenant>` on every request.
Request bodies are converted to `snake_case` on the way out and responses to `camelCase` on the way
in, so the backend should speak `snake_case` throughout. Errors should use FastAPI's `{ "detail": ... }`.

---

## 1. Auth - `src/services/authService.js` (all DECLARED)

| Method | Path | Body / query | Response fields the UI reads | Screen |
|---|---|---|---|---|
| POST | `/api/v1/auth/token` | `username`, `password` | `access_token`, `token_type`, `user{id, name, email, role, patient_id, staff_id, org_id, avatar}` | `/login` |
| POST | `/api/v1/auth/register` | `name`, `national_id`, `dob`, `gender`, `blood_type`, `governorate`, `district`, `phone`, `email`, `password` | `status`, `patient_id`, `user{...}` | `/register` |
| POST | `/api/v1/auth/forgot-password` | `email` | `status` | `/login` |
| GET | `/api/v1/auth/me` | - | the same `user` object | every portal page (session identity) |

`user.patient_id`, `user.staff_id` and `user.org_id` decide which record a portal opens. If they are
missing the app falls back to the demo ids (`P-1002`, `d1`, `pr1`).

## 2. Facility catalogue - `src/services/providerService.js`

| Method | Path | Response | Screen | State |
|---|---|---|---|---|
| GET | `/api/v1/providers/current` | `Provider[]` (shape below) | `/patient/find-care` | **WIRED** |
| GET | `/api/v1/branches` | `[{id, name, provider_id}]` | `/provider/branches`, booking step 3 | DECLARED |
| GET | `/api/v1/specialties` | `string[]` | find-care filters, booking step 4 | DECLARED |
| GET | `/api/v1/services` | `string[]` | provider org pages | DECLARED |
| GET | `/api/v1/doctors` | `Doctor[]` (shape below) | find-care, provider details, booking step 5, `/provider/doctors` | DECLARED |
| GET | `/api/v1/slots?slot_date=YYYY-MM-DD` | `string[]` of `"HH:MM"` | booking step 8, `/reception` reschedule, `/doctor/schedule` | DECLARED |

`Provider` as the screens consume it: `id, category, ownership, tenant_id, name, name_ar,
governorate, district, location, available_today, next, visits[], hours, phone, rating,
branches[{id,name}], specialties[], services[], status`.
`Doctor`: `id, name, name_ar, title, specialty, provider_id, branch, exp, rating, fee, online_fee,
languages[], about`.

Two things to settle here:

1. `GET /api/v1/slots` takes only `slot_date`. The booking screen needs slots **per doctor**, so it
   needs `doctor_id` (and probably `visit` for online vs in-person pricing). Flagging, not inventing.
2. `find-care` is the only screen that reads the API. If `providers/current` does not return exactly
   the shape above, that page breaks while every other page keeps working on demo data.

## 3. Appointments - `src/services/appointmentService.js` (all DECLARED)

| Method | Path | Body / query | Fields the UI reads | Screens |
|---|---|---|---|---|
| GET | `/api/v1/appointments` | `patient_id`, `doctor_id`, `status` | `id, patient_id, patient_name, provider_id, doctor_id, date, time, visit, specialty, branch, status, symptoms, encounter, teleconsult_room, recording_consent, recording_status` | `/patient`, `/patient/appointments`, `/provider`, `/provider/appointments`, `/doctor`, `/doctor/patients`, `/reception`, `/lab`, analytics, teleconsult hub |
| GET | `/api/v1/appointments/:id` | - | same | `/doctor/patients/:id`, `/reception` |
| POST | `/api/v1/appointments` | `doctor_id, provider_id, date, time, visit, specialty, branch, symptoms, patient_id` | the created appointment | `/patient/book` (step 13), `/reception` walk-in |
| PATCH | `/api/v1/appointments/:id` | `status` or `date, time, status` | the updated appointment | cancel (`/patient/appointments`), check-in and reschedule (`/reception`), status change (`/doctor/schedule`), session end (teleconsult) |

`status` values the UI renders: `Confirmed`, `Checked In`, `In Progress`, `Completed`, `Cancelled`,
`No Show`. The chip colours are keyed to those strings.

## 4. Patients and records - `src/services/patientService.js` (all DECLARED)

| Method | Path | Fields | Screens |
|---|---|---|---|
| GET | `/api/v1/patients/me` | `id, name, national_id, dob, gender, blood_type, governorate, district, phone, email, org_ids[], allergies[], conditions[], medications[], insurance{provider, policy_number, status}, history[{date, text}]` | `/patient`, `/patient/record`, record header |
| GET | `/api/v1/patients/:id` | same | `/doctor/patients/:id`, `/provider/patients/:id`, `/reception`, `/lab` |
| GET | `/api/v1/patients/:id/reports` | `Report[]` (below) | `/patient/reports`, `/patient/reports/:id`, `/patient/record`, staff report view |
| GET | `/api/v1/patients/:id/appointments` | `Appointment[]` | `/patient`, `/patient/record`, doctor chart |

`Report`: `id, name, category, type, source, patient_id, provider_id, doctor_id, encounter, date,
status, results[{test, value, unit, range}], notes, review_note, reviewed_by, reviewed_at,
doctor_approval{approved_by, approved_at, digital_signature}, file_url, file_name, version,
confidence_score, transcript[{speaker, time, text}], soap{subjective, objective, assessment, plan},
warnings[], recommendations[]`.

## 5. Report upload - `src/services/reportService.js` (**GAP**)

`uploadReport()` currently throws in live mode with "Report upload endpoint is not available yet."
Nothing is sent. The screen (`/patient/reports` → Upload) stays on demo data until a route exists.

Multipart body it would send: `title, category, report_date, provider_id, encounter_id, description,
file`. Response needed: `{ id, status }` with `status = "Uploaded by Patient"`.

## 6. Teleconsultation - `src/services/teleconsultService.js` (all DECLARED)

| Method | Path | Body / query | Response | Screen |
|---|---|---|---|---|
| GET | `/api/v1/teleconsult/sessions` | `patient_id` | appointment-shaped sessions | `/patient/teleconsult`, `/doctor/teleconsult` |
| POST | `/api/v1/teleconsult/rooms/:id/join` | - | `room_id, signaling_url, ice_servers[{urls, username, credential}]` | waiting room / room |
| POST | `/api/v1/teleconsult/rooms/:id/consent` | `consent` (bool) | `status`, `consent` | waiting room |
| POST | `/api/v1/teleconsult/rooms/:id/end` | `duration_seconds` | `status`, `ai_pipeline_triggered` | room |

The app captures no audio or video (no `getUserMedia`, no `<video>` element), so `join` is the only
place media credentials would be used.

## 7. AI clinical documentation - `src/services/aiDocumentationService.js`

| Method | Path | Body / query | State |
|---|---|---|---|
| GET | `/api/v1/ai/reports` | `doctor_id` | DECLARED - `/doctor/ai-reports` |
| GET | `/api/v1/ai/reports/:id` | - | DECLARED - `/doctor/ai-reports/:id` |
| PUT | `/api/v1/ai/reports/:id/soap` | `soap{subjective, objective, assessment, plan}` | DECLARED - SOAP editor |
| POST | `/api/v1/ai/reports/:id/approve` | `name`, `notes` (sign-off) | DECLARED - sign-off |
| POST | `/api/v1/ai/reports/:id/reject` | `reason` | DECLARED - reject |
| POST | `/api/v1/ai/pipeline/transcribe` | audio | DECLARED, no screen calls it |
| POST | `/api/v1/ai/pipeline/extract-soap` | transcript | DECLARED, no screen calls it |

## 8. Gaps: screens with no endpoint anywhere in the frontend

These screens read `DemoContext` state that is seeded from bundled files and saved in
`localStorage`. They need routes before they can go live. Data each one reads is listed so the
backend can decide the route names.

| Screen | Data it reads and writes | Suggested resource (agree with backend) |
|---|---|---|
| `/doctor/schedule` | availability rules `{id, doctor_id, kind: work\|break, days[], start, end, duration, enabled}`; blocked dates `{id, doctor_id, date, reason}` | doctor availability + blocked-dates endpoints |
| `/doctor/patients/:id` | clinical notes `{id, patient_id, doctor_id, date, text, ...}` | patient notes endpoints |
| `/lab`, `/lab/queue`, `/lab/review/:id` | report status writes (`Processing` → `Ready` → `Released`), review note, lab-created report | report status/review + lab report creation |
| `/doctor/patients/:id/reports/:rid`, `/provider/...` | report review `{review_note, status, reviewed_by, reviewed_at}`, appointment status change | report review + appointment patch |
| `/admin/providers`, `/admin/providers/:id` | provider orgs: list, create, edit, suspend with reason | platform org admin endpoints |
| `/admin/users`, `/admin/roles` | users `{id, name, email, role, org_id, status, last}`, role change, status change | platform user/RBAC endpoints |
| `/admin/audit` | audit rows `{time, user, role, action, resource, result}` | audit log endpoint |
| `/analytics` (platform, provider, doctor) | counts derived from appointments, reports, patients, orgs | either aggregate endpoints or keep computing client-side from the list endpoints |
| `/patient/messages` | placeholder only, says "not connected" | none needed for V1 |
| `/patient/assistant`, AI chat | chat turns | AI assistant endpoint if the chat goes live |

## 9. What the backend has to answer

- **CORS**: allow the deployed frontend origin (e.g. `https://<project>.vercel.app`) with
  `Authorization` and `X-Tenant-ID` in `Access-Control-Allow-Headers`.
- **Auth**: JWT bearer. The client clears the session and redirects to
  `/login?reason=session-expired` on any 401 or 403.
- **Errors**: `{ "detail": "<message>" }`, or FastAPI's validation array. The client shows `detail`
  as the message.
- **Casing**: `snake_case` keys, both in bodies and responses.
- **Tenant**: every response must be tenant-scoped. The client sends the tenant header but does not
  enforce isolation.
- **openapi.json**: send the file or the `/openapi.json` URL and every path above can be checked
  against the real schema in one pass.
