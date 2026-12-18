BEGIN TRANSACTION;

-- Running downgrade n7b9d1f3a5c6 -> m6a8c0e2f4b5

DROP TRIGGER IF EXISTS dbo.TR_staff_audit_logs_append_only;

GO

DROP TABLE doctor_specialties;

GO

DROP TABLE integration_credentials;

GO

DROP TABLE inbound_voice_calls;

GO

DROP TABLE external_identifiers;

GO

DROP TABLE data_access_requests;

GO

DROP TABLE conversation_messages;

GO

DROP TABLE agent_tool_calls;

GO

DROP TABLE provider_settings;

GO

DROP TABLE fhir_resource_mappings;

GO

DROP TABLE external_systems;

GO

DROP TABLE security_events;

GO

DROP TABLE data_retention_policies;

GO

UPDATE alembic_version SET version_num='m6a8c0e2f4b5' WHERE alembic_version.version_num = 'n7b9d1f3a5c6';

GO

-- Running downgrade m6a8c0e2f4b5 -> k5f7b9d1e3a4

DROP TRIGGER IF EXISTS dbo.TR_clinical_note_versions_append_only;

GO

IF EXISTS (SELECT 1 FROM clinical_notes WHERE status = 'reviewed' OR release_status <> 'not_released') THROW 50001, N'Downgrade refused: reviewed or released clinical notes exist.', 1;;

GO

ALTER TABLE patient_conditions DROP CONSTRAINT [CK_patient_conditions_verification];

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('patient_conditions')
and col_name(parent_object_id, parent_column_id) = 'verification_status'
exec('alter table patient_conditions drop constraint ' + @const_name);

GO

ALTER TABLE patient_conditions DROP COLUMN verification_status;

GO

ALTER TABLE patient_allergies DROP CONSTRAINT [CK_patient_allergies_verification];

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('patient_allergies')
and col_name(parent_object_id, parent_column_id) = 'verification_status'
exec('alter table patient_allergies drop constraint ' + @const_name);

GO

ALTER TABLE patient_allergies DROP COLUMN verification_status;

GO

ALTER TABLE patient_medications DROP CONSTRAINT [CK_patient_medications_verification];

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('patient_medications')
and col_name(parent_object_id, parent_column_id) = 'verification_status'
exec('alter table patient_medications drop constraint ' + @const_name);

GO

ALTER TABLE patient_medications DROP COLUMN verification_status;

GO

ALTER TABLE clinical_notes DROP CONSTRAINT [CK_clinical_notes_release_status];

GO

ALTER TABLE clinical_notes DROP CONSTRAINT [CK_clinical_notes_released];

GO

ALTER TABLE clinical_notes DROP CONSTRAINT [CK_clinical_notes_origin];

GO

ALTER TABLE clinical_notes DROP CONSTRAINT [CK_clinical_notes_status];

GO

ALTER TABLE clinical_notes ADD CONSTRAINT [CK_clinical_notes_status] CHECK (status IN ('draft','signed'));

GO

ALTER TABLE clinical_notes DROP CONSTRAINT [CK_clinical_notes_signed];

GO

ALTER TABLE clinical_notes ADD CONSTRAINT [CK_clinical_notes_signed] CHECK ((status = 'signed' AND signed_at IS NOT NULL) OR (status = 'draft' AND signed_at IS NULL));

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('clinical_notes')
and col_name(parent_object_id, parent_column_id) = 'origin'
exec('alter table clinical_notes drop constraint ' + @const_name);

GO

ALTER TABLE clinical_notes DROP COLUMN origin;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('clinical_notes')
and col_name(parent_object_id, parent_column_id) = 'reviewed_at'
exec('alter table clinical_notes drop constraint ' + @const_name);

GO

ALTER TABLE clinical_notes DROP COLUMN reviewed_at;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('clinical_notes')
and col_name(parent_object_id, parent_column_id) = 'reviewed_by_user_id'
exec('alter table clinical_notes drop constraint ' + @const_name);

GO

ALTER TABLE clinical_notes DROP COLUMN reviewed_by_user_id;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('clinical_notes')
and col_name(parent_object_id, parent_column_id) = 'patient_releasable'
exec('alter table clinical_notes drop constraint ' + @const_name);

GO

