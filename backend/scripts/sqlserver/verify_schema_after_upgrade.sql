/*
  MedMind clinical network: post-upgrade schema verification (audit package F, 21 Nov 2026).
  STATUS: prepared, NOT EXECUTED. Read-only: SELECTs on catalog views only.

  sqlcmd -S <scratch-server> -E -d MedMind_Scratch_WP10 -i verify_schema_after_upgrade.sql -b
  Every row of the final result must say PASS.
*/
:on error exit
SET NOCOUNT ON;
IF UPPER(DB_NAME()) = 'MEDMIND_BOOKING_DB' THROW 50000, 'Refusing the protected production database.', 1;

DECLARE @results TABLE (check_name NVARCHAR(200), outcome NVARCHAR(10), detail NVARCHAR(400));

/* 1. Alembic head */
INSERT INTO @results SELECT N'alembic head = o8c0e2a4b6d7', CASE WHEN EXISTS (SELECT 1 FROM alembic_version WHERE version_num = 'o8c0e2a4b6d7') THEN 'PASS' ELSE 'FAIL' END,
    (SELECT TOP 1 version_num FROM alembic_version);

/* 2. The 72 new tables exist */
DECLARE @expected TABLE (name SYSNAME);
INSERT INTO @expected VALUES
    (N'agent_tool_calls'),
    (N'appointment_cancellation_reasons'),
    (N'appointment_types'),
    (N'background_jobs'),
    (N'break_glass_events'),
    (N'clinical_ai_audit_events'),
    (N'clinical_extractions'),
    (N'clinical_note_reviews'),
    (N'clinical_note_versions'),
    (N'consultation_sessions'),
    (N'consultation_transcripts'),
    (N'conversation_messages'),
    (N'data_access_requests'),
    (N'data_retention_policies'),
    (N'diagnoses'),
    (N'diagnostic_ai_reviews'),
    (N'diagnostic_reports'),
    (N'doctor_specialties'),
    (N'encounter_participants'),
    (N'external_identifiers'),
    (N'external_systems'),
    (N'fhir_resource_mappings'),
    (N'identity_verification_tokens'),
    (N'inbound_voice_calls'),
    (N'inbox_events'),
    (N'integration_credentials'),
    (N'lab_order_items'),
    (N'lab_orders'),
    (N'medical_documents'),
    (N'medical_history_entries'),
    (N'medication_orders'),
    (N'notification_delivery_logs'),
    (N'notification_jobs'),
    (N'notification_templates'),
    (N'outbox_events'),
    (N'patient_accounts'),
    (N'patient_contacts'),
    (N'patient_emergency_contacts'),
    (N'patient_identifiers'),
    (N'patient_identity_verifications'),
    (N'patient_notification_preferences'),
    (N'patient_record_index'),
    (N'permissions'),
    (N'provider_invitations'),
    (N'provider_service_agreement_items'),
    (N'provider_service_agreements'),
    (N'provider_settings'),
    (N'radiology_orders'),
    (N'radiology_studies'),
    (N'record_release_events'),
    (N'referrals'),
    (N'refresh_tokens'),
    (N'report_access_grants'),
    (N'report_reviews'),
    (N'report_revisions'),
    (N'revoked_access_tokens'),
    (N'role_permissions'),
    (N'roles'),
    (N'security_events'),
    (N'service_catalog'),
    (N'service_events'),
    (N'service_requests'),
    (N'soap_note_drafts'),
    (N'specimens'),
    (N'staff_branch_assignments'),
    (N'transcript_segments'),
    (N'treatment_plans'),
    (N'user_mfa_factors'),
    (N'user_role_assignments'),
    (N'user_sessions'),
    (N'vital_signs'),
    (N'webhook_receipts');
INSERT INTO @results SELECT N'72 clinical-network tables present',
    CASE WHEN COUNT(*) = 72 THEN 'PASS' ELSE 'FAIL' END, CONCAT(COUNT(*), N' of 72')
FROM @expected e WHERE OBJECT_ID(N'dbo.' + e.name, N'U') IS NOT NULL;
INSERT INTO @results SELECT N'missing table: ' + e.name, 'FAIL', NULL FROM @expected e WHERE OBJECT_ID(N'dbo.' + e.name, N'U') IS NULL;

/* 3. Constraints trusted and enabled (WITH NOCHECK would void tenant guarantees) */
INSERT INTO @results SELECT N'untrusted/disabled FK: ' + name, 'FAIL', OBJECT_NAME(parent_object_id) FROM sys.foreign_keys WHERE is_not_trusted = 1 OR is_disabled = 1;
INSERT INTO @results SELECT N'untrusted/disabled CHECK: ' + name, 'FAIL', OBJECT_NAME(parent_object_id) FROM sys.check_constraints WHERE is_not_trusted = 1 OR is_disabled = 1;
INSERT INTO @results SELECT N'all FKs and CHECKs trusted', 'PASS', CONCAT((SELECT COUNT(*) FROM sys.foreign_keys), N' FKs, ', (SELECT COUNT(*) FROM sys.check_constraints), N' CHECKs')
WHERE NOT EXISTS (SELECT 1 FROM sys.foreign_keys WHERE is_not_trusted = 1 OR is_disabled = 1)
  AND NOT EXISTS (SELECT 1 FROM sys.check_constraints WHERE is_not_trusted = 1 OR is_disabled = 1);

