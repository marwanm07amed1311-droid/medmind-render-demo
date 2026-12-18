# Remaining integration dependencies

What the code does **not** yet provide, and who has to supply it. Nothing here is a defect in the
delivered code; each item is waiting on an owner decision, an external contract, infrastructure, or
SQL Server validation. Decision IDs refer to `docs/clinical_network/OWNER_DECISIONS_REQUIRED.md`;
defect IDs refer to `docs/clinical_network/closure_2026-11-21/E_DEFECT_REGISTER.md`.

## 1. SQL Server validation (blocks production use)

| Item | Status | Next step |
|---|---|---|
| Alembic `g1b7d4c9e2a8 → o8c0e2a4b6d7` on SQL Server | NOT EXECUTED | `docs/SQLSERVER_VALIDATION_HANDOVER.md` §3–7 on an approved scratch copy (OD-CN-16) |
| 13 SQL Server tests (concurrency, triggers, filtered indexes, trusted constraints, tenant FKs) | NOT EXECUTED | §8 |
| Downgrade refusals and reversibility | NOT EXECUTED | §9 |
| Backup/restore + audit-chain verification | NOT EXECUTED | §10 |

Offline tests run on SQLite and cannot prove SQL Server locking (`UPDLOCK`/`READPAST`/`sp_getapplock`),
trigger behaviour or constraint trust.

## 2. Owner and policy decisions

| Area | Decision | Effect on integrators today |
|---|---|---|
| Doctors' / lab staff's National-ID lookup scope | NC-1, OD-CN-13 | Existing provider-wide lookup unchanged |
| Receptionist branch scope | NC-2 (PARTIAL), OD-CN-01 | `STAFF_BRANCH_SCOPE_MODE=legacy_unassigned` keeps provider-wide reads for staff without assignments |
| Phone visibility per role | NC-5, OD-CN-14 | Legacy endpoints still return full phones where they did before |
| Explicit branch registration before booking | NC-7, OD-CN-15 | Booking still auto-creates the branch registration |
| Break-glass scope and the 404/201 probe | D-28, OD-CN-05 | Behaviour preserved; see the register |
| Performing branch on lab/radiology orders | D-31, OD-CN-18 | Lab staff see the provider's diagnostic work across branches; no schema change made |
| Staff access to emergency contacts | OD-CN-21 | Patient self-service only; no staff endpoint |
| Appointment types on bookings | OD-CN-22 | `/api/v1/appointment-types` is manage/list only; booking requests have no type field |
| MFA mandatory date | OD-CN-02 | `MFA_ENFORCEMENT=enrolled` |
| Portal identity proofing | OD-CN-03 | OTP does not mark identity verified by default |
| Retention / legal review | OD-CN-11 | Policies stay `pending_legal_review` |
| Synthetic dataset for clinical tables | D-26, OD-CN-23 | Dataset unchanged; clinical tables tested with in-memory fixtures |
| FHIR result matching across revisions | D-34, OD-CN-24 | Amended results get new Observation ids |

## 3. External contracts

| Consumer / provider | What is needed |
|---|---|
| Frontend (staff, portal) | Adopt the contract in `docs/openapi_full.json`. Additive closure fields: `reason_code` on staff cancel; `cancellation_reason_code` in the cancel response |
| Voice gateway / MCP / AI agent | Service tokens and tenant lists (`INTEGRATION_HANDOFF.md` §2, `python -m app.core.preflight`). Any change to booking or diagnostic-attachment contracts needs their sign-off |
| AI diagnostics pipeline | Legacy persistence routes now require the staff caller to pass the authorization engine for the attachment's patient (D-33). The pipeline must call them with a staff token of a member who has a care relationship (or lab processing role) for that patient |
| Notification providers | Webhook receivers per channel (`NOTIFICATION_CHANNEL_WEBHOOKS`) and the signing secret; inbound delivery callbacks use `INBOUND_WEBHOOK_SECRETS` |
| Push notifications | Device-token registry and provider (OD-CN-19): preference is stored, nothing is dispatched |
| FHIR clients | Read-only R4 subset; no external validator run |

## 4. Infrastructure

| Item | Current state |
|---|---|
| Document storage | Local private directory only (`STORAGE_BACKEND=local`, `MEDICAL_STORAGE_DIR`); object store not implemented (OD-CN-08) |
| Key management | Keys come from settings; no key vault (OD-CN-08) |
| Malware scanning | Needs a ClamAV `clamd` deployment (`MALWARE_SCAN_MODE=clamd`, OD-CN-09) |
| Worker process | Must be deployed next to the API (`python -m app.workers.run`) |
| TLS, reverse proxy, log shipping | Not part of this repository |
| ML runtime | `torch` and `sentence_transformers` and the embedding models are needed at API startup (RAG warm-up) |

## 5. Known engineering follow-ups (not blocking)

- Repository layer: assessed, deliberately not refactored (closure report C §5).
- `README.md` at the repository root describes milestone 1. The current entry points are this folder's guides.
- The full offline suite still shows environment-caused failures (offline guard, held-out data, ML
  packages); see the final test report F.