ALTER TABLE clinical_notes DROP COLUMN patient_releasable;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('clinical_notes')
and col_name(parent_object_id, parent_column_id) = 'release_status'
exec('alter table clinical_notes drop constraint ' + @const_name);

GO

ALTER TABLE clinical_notes DROP COLUMN release_status;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('clinical_notes')
and col_name(parent_object_id, parent_column_id) = 'released_at'
exec('alter table clinical_notes drop constraint ' + @const_name);

GO

ALTER TABLE clinical_notes DROP COLUMN released_at;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('clinical_notes')
and col_name(parent_object_id, parent_column_id) = 'released_by_user_id'
exec('alter table clinical_notes drop constraint ' + @const_name);

GO

ALTER TABLE clinical_notes DROP COLUMN released_by_user_id;

GO

DROP TABLE soap_note_drafts;

GO

DROP TABLE transcript_segments;

GO

DROP TABLE clinical_extractions;

GO

DROP TABLE consultation_transcripts;

GO

DROP TABLE clinical_note_versions;

GO

DROP TABLE clinical_note_reviews;

GO

DROP TABLE vital_signs;

GO

DROP TABLE treatment_plans;

GO

DROP TABLE medication_orders;

GO

DROP TABLE medical_history_entries;

GO

DROP TABLE encounter_participants;

GO

DROP TABLE diagnoses;

GO

DROP TABLE consultation_sessions;

GO

DROP TABLE clinical_ai_audit_events;

GO

DROP TABLE appointment_types;

GO

DROP TABLE appointment_cancellation_reasons;

GO

UPDATE alembic_version SET version_num='k5f7b9d1e3a4' WHERE alembic_version.version_num = 'm6a8c0e2f4b5';

GO

-- Running downgrade k5f7b9d1e3a4 -> j4e6a8c0d2f3

DROP TRIGGER IF EXISTS dbo.TR_record_release_events_append_only;

GO

ALTER TABLE medical_documents DROP CONSTRAINT [FK_medical_documents_service_event];

GO

DROP TABLE patient_record_index;

GO

DROP TABLE record_release_events;

GO

DROP TABLE service_events;

GO

DROP TABLE notification_delivery_logs;

GO

DROP TABLE notification_jobs;

GO

DROP TABLE patient_notification_preferences;

GO

DROP TABLE outbox_events;

GO

DROP TABLE webhook_receipts;

GO

DROP TABLE notification_templates;

GO

DROP TABLE inbox_events;

GO

DROP TABLE background_jobs;

GO

UPDATE alembic_version SET version_num='j4e6a8c0d2f3' WHERE alembic_version.version_num = 'k5f7b9d1e3a4';

GO

-- Running downgrade j4e6a8c0d2f3 -> i3d5f7b9c1e2

DROP TRIGGER IF EXISTS dbo.TR_report_revisions_protect_released;

GO

IF EXISTS (SELECT 1 FROM lab_reports WHERE diagnostic_attachment_id IS NULL) THROW 50001, N'Downgrade refused: manually entered lab reports exist (no attachment); the old schema cannot hold them.', 1;;

GO

ALTER TABLE lab_reports DROP CONSTRAINT [FK_lab_reports_lab_order];

GO

ALTER TABLE lab_reports DROP CONSTRAINT [CK_lab_reports_source];

GO

ALTER TABLE lab_reports DROP CONSTRAINT [CK_lab_reports_ai_attachment];

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('lab_reports')
and col_name(parent_object_id, parent_column_id) = 'source'
exec('alter table lab_reports drop constraint ' + @const_name);

GO

ALTER TABLE lab_reports DROP COLUMN source;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('lab_reports')
and col_name(parent_object_id, parent_column_id) = 'lab_order_id'
exec('alter table lab_reports drop constraint ' + @const_name);

GO

ALTER TABLE lab_reports DROP COLUMN lab_order_id;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('lab_reports')
and col_name(parent_object_id, parent_column_id) = 'entered_by_user_id'
exec('alter table lab_reports drop constraint ' + @const_name);

GO

ALTER TABLE lab_reports DROP COLUMN entered_by_user_id;

GO

DROP INDEX [UX_lab_reports_diagnostic_attachment] ON lab_reports;

GO

ALTER TABLE lab_reports DROP CONSTRAINT [FK_lab_reports_diagnostic_attachment];

GO

