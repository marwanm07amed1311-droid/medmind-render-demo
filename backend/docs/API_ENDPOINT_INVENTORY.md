# API endpoint inventory (generated)

Generated from `docs/openapi_full.json` by `scripts/docs/generate_api_inventory.py`. 238 operations.
Token types: none: 36, patient: 26, platform admin: 14, service: 22, staff: 130, staff (token decoded in route): 1, staff or patient: 9.
Do not edit by hand; regenerate after route changes. The authoritative schema of every request and
response is the OpenAPI document itself.

| Method | Path | Tag | Token | X-Tenant-ID | Idempotency-Key | Paging | Summary |
|---|---|---|---|---|---|---|---|
| GET | / | root | none |  |  |  | Root |
| DELETE | /api/v1/access-grants/{grant_id} | identity and access | staff | yes |  |  | Revoke Access Grant |
| POST | /api/v1/admin/doctors | admin catalog | staff | yes | yes |  | Create Doctor |
| PATCH | /api/v1/admin/doctors/{doctor_id} | admin catalog | staff | yes |  |  | Update Doctor |
| POST | /api/v1/admin/doctors/{doctor_id}/resubmit | admin catalog | staff | yes |  |  | Resubmit Doctor Verification |
| POST | /api/v1/admin/doctors/{doctor_id}/verification | admin catalog | staff | yes |  |  | Decide Doctor Verification |
| POST | /api/v1/admin/providers | admin providers | platform admin |  |  |  | Create Provider |
| GET | /api/v1/admin/providers | admin providers | platform admin |  |  | limit,offset | List Providers |
| GET | /api/v1/admin/providers/{provider_id} | admin providers | platform admin |  |  |  | Get Provider |
| PATCH | /api/v1/admin/providers/{provider_id} | admin providers | platform admin |  |  |  | Update Provider |
| POST | /api/v1/admin/providers/{provider_id}/activate | admin providers | platform admin |  |  |  | Activate Provider |
| POST | /api/v1/admin/providers/{provider_id}/admins | admin providers | platform admin |  |  |  | Add Provider Admin |
| POST | /api/v1/admin/providers/{provider_id}/branches | admin providers | platform admin |  |  |  | Create Provider Branch |
| POST | /api/v1/admin/providers/{provider_id}/invitations | identity and access | platform admin |  |  |  | Invite Provider Admin |
| POST | /api/v1/admin/providers/{provider_id}/suspend | admin providers | platform admin |  |  |  | Suspend Provider |
| POST | /api/v1/admin/services | admin catalog | staff | yes | yes |  | Create Service |
| POST | /api/v1/admin/working-hours | admin working hours | staff | yes |  |  | Create Working Hour |
| GET | /api/v1/admin/working-hours | admin working hours | none | yes |  |  | List Working Hours |
| POST | /api/v1/admin/working-hours/generate-slots | admin working hours | staff | yes |  |  | Generate Slots |
| POST | /api/v1/ai/chat | ai | service | yes |  |  | Chat |
| POST | /api/v1/ai/sessions | ai | service | yes |  |  | Create Chat Session |
| POST | /api/v1/ai/sessions/close | ai | service | yes |  |  | Close Chat Session |
| POST | /api/v1/ai/voice/session | ai | service | yes |  |  | Create Voice Session |
| GET | /api/v1/analytics/appointments | ops | staff | yes |  |  | Appointment Analytics |
| GET | /api/v1/analytics/booking-success | ops | staff | yes |  |  | Booking Success |
| GET | /api/v1/analytics/latency | operations | staff | yes |  |  | Latency |
| GET | /api/v1/appointment-cancellation-reasons | clinical depth and SOAP | staff | yes |  |  | List Cancellation Reasons |
| GET | /api/v1/appointment-types | clinical depth and SOAP | staff | yes |  |  | List Appointment Types |
| POST | /api/v1/appointment-types | clinical depth and SOAP | staff | yes |  |  | Create Appointment Type |
| POST | /api/v1/appointments | appointments | service | yes | yes |  | Create Appointment |
| GET | /api/v1/appointments | appointments | staff | yes |  | limit | List Appointments For Patient |
| POST | /api/v1/appointments/lookup | appointments | service | yes |  |  | Lookup Appointment |
| GET | /api/v1/appointments/patient/{patient_id} | appointments | staff | yes |  | limit | Get Patient Appointments |
| GET | /api/v1/appointments/reference/{appointment_reference} | appointments | staff | yes |  |  | Get Appointment By Reference |
| POST | /api/v1/appointments/search-by-national-id | appointments | service | yes |  |  | Search Appointments By National Id |
| GET | /api/v1/appointments/{appointment_reference} | appointments | staff | yes |  |  | Get Appointment By Reference |
| POST | /api/v1/appointments/{appointment_reference}/cancel | appointments | service | yes | yes |  | Cancel Appointment |
| POST | /api/v1/appointments/{appointment_reference}/confirm | appointments | service | yes |  |  | Confirm Appointment |
| POST | /api/v1/appointments/{appointment_reference}/reschedule | appointments | service | yes | yes |  | Reschedule Appointment |
| GET | /api/v1/audit-events | ops | staff | yes |  | limit | List Audit Events |
| POST | /api/v1/auth/login | auth | none | yes |  |  | Login Staff |
| POST | /api/v1/auth/logout | auth | staff (token decoded in route) |  |  |  | Logout Staff |
| GET | /api/v1/auth/me | auth | staff | yes |  |  | Get Current Staff Profile |
| POST | /api/v1/auth/mfa/totp/confirm | auth | staff |  |  |  | Confirm Totp |
| POST | /api/v1/auth/mfa/totp/enroll | auth | staff |  |  |  | Enroll Totp |
| POST | /api/v1/auth/mfa/verify | auth | none | yes |  |  | Verify Mfa |
| POST | /api/v1/auth/refresh | auth | none |  |  |  | Refresh Staff Tokens |
| GET | /api/v1/branches | catalog | none | yes |  |  | List Branches |
| POST | /api/v1/break-glass | identity and access | staff | yes |  |  | Start Break Glass |
| GET | /api/v1/break-glass/reviews | identity and access | staff | yes |  |  | Pending Break Glass Reviews |
| POST | /api/v1/break-glass/{event_id}/end | identity and access | staff | yes |  |  | End Break Glass |
| POST | /api/v1/break-glass/{event_id}/review | identity and access | staff | yes |  |  | Review Break Glass |
| POST | /api/v1/clinical-notes/{note_id}/release | clinical depth and SOAP | staff | yes |  |  | Release Note |
| POST | /api/v1/clinical-notes/{note_id}/review | clinical depth and SOAP | staff | yes |  |  | Review Note |
| GET | /api/v1/compliance/data-requests | compliance and integrations | staff | yes |  |  | Provider Data Requests |
| POST | /api/v1/compliance/data-requests/{request_id}/status | compliance and integrations | staff | yes |  |  | Resolve Data Request |
| GET | /api/v1/compliance/retention-policies | compliance and integrations | platform admin |  |  |  | List Retention Policies |
| POST | /api/v1/compliance/retention-policies | compliance and integrations | platform admin |  |  |  | Create Retention Policy |
| POST | /api/v1/compliance/retention-policies/{policy_id}/legal-review | compliance and integrations | platform admin |  |  |  | Legal Review |
| POST | /api/v1/compliance/retention/evaluate | compliance and integrations | platform admin |  |  |  | Run Retention |
| POST | /api/v1/consultations | clinical depth and SOAP | staff | yes |  |  | Open Consultation |
| POST | /api/v1/consultations/{consultation_id}/generate-soap | clinical depth and SOAP | staff | yes |  |  | Generate Soap |
| POST | /api/v1/consultations/{consultation_id}/transcript | clinical depth and SOAP | staff | yes |  |  | Ingest Transcript |
| POST | /api/v1/conversations | conversations | service | yes |  |  | Register Conversation |
| GET | /api/v1/conversations/{conversation_id} | conversations | service | yes |  |  | Get Conversation |
| POST | /api/v1/conversations/{conversation_id}/escalate | conversations | service | yes |  |  | Escalate Conversation |
| GET | /api/v1/departments | catalog | none | yes |  |  | List Departments |
| GET | /api/v1/departments/{department_id}/specialties | catalog | none | yes |  |  | List Department Specialties |
| POST | /api/v1/departments/{department_id}/specialties | catalog | staff | yes |  |  | Link Department Specialty |
| GET | /api/v1/diagnostic-reports/{report_id} | diagnostic reports | staff | yes |  |  | Get Report |
| POST | /api/v1/diagnostic-reports/{report_id}/ai-review | diagnostic reports | staff | yes |  |  | Ai Review |
| POST | /api/v1/diagnostic-reports/{report_id}/amend | diagnostic reports | staff | yes |  |  | Amend Report |
| POST | /api/v1/diagnostic-reports/{report_id}/documents | diagnostic reports | staff | yes |  |  | Upload Document |
| POST | /api/v1/diagnostic-reports/{report_id}/release | diagnostic reports | staff | yes |  |  | Release Report |
| POST | /api/v1/diagnostic-reports/{report_id}/review | diagnostic reports | staff | yes |  |  | Review Report |
| GET | /api/v1/diagnostic-reports/{report_id}/revisions | diagnostic reports | staff | yes |  |  | List Revisions |
| POST | /api/v1/diagnostic-reports/{report_id}/submit | diagnostic reports | staff | yes |  |  | Submit Report |
| POST | /api/v1/diagnostics/attachments | diagnostics | service | yes |  |  | Upload Diagnostic Attachment |
| GET | /api/v1/diagnostics/jobs/{attachment_id} | diagnostic reports | staff | yes |  |  | Diagnostic Job |
| POST | /api/v1/diagnostics/pathology-results | diagnostics | staff | yes |  |  | Persist Pathology Results |
| POST | /api/v1/diagnostics/radiology-results | diagnostics | staff | yes |  |  | Persist Radiology Results |
| GET | /api/v1/doctors | catalog | none | yes |  |  | List Doctors |
| GET | /api/v1/doctors/{doctor_id}/availability | catalog | none | yes |  | limit | Get Doctor Availability |
| GET | /api/v1/doctors/{doctor_id}/specialties | compliance and integrations | staff | yes |  |  | Get Doctor Specialties |
| PUT | /api/v1/doctors/{doctor_id}/specialties | compliance and integrations | staff | yes |  |  | Put Doctor Specialties |
| POST | /api/v1/encounters/{encounter_id}/participants | clinical depth and SOAP | staff | yes |  |  | Add Participant |
| GET | /api/v1/fhir/AllergyIntolerance | FHIR R4 | staff or patient |  |  | _count,_offset | Search Allergyintolerance |
| GET | /api/v1/fhir/Condition | FHIR R4 | staff or patient |  |  | _count,_offset | Search Condition |
| GET | /api/v1/fhir/DiagnosticReport | FHIR R4 | staff or patient |  |  | _count,_offset | Search Diagnosticreport |
| GET | /api/v1/fhir/DocumentReference | FHIR R4 | staff or patient |  |  | _count,_offset | Search Documentreference |
| GET | /api/v1/fhir/Encounter/{encounter_id} | FHIR R4 | staff or patient |  |  |  | Read Encounter |
| GET | /api/v1/fhir/MedicationRequest | FHIR R4 | staff or patient |  |  | _count,_offset | Search Medicationrequest |
| GET | /api/v1/fhir/Observation | FHIR R4 | staff or patient |  |  | _count,_offset | Search Observation |
| GET | /api/v1/fhir/Patient/{patient_id} | FHIR R4 | staff or patient |  |  |  | Read Patient |
| GET | /api/v1/fhir/Specimen | FHIR R4 | staff or patient |  |  | _count,_offset | Search Specimen |
| GET | /api/v1/fhir/metadata | FHIR R4 | none |  |  |  | Metadata |
| GET | /api/v1/files/{token} | diagnostic reports | none |  |  |  | Download File |
| GET | /api/v1/health | health | none |  |  |  | Readiness |
| POST | /api/v1/integrations/external-systems | compliance and integrations | staff | yes |  |  | Create External System |
| GET | /api/v1/integrations/external-systems | compliance and integrations | staff | yes |  |  | List External Systems |
| POST | /api/v1/integrations/external-systems/{system_id}/credentials | compliance and integrations | staff | yes |  |  | Add Credential |
| POST | /api/v1/integrations/external-systems/{system_id}/identifiers | compliance and integrations | staff | yes |  |  | Add Identifier |
| POST | /api/v1/invitations/accept | identity and access | none |  |  |  | Accept Invitation |
| GET | /api/v1/lab-orders | clinical orders and referrals | staff | yes |  |  | List Lab Orders |
| GET | /api/v1/lab-orders/{order_id} | clinical orders and referrals | staff | yes |  |  | Get Lab Order |
| POST | /api/v1/lab-orders/{order_id}/collect | clinical orders and referrals | staff | yes |  |  | Collect Specimen |
| PUT | /api/v1/lab-orders/{order_id}/external-accession | clinical orders and referrals | staff | yes |  |  | Set External Accession |
| POST | /api/v1/lab-results | clinical orders and referrals | staff | yes |  |  | Enter Lab Results |
| GET | /api/v1/medical-documents/{document_id}/download-url | diagnostic reports | staff | yes |  |  | Staff Download Url |
| POST | /api/v1/medical-documents/{document_id}/resolve-quarantine | diagnostic reports | staff | yes |  |  | Resolve Quarantine |
| POST | /api/v1/medical-reports/{note_id}/release | clinical depth and SOAP | staff | yes |  |  | Release Medical Report |
| POST | /api/v1/medication-orders/{order_id}/decision | clinical depth and SOAP | staff | yes |  |  | Medication Decision |
| POST | /api/v1/notifications/{notification_id}/read | patient portal | patient |  |  |  | Mark Read |
| GET | /api/v1/ops/audit-chain/verify | operations | staff | yes |  |  | Audit Chain |
| GET | /api/v1/ops/dead-letters | operations | staff | yes |  |  | Dead Letters |
| GET | /api/v1/ops/metrics | operations | staff | yes |  |  | Metrics |
| POST | /api/v1/ops/notifications/{job_id}/requeue | operations | staff | yes |  |  | Requeue |
| GET | /api/v1/ops/queues | operations | staff | yes |  |  | Queues |
| POST | /api/v1/outbound-calls | outbound calls | staff | yes | yes |  | Create Outbound Call |
| POST | /api/v1/outbound-calls/claim | outbound calls | service | yes |  |  | Claim Outbound Calls |
| POST | /api/v1/outbound-calls/events | outbound calls | service | yes |  |  | Receive Outbound Call Event |
| GET | /api/v1/outbound-calls/{call_id} | outbound calls | staff | yes |  |  | Get Outbound Call |
| POST | /api/v1/outbound-calls/{call_id}/cancel | outbound calls | staff | yes |  |  | Cancel Outbound Call |
| POST | /api/v1/patient-auth/login | patient portal auth | none |  |  |  | Login |
| POST | /api/v1/patient-auth/logout | patient portal auth | patient |  |  |  | Logout |
| POST | /api/v1/patient-auth/password-reset/confirm | patient portal auth | none |  |  |  | Password Reset Confirm |
| POST | /api/v1/patient-auth/password-reset/request | patient portal auth | none |  |  |  | Password Reset Request |
| POST | /api/v1/patient-auth/refresh | patient portal auth | none |  |  |  | Refresh |
| POST | /api/v1/patient-auth/register | patient portal auth | none |  |  |  | Register |
| POST | /api/v1/patient-auth/verify | patient portal auth | none |  |  |  | Verify |
| POST | /api/v1/patient-identity/verify | patients | service | yes |  |  | Verify Patient Identity |
| POST | /api/v1/patients | patients | service | yes |  |  | Resolve Patient |
| GET | /api/v1/patients | patients | staff | yes |  | limit,offset | List Patients |
| POST | /api/v1/patients/lookup | patients | service | yes |  |  | Lookup Patient |
| GET | /api/v1/patients/me | patient portal | patient |  |  |  | Me |
| GET | /api/v1/patients/me/access-grants | patient portal | patient |  |  |  | My Grants |
| POST | /api/v1/patients/me/access-grants | patient portal | patient |  |  |  | Create My Grant |
| DELETE | /api/v1/patients/me/access-grants/{grant_id} | patient portal | patient |  |  |  | Revoke My Grant |
| GET | /api/v1/patients/me/consents | patient portal | patient |  |  |  | My Consents |
| PUT | /api/v1/patients/me/consents | patient portal | patient |  |  |  | Set My Consent |
| GET | /api/v1/patients/me/contacts | patient portal | patient |  |  |  | Contacts |
| POST | /api/v1/patients/me/contacts | patient portal | patient |  |  |  | Add Contact |
| POST | /api/v1/patients/me/contacts/{contact_id}/verify | patient portal | patient |  |  |  | Verify Contact |
| GET | /api/v1/patients/me/data-requests | compliance and integrations | patient |  |  |  | My Data Requests |
| POST | /api/v1/patients/me/data-requests | compliance and integrations | patient |  |  |  | Create Data Request |
| GET | /api/v1/patients/me/emergency-contacts | patient portal | patient |  |  |  | List Emergency Contacts |
| POST | /api/v1/patients/me/emergency-contacts | patient portal | patient |  |  |  | Add Emergency Contact |
| DELETE | /api/v1/patients/me/emergency-contacts/{contact_id} | patient portal | patient |  |  |  | Remove Emergency Contact |
| GET | /api/v1/patients/me/export | compliance and integrations | patient |  |  |  | Export My Data |
| GET | /api/v1/patients/me/notes/{note_id} | patient portal | patient |  |  |  | Released Note |
| GET | /api/v1/patients/me/notification-preferences | patient portal | patient |  |  |  | Get Preferences |
| PATCH | /api/v1/patients/me/notification-preferences | patient portal | patient |  |  |  | Patch Preferences |
| GET | /api/v1/patients/me/notifications | patient portal | patient |  |  | limit | Notifications |
| GET | /api/v1/patients/me/reports | patient portal | patient |  |  |  | Reports |
| GET | /api/v1/patients/me/reports/{report_id} | patient portal | patient |  |  |  | Report |
| GET | /api/v1/patients/me/reports/{report_id}/documents/{document_id}/download-url | patient portal | patient |  |  |  | Report Document Url |
| GET | /api/v1/patients/me/services/{event_id} | patient portal | patient |  |  |  | Service Event |
| GET | /api/v1/patients/me/timeline | patient portal | patient |  |  | limit,offset | Timeline |
| POST | /api/v1/patients/resolve | patients | service | yes |  |  | Resolve Patient |
| POST | /api/v1/patients/{patient_id}/access-grants | identity and access | staff | yes |  |  | Create Access Grant |
| GET | /api/v1/patients/{patient_id}/access-grants | identity and access | staff | yes |  |  | List Access Grants |
| PATCH | /api/v1/patients/{patient_id}/profile | patients | service | yes |  |  | Update Patient Profile |
| GET | /api/v1/permissions | identity and access | staff | yes |  |  | List Permissions |
| POST | /api/v1/post-call/booking-confirmation | post-call | service | yes |  |  | Booking Confirmation Post Call |
| POST | /api/v1/provider-relationships | provider relationships | staff | yes |  |  | Create Provider Relationship |
| GET | /api/v1/provider-relationships | provider relationships | staff | yes |  |  | List Provider Relationships |
| GET | /api/v1/provider-settings | compliance and integrations | staff | yes |  |  | List Settings |
| PUT | /api/v1/provider-settings/{key} | compliance and integrations | staff | yes |  |  | Put Setting |
| GET | /api/v1/providers | public-catalog | none |  |  |  | List Public Providers |
| GET | /api/v1/providers/current | catalog | none | yes |  |  | Get Current Provider |
| GET | /api/v1/providers/{owner_provider_id}/shared-records/{patient_id} | diagnostic reports | staff | yes |  |  | Shared Records |
| GET | /api/v1/providers/{provider_id}/branches | public-catalog | none |  |  |  | List Public Provider Branches |
| GET | /api/v1/public/providers | public-catalog | none |  |  |  | List Public Providers |
| GET | /api/v1/public/providers/{provider_id}/branches | public-catalog | none |  |  |  | List Public Provider Branches |
| POST | /api/v1/radiology-orders/{order_id}/studies | clinical orders and referrals | staff | yes |  |  | Register Study |
| POST | /api/v1/radiology-results | clinical orders and referrals | staff | yes |  |  | Enter Radiology Report |
| GET | /api/v1/ready | health | none |  |  |  | Readiness |
| POST | /api/v1/referrals | clinical orders and referrals | staff | yes |  |  | Create Referral |
| GET | /api/v1/referrals | clinical orders and referrals | staff | yes |  |  | List Referrals |
| GET | /api/v1/referrals/{referral_id} | clinical orders and referrals | staff | yes |  |  | Get Referral |
| POST | /api/v1/referrals/{referral_id}/accept | clinical orders and referrals | staff | yes |  |  | Accept Referral |
| POST | /api/v1/referrals/{referral_id}/reject | clinical orders and referrals | staff | yes |  |  | Reject Referral |
| DELETE | /api/v1/role-assignments/{assignment_id} | identity and access | staff | yes |  |  | Revoke Role |
| GET | /api/v1/roles | identity and access | staff | yes |  |  | List Roles |
| GET | /api/v1/search/availability | search | none |  |  | limit | Search Availability |
| GET | /api/v1/search/doctors | search | none |  |  | limit | Search Doctors |
| GET | /api/v1/search/providers | search | none |  |  | limit | Search Providers |
| POST | /api/v1/service-agreements | clinical orders and referrals | staff | yes |  |  | Create Agreement |
| GET | /api/v1/service-agreements | clinical orders and referrals | staff | yes |  |  | List Agreements |
| POST | /api/v1/service-agreements/{agreement_id}/status | clinical orders and referrals | staff | yes |  |  | Change Agreement |
| GET | /api/v1/service-catalog | clinical orders and referrals | staff | yes |  |  | List Catalog |
| POST | /api/v1/service-catalog | clinical orders and referrals | platform admin |  |  |  | Create Catalog Entry |
| POST | /api/v1/service-requests | clinical orders and referrals | staff | yes |  |  | Create Service Request |
| GET | /api/v1/services | catalog | none | yes |  |  | List Services |
| GET | /api/v1/slots | catalog | none | yes |  | limit | List Slots |
| POST | /api/v1/soap-drafts/{draft_id}/decision | clinical depth and SOAP | staff | yes |  |  | Decide Soap |
| GET | /api/v1/soap-drafts/{draft_id}/evidence | clinical depth and SOAP | staff | yes |  |  | Soap Evidence |
| POST | /api/v1/soap-drafts/{draft_id}/submit | clinical depth and SOAP | staff | yes |  |  | Submit Soap |
| GET | /api/v1/specialties | catalog | none | yes |  |  | List Specialties |
| POST | /api/v1/staff/appointments | staff appointments | staff | yes | yes |  | Create Staff Appointment |
| POST | /api/v1/staff/appointments/{appointment_reference}/cancel | staff appointments | staff | yes | yes |  | Cancel Staff Appointment |
| POST | /api/v1/staff/appointments/{appointment_reference}/reschedule | staff appointments | staff | yes | yes |  | Reschedule Staff Appointment |
| POST | /api/v1/staff/invitations | identity and access | staff | yes |  |  | Invite Staff |
| DELETE | /api/v1/staff/invitations/{invitation_id} | identity and access | staff | yes |  |  | Revoke Invitation |
| PUT | /api/v1/staff/memberships/{membership_id}/branches | identity and access | staff | yes |  |  | Set Branches |
| POST | /api/v1/staff/patients/lookup | staff patients | staff | yes |  |  | Lookup Patient For Staff |
| PUT | /api/v1/staff/patients/{patient_id}/call-consent | patient consent | staff | yes |  |  | Set Call Consent |
| GET | /api/v1/staff/patients/{patient_id}/call-consent | patient consent | staff | yes |  |  | Get Call Consent |
| GET | /api/v1/staff/patients/{patient_id}/clinical-notes | staff patient records | staff | yes |  | limit,offset | List Clinical Notes |
| POST | /api/v1/staff/patients/{patient_id}/clinical-notes | staff patient records | staff | yes |  |  | Create Clinical Note |
| GET | /api/v1/staff/patients/{patient_id}/clinical-notes/{note_id} | staff patient records | staff | yes |  |  | Get Clinical Note |
| POST | /api/v1/staff/patients/{patient_id}/clinical-notes/{note_id}/sign | staff patient records | staff | yes |  |  | Sign Clinical Note |
| PUT | /api/v1/staff/patients/{patient_id}/communication-preferences | patient consent | staff | yes |  |  | Set Communication Preferences |
| GET | /api/v1/staff/patients/{patient_id}/communication-preferences | patient consent | staff | yes |  |  | Get Communication Preferences |
| PUT | /api/v1/staff/patients/{patient_id}/consents/{consent_type} | identity and access | staff | yes |  |  | Set Consent |
| GET | /api/v1/staff/patients/{patient_id}/consents/{consent_type} | identity and access | staff | yes |  |  | Get Consent |
| POST | /api/v1/staff/patients/{patient_id}/diagnoses | clinical depth and SOAP | staff | yes |  |  | Create Diagnoses |
| GET | /api/v1/staff/patients/{patient_id}/diagnoses | clinical depth and SOAP | staff | yes |  |  | List Diagnoses |
| POST | /api/v1/staff/patients/{patient_id}/history-entries | clinical depth and SOAP | staff | yes |  |  | Create History Entries |
| GET | /api/v1/staff/patients/{patient_id}/history-entries | clinical depth and SOAP | staff | yes |  |  | List History Entries |
| GET | /api/v1/staff/patients/{patient_id}/medical-history | staff patient records | staff | yes |  |  | Get Medical History |
| POST | /api/v1/staff/patients/{patient_id}/medication-orders | clinical depth and SOAP | staff | yes |  |  | Create Medication Orders |
| GET | /api/v1/staff/patients/{patient_id}/medication-orders | clinical depth and SOAP | staff | yes |  |  | List Medication Orders |
| POST | /api/v1/staff/patients/{patient_id}/portal-identity/verify | identity and access | staff | yes |  |  | Verify Portal Identity |
| GET | /api/v1/staff/patients/{patient_id}/reports | staff patient records | staff | yes |  | limit,offset | List Reports |
| GET | /api/v1/staff/patients/{patient_id}/reports/lab/{report_id} | staff patient records | staff | yes |  |  | Get Lab Report |
| GET | /api/v1/staff/patients/{patient_id}/reports/radiology/{report_id} | staff patient records | staff | yes |  |  | Get Radiology Report |
| POST | /api/v1/staff/patients/{patient_id}/treatment-plans | clinical depth and SOAP | staff | yes |  |  | Create Treatment Plans |
| GET | /api/v1/staff/patients/{patient_id}/treatment-plans | clinical depth and SOAP | staff | yes |  |  | List Treatment Plans |
| GET | /api/v1/staff/patients/{patient_id}/visits | staff patient records | staff | yes |  | limit,offset | List Visits |
| POST | /api/v1/staff/patients/{patient_id}/vitals | clinical depth and SOAP | staff | yes |  |  | Create Vitals |
| GET | /api/v1/staff/patients/{patient_id}/vitals | clinical depth and SOAP | staff | yes |  |  | List Vitals |
| GET | /api/v1/users | identity and access | staff | yes |  |  | List Users |
| POST | /api/v1/users/{user_id}/role-assignments | identity and access | staff | yes |  |  | Assign Role |
| POST | /api/v1/webhooks/{source} | webhooks | none |  |  |  | Receive Webhook |
| GET | /health | health | none |  |  |  | Readiness |
| GET | /health/live | - | none |  |  |  | Health Live |
| GET | /ready | health | none |  |  |  | Readiness |
