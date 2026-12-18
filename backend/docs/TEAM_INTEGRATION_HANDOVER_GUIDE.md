# Team integration handover guide (deliverable G)

**Status: ENGINEERING HANDOVER READY — SQL SERVER VALIDATION PENDING** (21 Nov 2026).

The code, the offline tests and the documentation are complete for team integration. SQL Server has
**not** been validated, and several policy decisions remain with the owner. This is not a production
release: nothing here has been run on SQL Server, against real providers, or with real patient data.

## 1. Where to start

| You are… | Read first | Then |
|---|---|---|
| Setting up a machine | `docs/LOCAL_SETUP_AND_STARTUP.md` | `docs/ENVIRONMENT_CONFIGURATION.md` |
| Building a frontend or another client | `docs/INTEGRATION_GUIDE.md` | `docs/API_INTEGRATION_CHECKLIST.md`, `docs/openapi_full.json`, `docs/API_ENDPOINT_INVENTORY.md` |
| Running the SQL Server validation | `docs/SQLSERVER_VALIDATION_HANDOVER.md` | `scripts/sqlserver/`, `tests/sqlserver/` |
| Planning what is left | `docs/REMAINING_INTEGRATION_DEPENDENCIES.md` | `docs/clinical_network/OWNER_DECISIONS_REQUIRED.md` |
| Reviewing the closure | `docs/clinical_network/closure_2026-11-21/README.md` | C closure report, D traceability, E defects, F tests |
| Working on the clinical network | `docs/clinical_network/README.md` | `ARCHITECTURE.md`, `DATABASE.md`, `API.md` |
| Working on the AI / voice / MCP path | `INTEGRATION_HANDOFF.md` | `python -m app.core.preflight` |

## 2. What changed in the closure (21 Nov)

| Item | Change | Contract impact |
|---|---|---|
| Coded cancellation reasons | Optional `reason_code` on staff cancel, validated against active codes; stored in `appointments.cancellation_reason_code` (migration `o8c0e2a4b6d7`) | Additive |
| Emergency contacts | `GET`/`POST /api/v1/patients/me/emergency-contacts`, `DELETE …/{contact_id}`; identity-verified patients; phones encrypted and masked | New endpoints |
| Doctor specialties | `GET`/`PUT /api/v1/doctors/{doctor_id}/specialties` | New endpoints |
| D-33 | Legacy diagnostics result-persistence routes now pass the authorization engine | Stricter: callers without a care relationship are refused |
| D-27 | Signed download links are re-authorized when used (session, membership, identity, grant) | Revoked links answer 404 `LINK_INVALID` |
| D-32 | The revocation check fails closed if the production repository has no session | None |
| Docs | Full OpenAPI, endpoint inventory, environment reference, the guides in this folder | — |

No existing endpoint was removed or renamed; no existing request field became required.

## 3. Verified vs not verified

| Verified offline (executed here) | Not verified |
|---|---|
| Clinical-network suite and the full offline suite (results: F report) | Every SQL Server behaviour (13 tests, migrations, backup/restore) |
| Alembic chain and rendered SQL consistent with the models (offline render) | Real notification providers, ClamAV, object storage, key vault |
| Authorization, tenant and branch isolation on SQLite | Load, concurrency on SQL Server, failover |
| SQL Server scratch guard refusals (without connecting) | Real or production data |

## 4. Rules for the team

1. Never point any tool, test or service at `MedMind_Booking_DB`. Use a scratch or integration database.
2. Keep the guards (`app/core/db_target.py`, `migrations/env.py`, `tests/sqlserver/scratch_target.py`,
   `tools/test_guard`). If a guard blocks a step, the configuration is wrong, not the guard.
3. Use synthetic test data only. Do not load real patient records into development databases.
4. Keep secrets out of the repository; `.env.example` holds placeholders only.
5. Regenerate the OpenAPI and inventory after any route change (`docs/LOCAL_SETUP_AND_STARTUP.md` §6).
6. Record SQL Server results only in the log of `docs/SQLSERVER_VALIDATION_HANDOVER.md` §11; statuses move
   to VERIFIED only from that log.
7. Owner decisions (OD-CN-xx) are not engineering choices. Do not implement a default for them without a
   written decision.

## 5. Suggested order of work

1. Set up locally against a scratch database (§1).
2. SQL Server validation by the DBA (handover H), in parallel with frontend integration.
3. Frontend and component integration with the checklist, one copy per component.
4. Owner decisions in the order of `REMAINING_INTEGRATION_DEPENDENCIES.md` §2, each followed by its
   implementation and tests.
5. Infrastructure items (§4 of the same file) before any pilot.