ALTER TABLE lab_reports ALTER COLUMN diagnostic_attachment_id UNIQUEIDENTIFIER NOT NULL;

GO

ALTER TABLE lab_reports ADD CONSTRAINT [FK_lab_reports_diagnostic_attachment] FOREIGN KEY(diagnostic_attachment_id) REFERENCES diagnostic_attachments (id);

GO

ALTER TABLE lab_reports ADD CONSTRAINT [UQ_lab_reports_diagnostic_attachment] UNIQUE (diagnostic_attachment_id);

GO

DROP TABLE report_reviews;

GO

DROP TABLE patient_identity_verifications;

GO

DROP TABLE report_revisions;

GO

DROP TABLE report_access_grants;

GO

DROP TABLE medical_documents;

GO

DROP TABLE diagnostic_ai_reviews;

GO

DROP TABLE diagnostic_reports;

GO

UPDATE alembic_version SET version_num='i3d5f7b9c1e2' WHERE alembic_version.version_num = 'j4e6a8c0d2f3';

GO

-- Running downgrade i3d5f7b9c1e2 -> h2c4e6a8b0d1

ALTER TABLE services DROP CONSTRAINT [FK_services_service_catalog];

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('services')
and col_name(parent_object_id, parent_column_id) = 'service_catalog_id'
exec('alter table services drop constraint ' + @const_name);

GO

ALTER TABLE services DROP COLUMN service_catalog_id;

GO

DROP TABLE specimens;

GO

DROP TABLE radiology_studies;

GO

DROP TABLE lab_order_items;

GO

DROP TABLE radiology_orders;

GO

DROP TABLE lab_orders;

GO

DROP TABLE referrals;

GO

DROP TABLE service_requests;

GO

DROP TABLE provider_service_agreement_items;

GO

DROP TABLE provider_service_agreements;

GO

DROP TABLE service_catalog;

GO

UPDATE alembic_version SET version_num='h2c4e6a8b0d1' WHERE alembic_version.version_num = 'i3d5f7b9c1e2';

GO

-- Running downgrade h2c4e6a8b0d1 -> g1b7d4c9e2a8

IF EXISTS (SELECT 1 FROM staff_audit_logs WHERE actor_type <> 'staff') THROW 50001, N'Downgrade refused: non-staff audit rows exist and staff_audit_logs.user_id cannot become NOT NULL again.', 1;;

GO

IF EXISTS (SELECT 1 FROM patient_consents WHERE consent_type <> 'outbound_voice_call') THROW 50001, N'Downgrade refused: generalized consent rows exist; export and remove them deliberately first.', 1;;

GO

IF EXISTS (SELECT 1 FROM provider_relationships WHERE status NOT IN ('active','revoked')) THROW 50001, N'Downgrade refused: provider relationships use the new pending/suspended states.', 1;;

GO

DROP INDEX [IX_ehr_encounters_patient_provider_started] ON ehr_encounters;

GO

DROP INDEX ix_staff_audit_logs_chain ON staff_audit_logs;

GO

DROP INDEX ix_staff_audit_logs_correlation ON staff_audit_logs;

GO

ALTER TABLE staff_audit_logs DROP CONSTRAINT ck_staff_audit_logs_actor_type;

GO

ALTER TABLE staff_audit_logs DROP CONSTRAINT ck_staff_audit_logs_staff_actor;

GO

ALTER TABLE staff_audit_logs DROP CONSTRAINT ck_staff_audit_logs_patient_actor;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('staff_audit_logs')
and col_name(parent_object_id, parent_column_id) = 'actor_type'
exec('alter table staff_audit_logs drop constraint ' + @const_name);

GO

ALTER TABLE staff_audit_logs DROP COLUMN actor_type;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('staff_audit_logs')
and col_name(parent_object_id, parent_column_id) = 'patient_account_id'
exec('alter table staff_audit_logs drop constraint ' + @const_name);

GO

ALTER TABLE staff_audit_logs DROP COLUMN patient_account_id;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('staff_audit_logs')
and col_name(parent_object_id, parent_column_id) = 'service_name'
exec('alter table staff_audit_logs drop constraint ' + @const_name);

GO

ALTER TABLE staff_audit_logs DROP COLUMN service_name;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('staff_audit_logs')
and col_name(parent_object_id, parent_column_id) = 'purpose'
exec('alter table staff_audit_logs drop constraint ' + @const_name);

