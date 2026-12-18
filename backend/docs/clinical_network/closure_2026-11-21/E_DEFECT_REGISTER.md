# E. Defect register — engineering closure 21 Nov 2026

35 defects (IDs unchanged from `audit_2026-11-21/C_DEFECT_REGISTER`) and 4 open non-conformances.
Categories: 1 Safe code fix; 2 Additive improvement; 3 Owner decision; 4 Clinical/business policy decision; 5 External contract; 6 Infrastructure; 7 Must remain for SQL Server validation.

## Dispositions decided in the closure

| ID | Severity | Audit status | Category | Disposition | Closure status | Evidence |
|---|---|---|---|---|---|---|
| D-18 | High (SQL Server only) | FIXED in migration; NOT EXECUTED on SQL Server | 7 Must remain for SQL Server validation | Unchanged; only SQL Server can prove the ALTER sequence. | FIXED in migration; NOT EXECUTED on SQL Server | NOT EXECUTED on SQL Server |
| D-26 | Low | OPEN (documented) | 3 Owner decision; 4 Clinical/business policy decision | Extending the registered synthetic dataset changes a pinned, registered artefact and needs rules for synthetic clinical content. Clinical tables are excluded by design (test_clinical_tables_are_not_generated). The new domains are covered by in-memory synthetic fixtures. Owner/data-governance decision OD-CN-23. | OPEN (owner decision OD-CN-23) | tests/test_synthetic_schema_dataset.py unchanged in intent; head assertion updated to o8c0e2a4b6d7 |
| D-27 | Low | OPEN (accepted design, documented) | 1 Safe code fix | Download tokens now carry the session id and token id; open_token re-authorizes the actor (patient session active and identity verified, portal access rule; staff membership active and engine/report access). Any failure answers 404 LINK_INVALID. Token lifetime unchanged. | FIXED (offline) | PASSED offline: tests/clinical_network/test_closure_2026_11_21.py::test_d27_a_patient_link_dies_with_the_session, ::test_d27_a_staff_link_dies_with_the_membership, ::test_d27_a_patient_link_dies_when_identity_is_withdrawn (mutation-checked: fail without the fix) |
| D-28 | Low | OPEN (documented) | 4 Clinical/business policy decision | Behaviour preserved as instructed. The 404/201 difference depends on the emergency scope (OD-CN-05); changing it before that decision would change break-glass semantics. | OPEN (policy decision OD-CN-05; behaviour preserved) | Existing break-glass tests unchanged and passing |
| D-30 | Medium (safety) | FIXED | 7 Must remain for SQL Server validation | Guard unchanged; now also tested offline (refusals before any engine is created). | FIXED (offline guard tests); SQL Server run NOT EXECUTED | PASSED offline: tests/clinical_network/test_closure_2026_11_21.py::test_the_sql_server_scratch_guard_refuses_before_connecting (5 cases) |
| D-31 | Medium | OPEN (BLOCKED: workflow/schema decision) | 3 Owner decision; 4 Clinical/business policy decision | Not implemented: a performing-branch column and the rule for setting it are an owner/workflow decision (OD-CN-18). No data-model change made. | OPEN (BLOCKED: owner decision OD-CN-18) | — |
| D-32 | Low | OPEN (documented) | 1 Safe code fix | staff_access_session(): a production AuthRepository without a SQLAlchemy session raises instead of silently skipping revocation. Test doubles keep working. | FIXED (offline) | PASSED offline: tests/clinical_network/test_closure_2026_11_21.py::test_d32_the_production_repository_must_carry_a_session; p01::test_logout_revokes_the_access_token still PASSED |
| D-34 | Low | OPEN (documented) | 4 Clinical/business policy decision | No reliable rule exists to match a result across revisions (results can be re-ordered or renamed). Inventing one could link different analytes. Clinical/FHIR decision OD-CN-24. | OPEN (clinical/FHIR decision OD-CN-24) | DiagnosticReport ids stable with meta.versionId (acceptance 14) |
| D-33 | Medium | OPEN (PARTIAL by design) | 1 Safe code fix; 5 External contract | DiagnosticResultWriteAuthorizer: the pathology/radiology persistence routes run engine.require (REPORT category, purpose lab_processing for lab staff, treatment otherwise) for the attachment's patient before any write. The AI chat path (service identity) is unchanged. Contract note for the AI pipeline owner: callers without a care relationship are now refused. | FIXED (offline) | PASSED offline: tests/clinical_network/test_closure_2026_11_21.py::test_d33_result_writes_go_through_the_engine, ::test_d33_adapters_authorize_before_writing_and_routes_bind_the_authorizer (mutation-checked) |