/* 4. Immutability triggers present and enabled */
DECLARE @triggers TABLE (name SYSNAME);
INSERT INTO @triggers VALUES (N'TR_report_revisions_protect_released'), (N'TR_record_release_events_append_only'),
    (N'TR_clinical_note_versions_append_only'), (N'TR_staff_audit_logs_append_only'), (N'TR_clinical_notes_protect_signed');
INSERT INTO @results SELECT N'trigger ' + t.name,
    CASE WHEN tr.object_id IS NOT NULL AND tr.is_disabled = 0 THEN 'PASS' ELSE 'FAIL' END,
    CASE WHEN tr.object_id IS NULL THEN N'missing' WHEN tr.is_disabled = 1 THEN N'disabled' ELSE N'enabled' END
FROM @triggers t LEFT JOIN sys.triggers tr ON tr.name = t.name;

/* 5. Filtered unique indexes are filtered (NULLs are equal in a UNIQUE constraint on SQL Server) */
DECLARE @filtered TABLE (name SYSNAME);
INSERT INTO @filtered VALUES (N'UX_lab_orders_provider_external_accession'), (N'UX_lab_reports_diagnostic_attachment'),
    (N'UX_record_release_events_report_revision'), (N'UX_record_release_events_note_revision'), (N'UX_background_jobs_dedupe');
INSERT INTO @results SELECT N'filtered unique index ' + f.name,
    CASE WHEN i.is_unique = 1 AND i.has_filter = 1 THEN 'PASS' ELSE 'FAIL' END, i.filter_definition
FROM @filtered f LEFT JOIN sys.indexes i ON i.name = f.name;

/* 6. D-18: the altered column kept its FK and is nullable; staff audit actor columns nullable */
INSERT INTO @results SELECT N'FK_lab_reports_diagnostic_attachment present and trusted',
    CASE WHEN EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = N'FK_lab_reports_diagnostic_attachment' AND is_not_trusted = 0) THEN 'PASS' ELSE 'FAIL' END, NULL;
INSERT INTO @results SELECT N'nullable ' + t.name + N'.' + c.name, CASE WHEN c.is_nullable = 1 THEN 'PASS' ELSE 'FAIL' END, NULL
FROM sys.columns c JOIN sys.tables t ON t.object_id = c.object_id
WHERE (t.name = N'lab_reports' AND c.name = N'diagnostic_attachment_id') OR (t.name = N'staff_audit_logs' AND c.name IN (N'user_id', N'membership_id'));

/* 7. National IDs copied (copy, not move) */
INSERT INTO @results SELECT N'every patient national ID copied to patient_identifiers',
    CASE WHEN NOT EXISTS (SELECT 1 FROM patients p WHERE p.national_id_hash IS NOT NULL AND NOT EXISTS
        (SELECT 1 FROM patient_identifiers i WHERE i.identifier_type = 'national_id' AND i.value_hash = p.national_id_hash)) THEN 'PASS' ELSE 'FAIL' END, NULL;

/* 7b. Closure revision: coded cancellation reason column, FK and CHECK */
INSERT INTO @results SELECT N'appointments.cancellation_reason_code + FK + CHECK',
    CASE WHEN COL_LENGTH(N'dbo.appointments', N'cancellation_reason_code') IS NOT NULL
          AND EXISTS (SELECT 1 FROM sys.foreign_keys WHERE name = N'FK_appointments_cancellation_reason' AND is_not_trusted = 0)
          AND EXISTS (SELECT 1 FROM sys.check_constraints WHERE name = N'CK_appointments_cancellation_code' AND is_not_trusted = 0)
         THEN 'PASS' ELSE 'FAIL' END, NULL;

/* 8. RBAC catalog seeded */
INSERT INTO @results SELECT N'RBAC seed (7 roles, 33 permissions, 40 role-permission pairs)',
    CASE WHEN (SELECT COUNT(*) FROM roles) >= 7 AND (SELECT COUNT(*) FROM permissions) >= 33 AND (SELECT COUNT(*) FROM role_permissions) >= 40 THEN 'PASS' ELSE 'FAIL' END,
    CONCAT((SELECT COUNT(*) FROM roles), N'/', (SELECT COUNT(*) FROM permissions), N'/', (SELECT COUNT(*) FROM role_permissions));

SELECT check_name, outcome, detail FROM @results ORDER BY CASE outcome WHEN 'FAIL' THEN 0 ELSE 1 END, check_name;
IF EXISTS (SELECT 1 FROM @results WHERE outcome = 'FAIL') THROW 50010, 'Schema verification FAILED (see rows above).', 1;