GO

ALTER TABLE staff_audit_logs DROP COLUMN purpose;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('staff_audit_logs')
and col_name(parent_object_id, parent_column_id) = 'branch_id'
exec('alter table staff_audit_logs drop constraint ' + @const_name);

GO

ALTER TABLE staff_audit_logs DROP COLUMN branch_id;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('staff_audit_logs')
and col_name(parent_object_id, parent_column_id) = 'correlation_id'
exec('alter table staff_audit_logs drop constraint ' + @const_name);

GO

ALTER TABLE staff_audit_logs DROP COLUMN correlation_id;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('staff_audit_logs')
and col_name(parent_object_id, parent_column_id) = 'reason_code'
exec('alter table staff_audit_logs drop constraint ' + @const_name);

GO

ALTER TABLE staff_audit_logs DROP COLUMN reason_code;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('staff_audit_logs')
and col_name(parent_object_id, parent_column_id) = 'access_basis'
exec('alter table staff_audit_logs drop constraint ' + @const_name);

GO

ALTER TABLE staff_audit_logs DROP COLUMN access_basis;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('staff_audit_logs')
and col_name(parent_object_id, parent_column_id) = 'grant_id'
exec('alter table staff_audit_logs drop constraint ' + @const_name);

GO

ALTER TABLE staff_audit_logs DROP COLUMN grant_id;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('staff_audit_logs')
and col_name(parent_object_id, parent_column_id) = 'chain_seq'
exec('alter table staff_audit_logs drop constraint ' + @const_name);

GO

ALTER TABLE staff_audit_logs DROP COLUMN chain_seq;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('staff_audit_logs')
and col_name(parent_object_id, parent_column_id) = 'prev_hash'
exec('alter table staff_audit_logs drop constraint ' + @const_name);

GO

ALTER TABLE staff_audit_logs DROP COLUMN prev_hash;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('staff_audit_logs')
and col_name(parent_object_id, parent_column_id) = 'row_hash'
exec('alter table staff_audit_logs drop constraint ' + @const_name);

GO

ALTER TABLE staff_audit_logs DROP COLUMN row_hash;

GO

DROP INDEX ix_staff_audit_logs_user_created ON staff_audit_logs;

GO

ALTER TABLE staff_audit_logs ALTER COLUMN user_id UNIQUEIDENTIFIER NOT NULL;

GO

ALTER TABLE staff_audit_logs ALTER COLUMN membership_id UNIQUEIDENTIFIER NOT NULL;

GO

CREATE INDEX ix_staff_audit_logs_user_created ON staff_audit_logs (user_id, created_at);

GO

ALTER TABLE patient_access_grants DROP CONSTRAINT [FK_patient_access_grants_consent];

GO

ALTER TABLE patient_access_grants DROP CONSTRAINT [FK_patient_access_grants_grantee_user];

GO

ALTER TABLE patient_access_grants DROP CONSTRAINT [CK_patient_access_grants_purpose];

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('patient_access_grants')
and col_name(parent_object_id, parent_column_id) = 'purpose'
exec('alter table patient_access_grants drop constraint ' + @const_name);

GO

ALTER TABLE patient_access_grants DROP COLUMN purpose;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('patient_access_grants')
and col_name(parent_object_id, parent_column_id) = 'consent_id'
exec('alter table patient_access_grants drop constraint ' + @const_name);

GO

ALTER TABLE patient_access_grants DROP COLUMN consent_id;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('patient_access_grants')
and col_name(parent_object_id, parent_column_id) = 'grantee_user_id'
exec('alter table patient_access_grants drop constraint ' + @const_name);

GO

ALTER TABLE patient_access_grants DROP COLUMN grantee_user_id;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('patient_access_grants')
and col_name(parent_object_id, parent_column_id) = 'granted_by_user_id'
exec('alter table patient_access_grants drop constraint ' + @const_name);

GO

ALTER TABLE patient_access_grants DROP COLUMN granted_by_user_id;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('patient_access_grants')
and col_name(parent_object_id, parent_column_id) = 'granted_by_patient_account_id'
exec('alter table patient_access_grants drop constraint ' + @const_name);

GO

ALTER TABLE patient_access_grants DROP COLUMN granted_by_patient_account_id;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('patient_access_grants')
and col_name(parent_object_id, parent_column_id) = 'revoked_by'
exec('alter table patient_access_grants drop constraint ' + @const_name);