## Non-conformances

| NC | Non-conformance | Category | Status | Reason |
|---|---|---|---|---|
| NC-1 | Doctors/lab staff provider-wide National-ID lookup | 3 Owner decision; 4 Clinical/business policy decision | BLOCKED (owner decision OD-CN-13) | 'Own patients' / 'diagnostic patients' definitions not given; not invented. |
| NC-2 | Receptionist limited to assigned branches | 3 Owner decision | PARTIAL (OD-CN-01, OQ-B2, D-31) | Directory and appointment reads scoped; transition mode and NID lookup scope are owner decisions. |
| NC-5 | Phone masked/minimized | 3 Owner decision; 4 Clinical/business policy decision | BLOCKED (owner decision OD-CN-14) | Visibility per role not given; new tables store phones encrypted and masked. |
| NC-7 | Booking must not create a branch registration | 3 Owner decision; 5 External contract | BLOCKED (owner decision OD-CN-15) | Needs explicit branch registration first; would change booking contracts of portal, staff UI and voice/MCP. |

## Every defect

| ID | Severity | Audit status | Closure status |
|---|---|---|---|
| D-01 | High | FIXED | FIXED |
| D-02 | High | FIXED | FIXED |
| D-03 | Low | FIXED | FIXED |
| D-04 | Medium | FIXED | FIXED |
| D-05 | Low | FIXED | FIXED |
| D-06 | Medium | FIXED | FIXED |
| D-07 | Medium | FIXED | FIXED |
| D-08 | Medium | FIXED | FIXED |
| D-09 | Medium | FIXED | FIXED |
| D-10 | Medium | FIXED | FIXED |
| D-11 | Medium | FIXED (offline) | FIXED (offline) |
| D-12 | Medium | FIXED | FIXED |
| D-13 | High | FIXED (offline); SQL Server NOT EXECUTED | FIXED (offline); SQL Server NOT EXECUTED |
| D-14 | High | FIXED (offline); SQL Server NOT EXECUTED | FIXED (offline); SQL Server NOT EXECUTED |
| D-15 | Medium | FIXED | FIXED |
| D-16 | Medium | FIXED (offline); SQL Server NOT EXECUTED | FIXED (offline); SQL Server NOT EXECUTED |
| D-17 | Low | FIXED | FIXED |
| D-18 | High (SQL Server only) | FIXED in migration; NOT EXECUTED on SQL Server | FIXED in migration; NOT EXECUTED on SQL Server |
| D-19 | Low | FIXED | FIXED |
| D-20 | Medium | FIXED | FIXED |
| D-21 | Low | FIXED | FIXED |
| D-22 | Low | FIXED | FIXED |
| D-23 | Medium | FIXED | FIXED |
| D-24 | Medium (test evidence) | FIXED | FIXED |
| D-25 | Low (documentation) | FIXED | FIXED |
| D-26 | Low | OPEN (documented) | OPEN (owner decision OD-CN-23) |
| D-27 | Low | OPEN (accepted design, documented) | FIXED (offline) |
| D-28 | Low | OPEN (documented) | OPEN (policy decision OD-CN-05; behaviour preserved) |
| D-29 | — | NOT A DEFECT | NOT A DEFECT |
| D-30 | Medium (safety) | FIXED | FIXED (offline guard tests); SQL Server run NOT EXECUTED |
| D-31 | Medium | OPEN (BLOCKED: workflow/schema decision) | OPEN (BLOCKED: owner decision OD-CN-18) |
| D-32 | Low | OPEN (documented) | FIXED (offline) |
| D-34 | Low | OPEN (documented) | OPEN (clinical/FHIR decision OD-CN-24) |
| D-35 | Low | FIXED | FIXED |
| D-33 | Medium | OPEN (PARTIAL by design) | FIXED (offline) |

Still open after the closure: D-26, D-28, D-31, D-34. None of them is a safe code fix without a decision.