GO

ALTER TABLE patient_access_grants DROP COLUMN revoked_by;

GO

ALTER TABLE patient_consents DROP CONSTRAINT ck_patient_consents_scope;

GO

ALTER TABLE patient_consents DROP CONSTRAINT ck_patient_consents_validity;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('patient_consents')
and col_name(parent_object_id, parent_column_id) = 'purpose'
exec('alter table patient_consents drop constraint ' + @const_name);

GO

ALTER TABLE patient_consents DROP COLUMN purpose;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('patient_consents')
and col_name(parent_object_id, parent_column_id) = 'scope'
exec('alter table patient_consents drop constraint ' + @const_name);

GO

ALTER TABLE patient_consents DROP COLUMN scope;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('patient_consents')
and col_name(parent_object_id, parent_column_id) = 'valid_from'
exec('alter table patient_consents drop constraint ' + @const_name);

GO

ALTER TABLE patient_consents DROP COLUMN valid_from;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('patient_consents')
and col_name(parent_object_id, parent_column_id) = 'valid_to'
exec('alter table patient_consents drop constraint ' + @const_name);

GO

ALTER TABLE patient_consents DROP COLUMN valid_to;

GO

ALTER TABLE patient_consents DROP CONSTRAINT ck_patient_consents_type;

GO

ALTER TABLE patient_consents ADD CONSTRAINT ck_patient_consents_type CHECK (consent_type IN ('outbound_voice_call'));

GO

ALTER TABLE provider_relationships DROP CONSTRAINT [UQ_provider_relationships_id_source_target];

GO

ALTER TABLE provider_relationships DROP CONSTRAINT ck_provider_relationships_validity;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('provider_relationships')
and col_name(parent_object_id, parent_column_id) = 'valid_from'
exec('alter table provider_relationships drop constraint ' + @const_name);

GO

ALTER TABLE provider_relationships DROP COLUMN valid_from;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('provider_relationships')
and col_name(parent_object_id, parent_column_id) = 'valid_to'
exec('alter table provider_relationships drop constraint ' + @const_name);

GO

ALTER TABLE provider_relationships DROP COLUMN valid_to;

GO

ALTER TABLE provider_relationships DROP CONSTRAINT ck_provider_relationships_status;

GO

ALTER TABLE provider_relationships ADD CONSTRAINT ck_provider_relationships_status CHECK (status IN ('active', 'revoked'));

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('provider_status_history')
and col_name(parent_object_id, parent_column_id) = 'from_status'
exec('alter table provider_status_history drop constraint ' + @const_name);

GO

ALTER TABLE provider_status_history DROP COLUMN from_status;

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('provider_status_history')
and col_name(parent_object_id, parent_column_id) = 'to_status'
exec('alter table provider_status_history drop constraint ' + @const_name);

GO

ALTER TABLE provider_status_history DROP COLUMN to_status;

GO

ALTER TABLE providers DROP CONSTRAINT [CK_providers_lifecycle_status];

GO

declare @const_name varchar(256)
select @const_name = QUOTENAME([name]) from sys.default_constraints
where parent_object_id = object_id('providers')
and col_name(parent_object_id, parent_column_id) = 'lifecycle_status'
exec('alter table providers drop constraint ' + @const_name);

GO

ALTER TABLE providers DROP COLUMN lifecycle_status;

GO

DROP TABLE refresh_tokens;

GO

DROP TABLE user_sessions;

GO

DROP TABLE staff_branch_assignments;

GO

DROP TABLE break_glass_events;

GO

DROP TABLE provider_invitations;

GO

DROP TABLE user_mfa_factors;

GO

DROP TABLE identity_verification_tokens;

GO

DROP TABLE user_role_assignments;

GO

DROP TABLE role_permissions;

GO

DROP TABLE patient_identifiers;

GO

DROP TABLE patient_emergency_contacts;

GO

DROP TABLE patient_contacts;

GO

DROP TABLE patient_accounts;

GO

DROP TABLE roles;

GO

DROP TABLE revoked_access_tokens;

GO

DROP TABLE permissions;

GO

UPDATE alembic_version SET version_num='g1b7d4c9e2a8' WHERE alembic_version.version_num = 'h2c4e6a8b0d1';

GO

COMMIT;

GO

