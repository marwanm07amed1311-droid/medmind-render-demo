BEGIN TRANSACTION;

-- Running upgrade g1b7d4c9e2a8 -> h2c4e6a8b0d1

CREATE TABLE permissions (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    code VARCHAR(80) NOT NULL, 
    description NVARCHAR(200) NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [UQ_permissions_code] UNIQUE (code)
);

GO

CREATE TABLE revoked_access_tokens (
    jti UNIQUEIDENTIFIER NOT NULL, 
    session_id UNIQUEIDENTIFIER NULL, 
    expires_at DATETIMEOFFSET NOT NULL, 
    revoked_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    reason VARCHAR(40) NOT NULL, 
    PRIMARY KEY (jti)
);

GO

CREATE INDEX [IX_revoked_access_tokens_expiry] ON revoked_access_tokens (expires_at);

GO

CREATE TABLE roles (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    code VARCHAR(50) NOT NULL, 
    name NVARCHAR(100) NOT NULL, 
    scope VARCHAR(20) NOT NULL, 
    is_system BIT NOT NULL DEFAULT 1, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_roles_scope] CHECK (scope IN ('platform','provider','patient')), 
    CONSTRAINT [UQ_roles_code] UNIQUE (code)
);

GO

CREATE TABLE patient_accounts (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    login_identifier_hash VARCHAR(64) NOT NULL, 
    password_hash VARCHAR(255) NOT NULL, 
    identity_state VARCHAR(30) NOT NULL DEFAULT 'unverified', 
    identity_verified_at DATETIMEOFFSET NULL, 
    identity_verification_method VARCHAR(40) NULL, 
    failed_login_count INTEGER NOT NULL DEFAULT 0, 
    locked_until DATETIMEOFFSET NULL, 
    last_login_at DATETIMEOFFSET NULL, 
    is_active BIT NOT NULL DEFAULT 1, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_patient_accounts_identity_state] CHECK (identity_state IN ('unverified','contact_verified','identity_verified','suspended')), 
    CONSTRAINT [CK_patient_accounts_failed_logins] CHECK (failed_login_count >= 0), 
    CONSTRAINT [FK_patient_accounts_patient] FOREIGN KEY(patient_id) REFERENCES patients (id), 
    CONSTRAINT [UQ_patient_accounts_login] UNIQUE (login_identifier_hash), 
    CONSTRAINT [UQ_patient_accounts_patient] UNIQUE (patient_id)
);

GO

CREATE TABLE patient_contacts (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    contact_type VARCHAR(10) NOT NULL, 
    value_hash VARCHAR(64) NOT NULL, 
    value_encrypted VARBINARY(max) NOT NULL, 
    value_masked NVARCHAR(60) NOT NULL, 
    is_verified BIT NOT NULL DEFAULT 0, 
    verified_at DATETIMEOFFSET NULL, 
    is_preferred BIT NOT NULL DEFAULT 0, 
    is_active BIT NOT NULL DEFAULT 1, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_patient_contacts_type] CHECK (contact_type IN ('phone','email')), 
    CONSTRAINT [CK_patient_contacts_verified] CHECK ((is_verified = 1 AND verified_at IS NOT NULL) OR (is_verified = 0 AND verified_at IS NULL)), 
    CONSTRAINT [FK_patient_contacts_patient] FOREIGN KEY(patient_id) REFERENCES patients (id), 
    CONSTRAINT [UQ_patient_contacts_value] UNIQUE (patient_id, contact_type, value_hash)
);

GO

CREATE INDEX [IX_patient_contacts_lookup] ON patient_contacts (contact_type, value_hash);

GO

CREATE TABLE patient_emergency_contacts (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    full_name NVARCHAR(150) NOT NULL, 
    relationship NVARCHAR(60) NULL, 
    phone_encrypted VARBINARY(max) NOT NULL, 
    phone_masked NVARCHAR(40) NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [FK_patient_emergency_contacts_patient] FOREIGN KEY(patient_id) REFERENCES patients (id)
);

GO

CREATE INDEX [IX_patient_emergency_contacts_patient] ON patient_emergency_contacts (patient_id);

GO

CREATE TABLE patient_identifiers (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    identifier_type VARCHAR(20) NOT NULL, 
    issuing_country VARCHAR(2) NOT NULL DEFAULT 'EG', 
    value_hash VARCHAR(64) NOT NULL, 
    value_encrypted VARBINARY(max) NOT NULL, 
    value_last4 VARCHAR(4) NOT NULL, 
    is_primary BIT NOT NULL DEFAULT 0, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_patient_identifiers_type] CHECK (identifier_type IN ('national_id','passport','residence_card')), 
    CONSTRAINT [FK_patient_identifiers_patient] FOREIGN KEY(patient_id) REFERENCES patients (id), 
    CONSTRAINT [UQ_patient_identifiers_value] UNIQUE (identifier_type, issuing_country, value_hash)
);

GO

CREATE INDEX [IX_patient_identifiers_patient] ON patient_identifiers (patient_id);

GO

CREATE TABLE role_permissions (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    role_id UNIQUEIDENTIFIER NOT NULL, 
    permission_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [FK_role_permissions_permission] FOREIGN KEY(permission_id) REFERENCES permissions (id), 
    CONSTRAINT [FK_role_permissions_role] FOREIGN KEY(role_id) REFERENCES roles (id), 
    CONSTRAINT [UQ_role_permissions_pair] UNIQUE (role_id, permission_id)
);

GO

CREATE TABLE user_role_assignments (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    user_id UNIQUEIDENTIFIER NOT NULL, 
    role_id UNIQUEIDENTIFIER NOT NULL, 
    provider_id UNIQUEIDENTIFIER NULL, 
    assigned_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    revoked_at DATETIMEOFFSET NULL, 
    revoked_by_user_id UNIQUEIDENTIFIER NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT [FK_user_role_assignments_provider] FOREIGN KEY(provider_id) REFERENCES providers (id), 
    CONSTRAINT [FK_user_role_assignments_role] FOREIGN KEY(role_id) REFERENCES roles (id), 
    CONSTRAINT [FK_user_role_assignments_user] FOREIGN KEY(user_id) REFERENCES user_accounts (id)
);

GO

CREATE INDEX [IX_user_role_assignments_provider] ON user_role_assignments (provider_id, role_id);

GO

CREATE UNIQUE INDEX [UX_user_role_assignments_active] ON user_role_assignments (user_id, role_id, provider_id) WHERE revoked_at IS NULL;

GO

CREATE TABLE identity_verification_tokens (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    purpose VARCHAR(30) NOT NULL, 
    patient_account_id UNIQUEIDENTIFIER NULL, 
    user_id UNIQUEIDENTIFIER NULL, 
    contact_id UNIQUEIDENTIFIER NULL, 
    code_hash VARCHAR(64) NOT NULL, 
    attempts INTEGER NOT NULL DEFAULT 0, 
    max_attempts INTEGER NOT NULL DEFAULT 5, 
    expires_at DATETIMEOFFSET NOT NULL, 
    consumed_at DATETIMEOFFSET NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_identity_verification_tokens_purpose] CHECK (purpose IN ('contact_verification','password_reset','identity_verification')), 
    CONSTRAINT [CK_identity_verification_tokens_subject] CHECK ((patient_account_id IS NOT NULL AND user_id IS NULL) OR (patient_account_id IS NULL AND user_id IS NOT NULL)), 
    CONSTRAINT [CK_identity_verification_tokens_attempts] CHECK (attempts >= 0 AND attempts <= max_attempts), 
    CONSTRAINT [FK_identity_verification_tokens_contact] FOREIGN KEY(contact_id) REFERENCES patient_contacts (id), 
    CONSTRAINT [FK_identity_verification_tokens_account] FOREIGN KEY(patient_account_id) REFERENCES patient_accounts (id), 
    CONSTRAINT [FK_identity_verification_tokens_user] FOREIGN KEY(user_id) REFERENCES user_accounts (id)
);

GO

CREATE INDEX [IX_identity_verification_tokens_account] ON identity_verification_tokens (patient_account_id, purpose, created_at);

GO

CREATE TABLE user_mfa_factors (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    user_id UNIQUEIDENTIFIER NULL, 
    patient_account_id UNIQUEIDENTIFIER NULL, 
    factor_type VARCHAR(10) NOT NULL DEFAULT 'totp', 
    secret_encrypted VARBINARY(max) NOT NULL, 
    confirmed_at DATETIMEOFFSET NULL, 
    last_used_step BIGINT NULL, 
    is_active BIT NOT NULL DEFAULT 1, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_user_mfa_factors_type] CHECK (factor_type IN ('totp')), 
    CONSTRAINT [CK_user_mfa_factors_subject] CHECK ((user_id IS NOT NULL AND patient_account_id IS NULL) OR (user_id IS NULL AND patient_account_id IS NOT NULL)), 
    CONSTRAINT [FK_user_mfa_factors_patient_account] FOREIGN KEY(patient_account_id) REFERENCES patient_accounts (id), 
    CONSTRAINT [FK_user_mfa_factors_user] FOREIGN KEY(user_id) REFERENCES user_accounts (id)
);

GO

CREATE UNIQUE INDEX [UX_user_mfa_factors_user_active] ON user_mfa_factors (user_id, factor_type) WHERE is_active = 1 AND user_id IS NOT NULL;

GO

CREATE TABLE provider_invitations (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    kind VARCHAR(20) NOT NULL, 
    invited_email NVARCHAR(255) NOT NULL, 
    role VARCHAR(30) NOT NULL, 
    doctor_id UNIQUEIDENTIFIER NULL, 
    branch_ids_json NVARCHAR(2000) NULL, 
    token_hash VARCHAR(64) NOT NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'pending', 
    invited_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    accepted_user_id UNIQUEIDENTIFIER NULL, 
    accepted_at DATETIMEOFFSET NULL, 
    expires_at DATETIMEOFFSET NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_provider_invitations_accepted] CHECK ((status = 'accepted' AND accepted_at IS NOT NULL AND accepted_user_id IS NOT NULL) OR (status <> 'accepted' AND accepted_at IS NULL)), 
    CONSTRAINT [CK_provider_invitations_kind] CHECK (kind IN ('provider_admin','staff')), 
    CONSTRAINT [CK_provider_invitations_doctor] CHECK (role <> 'doctor' OR doctor_id IS NOT NULL), 
    CONSTRAINT [CK_provider_invitations_role] CHECK (role IN ('provider_admin','doctor','receptionist','lab_staff')), 
    CONSTRAINT [CK_provider_invitations_status] CHECK (status IN ('pending','accepted','revoked','expired')), 
    CONSTRAINT [CK_provider_invitations_expiry] CHECK (expires_at > created_at), 
    CONSTRAINT [FK_provider_invitations_accepted_user] FOREIGN KEY(accepted_user_id) REFERENCES user_accounts (id), 
    CONSTRAINT [FK_provider_invitations_doctor] FOREIGN KEY(doctor_id, provider_id) REFERENCES doctors (id, provider_id), 
    CONSTRAINT [FK_provider_invitations_provider] FOREIGN KEY(provider_id) REFERENCES providers (id), 
    CONSTRAINT [UQ_provider_invitations_token] UNIQUE (token_hash)
);

GO

CREATE INDEX [IX_provider_invitations_provider] ON provider_invitations (provider_id, status);

GO

CREATE TABLE break_glass_events (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    user_id UNIQUEIDENTIFIER NOT NULL, 
    membership_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    owner_provider_id UNIQUEIDENTIFIER NULL, 
    scope VARCHAR(20) NOT NULL, 
    reason_code VARCHAR(40) NOT NULL, 
    reason_text NVARCHAR(500) NOT NULL, 
    started_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    expires_at DATETIMEOFFSET NOT NULL, 
    ended_at DATETIMEOFFSET NULL, 
    review_status VARCHAR(20) NOT NULL DEFAULT 'pending_review', 
    reviewed_by_user_id UNIQUEIDENTIFIER NULL, 
    reviewed_at DATETIMEOFFSET NULL, 
    review_note NVARCHAR(500) NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_break_glass_events_reviewed] CHECK ((review_status = 'pending_review' AND reviewed_at IS NULL) OR (review_status <> 'pending_review' AND reviewed_at IS NOT NULL AND reviewed_by_user_id IS NOT NULL)), 
    CONSTRAINT [CK_break_glass_events_review] CHECK (review_status IN ('pending_review','justified','unjustified')), 
    CONSTRAINT [CK_break_glass_events_scope] CHECK (scope IN ('history_only','reports_only','full_record')), 
    CONSTRAINT [CK_break_glass_events_reason] CHECK (LEN(LTRIM(RTRIM(reason_text))) >= 10), 
    CONSTRAINT [CK_break_glass_events_expiry] CHECK (expires_at > started_at), 
    CONSTRAINT [FK_break_glass_events_membership] FOREIGN KEY(membership_id, user_id, provider_id) REFERENCES provider_memberships (id, user_id, provider_id), 
    CONSTRAINT [FK_break_glass_events_owner_provider] FOREIGN KEY(owner_provider_id) REFERENCES providers (id), 
    CONSTRAINT [FK_break_glass_events_patient] FOREIGN KEY(patient_id) REFERENCES patients (id)
);

GO

CREATE INDEX [IX_break_glass_events_actor] ON break_glass_events (membership_id, patient_id, expires_at);

GO

CREATE INDEX [IX_break_glass_events_review] ON break_glass_events (provider_id, review_status, started_at);

GO

CREATE TABLE staff_branch_assignments (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    membership_id UNIQUEIDENTIFIER NOT NULL, 
    user_id UNIQUEIDENTIFIER NOT NULL, 
    branch_id UNIQUEIDENTIFIER NOT NULL, 
    is_active BIT NOT NULL DEFAULT 1, 
    created_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [FK_staff_branch_assignments_branch] FOREIGN KEY(branch_id, provider_id) REFERENCES branches (id, provider_id), 
    CONSTRAINT [FK_staff_branch_assignments_membership] FOREIGN KEY(membership_id, user_id, provider_id) REFERENCES provider_memberships (id, user_id, provider_id), 
    CONSTRAINT [UQ_staff_branch_assignments_pair] UNIQUE (membership_id, branch_id)
);

GO

CREATE INDEX [IX_staff_branch_assignments_membership] ON staff_branch_assignments (membership_id, is_active);

GO

CREATE TABLE user_sessions (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    subject_type VARCHAR(10) NOT NULL, 
    user_id UNIQUEIDENTIFIER NULL, 
    membership_id UNIQUEIDENTIFIER NULL, 
    provider_id UNIQUEIDENTIFIER NULL, 
    patient_account_id UNIQUEIDENTIFIER NULL, 
    mfa_verified BIT NOT NULL DEFAULT 0, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    last_seen_at DATETIMEOFFSET NULL, 
    expires_at DATETIMEOFFSET NOT NULL, 
    revoked_at DATETIMEOFFSET NULL, 
    revoke_reason VARCHAR(40) NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_user_sessions_subject] CHECK ((subject_type = 'staff' AND user_id IS NOT NULL AND membership_id IS NOT NULL AND provider_id IS NOT NULL AND patient_account_id IS NULL) OR (subject_type = 'patient' AND patient_account_id IS NOT NULL AND user_id IS NULL AND membership_id IS NULL)), 
    CONSTRAINT [CK_user_sessions_subject_type] CHECK (subject_type IN ('staff','patient')), 
    CONSTRAINT [CK_user_sessions_expiry] CHECK (expires_at > created_at), 
    CONSTRAINT [FK_user_sessions_membership] FOREIGN KEY(membership_id) REFERENCES provider_memberships (id), 
    CONSTRAINT [FK_user_sessions_patient_account] FOREIGN KEY(patient_account_id) REFERENCES patient_accounts (id), 
    CONSTRAINT [FK_user_sessions_provider] FOREIGN KEY(provider_id) REFERENCES providers (id), 
    CONSTRAINT [FK_user_sessions_user] FOREIGN KEY(user_id) REFERENCES user_accounts (id)
);

GO

CREATE INDEX [IX_user_sessions_patient_account] ON user_sessions (patient_account_id, revoked_at);

GO

CREATE INDEX [IX_user_sessions_user] ON user_sessions (user_id, revoked_at);

GO

CREATE TABLE refresh_tokens (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    session_id UNIQUEIDENTIFIER NOT NULL, 
    token_hash VARCHAR(64) NOT NULL, 
    issued_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    expires_at DATETIMEOFFSET NOT NULL, 
    used_at DATETIMEOFFSET NULL, 
    revoked_at DATETIMEOFFSET NULL, 
    replaced_by_id UNIQUEIDENTIFIER NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_refresh_tokens_expiry] CHECK (expires_at > issued_at), 
    CONSTRAINT [FK_refresh_tokens_replaced_by] FOREIGN KEY(replaced_by_id) REFERENCES refresh_tokens (id), 
    CONSTRAINT [FK_refresh_tokens_session] FOREIGN KEY(session_id) REFERENCES user_sessions (id), 
    CONSTRAINT [UQ_refresh_tokens_hash] UNIQUE (token_hash)
);

GO

CREATE INDEX [IX_refresh_tokens_session] ON refresh_tokens (session_id);

GO

ALTER TABLE providers ADD lifecycle_status VARCHAR(30) NOT NULL DEFAULT 'active';

GO

UPDATE providers SET lifecycle_status = CASE WHEN is_active = 0 THEN 'suspended' WHEN verification_status = 'verified' THEN 'active' ELSE 'pending_verification' END;

GO

ALTER TABLE providers ADD CONSTRAINT [CK_providers_lifecycle_status] CHECK (lifecycle_status IN ('draft','pending_verification','active','suspended','archived'));

GO

ALTER TABLE provider_status_history ADD from_status VARCHAR(30) NULL;

GO

ALTER TABLE provider_status_history ADD to_status VARCHAR(30) NULL;

GO

ALTER TABLE provider_relationships DROP CONSTRAINT ck_provider_relationships_status;

GO

ALTER TABLE provider_relationships ADD CONSTRAINT ck_provider_relationships_status CHECK (status IN ('pending', 'active', 'suspended', 'revoked'));

GO

ALTER TABLE provider_relationships ADD valid_from DATETIMEOFFSET NULL;

GO

ALTER TABLE provider_relationships ADD valid_to DATETIMEOFFSET NULL;

GO

ALTER TABLE provider_relationships ADD CONSTRAINT ck_provider_relationships_validity CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to > valid_from);

GO

ALTER TABLE provider_relationships ADD CONSTRAINT [UQ_provider_relationships_id_source_target] UNIQUE (id, provider_id, related_provider_id);

GO

ALTER TABLE patient_consents DROP CONSTRAINT ck_patient_consents_type;

GO

ALTER TABLE patient_consents ADD CONSTRAINT ck_patient_consents_type CHECK (consent_type IN ('outbound_voice_call','cross_provider_sharing','report_notification','data_processing'));

GO

ALTER TABLE patient_consents ADD purpose VARCHAR(60) NULL;

GO

ALTER TABLE patient_consents ADD scope VARCHAR(20) NOT NULL DEFAULT 'provider';

GO

ALTER TABLE patient_consents ADD valid_from DATETIMEOFFSET NULL;

GO

ALTER TABLE patient_consents ADD valid_to DATETIMEOFFSET NULL;

GO

ALTER TABLE patient_consents ADD CONSTRAINT ck_patient_consents_scope CHECK (scope IN ('provider','network'));

GO

ALTER TABLE patient_consents ADD CONSTRAINT ck_patient_consents_validity CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to > valid_from);

GO

ALTER TABLE patient_access_grants ADD purpose VARCHAR(30) NOT NULL DEFAULT 'treatment';

GO

ALTER TABLE patient_access_grants ADD consent_id UNIQUEIDENTIFIER NULL;

GO

ALTER TABLE patient_access_grants ADD grantee_user_id UNIQUEIDENTIFIER NULL;

GO

ALTER TABLE patient_access_grants ADD granted_by_user_id UNIQUEIDENTIFIER NULL;

GO

ALTER TABLE patient_access_grants ADD granted_by_patient_account_id UNIQUEIDENTIFIER NULL;

GO

ALTER TABLE patient_access_grants ADD revoked_by VARCHAR(20) NULL;

GO

ALTER TABLE patient_access_grants ADD CONSTRAINT [CK_patient_access_grants_purpose] CHECK (purpose IN ('treatment','referral_results','second_opinion','continuity_of_care','emergency','patient_request'));

GO

ALTER TABLE patient_access_grants ADD CONSTRAINT [FK_patient_access_grants_consent] FOREIGN KEY(consent_id) REFERENCES patient_consents (id);

GO

ALTER TABLE patient_access_grants ADD CONSTRAINT [FK_patient_access_grants_grantee_user] FOREIGN KEY(grantee_user_id) REFERENCES user_accounts (id);

GO

DROP INDEX ix_staff_audit_logs_user_created ON staff_audit_logs;

GO

ALTER TABLE staff_audit_logs ALTER COLUMN user_id UNIQUEIDENTIFIER NULL;

GO

ALTER TABLE staff_audit_logs ALTER COLUMN membership_id UNIQUEIDENTIFIER NULL;

GO

CREATE INDEX ix_staff_audit_logs_user_created ON staff_audit_logs (user_id, created_at);

GO

ALTER TABLE staff_audit_logs ADD actor_type VARCHAR(20) NOT NULL DEFAULT 'staff';

GO

ALTER TABLE staff_audit_logs ADD patient_account_id UNIQUEIDENTIFIER NULL;

GO

ALTER TABLE staff_audit_logs ADD service_name VARCHAR(50) NULL;

GO

ALTER TABLE staff_audit_logs ADD purpose VARCHAR(40) NULL;

GO

ALTER TABLE staff_audit_logs ADD branch_id UNIQUEIDENTIFIER NULL;

GO

ALTER TABLE staff_audit_logs ADD correlation_id VARCHAR(64) NULL;

GO

ALTER TABLE staff_audit_logs ADD reason_code VARCHAR(60) NULL;

GO

ALTER TABLE staff_audit_logs ADD access_basis VARCHAR(30) NULL;

GO

ALTER TABLE staff_audit_logs ADD grant_id UNIQUEIDENTIFIER NULL;

GO

ALTER TABLE staff_audit_logs ADD chain_seq BIGINT NULL;

GO

ALTER TABLE staff_audit_logs ADD prev_hash VARCHAR(64) NULL;

GO

ALTER TABLE staff_audit_logs ADD row_hash VARCHAR(64) NULL;

GO

ALTER TABLE staff_audit_logs ADD CONSTRAINT ck_staff_audit_logs_actor_type CHECK (actor_type IN ('staff','patient','service','platform_admin','system'));

GO

ALTER TABLE staff_audit_logs ADD CONSTRAINT ck_staff_audit_logs_staff_actor CHECK (actor_type <> 'staff' OR (user_id IS NOT NULL AND membership_id IS NOT NULL));

GO

ALTER TABLE staff_audit_logs ADD CONSTRAINT ck_staff_audit_logs_patient_actor CHECK (actor_type <> 'patient' OR patient_account_id IS NOT NULL);

GO

CREATE INDEX ix_staff_audit_logs_chain ON staff_audit_logs (provider_id, chain_seq);

GO

CREATE INDEX ix_staff_audit_logs_correlation ON staff_audit_logs (correlation_id);

GO

CREATE INDEX [IX_ehr_encounters_patient_provider_started] ON ehr_encounters (patient_id, provider_id, started_at);

GO

INSERT INTO patient_identifiers (id, patient_id, identifier_type, issuing_country, value_hash, value_encrypted, value_last4, is_primary, created_at) SELECT NEWID(), p.id, 'national_id', 'EG', p.national_id_hash, p.national_id_encrypted, p.national_id_last4, 1, SYSUTCDATETIME() FROM patients p WHERE p.national_id_hash IS NOT NULL AND p.national_id_encrypted IS NOT NULL AND p.national_id_last4 IS NOT NULL AND NOT EXISTS (SELECT 1 FROM patient_identifiers i WHERE i.identifier_type = 'national_id' AND i.issuing_country = 'EG' AND i.value_hash = p.national_id_hash);

GO

IF NOT EXISTS (SELECT 1 FROM roles WHERE code = 'super_admin') INSERT INTO roles (id, code, name, scope, is_system, created_at) VALUES ('d27b7c29-4517-5b0c-85ae-122c2e8319d3', 'super_admin', N'Super Admin', 'platform', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM roles WHERE code = 'provider_admin') INSERT INTO roles (id, code, name, scope, is_system, created_at) VALUES ('e98eedc2-f0d6-5211-bc07-b80bda849f60', 'provider_admin', N'Provider administrator', 'provider', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM roles WHERE code = 'doctor') INSERT INTO roles (id, code, name, scope, is_system, created_at) VALUES ('d4dcef44-bad5-580c-81b4-b0afbd30ecd1', 'doctor', N'Doctor', 'provider', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM roles WHERE code = 'receptionist') INSERT INTO roles (id, code, name, scope, is_system, created_at) VALUES ('f5c93b79-22b3-51a2-b6e3-2a26b39f816d', 'receptionist', N'Receptionist', 'provider', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM roles WHERE code = 'lab_staff') INSERT INTO roles (id, code, name, scope, is_system, created_at) VALUES ('bf00892b-f263-5651-a5f3-8abcc6cf2e43', 'lab_staff', N'Laboratory staff', 'provider', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM roles WHERE code = 'diagnostic_reviewer') INSERT INTO roles (id, code, name, scope, is_system, created_at) VALUES ('76711d2f-2434-5684-8e47-5ef601bc0e5b', 'diagnostic_reviewer', N'Qualified diagnostic reviewer', 'provider', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM roles WHERE code = 'patient') INSERT INTO roles (id, code, name, scope, is_system, created_at) VALUES ('84eeceb4-0ef4-5f2b-ae22-ddd76e86f97e', 'patient', N'Patient', 'patient', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'provider.manage') INSERT INTO permissions (id, code, description, created_at) VALUES ('8a1bcde6-f670-58c4-b354-edf846ef4e6a', 'provider.manage', N'Create, activate and suspend providers (platform).', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'patient.directory.read') INSERT INTO permissions (id, code, description, created_at) VALUES ('f5f4c566-3669-512e-be77-d29fc468bec9', 'patient.directory.read', N'Search this provider''s patient directory.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'patient.chart.read') INSERT INTO permissions (id, code, description, created_at) VALUES ('804b4519-78e4-54ee-aed9-6ccf1952a751', 'patient.chart.read', N'Read a patient''s chart under the authorization engine.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'patient.chart.write') INSERT INTO permissions (id, code, description, created_at) VALUES ('2ad82d49-58fd-5bdd-aa7c-9737aa481d9a', 'patient.chart.write', N'Record clinical data for a patient in care.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'clinical_note.write') INSERT INTO permissions (id, code, description, created_at) VALUES ('50664c67-0b2c-5351-b33f-37580741303c', 'clinical_note.write', N'Write clinical notes.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'clinical_note.sign') INSERT INTO permissions (id, code, description, created_at) VALUES ('e9d243bc-e6e9-586f-929c-2ccae2290db2', 'clinical_note.sign', N'Sign own clinical notes (human clinicians only).', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'clinical_note.release') INSERT INTO permissions (id, code, description, created_at) VALUES ('25b01575-36e6-5095-8206-f0f1f3e501e2', 'clinical_note.release', N'Release a signed note to the patient portal.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'access_grant.manage') INSERT INTO permissions (id, code, description, created_at) VALUES ('32da9648-2593-528d-90b7-354612f3e93f', 'access_grant.manage', N'Create and revoke cross-provider access grants with patient consent.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'break_glass.invoke') INSERT INTO permissions (id, code, description, created_at) VALUES ('beef94e9-b61f-517e-bf9d-43a1a65959a5', 'break_glass.invoke', N'Start emergency access (reason, short expiry, review).', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'break_glass.review') INSERT INTO permissions (id, code, description, created_at) VALUES ('a4682f2f-bcbc-5129-a72f-a89a6cf4949c', 'break_glass.review', N'Review emergency access events.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'service_request.create') INSERT INTO permissions (id, code, description, created_at) VALUES ('c9f41eeb-ad3e-59f0-af2e-a514c4f9d5d0', 'service_request.create', N'Order a service for a patient in care.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'referral.create') INSERT INTO permissions (id, code, description, created_at) VALUES ('833ceaa4-9805-5aa6-a324-456028743b43', 'referral.create', N'Refer a service request to a partner provider.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'referral.receive') INSERT INTO permissions (id, code, description, created_at) VALUES ('48481485-4482-5e2d-85dd-4db7f3fa6f6b', 'referral.receive', N'Accept or reject incoming referrals.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'lab_order.process') INSERT INTO permissions (id, code, description, created_at) VALUES ('8836d84c-d378-5c66-be7a-3729fbe2936b', 'lab_order.process', N'Process authorized laboratory and imaging orders.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'specimen.collect') INSERT INTO permissions (id, code, description, created_at) VALUES ('70e71a5c-7f8c-54ba-ac5d-899e2693dfdc', 'specimen.collect', N'Record specimen collection.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'lab_result.enter') INSERT INTO permissions (id, code, description, created_at) VALUES ('e3695eff-f97b-596a-bb3e-48c51a170ada', 'lab_result.enter', N'Enter structured results as drafts.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'diagnostic_report.read') INSERT INTO permissions (id, code, description, created_at) VALUES ('9a1c32e4-65f0-584a-808f-264e8ccf73bd', 'diagnostic_report.read', N'Read diagnostic reports within scope.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'diagnostic_report.submit') INSERT INTO permissions (id, code, description, created_at) VALUES ('2b88a6dd-e0b3-5a5f-bc8e-b12b3e6dfe4f', 'diagnostic_report.submit', N'Submit a draft report for review.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'diagnostic_report.amend') INSERT INTO permissions (id, code, description, created_at) VALUES ('4f0c1f3c-3b82-520a-9712-ea2f769adaa8', 'diagnostic_report.amend', N'Start an amendment of a released report.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'diagnostic_report.review') INSERT INTO permissions (id, code, description, created_at) VALUES ('3106a2c3-69ff-5368-a186-ab7e091dbdbe', 'diagnostic_report.review', N'Approve or reject a report revision.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'diagnostic_report.release') INSERT INTO permissions (id, code, description, created_at) VALUES ('51de2263-39dd-554f-af78-e6f7281b382c', 'diagnostic_report.release', N'Release an approved report revision.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'service_agreement.manage') INSERT INTO permissions (id, code, description, created_at) VALUES ('8b080a31-96c7-545c-9885-f6b0d75bcd16', 'service_agreement.manage', N'Create and activate provider service agreements.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'staff.invite') INSERT INTO permissions (id, code, description, created_at) VALUES ('7331ad40-2429-5c46-bca1-9a90d041f313', 'staff.invite', N'Invite staff members.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'staff.branch_assign') INSERT INTO permissions (id, code, description, created_at) VALUES ('81dcf8f9-12b4-551f-b805-e86789125767', 'staff.branch_assign', N'Assign staff to branches.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'role.assign') INSERT INTO permissions (id, code, description, created_at) VALUES ('48210271-fb6f-5337-ba8a-772a29287297', 'role.assign', N'Assign provider-scoped roles.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'provider.settings.manage') INSERT INTO permissions (id, code, description, created_at) VALUES ('656053f2-141e-59b7-b4e4-bc91f51e04d0', 'provider.settings.manage', N'Manage provider settings and integrations.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'consultation.manage') INSERT INTO permissions (id, code, description, created_at) VALUES ('4ff27137-0245-5623-af8b-659f51d7e0cc', 'consultation.manage', N'Run consultations and transcripts.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'soap.review') INSERT INTO permissions (id, code, description, created_at) VALUES ('8a53a356-0725-591d-b3d9-b76f2edbad6d', 'soap.review', N'Review AI-assisted SOAP drafts.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'audit.read') INSERT INTO permissions (id, code, description, created_at) VALUES ('fe2246fc-4e54-53da-9766-e38c5ee20d42', 'audit.read', N'Read audit logs.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'ops.monitor') INSERT INTO permissions (id, code, description, created_at) VALUES ('4e6930b1-c105-567a-8c65-f72d6b146a52', 'ops.monitor', N'Read queue, retry and dead-letter monitoring.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'fhir.read') INSERT INTO permissions (id, code, description, created_at) VALUES ('7b48b0f5-2755-59cb-9d4a-5331b8ab5943', 'fhir.read', N'Read through the FHIR R4 API within scope.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'compliance.manage') INSERT INTO permissions (id, code, description, created_at) VALUES ('f9075bdb-6afd-59e6-9c2d-9c62dd54de4e', 'compliance.manage', N'Process data-subject requests and retention policies.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM permissions WHERE code = 'patient.portal') INSERT INTO permissions (id, code, description, created_at) VALUES ('8e83054c-3eb0-5cc8-90e2-f73fde59a877', 'patient.portal', N'Use the patient portal for own records.', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd27b7c29-4517-5b0c-85ae-122c2e8319d3' AND permission_id = '8a1bcde6-f670-58c4-b354-edf846ef4e6a') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('49f60506-d663-5b1f-adad-d99f48a9d1e1', 'd27b7c29-4517-5b0c-85ae-122c2e8319d3', '8a1bcde6-f670-58c4-b354-edf846ef4e6a', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd27b7c29-4517-5b0c-85ae-122c2e8319d3' AND permission_id = '4e6930b1-c105-567a-8c65-f72d6b146a52') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('57d69ef9-e006-5775-8b88-76c91de40e8f', 'd27b7c29-4517-5b0c-85ae-122c2e8319d3', '4e6930b1-c105-567a-8c65-f72d6b146a52', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd27b7c29-4517-5b0c-85ae-122c2e8319d3' AND permission_id = 'f9075bdb-6afd-59e6-9c2d-9c62dd54de4e') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('3de26abb-c775-5dd3-848f-e5d6cfe05d56', 'd27b7c29-4517-5b0c-85ae-122c2e8319d3', 'f9075bdb-6afd-59e6-9c2d-9c62dd54de4e', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd27b7c29-4517-5b0c-85ae-122c2e8319d3' AND permission_id = 'fe2246fc-4e54-53da-9766-e38c5ee20d42') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('f196b4d6-012b-5339-a59c-32c9ee551172', 'd27b7c29-4517-5b0c-85ae-122c2e8319d3', 'fe2246fc-4e54-53da-9766-e38c5ee20d42', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = 'f5f4c566-3669-512e-be77-d29fc468bec9') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('2a49e4c6-6243-53fb-9f96-c40c3336c033', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', 'f5f4c566-3669-512e-be77-d29fc468bec9', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = '32da9648-2593-528d-90b7-354612f3e93f') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('d82294c3-9c78-561d-8a37-d3fcfed55e97', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', '32da9648-2593-528d-90b7-354612f3e93f', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = 'a4682f2f-bcbc-5129-a72f-a89a6cf4949c') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('91c97253-9975-5dcb-99df-25ff13b086fd', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', 'a4682f2f-bcbc-5129-a72f-a89a6cf4949c', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = '8b080a31-96c7-545c-9885-f6b0d75bcd16') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('3d3f0094-b235-5e54-8e5b-0fb741cf0d49', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', '8b080a31-96c7-545c-9885-f6b0d75bcd16', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = '7331ad40-2429-5c46-bca1-9a90d041f313') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('8a94fb1c-934c-53ce-8e7b-d0f7cbe02eaf', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', '7331ad40-2429-5c46-bca1-9a90d041f313', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = '81dcf8f9-12b4-551f-b805-e86789125767') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('df82a450-278b-54f4-98d0-f65f9824f5ca', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', '81dcf8f9-12b4-551f-b805-e86789125767', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = '48210271-fb6f-5337-ba8a-772a29287297') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('0823de40-3de2-5575-9b19-a982ed0d7ab9', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', '48210271-fb6f-5337-ba8a-772a29287297', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = '656053f2-141e-59b7-b4e4-bc91f51e04d0') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('f9c61a69-f325-54c0-ae21-d6a3df363a26', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', '656053f2-141e-59b7-b4e4-bc91f51e04d0', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = 'fe2246fc-4e54-53da-9766-e38c5ee20d42') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('747337a4-fbed-5ea1-9f7e-cda5c5c7b8e4', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', 'fe2246fc-4e54-53da-9766-e38c5ee20d42', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = '4e6930b1-c105-567a-8c65-f72d6b146a52') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('2706c41c-1c28-5709-856e-aae0bb6907c1', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', '4e6930b1-c105-567a-8c65-f72d6b146a52', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'e98eedc2-f0d6-5211-bc07-b80bda849f60' AND permission_id = 'f9075bdb-6afd-59e6-9c2d-9c62dd54de4e') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('103c9de0-ca74-5ee6-8a32-c02c0bb60bf9', 'e98eedc2-f0d6-5211-bc07-b80bda849f60', 'f9075bdb-6afd-59e6-9c2d-9c62dd54de4e', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '804b4519-78e4-54ee-aed9-6ccf1952a751') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('e2411052-a1ec-59ac-892c-55a355ddd921', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '804b4519-78e4-54ee-aed9-6ccf1952a751', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '2ad82d49-58fd-5bdd-aa7c-9737aa481d9a') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('29e3499d-c479-5f9f-8270-74dc440dbc0f', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '2ad82d49-58fd-5bdd-aa7c-9737aa481d9a', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '50664c67-0b2c-5351-b33f-37580741303c') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('cf97dbae-37a6-502d-a092-b0d6a6f8cc13', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '50664c67-0b2c-5351-b33f-37580741303c', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = 'e9d243bc-e6e9-586f-929c-2ccae2290db2') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('cc11fb0d-cd62-5862-b201-33612a285666', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', 'e9d243bc-e6e9-586f-929c-2ccae2290db2', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '25b01575-36e6-5095-8206-f0f1f3e501e2') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('f9ab36ce-8970-51c0-9a52-52a100b3e417', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '25b01575-36e6-5095-8206-f0f1f3e501e2', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '32da9648-2593-528d-90b7-354612f3e93f') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('cf161d1d-e448-5741-a0c9-769bcb2625d2', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '32da9648-2593-528d-90b7-354612f3e93f', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = 'beef94e9-b61f-517e-bf9d-43a1a65959a5') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('0d34064b-fcb0-51e9-8fd2-2b39fa522f79', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', 'beef94e9-b61f-517e-bf9d-43a1a65959a5', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = 'c9f41eeb-ad3e-59f0-af2e-a514c4f9d5d0') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('941a113e-9d4c-5c91-853b-da61149ddeed', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', 'c9f41eeb-ad3e-59f0-af2e-a514c4f9d5d0', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '833ceaa4-9805-5aa6-a324-456028743b43') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('2932b5b1-fc19-5ec3-bdec-0d5189fadff0', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '833ceaa4-9805-5aa6-a324-456028743b43', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '9a1c32e4-65f0-584a-808f-264e8ccf73bd') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('ec388217-8ebe-52d4-a27f-0cce4d45b48d', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '9a1c32e4-65f0-584a-808f-264e8ccf73bd', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '4ff27137-0245-5623-af8b-659f51d7e0cc') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('cbbbd2c7-7ebb-5572-b132-7e9c09eaff3d', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '4ff27137-0245-5623-af8b-659f51d7e0cc', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '8a53a356-0725-591d-b3d9-b76f2edbad6d') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('f6315088-41f2-5e03-ae91-8dee43a2e05d', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '8a53a356-0725-591d-b3d9-b76f2edbad6d', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1' AND permission_id = '7b48b0f5-2755-59cb-9d4a-5331b8ab5943') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('444fd6e7-7607-56b8-bced-4f11d421c629', 'd4dcef44-bad5-580c-81b4-b0afbd30ecd1', '7b48b0f5-2755-59cb-9d4a-5331b8ab5943', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'f5c93b79-22b3-51a2-b6e3-2a26b39f816d' AND permission_id = 'f5f4c566-3669-512e-be77-d29fc468bec9') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('0f1362fc-070a-5d31-b3f6-ac6a7b9c4958', 'f5c93b79-22b3-51a2-b6e3-2a26b39f816d', 'f5f4c566-3669-512e-be77-d29fc468bec9', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'bf00892b-f263-5651-a5f3-8abcc6cf2e43' AND permission_id = '48481485-4482-5e2d-85dd-4db7f3fa6f6b') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('ec26704a-1515-5965-b572-197b765ade69', 'bf00892b-f263-5651-a5f3-8abcc6cf2e43', '48481485-4482-5e2d-85dd-4db7f3fa6f6b', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'bf00892b-f263-5651-a5f3-8abcc6cf2e43' AND permission_id = '8836d84c-d378-5c66-be7a-3729fbe2936b') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('20e6e59b-0fe8-57da-a5cc-defff49635de', 'bf00892b-f263-5651-a5f3-8abcc6cf2e43', '8836d84c-d378-5c66-be7a-3729fbe2936b', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'bf00892b-f263-5651-a5f3-8abcc6cf2e43' AND permission_id = '70e71a5c-7f8c-54ba-ac5d-899e2693dfdc') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('1710099f-a7c5-5647-8250-51125bcc2006', 'bf00892b-f263-5651-a5f3-8abcc6cf2e43', '70e71a5c-7f8c-54ba-ac5d-899e2693dfdc', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'bf00892b-f263-5651-a5f3-8abcc6cf2e43' AND permission_id = 'e3695eff-f97b-596a-bb3e-48c51a170ada') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('969724fc-49de-5bf0-8133-9f0612e26b5c', 'bf00892b-f263-5651-a5f3-8abcc6cf2e43', 'e3695eff-f97b-596a-bb3e-48c51a170ada', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'bf00892b-f263-5651-a5f3-8abcc6cf2e43' AND permission_id = '2b88a6dd-e0b3-5a5f-bc8e-b12b3e6dfe4f') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('43ce54c2-bd2e-57c8-918a-fcd9b224c8a0', 'bf00892b-f263-5651-a5f3-8abcc6cf2e43', '2b88a6dd-e0b3-5a5f-bc8e-b12b3e6dfe4f', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'bf00892b-f263-5651-a5f3-8abcc6cf2e43' AND permission_id = '4f0c1f3c-3b82-520a-9712-ea2f769adaa8') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('7652339c-53a0-52ec-b220-fe4791f1fff0', 'bf00892b-f263-5651-a5f3-8abcc6cf2e43', '4f0c1f3c-3b82-520a-9712-ea2f769adaa8', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = 'bf00892b-f263-5651-a5f3-8abcc6cf2e43' AND permission_id = '9a1c32e4-65f0-584a-808f-264e8ccf73bd') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('8348a68f-2624-542c-b93a-c020c01f66ae', 'bf00892b-f263-5651-a5f3-8abcc6cf2e43', '9a1c32e4-65f0-584a-808f-264e8ccf73bd', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = '76711d2f-2434-5684-8e47-5ef601bc0e5b' AND permission_id = '3106a2c3-69ff-5368-a186-ab7e091dbdbe') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('d1643ded-94d9-53ce-90d9-1242520c813e', '76711d2f-2434-5684-8e47-5ef601bc0e5b', '3106a2c3-69ff-5368-a186-ab7e091dbdbe', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = '76711d2f-2434-5684-8e47-5ef601bc0e5b' AND permission_id = '51de2263-39dd-554f-af78-e6f7281b382c') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('27b20606-cb87-5f3d-96c7-96214d1c0a75', '76711d2f-2434-5684-8e47-5ef601bc0e5b', '51de2263-39dd-554f-af78-e6f7281b382c', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = '76711d2f-2434-5684-8e47-5ef601bc0e5b' AND permission_id = '9a1c32e4-65f0-584a-808f-264e8ccf73bd') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('6b5961bc-bb41-5b5f-b64a-40285c8e5eef', '76711d2f-2434-5684-8e47-5ef601bc0e5b', '9a1c32e4-65f0-584a-808f-264e8ccf73bd', SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM role_permissions WHERE role_id = '84eeceb4-0ef4-5f2b-ae22-ddd76e86f97e' AND permission_id = '8e83054c-3eb0-5cc8-90e2-f73fde59a877') INSERT INTO role_permissions (id, role_id, permission_id, created_at) VALUES ('88971deb-e608-5083-9c07-816d16e07832', '84eeceb4-0ef4-5f2b-ae22-ddd76e86f97e', '8e83054c-3eb0-5cc8-90e2-f73fde59a877', SYSUTCDATETIME());

GO

UPDATE alembic_version SET version_num='h2c4e6a8b0d1' WHERE alembic_version.version_num = 'g1b7d4c9e2a8';

GO

-- Running upgrade h2c4e6a8b0d1 -> i3d5f7b9c1e2

CREATE TABLE service_catalog (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    code VARCHAR(50) NOT NULL, 
    category VARCHAR(20) NOT NULL, 
    name_en NVARCHAR(200) NOT NULL, 
    name_ar NVARCHAR(200) NOT NULL, 
    loinc_code VARCHAR(20) NULL, 
    modality VARCHAR(10) NULL, 
    is_active BIT NOT NULL DEFAULT 1, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_service_catalog_category] CHECK (category IN ('lab_test','radiology_exam','consultation','procedure')), 
    CONSTRAINT [UQ_service_catalog_code] UNIQUE (code)
);

GO

CREATE TABLE provider_service_agreements (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    relationship_id UNIQUEIDENTIFIER NOT NULL, 
    source_provider_id UNIQUEIDENTIFIER NOT NULL, 
    target_provider_id UNIQUEIDENTIFIER NOT NULL, 
    contract_status VARCHAR(20) NOT NULL DEFAULT 'pending', 
    valid_from DATETIMEOFFSET NOT NULL, 
    valid_to DATETIMEOFFSET NULL, 
    created_by_provider_id UNIQUEIDENTIFIER NOT NULL, 
    created_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    activated_by_user_id UNIQUEIDENTIFIER NULL, 
    activated_at DATETIMEOFFSET NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_provider_service_agreements_activated] CHECK ((contract_status IN ('active','suspended','terminated') AND activated_at IS NOT NULL) OR contract_status = 'pending'), 
    CONSTRAINT [CK_provider_service_agreements_status] CHECK (contract_status IN ('pending','active','suspended','terminated')), 
    CONSTRAINT [CK_provider_service_agreements_distinct] CHECK (source_provider_id <> target_provider_id), 
    CONSTRAINT [CK_provider_service_agreements_validity] CHECK (valid_to IS NULL OR valid_to > valid_from), 
    CONSTRAINT [FK_provider_service_agreements_relationship] FOREIGN KEY(relationship_id, source_provider_id, target_provider_id) REFERENCES provider_relationships (id, provider_id, related_provider_id)
);

GO

CREATE INDEX [IX_provider_service_agreements_pair] ON provider_service_agreements (source_provider_id, target_provider_id, contract_status);

GO

CREATE TABLE provider_service_agreement_items (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    agreement_id UNIQUEIDENTIFIER NOT NULL, 
    service_catalog_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [FK_provider_service_agreement_items_agreement] FOREIGN KEY(agreement_id) REFERENCES provider_service_agreements (id), 
    CONSTRAINT [FK_provider_service_agreement_items_service] FOREIGN KEY(service_catalog_id) REFERENCES service_catalog (id), 
    CONSTRAINT [UQ_provider_service_agreement_items_pair] UNIQUE (agreement_id, service_catalog_id)
);

GO

CREATE TABLE service_requests (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    encounter_id UNIQUEIDENTIFIER NOT NULL, 
    requesting_doctor_id UNIQUEIDENTIFIER NOT NULL, 
    service_catalog_id UNIQUEIDENTIFIER NOT NULL, 
    priority VARCHAR(10) NOT NULL DEFAULT 'routine', 
    clinical_question NVARCHAR(500) NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'active', 
    requested_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_service_requests_priority] CHECK (priority IN ('routine','urgent','stat')), 
    CONSTRAINT [CK_service_requests_status] CHECK (status IN ('active','referred','completed','cancelled')), 
    CONSTRAINT [FK_service_requests_encounter] FOREIGN KEY(encounter_id, provider_id, patient_id) REFERENCES ehr_encounters (id, provider_id, patient_id), 
    CONSTRAINT [FK_service_requests_profile] FOREIGN KEY(patient_id, provider_id) REFERENCES patient_provider_profiles (patient_id, provider_id), 
    CONSTRAINT [FK_service_requests_doctor] FOREIGN KEY(requesting_doctor_id, provider_id) REFERENCES doctors (id, provider_id), 
    CONSTRAINT [FK_service_requests_service] FOREIGN KEY(service_catalog_id) REFERENCES service_catalog (id), 
    CONSTRAINT [UQ_service_requests_id_provider_patient] UNIQUE (id, provider_id, patient_id)
);

GO

CREATE INDEX [IX_service_requests_patient] ON service_requests (provider_id, patient_id, created_at);

GO

CREATE TABLE referrals (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    service_request_id UNIQUEIDENTIFIER NOT NULL, 
    source_provider_id UNIQUEIDENTIFIER NOT NULL, 
    destination_provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    relationship_id UNIQUEIDENTIFIER NOT NULL, 
    agreement_id UNIQUEIDENTIFIER NOT NULL, 
    consent_id UNIQUEIDENTIFIER NOT NULL, 
    authorization_reference VARCHAR(40) NOT NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'sent', 
    created_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    accepted_by_user_id UNIQUEIDENTIFIER NULL, 
    accepted_at DATETIMEOFFSET NULL, 
    rejection_reason NVARCHAR(300) NULL, 
    completed_at DATETIMEOFFSET NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_referrals_accepted] CHECK ((status IN ('accepted','completed') AND accepted_at IS NOT NULL) OR status NOT IN ('accepted','completed')), 
    CONSTRAINT [CK_referrals_status] CHECK (status IN ('sent','accepted','rejected','cancelled','completed')), 
    CONSTRAINT [CK_referrals_distinct] CHECK (source_provider_id <> destination_provider_id), 
    CONSTRAINT [FK_referrals_agreement] FOREIGN KEY(agreement_id) REFERENCES provider_service_agreements (id), 
    CONSTRAINT [FK_referrals_consent] FOREIGN KEY(consent_id) REFERENCES patient_consents (id), 
    CONSTRAINT [FK_referrals_destination] FOREIGN KEY(destination_provider_id) REFERENCES providers (id), 
    CONSTRAINT [FK_referrals_relationship] FOREIGN KEY(relationship_id) REFERENCES provider_relationships (id), 
    CONSTRAINT [FK_referrals_service_request] FOREIGN KEY(service_request_id, source_provider_id, patient_id) REFERENCES service_requests (id, provider_id, patient_id), 
    CONSTRAINT [UQ_referrals_authorization_reference] UNIQUE (authorization_reference), 
    CONSTRAINT [UQ_referrals_id_destination_patient] UNIQUE (id, destination_provider_id, patient_id), 
    CONSTRAINT [UQ_referrals_request_destination] UNIQUE (service_request_id, destination_provider_id)
);

GO

CREATE INDEX [IX_referrals_destination_status] ON referrals (destination_provider_id, status);

GO

CREATE INDEX [IX_referrals_source] ON referrals (source_provider_id, created_at);

GO

CREATE TABLE lab_orders (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    performing_provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    referral_id UNIQUEIDENTIFIER NOT NULL, 
    accession_no VARCHAR(40) NOT NULL, 
    external_accession_no VARCHAR(64) NULL, 
    priority VARCHAR(10) NOT NULL DEFAULT 'routine', 
    status VARCHAR(20) NOT NULL DEFAULT 'received', 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_lab_orders_priority] CHECK (priority IN ('routine','urgent','stat')), 
    CONSTRAINT [CK_lab_orders_status] CHECK (status IN ('received','accepted','collected','in_progress','resulted','cancelled')), 
    CONSTRAINT [FK_lab_orders_patient] FOREIGN KEY(patient_id) REFERENCES patients (id), 
    CONSTRAINT [FK_lab_orders_provider] FOREIGN KEY(performing_provider_id) REFERENCES providers (id), 
    CONSTRAINT [FK_lab_orders_referral] FOREIGN KEY(referral_id, performing_provider_id, patient_id) REFERENCES referrals (id, destination_provider_id, patient_id), 
    CONSTRAINT [UQ_lab_orders_id_provider_patient] UNIQUE (id, performing_provider_id, patient_id), 
    CONSTRAINT [UQ_lab_orders_provider_accession] UNIQUE (performing_provider_id, accession_no), 
    CONSTRAINT [UQ_lab_orders_referral] UNIQUE (referral_id)
);

GO

CREATE INDEX [IX_lab_orders_provider_status] ON lab_orders (performing_provider_id, status, created_at);

GO

CREATE UNIQUE INDEX [UX_lab_orders_provider_external_accession] ON lab_orders (performing_provider_id, external_accession_no) WHERE external_accession_no IS NOT NULL;

GO

CREATE TABLE radiology_orders (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    performing_provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    referral_id UNIQUEIDENTIFIER NOT NULL, 
    service_catalog_id UNIQUEIDENTIFIER NOT NULL, 
    accession_uid VARCHAR(64) NOT NULL, 
    modality VARCHAR(10) NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'received', 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_radiology_orders_status] CHECK (status IN ('received','accepted','collected','in_progress','resulted','cancelled')), 
    CONSTRAINT [FK_radiology_orders_patient] FOREIGN KEY(patient_id) REFERENCES patients (id), 
    CONSTRAINT [FK_radiology_orders_provider] FOREIGN KEY(performing_provider_id) REFERENCES providers (id), 
    CONSTRAINT [FK_radiology_orders_referral] FOREIGN KEY(referral_id, performing_provider_id, patient_id) REFERENCES referrals (id, destination_provider_id, patient_id), 
    CONSTRAINT [FK_radiology_orders_service] FOREIGN KEY(service_catalog_id) REFERENCES service_catalog (id), 
    CONSTRAINT [UQ_radiology_orders_id_provider_patient] UNIQUE (id, performing_provider_id, patient_id), 
    CONSTRAINT [UQ_radiology_orders_provider_accession] UNIQUE (performing_provider_id, accession_uid), 
    CONSTRAINT [UQ_radiology_orders_referral] UNIQUE (referral_id)
);

GO

CREATE INDEX [IX_radiology_orders_provider_status] ON radiology_orders (performing_provider_id, status, created_at);

GO

CREATE TABLE lab_order_items (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    lab_order_id UNIQUEIDENTIFIER NOT NULL, 
    service_catalog_id UNIQUEIDENTIFIER NOT NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'pending', 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_lab_order_items_status] CHECK (status IN ('pending','resulted','cancelled')), 
    CONSTRAINT [FK_lab_order_items_order] FOREIGN KEY(lab_order_id) REFERENCES lab_orders (id), 
    CONSTRAINT [FK_lab_order_items_service] FOREIGN KEY(service_catalog_id) REFERENCES service_catalog (id), 
    CONSTRAINT [UQ_lab_order_items_order_service] UNIQUE (lab_order_id, service_catalog_id)
);

GO

CREATE TABLE radiology_studies (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    radiology_order_id UNIQUEIDENTIFIER NOT NULL, 
    performing_provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    study_instance_uid VARCHAR(64) NOT NULL, 
    modality VARCHAR(10) NOT NULL, 
    performed_at DATETIMEOFFSET NOT NULL, 
    storage_reference VARCHAR(300) NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'acquired', 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_radiology_studies_status] CHECK (status IN ('acquired','available','cancelled')), 
    CONSTRAINT [FK_radiology_studies_order] FOREIGN KEY(radiology_order_id, performing_provider_id, patient_id) REFERENCES radiology_orders (id, performing_provider_id, patient_id), 
    CONSTRAINT [UQ_radiology_studies_id_provider_patient] UNIQUE (id, performing_provider_id, patient_id), 
    CONSTRAINT [UQ_radiology_studies_uid] UNIQUE (performing_provider_id, study_instance_uid)
);

GO

CREATE TABLE specimens (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    lab_order_id UNIQUEIDENTIFIER NOT NULL, 
    performing_provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    specimen_type VARCHAR(40) NOT NULL, 
    container_barcode VARCHAR(64) NULL, 
    collected_at DATETIMEOFFSET NOT NULL, 
    collected_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'collected', 
    rejection_reason NVARCHAR(300) NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_specimens_rejection] CHECK (status <> 'rejected' OR rejection_reason IS NOT NULL), 
    CONSTRAINT [CK_specimens_status] CHECK (status IN ('collected','received','rejected','consumed')), 
    CONSTRAINT [FK_specimens_lab_order] FOREIGN KEY(lab_order_id, performing_provider_id, patient_id) REFERENCES lab_orders (id, performing_provider_id, patient_id)
);

GO

CREATE INDEX [IX_specimens_order] ON specimens (lab_order_id);

GO

CREATE UNIQUE INDEX [UX_specimens_provider_barcode] ON specimens (performing_provider_id, container_barcode) WHERE container_barcode IS NOT NULL;

GO

ALTER TABLE services ADD service_catalog_id UNIQUEIDENTIFIER NULL;

GO

ALTER TABLE services ADD CONSTRAINT [FK_services_service_catalog] FOREIGN KEY(service_catalog_id) REFERENCES service_catalog (id);

GO

UPDATE alembic_version SET version_num='i3d5f7b9c1e2' WHERE alembic_version.version_num = 'h2c4e6a8b0d1';

GO

-- Running upgrade i3d5f7b9c1e2 -> j4e6a8c0d2f3

CREATE TABLE diagnostic_reports (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    report_type VARCHAR(10) NOT NULL, 
    title NVARCHAR(200) NOT NULL, 
    encounter_id UNIQUEIDENTIFIER NULL, 
    referral_id UNIQUEIDENTIFIER NULL, 
    lab_order_id UNIQUEIDENTIFIER NULL, 
    radiology_order_id UNIQUEIDENTIFIER NULL, 
    radiology_study_id UNIQUEIDENTIFIER NULL, 
    ai_lab_report_id UNIQUEIDENTIFIER NULL, 
    ai_radiology_report_id UNIQUEIDENTIFIER NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'draft', 
    current_revision_no INTEGER NOT NULL DEFAULT 1, 
    released_revision_no INTEGER NULL, 
    released_at DATETIMEOFFSET NULL, 
    released_by_user_id UNIQUEIDENTIFIER NULL, 
    created_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_diagnostic_reports_typed_links] CHECK ((report_type = 'lab' AND radiology_order_id IS NULL AND radiology_study_id IS NULL AND ai_radiology_report_id IS NULL) OR (report_type = 'radiology' AND lab_order_id IS NULL AND ai_lab_report_id IS NULL)), 
    CONSTRAINT [CK_diagnostic_reports_released] CHECK ((status IN ('released','amended') AND released_at IS NOT NULL AND released_revision_no IS NOT NULL) OR (status IN ('draft','under_review') AND released_at IS NULL)), 
    CONSTRAINT [CK_diagnostic_reports_type] CHECK (report_type IN ('lab','radiology')), 
    CONSTRAINT [CK_diagnostic_reports_status] CHECK (status IN ('draft','under_review','released','amended')), 
    CONSTRAINT [CK_diagnostic_reports_revision] CHECK (current_revision_no >= 1), 
    CONSTRAINT [FK_diagnostic_reports_ai_lab_report] FOREIGN KEY(ai_lab_report_id) REFERENCES lab_reports (id), 
    CONSTRAINT [FK_diagnostic_reports_ai_radiology_report] FOREIGN KEY(ai_radiology_report_id) REFERENCES radiology_reports (id), 
    CONSTRAINT [FK_diagnostic_reports_encounter] FOREIGN KEY(encounter_id, provider_id, patient_id) REFERENCES ehr_encounters (id, provider_id, patient_id), 
    CONSTRAINT [FK_diagnostic_reports_lab_order] FOREIGN KEY(lab_order_id, provider_id, patient_id) REFERENCES lab_orders (id, performing_provider_id, patient_id), 
    CONSTRAINT [FK_diagnostic_reports_profile] FOREIGN KEY(patient_id, provider_id) REFERENCES patient_provider_profiles (patient_id, provider_id), 
    CONSTRAINT [FK_diagnostic_reports_radiology_order] FOREIGN KEY(radiology_order_id, provider_id, patient_id) REFERENCES radiology_orders (id, performing_provider_id, patient_id), 
    CONSTRAINT [FK_diagnostic_reports_radiology_study] FOREIGN KEY(radiology_study_id, provider_id, patient_id) REFERENCES radiology_studies (id, performing_provider_id, patient_id), 
    CONSTRAINT [FK_diagnostic_reports_referral] FOREIGN KEY(referral_id) REFERENCES referrals (id), 
    CONSTRAINT [UQ_diagnostic_reports_id_provider_patient] UNIQUE (id, provider_id, patient_id)
);

GO

CREATE INDEX [IX_diagnostic_reports_patient_released] ON diagnostic_reports (patient_id, released_at);

GO

CREATE INDEX [IX_diagnostic_reports_provider_status] ON diagnostic_reports (provider_id, status, updated_at);

GO

CREATE TABLE diagnostic_ai_reviews (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    diagnostic_report_id UNIQUEIDENTIFIER NOT NULL, 
    lab_report_id UNIQUEIDENTIFIER NULL, 
    radiology_report_id UNIQUEIDENTIFIER NULL, 
    decision VARCHAR(20) NOT NULL, 
    reviewer_user_id UNIQUEIDENTIFIER NOT NULL, 
    note NVARCHAR(500) NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    is_current BIT NOT NULL DEFAULT 1, 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_diagnostic_ai_reviews_decision] CHECK (decision IN ('accepted','corrected','rejected')), 
    CONSTRAINT [CK_diagnostic_ai_reviews_subject] CHECK ((lab_report_id IS NOT NULL AND radiology_report_id IS NULL) OR (lab_report_id IS NULL AND radiology_report_id IS NOT NULL)), 
    CONSTRAINT [FK_diagnostic_ai_reviews_report] FOREIGN KEY(diagnostic_report_id) REFERENCES diagnostic_reports (id), 
    CONSTRAINT [FK_diagnostic_ai_reviews_lab_report] FOREIGN KEY(lab_report_id) REFERENCES lab_reports (id), 
    CONSTRAINT [FK_diagnostic_ai_reviews_provider] FOREIGN KEY(provider_id) REFERENCES providers (id), 
    CONSTRAINT [FK_diagnostic_ai_reviews_radiology_report] FOREIGN KEY(radiology_report_id) REFERENCES radiology_reports (id)
);

GO

CREATE INDEX [IX_diagnostic_ai_reviews_report] ON diagnostic_ai_reviews (diagnostic_report_id);

GO

CREATE TABLE medical_documents (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    diagnostic_report_id UNIQUEIDENTIFIER NULL, 
    diagnostic_attachment_id UNIQUEIDENTIFIER NULL, 
    service_event_id UNIQUEIDENTIFIER NULL, 
    document_type VARCHAR(40) NOT NULL, 
    storage_backend VARCHAR(20) NOT NULL, 
    storage_key VARCHAR(300) NOT NULL, 
    content_sha256 VARCHAR(64) NOT NULL, 
    mime_type VARCHAR(100) NOT NULL, 
    size_bytes BIGINT NOT NULL, 
    scan_status VARCHAR(20) NOT NULL DEFAULT 'pending', 
    scanned_at DATETIMEOFFSET NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'active', 
    release_status VARCHAR(20) NOT NULL DEFAULT 'unreleased', 
    uploaded_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_medical_documents_releasable] CHECK (release_status <> 'released' OR (status = 'active' AND scan_status IN ('clean','not_scanned'))), 
    CONSTRAINT [CK_medical_documents_release_status] CHECK (release_status IN ('unreleased','released','withheld')), 
    CONSTRAINT [CK_medical_documents_scan_status] CHECK (scan_status IN ('pending','clean','infected','error','not_scanned')), 
    CONSTRAINT [CK_medical_documents_status] CHECK (status IN ('active','quarantined','superseded','archived')), 
    CONSTRAINT [CK_medical_documents_size] CHECK (size_bytes > 0), 
    CONSTRAINT [FK_medical_documents_attachment] FOREIGN KEY(diagnostic_attachment_id) REFERENCES diagnostic_attachments (id), 
    CONSTRAINT [FK_medical_documents_report] FOREIGN KEY(diagnostic_report_id, provider_id, patient_id) REFERENCES diagnostic_reports (id, provider_id, patient_id), 
    CONSTRAINT [FK_medical_documents_profile] FOREIGN KEY(patient_id, provider_id) REFERENCES patient_provider_profiles (patient_id, provider_id), 
    CONSTRAINT [UQ_medical_documents_storage_key] UNIQUE (storage_key)
);

GO

CREATE INDEX [IX_medical_documents_patient] ON medical_documents (provider_id, patient_id, created_at);

GO

CREATE TABLE report_access_grants (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    diagnostic_report_id UNIQUEIDENTIFIER NOT NULL, 
    owner_provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    grantee_provider_id UNIQUEIDENTIFIER NOT NULL, 
    referral_id UNIQUEIDENTIFIER NULL, 
    consent_id UNIQUEIDENTIFIER NULL, 
    purpose VARCHAR(30) NOT NULL, 
    granted_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    expires_at DATETIMEOFFSET NOT NULL, 
    revoked_at DATETIMEOFFSET NULL, 
    revoked_reason NVARCHAR(300) NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_report_access_grants_purpose] CHECK (purpose IN ('referral_results','treatment','patient_request')), 
    CONSTRAINT [CK_report_access_grants_expiry] CHECK (expires_at > granted_at), 
    CONSTRAINT [CK_report_access_grants_distinct] CHECK (owner_provider_id <> grantee_provider_id), 
    CONSTRAINT [FK_report_access_grants_consent] FOREIGN KEY(consent_id) REFERENCES patient_consents (id), 
    CONSTRAINT [FK_report_access_grants_report] FOREIGN KEY(diagnostic_report_id, owner_provider_id, patient_id) REFERENCES diagnostic_reports (id, provider_id, patient_id), 
    CONSTRAINT [FK_report_access_grants_grantee] FOREIGN KEY(grantee_provider_id) REFERENCES providers (id), 
    CONSTRAINT [FK_report_access_grants_referral] FOREIGN KEY(referral_id) REFERENCES referrals (id)
);

GO

CREATE INDEX [IX_report_access_grants_grantee] ON report_access_grants (grantee_provider_id, patient_id);

GO

CREATE UNIQUE INDEX [UX_report_access_grants_active] ON report_access_grants (diagnostic_report_id, grantee_provider_id) WHERE revoked_at IS NULL;

GO

CREATE TABLE report_revisions (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    diagnostic_report_id UNIQUEIDENTIFIER NOT NULL, 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    revision_no INTEGER NOT NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'draft', 
    content_json NVARCHAR(max) NOT NULL, 
    content_sha256 VARCHAR(64) NOT NULL, 
    lab_report_id UNIQUEIDENTIFIER NULL, 
    change_reason NVARCHAR(500) NULL, 
    created_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    submitted_at DATETIMEOFFSET NULL, 
    submitted_by_user_id UNIQUEIDENTIFIER NULL, 
    approved_at DATETIMEOFFSET NULL, 
    approved_by_user_id UNIQUEIDENTIFIER NULL, 
    released_at DATETIMEOFFSET NULL, 
    released_by_user_id UNIQUEIDENTIFIER NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_report_revisions_released] CHECK ((status IN ('released','superseded') AND released_at IS NOT NULL AND released_by_user_id IS NOT NULL) OR status NOT IN ('released','superseded')), 
    CONSTRAINT [CK_report_revisions_status] CHECK (status IN ('draft','under_review','approved','released','superseded','rejected')), 
    CONSTRAINT [CK_report_revisions_amend_reason] CHECK (revision_no = 1 OR (change_reason IS NOT NULL AND LEN(LTRIM(RTRIM(change_reason))) > 0)), 
    CONSTRAINT [CK_report_revisions_number] CHECK (revision_no >= 1), 
    CONSTRAINT [FK_report_revisions_report] FOREIGN KEY(diagnostic_report_id, provider_id, patient_id) REFERENCES diagnostic_reports (id, provider_id, patient_id), 
    CONSTRAINT [FK_report_revisions_lab_report] FOREIGN KEY(lab_report_id) REFERENCES lab_reports (id), 
    CONSTRAINT [UQ_report_revisions_number] UNIQUE (diagnostic_report_id, revision_no), 
    CONSTRAINT [UQ_report_revisions_id_report] UNIQUE (id, diagnostic_report_id)
);

GO

CREATE TABLE patient_identity_verifications (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    subject_type VARCHAR(20) NOT NULL, 
    lab_order_id UNIQUEIDENTIFIER NULL, 
    medical_document_id UNIQUEIDENTIFIER NULL, 
    matched_on VARCHAR(200) NOT NULL, 
    outcome VARCHAR(20) NOT NULL, 
    verified_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    resolution_note NVARCHAR(500) NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_patient_identity_verifications_typed] CHECK ((subject_type = 'lab_order' AND lab_order_id IS NOT NULL AND medical_document_id IS NULL) OR (subject_type = 'medical_document' AND medical_document_id IS NOT NULL AND lab_order_id IS NULL)), 
    CONSTRAINT [CK_patient_identity_verifications_outcome] CHECK (outcome IN ('matched','mismatch','quarantined','resolved')), 
    CONSTRAINT [CK_patient_identity_verifications_subject] CHECK (subject_type IN ('lab_order','medical_document')), 
    CONSTRAINT [FK_patient_identity_verifications_lab_order] FOREIGN KEY(lab_order_id) REFERENCES lab_orders (id), 
    CONSTRAINT [FK_patient_identity_verifications_document] FOREIGN KEY(medical_document_id) REFERENCES medical_documents (id), 
    CONSTRAINT [FK_patient_identity_verifications_patient] FOREIGN KEY(patient_id) REFERENCES patients (id), 
    CONSTRAINT [FK_patient_identity_verifications_provider] FOREIGN KEY(provider_id) REFERENCES providers (id)
);

GO

CREATE INDEX [IX_patient_identity_verifications_provider] ON patient_identity_verifications (provider_id, outcome, created_at);

GO

CREATE TABLE report_reviews (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    diagnostic_report_id UNIQUEIDENTIFIER NOT NULL, 
    revision_id UNIQUEIDENTIFIER NOT NULL, 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    reviewer_user_id UNIQUEIDENTIFIER NOT NULL, 
    reviewer_membership_id UNIQUEIDENTIFIER NOT NULL, 
    action VARCHAR(20) NOT NULL, 
    comment NVARCHAR(1000) NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_report_reviews_reject_comment] CHECK (action <> 'reject' OR (comment IS NOT NULL AND LEN(LTRIM(RTRIM(comment))) > 0)), 
    CONSTRAINT [CK_report_reviews_action] CHECK (action IN ('submit','approve','reject','release','amend')), 
    CONSTRAINT [FK_report_reviews_reviewer] FOREIGN KEY(reviewer_membership_id, reviewer_user_id, provider_id) REFERENCES provider_memberships (id, user_id, provider_id), 
    CONSTRAINT [FK_report_reviews_revision] FOREIGN KEY(revision_id, diagnostic_report_id) REFERENCES report_revisions (id, diagnostic_report_id)
);

GO

CREATE INDEX [IX_report_reviews_report] ON report_reviews (diagnostic_report_id, created_at);

GO

ALTER TABLE lab_reports DROP CONSTRAINT [UQ_lab_reports_diagnostic_attachment];

GO

ALTER TABLE lab_reports DROP CONSTRAINT [FK_lab_reports_diagnostic_attachment];

GO

ALTER TABLE lab_reports ALTER COLUMN diagnostic_attachment_id UNIQUEIDENTIFIER NULL;

GO

ALTER TABLE lab_reports ADD CONSTRAINT [FK_lab_reports_diagnostic_attachment] FOREIGN KEY(diagnostic_attachment_id) REFERENCES diagnostic_attachments (id);

GO

CREATE UNIQUE INDEX [UX_lab_reports_diagnostic_attachment] ON lab_reports (diagnostic_attachment_id) WHERE diagnostic_attachment_id IS NOT NULL;

GO

ALTER TABLE lab_reports ADD source VARCHAR(20) NOT NULL DEFAULT 'ai_extraction';

GO

ALTER TABLE lab_reports ADD lab_order_id UNIQUEIDENTIFIER NULL;

GO

ALTER TABLE lab_reports ADD entered_by_user_id UNIQUEIDENTIFIER NULL;

GO

ALTER TABLE lab_reports ADD CONSTRAINT [CK_lab_reports_source] CHECK (source IN ('ai_extraction','manual_entry'));

GO

ALTER TABLE lab_reports ADD CONSTRAINT [CK_lab_reports_ai_attachment] CHECK (source <> 'ai_extraction' OR diagnostic_attachment_id IS NOT NULL);

GO

ALTER TABLE lab_reports ADD CONSTRAINT [FK_lab_reports_lab_order] FOREIGN KEY(lab_order_id, provider_id, patient_id) REFERENCES lab_orders (id, performing_provider_id, patient_id);

GO

CREATE OR ALTER TRIGGER dbo.TR_report_revisions_protect_released
        ON dbo.report_revisions
        AFTER UPDATE, DELETE
        AS
        BEGIN
            SET NOCOUNT ON;
            IF EXISTS (
                SELECT 1
                FROM deleted d
                LEFT JOIN inserted i ON i.id = d.id
                WHERE d.status IN ('released', 'superseded')
                  AND (   i.id IS NULL
                       OR i.content_json <> d.content_json
                       OR i.content_sha256 <> d.content_sha256
                       OR ISNULL(CONVERT(NVARCHAR(36), i.lab_report_id), N'') <> ISNULL(CONVERT(NVARCHAR(36), d.lab_report_id), N'')
                       OR i.revision_no <> d.revision_no
                       OR i.diagnostic_report_id <> d.diagnostic_report_id
                       OR i.released_at <> d.released_at
                       OR i.released_by_user_id <> d.released_by_user_id
                       OR NOT (i.status = d.status OR (d.status = 'released' AND i.status = 'superseded')))
            )
            BEGIN
                RAISERROR(N'Released report revisions cannot be changed or deleted. Amend the report instead.', 16, 1);
                ROLLBACK TRANSACTION;
            END
        END;

GO

UPDATE alembic_version SET version_num='j4e6a8c0d2f3' WHERE alembic_version.version_num = 'i3d5f7b9c1e2';

GO

-- Running upgrade j4e6a8c0d2f3 -> k5f7b9d1e3a4

CREATE TABLE background_jobs (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    job_type VARCHAR(60) NOT NULL, 
    state VARCHAR(20) NOT NULL DEFAULT 'queued', 
    retry_count INTEGER NOT NULL DEFAULT 0, 
    max_retries INTEGER NOT NULL DEFAULT 5, 
    run_after DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    dedupe_key VARCHAR(120) NULL, 
    correlation_id VARCHAR(64) NULL, 
    payload_json NVARCHAR(max) NULL, 
    locked_by VARCHAR(80) NULL, 
    started_at DATETIMEOFFSET NULL, 
    finished_at DATETIMEOFFSET NULL, 
    last_error_code VARCHAR(60) NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_background_jobs_state] CHECK (state IN ('queued','running','succeeded','failed','dead_letter')), 
    CONSTRAINT [CK_background_jobs_retry_count] CHECK (retry_count >= 0)
);

GO

CREATE INDEX [IX_background_jobs_due] ON background_jobs (state, run_after);

GO

CREATE UNIQUE INDEX [UX_background_jobs_dedupe] ON background_jobs (dedupe_key) WHERE dedupe_key IS NOT NULL;

GO

CREATE TABLE inbox_events (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    consumer_name VARCHAR(60) NOT NULL, 
    event_id UNIQUEIDENTIFIER NOT NULL, 
    event_type VARCHAR(60) NOT NULL, 
    processed_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [UQ_inbox_events_consumer_event] UNIQUE (consumer_name, event_id)
);

GO

CREATE TABLE notification_templates (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    code VARCHAR(60) NOT NULL, 
    event_type VARCHAR(60) NOT NULL, 
    channel VARCHAR(20) NOT NULL, 
    locale VARCHAR(5) NOT NULL, 
    title_text NVARCHAR(120) NULL, 
    body_text NVARCHAR(500) NOT NULL, 
    is_active BIT NOT NULL DEFAULT 1, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_notification_templates_neutral] CHECK (body_text NOT LIKE '%{%' AND body_text NOT LIKE '%http%'), 
    CONSTRAINT [CK_notification_templates_channel] CHECK (channel IN ('in_app','push','sms','whatsapp','email')), 
    CONSTRAINT [CK_notification_templates_locale] CHECK (locale IN ('ar','en')), 
    CONSTRAINT [UQ_notification_templates_code_channel_locale] UNIQUE (code, channel, locale)
);

GO

CREATE TABLE webhook_receipts (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    source VARCHAR(40) NOT NULL, 
    external_event_id VARCHAR(120) NOT NULL, 
    event_type VARCHAR(60) NOT NULL, 
    signature_verified BIT NOT NULL, 
    payload_sha256 VARCHAR(64) NOT NULL, 
    status VARCHAR(20) NOT NULL, 
    error_code VARCHAR(60) NULL, 
    received_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    processed_at DATETIMEOFFSET NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_webhook_receipts_status] CHECK (status IN ('accepted','rejected','processed','failed')), 
    CONSTRAINT [UQ_webhook_receipts_external_event] UNIQUE (source, external_event_id)
);

GO

CREATE TABLE outbox_events (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    event_type VARCHAR(60) NOT NULL, 
    aggregate_type VARCHAR(40) NOT NULL, 
    aggregate_id UNIQUEIDENTIFIER NOT NULL, 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NULL, 
    payload_json NVARCHAR(max) NOT NULL, 
    correlation_id VARCHAR(64) NULL, 
    occurred_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    published_at DATETIMEOFFSET NULL, 
    publish_attempts INTEGER NOT NULL DEFAULT 0, 
    last_error_code VARCHAR(60) NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_outbox_events_attempts] CHECK (publish_attempts >= 0), 
    CONSTRAINT [FK_outbox_events_patient] FOREIGN KEY(patient_id) REFERENCES patients (id), 
    CONSTRAINT [FK_outbox_events_provider] FOREIGN KEY(provider_id) REFERENCES providers (id)
);

GO

CREATE INDEX [IX_outbox_events_aggregate] ON outbox_events (aggregate_type, aggregate_id);

GO

CREATE INDEX [IX_outbox_events_unpublished] ON outbox_events (published_at, occurred_at);

GO

CREATE TABLE patient_notification_preferences (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    channel VARCHAR(20) NOT NULL, 
    opt_in BIT NOT NULL DEFAULT 0, 
    locale VARCHAR(5) NOT NULL DEFAULT 'ar', 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_patient_notification_preferences_channel] CHECK (channel IN ('in_app','push','sms','whatsapp','email')), 
    CONSTRAINT [CK_patient_notification_preferences_locale] CHECK (locale IN ('ar','en')), 
    CONSTRAINT [FK_patient_notification_preferences_patient] FOREIGN KEY(patient_id) REFERENCES patients (id), 
    CONSTRAINT [UQ_patient_notification_preferences_channel] UNIQUE (patient_id, channel)
);

GO

CREATE TABLE notification_jobs (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    event_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    channel VARCHAR(20) NOT NULL, 
    template_code VARCHAR(60) NOT NULL, 
    locale VARCHAR(5) NOT NULL, 
    destination_contact_id UNIQUEIDENTIFIER NULL, 
    dedupe_key VARCHAR(64) NOT NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'pending', 
    attempts INTEGER NOT NULL DEFAULT 0, 
    max_attempts INTEGER NOT NULL DEFAULT 5, 
    next_attempt_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    provider_message_id VARCHAR(120) NULL, 
    last_error_code VARCHAR(60) NULL, 
    sent_at DATETIMEOFFSET NULL, 
    read_at DATETIMEOFFSET NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_notification_jobs_destination] CHECK (channel = 'in_app' OR destination_contact_id IS NOT NULL OR channel = 'push'), 
    CONSTRAINT [CK_notification_jobs_channel] CHECK (channel IN ('in_app','push','sms','whatsapp','email')), 
    CONSTRAINT [CK_notification_jobs_status] CHECK (status IN ('pending','sending','sent','retry','dead_letter','cancelled')), 
    CONSTRAINT [CK_notification_jobs_attempts] CHECK (attempts >= 0 AND attempts <= max_attempts), 
    CONSTRAINT [FK_notification_jobs_contact] FOREIGN KEY(destination_contact_id) REFERENCES patient_contacts (id), 
    CONSTRAINT [FK_notification_jobs_event] FOREIGN KEY(event_id) REFERENCES outbox_events (id), 
    CONSTRAINT [FK_notification_jobs_patient] FOREIGN KEY(patient_id) REFERENCES patients (id), 
    CONSTRAINT [FK_notification_jobs_provider] FOREIGN KEY(provider_id) REFERENCES providers (id), 
    CONSTRAINT [UQ_notification_jobs_dedupe_key] UNIQUE (dedupe_key)
);

GO

CREATE INDEX [IX_notification_jobs_due] ON notification_jobs (status, next_attempt_at);

GO

CREATE INDEX [IX_notification_jobs_patient_inbox] ON notification_jobs (patient_id, channel, created_at);

GO

CREATE TABLE notification_delivery_logs (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    job_id UNIQUEIDENTIFIER NOT NULL, 
    attempt_no INTEGER NOT NULL, 
    outcome VARCHAR(20) NOT NULL, 
    error_code VARCHAR(60) NULL, 
    provider_message_id VARCHAR(120) NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_notification_delivery_logs_outcome] CHECK (outcome IN ('sent','failed','delivered','undeliverable','dead_letter')), 
    CONSTRAINT [FK_notification_delivery_logs_job] FOREIGN KEY(job_id) REFERENCES notification_jobs (id), 
    CONSTRAINT [UQ_notification_delivery_logs_attempt] UNIQUE (job_id, attempt_no, outcome)
);

GO

CREATE TABLE service_events (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    event_type VARCHAR(20) NOT NULL, 
    encounter_id UNIQUEIDENTIFIER NULL, 
    service_catalog_id UNIQUEIDENTIFIER NULL, 
    referral_id UNIQUEIDENTIFIER NULL, 
    title NVARCHAR(200) NOT NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'completed', 
    occurred_at DATETIMEOFFSET NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_service_events_type] CHECK (event_type IN ('lab_test','radiology_exam','consultation','procedure')), 
    CONSTRAINT [CK_service_events_status] CHECK (status IN ('completed','cancelled')), 
    CONSTRAINT [FK_service_events_encounter] FOREIGN KEY(encounter_id, provider_id, patient_id) REFERENCES ehr_encounters (id, provider_id, patient_id), 
    CONSTRAINT [FK_service_events_profile] FOREIGN KEY(patient_id, provider_id) REFERENCES patient_provider_profiles (patient_id, provider_id), 
    CONSTRAINT [FK_service_events_referral] FOREIGN KEY(referral_id) REFERENCES referrals (id), 
    CONSTRAINT [FK_service_events_service] FOREIGN KEY(service_catalog_id) REFERENCES service_catalog (id), 
    CONSTRAINT [UQ_service_events_id_provider_patient] UNIQUE (id, provider_id, patient_id)
);

GO

CREATE INDEX [IX_service_events_patient] ON service_events (patient_id, occurred_at);

GO

CREATE TABLE record_release_events (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    resource_type VARCHAR(30) NOT NULL, 
    diagnostic_report_id UNIQUEIDENTIFIER NULL, 
    clinical_note_id UNIQUEIDENTIFIER NULL, 
    revision_no INTEGER NOT NULL, 
    release_kind VARCHAR(20) NOT NULL, 
    service_event_id UNIQUEIDENTIFIER NULL, 
    released_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    released_at DATETIMEOFFSET NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_record_release_events_typed] CHECK ((resource_type = 'diagnostic_report' AND diagnostic_report_id IS NOT NULL AND clinical_note_id IS NULL) OR (resource_type = 'clinical_note' AND clinical_note_id IS NOT NULL AND diagnostic_report_id IS NULL)), 
    CONSTRAINT [CK_record_release_events_kind] CHECK (release_kind IN ('initial','amendment')), 
    CONSTRAINT [CK_record_release_events_resource_type] CHECK (resource_type IN ('diagnostic_report','clinical_note')), 
    CONSTRAINT [FK_record_release_events_note] FOREIGN KEY(clinical_note_id) REFERENCES clinical_notes (id), 
    CONSTRAINT [FK_record_release_events_report] FOREIGN KEY(diagnostic_report_id, provider_id, patient_id) REFERENCES diagnostic_reports (id, provider_id, patient_id), 
    CONSTRAINT [FK_record_release_events_service_event] FOREIGN KEY(service_event_id, provider_id, patient_id) REFERENCES service_events (id, provider_id, patient_id)
);

GO

CREATE INDEX [IX_record_release_events_patient] ON record_release_events (patient_id, released_at);

GO

CREATE UNIQUE INDEX [UX_record_release_events_note_revision] ON record_release_events (clinical_note_id, revision_no) WHERE clinical_note_id IS NOT NULL;

GO

CREATE UNIQUE INDEX [UX_record_release_events_report_revision] ON record_release_events (diagnostic_report_id, revision_no) WHERE diagnostic_report_id IS NOT NULL;

GO

CREATE TABLE patient_record_index (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    source_provider_id UNIQUEIDENTIFIER NOT NULL, 
    resource_type VARCHAR(30) NOT NULL, 
    resource_id UNIQUEIDENTIFIER NOT NULL, 
    diagnostic_report_id UNIQUEIDENTIFIER NULL, 
    clinical_note_id UNIQUEIDENTIFIER NULL, 
    release_id UNIQUEIDENTIFIER NOT NULL, 
    service_event_id UNIQUEIDENTIFIER NULL, 
    category VARCHAR(30) NOT NULL, 
    title NVARCHAR(200) NOT NULL, 
    released_at DATETIMEOFFSET NOT NULL, 
    is_current BIT NOT NULL DEFAULT 1, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_patient_record_index_typed] CHECK ((resource_type = 'diagnostic_report' AND diagnostic_report_id IS NOT NULL AND clinical_note_id IS NULL AND resource_id = diagnostic_report_id) OR (resource_type = 'clinical_note' AND clinical_note_id IS NOT NULL AND diagnostic_report_id IS NULL AND resource_id = clinical_note_id)), 
    CONSTRAINT [CK_patient_record_index_resource_type] CHECK (resource_type IN ('diagnostic_report','clinical_note')), 
    CONSTRAINT [FK_patient_record_index_note] FOREIGN KEY(clinical_note_id) REFERENCES clinical_notes (id), 
    CONSTRAINT [FK_patient_record_index_report] FOREIGN KEY(diagnostic_report_id, source_provider_id, patient_id) REFERENCES diagnostic_reports (id, provider_id, patient_id), 
    CONSTRAINT [FK_patient_record_index_patient] FOREIGN KEY(patient_id) REFERENCES patients (id), 
    CONSTRAINT [FK_patient_record_index_release] FOREIGN KEY(release_id) REFERENCES record_release_events (id), 
    CONSTRAINT [FK_patient_record_index_service_event] FOREIGN KEY(service_event_id, source_provider_id, patient_id) REFERENCES service_events (id, provider_id, patient_id), 
    CONSTRAINT [FK_patient_record_index_provider] FOREIGN KEY(source_provider_id) REFERENCES providers (id), 
    CONSTRAINT [UQ_patient_record_index_entry] UNIQUE (patient_id, source_provider_id, resource_type, resource_id, release_id)
);

GO

CREATE INDEX [IX_patient_record_index_timeline] ON patient_record_index (patient_id, is_current, released_at);

GO

ALTER TABLE medical_documents ADD CONSTRAINT [FK_medical_documents_service_event] FOREIGN KEY(service_event_id) REFERENCES service_events (id);

GO

CREATE OR ALTER TRIGGER dbo.TR_record_release_events_append_only
        ON dbo.record_release_events
        AFTER UPDATE, DELETE
        AS
        BEGIN
            SET NOCOUNT ON;
            RAISERROR(N'Record release events are append-only.', 16, 1);
            ROLLBACK TRANSACTION;
        END;

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'in_app' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('5f95ff83-857f-5c5f-87d6-8f09684587df', 'lab_report_ready', 'lab.report.released', 'in_app', 'ar', N'تقرير المعمل جاهز', N'تقرير المعمل الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'push' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('44bc2472-4933-54de-b67e-05546c610cd7', 'lab_report_ready', 'lab.report.released', 'push', 'ar', N'تقرير المعمل جاهز', N'تقرير المعمل الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'sms' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('24bc904d-7933-50dd-aebe-f34e3f57522a', 'lab_report_ready', 'lab.report.released', 'sms', 'ar', N'تقرير المعمل جاهز', N'تقرير المعمل الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'whatsapp' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('f166d56f-f74c-5e87-8b8d-9a66c18dcf6d', 'lab_report_ready', 'lab.report.released', 'whatsapp', 'ar', N'تقرير المعمل جاهز', N'تقرير المعمل الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'email' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('793db1c4-057e-584c-b574-b4fac12301bd', 'lab_report_ready', 'lab.report.released', 'email', 'ar', N'تقرير المعمل جاهز', N'تقرير المعمل الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'in_app' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('5de45ee6-4c78-5c1e-8ef7-933cb1dd89de', 'lab_report_ready', 'lab.report.released', 'in_app', 'en', N'Laboratory report ready', N'Your laboratory report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'push' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('0bdca5af-5f7b-58b1-af6a-c48df1a3c87d', 'lab_report_ready', 'lab.report.released', 'push', 'en', N'Laboratory report ready', N'Your laboratory report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'sms' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('c264643e-7045-5944-bddf-7f8938856dda', 'lab_report_ready', 'lab.report.released', 'sms', 'en', N'Laboratory report ready', N'Your laboratory report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'whatsapp' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('7f00bab7-286d-50da-b3f7-62004cd52ab0', 'lab_report_ready', 'lab.report.released', 'whatsapp', 'en', N'Laboratory report ready', N'Your laboratory report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'lab_report_ready' AND channel = 'email' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('e00b7698-780e-58fa-bb18-941900e6812d', 'lab_report_ready', 'lab.report.released', 'email', 'en', N'Laboratory report ready', N'Your laboratory report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'in_app' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('23009ca9-7f4d-5968-87b2-b6ccf8ca677a', 'radiology_report_ready', 'radiology.report.released', 'in_app', 'ar', N'تقرير الأشعة جاهز', N'تقرير الأشعة الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'push' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('bed6202b-7e49-5c70-bdf2-933d37b3bdbd', 'radiology_report_ready', 'radiology.report.released', 'push', 'ar', N'تقرير الأشعة جاهز', N'تقرير الأشعة الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'sms' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('21bf3326-c303-526a-9140-ec712ee8e4fa', 'radiology_report_ready', 'radiology.report.released', 'sms', 'ar', N'تقرير الأشعة جاهز', N'تقرير الأشعة الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'whatsapp' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('47da9b74-2fec-5720-bccd-98af42a50aec', 'radiology_report_ready', 'radiology.report.released', 'whatsapp', 'ar', N'تقرير الأشعة جاهز', N'تقرير الأشعة الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'email' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('af807f20-209b-54e9-8338-94b7a687e824', 'radiology_report_ready', 'radiology.report.released', 'email', 'ar', N'تقرير الأشعة جاهز', N'تقرير الأشعة الخاص بك جاهز. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'in_app' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('a4fc0283-c4fe-57d3-a31e-0b55bbd996ee', 'radiology_report_ready', 'radiology.report.released', 'in_app', 'en', N'Imaging report ready', N'Your imaging report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'push' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('fe5a57f7-e78b-529f-a83c-7bea094aa1a8', 'radiology_report_ready', 'radiology.report.released', 'push', 'en', N'Imaging report ready', N'Your imaging report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'sms' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('cf07b31c-4b6b-5814-bc70-a0a9a442d603', 'radiology_report_ready', 'radiology.report.released', 'sms', 'en', N'Imaging report ready', N'Your imaging report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'whatsapp' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('93ba20bb-b275-55fb-8f91-9c3532243c14', 'radiology_report_ready', 'radiology.report.released', 'whatsapp', 'en', N'Imaging report ready', N'Your imaging report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'radiology_report_ready' AND channel = 'email' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('40ad1cdf-38c0-5a19-ae41-77faa3ab73c2', 'radiology_report_ready', 'radiology.report.released', 'email', 'en', N'Imaging report ready', N'Your imaging report is ready. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'in_app' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('cf875ef4-bc8f-538a-9964-7047fc6ec7ec', 'report_amended', 'report.amended', 'in_app', 'ar', N'تم تحديث تقرير', N'تم تحديث أحد تقاريرك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'push' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('5805a3a4-65ee-5c20-8a18-fa7e11d6f546', 'report_amended', 'report.amended', 'push', 'ar', N'تم تحديث تقرير', N'تم تحديث أحد تقاريرك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'sms' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('7413ca8c-1e9d-5258-9718-4fb8ded09150', 'report_amended', 'report.amended', 'sms', 'ar', N'تم تحديث تقرير', N'تم تحديث أحد تقاريرك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'whatsapp' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('c59d1d44-ee43-504f-8973-da588ad1fa8c', 'report_amended', 'report.amended', 'whatsapp', 'ar', N'تم تحديث تقرير', N'تم تحديث أحد تقاريرك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'email' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('eba684ab-c438-5725-aa87-7c7a41786e80', 'report_amended', 'report.amended', 'email', 'ar', N'تم تحديث تقرير', N'تم تحديث أحد تقاريرك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'in_app' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('6b69383a-35e9-5db9-bc2e-9f6cafe2aaaf', 'report_amended', 'report.amended', 'in_app', 'en', N'A report was updated', N'One of your reports was updated. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'push' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('8010623c-3060-5b3f-b897-7127b6d058f8', 'report_amended', 'report.amended', 'push', 'en', N'A report was updated', N'One of your reports was updated. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'sms' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('cbb4df8f-ffdd-57ad-8990-c843ecd62fa8', 'report_amended', 'report.amended', 'sms', 'en', N'A report was updated', N'One of your reports was updated. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'whatsapp' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('224a9b99-638e-5dd7-8544-c4b44e788d75', 'report_amended', 'report.amended', 'whatsapp', 'en', N'A report was updated', N'One of your reports was updated. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'report_amended' AND channel = 'email' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('5d1bcad0-7dc0-5aa5-9558-d7b7e5579742', 'report_amended', 'report.amended', 'email', 'en', N'A report was updated', N'One of your reports was updated. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'in_app' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('7aec40b5-0c00-5d3e-b9d1-17d6e9a40007', 'medical_record_released', 'service.released', 'in_app', 'ar', N'سجل طبي جديد', N'يوجد سجل طبي جديد في حسابك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'push' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('dd6989e4-85f8-5151-806e-9b1ad45ca9ca', 'medical_record_released', 'service.released', 'push', 'ar', N'سجل طبي جديد', N'يوجد سجل طبي جديد في حسابك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'sms' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('b5ca0cd9-0e07-52d7-a132-8ca42b1ad4ce', 'medical_record_released', 'service.released', 'sms', 'ar', N'سجل طبي جديد', N'يوجد سجل طبي جديد في حسابك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'whatsapp' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('8a75fc79-16a5-5e7d-b871-5858538137ed', 'medical_record_released', 'service.released', 'whatsapp', 'ar', N'سجل طبي جديد', N'يوجد سجل طبي جديد في حسابك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'email' AND locale = 'ar') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('bf2f79d4-6bf2-5b37-8817-8167ad3d2c93', 'medical_record_released', 'service.released', 'email', 'ar', N'سجل طبي جديد', N'يوجد سجل طبي جديد في حسابك. سجّل الدخول إلى ميدمايند لعرضه.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'in_app' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('b9cd9690-f59e-5be0-aeaf-94180376b001', 'medical_record_released', 'service.released', 'in_app', 'en', N'New medical record', N'A new medical record is available. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'push' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('7c9d372f-14ae-52bb-b794-2f7f942a75a0', 'medical_record_released', 'service.released', 'push', 'en', N'New medical record', N'A new medical record is available. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'sms' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('f0f912f4-1fa2-537b-9036-6c4a11a54f7d', 'medical_record_released', 'service.released', 'sms', 'en', N'New medical record', N'A new medical record is available. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'whatsapp' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('e8308033-3428-58ea-992f-bfa641a2f7a7', 'medical_record_released', 'service.released', 'whatsapp', 'en', N'New medical record', N'A new medical record is available. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

IF NOT EXISTS (SELECT 1 FROM notification_templates WHERE code = 'medical_record_released' AND channel = 'email' AND locale = 'en') INSERT INTO notification_templates (id, code, event_type, channel, locale, title_text, body_text, is_active, created_at) VALUES ('f502a5bd-aa2d-5aa0-a022-78a5e2132d83', 'medical_record_released', 'service.released', 'email', 'en', N'New medical record', N'A new medical record is available. Sign in to MedMind to view it.', 1, SYSUTCDATETIME());

GO

UPDATE alembic_version SET version_num='k5f7b9d1e3a4' WHERE alembic_version.version_num = 'j4e6a8c0d2f3';

GO

-- Running upgrade k5f7b9d1e3a4 -> m6a8c0e2f4b5

CREATE TABLE appointment_cancellation_reasons (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    code VARCHAR(40) NOT NULL, 
    initiated_by VARCHAR(20) NOT NULL, 
    label_en NVARCHAR(120) NOT NULL, 
    label_ar NVARCHAR(120) NOT NULL, 
    is_active BIT NOT NULL DEFAULT 1, 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_appointment_cancellation_reasons_by] CHECK (initiated_by IN ('patient','provider','system')), 
    CONSTRAINT [UQ_appointment_cancellation_reasons_code] UNIQUE (code)
);

GO

CREATE TABLE appointment_types (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    code VARCHAR(40) NOT NULL, 
    name_en NVARCHAR(100) NOT NULL, 
    name_ar NVARCHAR(100) NOT NULL, 
    modality VARCHAR(20) NOT NULL, 
    is_active BIT NOT NULL DEFAULT 1, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_appointment_types_modality] CHECK (modality IN ('in_person','tele','home_sampling')), 
    CONSTRAINT [FK_appointment_types_provider] FOREIGN KEY(provider_id) REFERENCES providers (id), 
    CONSTRAINT [UQ_appointment_types_provider_code] UNIQUE (provider_id, code)
);

GO

CREATE TABLE clinical_ai_audit_events (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    service_name VARCHAR(50) NOT NULL, 
    model_name VARCHAR(80) NULL, 
    model_version VARCHAR(40) NULL, 
    operation VARCHAR(30) NOT NULL, 
    decision VARCHAR(20) NOT NULL, 
    consultation_id UNIQUEIDENTIFIER NULL, 
    clinical_note_id UNIQUEIDENTIFIER NULL, 
    diagnostic_report_id UNIQUEIDENTIFIER NULL, 
    reason_code VARCHAR(60) NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_clinical_ai_audit_events_decision] CHECK (decision IN ('allowed','denied','failed')), 
    CONSTRAINT [CK_clinical_ai_audit_events_operation] CHECK (operation IN ('generate_soap','validate_extraction','sign_attempt','release_attempt','extract_report')), 
    CONSTRAINT [CK_clinical_ai_audit_events_never_signs] CHECK (operation NOT IN ('sign_attempt','release_attempt') OR decision = 'denied'), 
    CONSTRAINT [FK_clinical_ai_audit_events_provider] FOREIGN KEY(provider_id) REFERENCES providers (id)
);

GO

CREATE INDEX [IX_clinical_ai_audit_events_provider] ON clinical_ai_audit_events (provider_id, created_at);

GO

CREATE TABLE consultation_sessions (
    encounter_id UNIQUEIDENTIFIER NOT NULL, 
    doctor_id UNIQUEIDENTIFIER NOT NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'open', 
    started_at DATETIMEOFFSET NOT NULL, 
    ended_at DATETIMEOFFSET NULL, 
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_consultation_sessions_status] CHECK (status IN ('open','transcribed','draft_generated','closed')), 
    CONSTRAINT [FK_consultation_sessions_doctor] FOREIGN KEY(doctor_id, provider_id) REFERENCES doctors (id, provider_id), 
    CONSTRAINT [FK_consultation_sessions_encounter] FOREIGN KEY(encounter_id, provider_id, patient_id) REFERENCES ehr_encounters (id, provider_id, patient_id), 
    CONSTRAINT [FK_consultation_sessions_profile] FOREIGN KEY(patient_id, provider_id) REFERENCES patient_provider_profiles (patient_id, provider_id), 
    CONSTRAINT [UQ_consultation_sessions_id_provider_patient] UNIQUE (id, provider_id, patient_id)
);

GO

CREATE INDEX [IX_consultation_sessions_encounter] ON consultation_sessions (encounter_id);

GO

CREATE TABLE diagnoses (
    encounter_id UNIQUEIDENTIFIER NOT NULL, 
    clinician_doctor_id UNIQUEIDENTIFIER NOT NULL, 
    code_system VARCHAR(20) NOT NULL DEFAULT 'ICD-10', 
    code VARCHAR(20) NOT NULL, 
    description NVARCHAR(300) NOT NULL, 
    diagnosis_rank VARCHAR(10) NOT NULL DEFAULT 'primary', 
    status VARCHAR(20) NOT NULL DEFAULT 'provisional', 
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_diagnoses_rank] CHECK (diagnosis_rank IN ('primary','secondary')), 
    CONSTRAINT [CK_diagnoses_status] CHECK (status IN ('provisional','confirmed','refuted','entered_in_error')), 
    CONSTRAINT [FK_diagnoses_doctor] FOREIGN KEY(clinician_doctor_id, provider_id) REFERENCES doctors (id, provider_id), 
    CONSTRAINT [FK_diagnoses_encounter] FOREIGN KEY(encounter_id, provider_id, patient_id) REFERENCES ehr_encounters (id, provider_id, patient_id), 
    CONSTRAINT [FK_diagnoses_profile] FOREIGN KEY(patient_id, provider_id) REFERENCES patient_provider_profiles (patient_id, provider_id)
);

GO

CREATE INDEX [IX_diagnoses_patient] ON diagnoses (provider_id, patient_id, created_at);

GO

CREATE TABLE encounter_participants (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    encounter_id UNIQUEIDENTIFIER NOT NULL, 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    membership_id UNIQUEIDENTIFIER NOT NULL, 
    user_id UNIQUEIDENTIFIER NOT NULL, 
    participant_role VARCHAR(20) NOT NULL, 
    period_start DATETIMEOFFSET NOT NULL, 
    period_end DATETIMEOFFSET NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_encounter_participants_role] CHECK (participant_role IN ('attending','consultant','nurse','technician','scribe')), 
    CONSTRAINT [CK_encounter_participants_period] CHECK (period_end IS NULL OR period_end > period_start), 
    CONSTRAINT [FK_encounter_participants_encounter] FOREIGN KEY(encounter_id, provider_id, patient_id) REFERENCES ehr_encounters (id, provider_id, patient_id), 
    CONSTRAINT [FK_encounter_participants_membership] FOREIGN KEY(membership_id, user_id, provider_id) REFERENCES provider_memberships (id, user_id, provider_id), 
    CONSTRAINT [UQ_encounter_participants_role] UNIQUE (encounter_id, membership_id, participant_role)
);

GO

CREATE INDEX [IX_encounter_participants_member] ON encounter_participants (membership_id, patient_id);

GO

CREATE TABLE medical_history_entries (
    source_encounter_id UNIQUEIDENTIFIER NULL, 
    category VARCHAR(20) NOT NULL, 
    entry_text NVARCHAR(2000) NOT NULL, 
    source VARCHAR(20) NOT NULL, 
    occurred_on DATETIME NULL, 
    recorded_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'active', 
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_medical_history_entries_category] CHECK (category IN ('past_medical','surgical','family','social','obstetric','other')), 
    CONSTRAINT [CK_medical_history_entries_source] CHECK (source IN ('clinician','patient_reported','imported')), 
    CONSTRAINT [CK_medical_history_entries_status] CHECK (status IN ('active','entered_in_error')), 
    CONSTRAINT [FK_medical_history_entries_profile] FOREIGN KEY(patient_id, provider_id) REFERENCES patient_provider_profiles (patient_id, provider_id), 
    CONSTRAINT [FK_medical_history_entries_encounter] FOREIGN KEY(source_encounter_id, provider_id, patient_id) REFERENCES ehr_encounters (id, provider_id, patient_id)
);

GO

CREATE INDEX [IX_medical_history_entries_patient] ON medical_history_entries (provider_id, patient_id, created_at);

GO

CREATE TABLE medication_orders (
    encounter_id UNIQUEIDENTIFIER NOT NULL, 
    prescriber_doctor_id UNIQUEIDENTIFIER NOT NULL, 
    medication_name NVARCHAR(200) NOT NULL, 
    medication_code VARCHAR(40) NULL, 
    dose NVARCHAR(100) NULL, 
    route NVARCHAR(50) NULL, 
    frequency NVARCHAR(100) NULL, 
    duration_days INTEGER NULL, 
    instructions NVARCHAR(1000) NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'draft', 
    finalized_at DATETIMEOFFSET NULL, 
    cancelled_reason NVARCHAR(300) NULL, 
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_medication_orders_finalized] CHECK ((status = 'finalized' AND finalized_at IS NOT NULL) OR status <> 'finalized'), 
    CONSTRAINT [CK_medication_orders_status] CHECK (status IN ('draft','finalized','cancelled')), 
    CONSTRAINT [FK_medication_orders_encounter] FOREIGN KEY(encounter_id, provider_id, patient_id) REFERENCES ehr_encounters (id, provider_id, patient_id), 
    CONSTRAINT [FK_medication_orders_profile] FOREIGN KEY(patient_id, provider_id) REFERENCES patient_provider_profiles (patient_id, provider_id), 
    CONSTRAINT [FK_medication_orders_doctor] FOREIGN KEY(prescriber_doctor_id, provider_id) REFERENCES doctors (id, provider_id)
);

GO

CREATE INDEX [IX_medication_orders_patient] ON medication_orders (provider_id, patient_id, created_at);

GO

CREATE TABLE treatment_plans (
    encounter_id UNIQUEIDENTIFIER NOT NULL, 
    author_doctor_id UNIQUEIDENTIFIER NOT NULL, 
    title NVARCHAR(200) NOT NULL, 
    plan_text NVARCHAR(max) NOT NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'draft', 
    review_date DATETIME NULL, 
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_treatment_plans_status] CHECK (status IN ('draft','active','completed','revoked')), 
    CONSTRAINT [FK_treatment_plans_doctor] FOREIGN KEY(author_doctor_id, provider_id) REFERENCES doctors (id, provider_id), 
    CONSTRAINT [FK_treatment_plans_encounter] FOREIGN KEY(encounter_id, provider_id, patient_id) REFERENCES ehr_encounters (id, provider_id, patient_id), 
    CONSTRAINT [FK_treatment_plans_profile] FOREIGN KEY(patient_id, provider_id) REFERENCES patient_provider_profiles (patient_id, provider_id)
);

GO

CREATE INDEX [IX_treatment_plans_patient] ON treatment_plans (provider_id, patient_id, created_at);

GO

CREATE TABLE vital_signs (
    encounter_id UNIQUEIDENTIFIER NOT NULL, 
    observation_type VARCHAR(30) NOT NULL, 
    loinc_code VARCHAR(20) NULL, 
    value NUMERIC(10, 3) NOT NULL, 
    unit VARCHAR(20) NOT NULL, 
    recorded_at DATETIMEOFFSET NOT NULL, 
    recorded_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'final', 
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_vital_signs_type] CHECK (observation_type IN ('heart_rate','systolic_bp','diastolic_bp','respiratory_rate','temperature','spo2','weight','height','bmi','blood_glucose')), 
    CONSTRAINT [CK_vital_signs_status] CHECK (status IN ('final','entered_in_error')), 
    CONSTRAINT [FK_vital_signs_encounter] FOREIGN KEY(encounter_id, provider_id, patient_id) REFERENCES ehr_encounters (id, provider_id, patient_id), 
    CONSTRAINT [FK_vital_signs_profile] FOREIGN KEY(patient_id, provider_id) REFERENCES patient_provider_profiles (patient_id, provider_id)
);

GO

CREATE INDEX [IX_vital_signs_patient] ON vital_signs (provider_id, patient_id, recorded_at);

GO

CREATE TABLE clinical_note_reviews (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    clinical_note_id UNIQUEIDENTIFIER NOT NULL, 
    reviewer_user_id UNIQUEIDENTIFIER NOT NULL, 
    action VARCHAR(30) NOT NULL, 
    comment NVARCHAR(1000) NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_clinical_note_reviews_action] CHECK (action IN ('reviewed','changes_requested','signed','released','release_withheld')), 
    CONSTRAINT [FK_clinical_note_reviews_note] FOREIGN KEY(clinical_note_id) REFERENCES clinical_notes (id)
);

GO

CREATE INDEX [IX_clinical_note_reviews_note] ON clinical_note_reviews (clinical_note_id, created_at);

GO

CREATE TABLE clinical_note_versions (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    clinical_note_id UNIQUEIDENTIFIER NOT NULL, 
    version_no INTEGER NOT NULL, 
    note_text NVARCHAR(max) NOT NULL, 
    content_sha256 VARCHAR(64) NOT NULL, 
    author_type VARCHAR(20) NOT NULL, 
    author_user_id UNIQUEIDENTIFIER NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_clinical_note_versions_author_type] CHECK (author_type IN ('clinician','ai_draft')), 
    CONSTRAINT [CK_clinical_note_versions_number] CHECK (version_no >= 1), 
    CONSTRAINT [FK_clinical_note_versions_note] FOREIGN KEY(clinical_note_id) REFERENCES clinical_notes (id), 
    CONSTRAINT [UQ_clinical_note_versions_number] UNIQUE (clinical_note_id, version_no)
);

GO

CREATE TABLE consultation_transcripts (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    consultation_id UNIQUEIDENTIFIER NOT NULL, 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    version_no INTEGER NOT NULL, 
    source VARCHAR(20) NOT NULL, 
    language VARCHAR(10) NOT NULL, 
    retention_until DATETIME NULL, 
    created_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_consultation_transcripts_source] CHECK (source IN ('live_stt','upload','manual')), 
    CONSTRAINT [FK_consultation_transcripts_session] FOREIGN KEY(consultation_id, provider_id, patient_id) REFERENCES consultation_sessions (id, provider_id, patient_id), 
    CONSTRAINT [UQ_consultation_transcripts_version] UNIQUE (consultation_id, version_no), 
    CONSTRAINT [UQ_consultation_transcripts_id_session] UNIQUE (id, consultation_id)
);

GO

CREATE TABLE clinical_extractions (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    consultation_id UNIQUEIDENTIFIER NOT NULL, 
    transcript_id UNIQUEIDENTIFIER NOT NULL, 
    model_name VARCHAR(80) NOT NULL, 
    model_version VARCHAR(40) NOT NULL, 
    statements_json NVARCHAR(max) NOT NULL, 
    validation_state VARCHAR(20) NOT NULL, 
    validation_errors_json NVARCHAR(max) NULL, 
    created_by_service VARCHAR(50) NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_clinical_extractions_validation] CHECK (validation_state IN ('pending','valid','invalid')), 
    CONSTRAINT [FK_clinical_extractions_transcript] FOREIGN KEY(transcript_id, consultation_id) REFERENCES consultation_transcripts (id, consultation_id), 
    CONSTRAINT [UQ_clinical_extractions_id_session] UNIQUE (id, consultation_id)
);

GO

CREATE TABLE transcript_segments (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    transcript_id UNIQUEIDENTIFIER NOT NULL, 
    consultation_id UNIQUEIDENTIFIER NOT NULL, 
    sequence_no INTEGER NOT NULL, 
    speaker VARCHAR(20) NOT NULL, 
    start_ms INTEGER NOT NULL, 
    end_ms INTEGER NOT NULL, 
    segment_text NVARCHAR(4000) NOT NULL, 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_transcript_segments_speaker] CHECK (speaker IN ('clinician','patient','companion','other')), 
    CONSTRAINT [CK_transcript_segments_timing] CHECK (end_ms > start_ms AND start_ms >= 0), 
    CONSTRAINT [FK_transcript_segments_transcript] FOREIGN KEY(transcript_id, consultation_id) REFERENCES consultation_transcripts (id, consultation_id), 
    CONSTRAINT [UQ_transcript_segments_sequence] UNIQUE (transcript_id, sequence_no)
);

GO

CREATE TABLE soap_note_drafts (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    consultation_id UNIQUEIDENTIFIER NOT NULL, 
    extraction_id UNIQUEIDENTIFIER NOT NULL, 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    subjective NVARCHAR(max) NOT NULL, 
    objective NVARCHAR(max) NOT NULL, 
    assessment NVARCHAR(max) NOT NULL, 
    [plan] NVARCHAR(max) NOT NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'draft', 
    clinical_note_id UNIQUEIDENTIFIER NULL, 
    reviewed_by_user_id UNIQUEIDENTIFIER NULL, 
    reviewed_at DATETIMEOFFSET NULL, 
    review_comment NVARCHAR(1000) NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_soap_note_drafts_accepted] CHECK ((status = 'accepted' AND clinical_note_id IS NOT NULL AND reviewed_by_user_id IS NOT NULL) OR status <> 'accepted'), 
    CONSTRAINT [CK_soap_note_drafts_status] CHECK (status IN ('draft','under_review','accepted','rejected')), 
    CONSTRAINT [FK_soap_note_drafts_note] FOREIGN KEY(clinical_note_id) REFERENCES clinical_notes (id), 
    CONSTRAINT [FK_soap_note_drafts_session] FOREIGN KEY(consultation_id, provider_id, patient_id) REFERENCES consultation_sessions (id, provider_id, patient_id), 
    CONSTRAINT [FK_soap_note_drafts_extraction] FOREIGN KEY(extraction_id, consultation_id) REFERENCES clinical_extractions (id, consultation_id)
);

GO

ALTER TABLE clinical_notes ADD origin VARCHAR(20) NOT NULL DEFAULT 'clinician';

GO

ALTER TABLE clinical_notes ADD reviewed_at DATETIMEOFFSET NULL;

GO

ALTER TABLE clinical_notes ADD reviewed_by_user_id UNIQUEIDENTIFIER NULL;

GO

ALTER TABLE clinical_notes ADD patient_releasable BIT NOT NULL DEFAULT 0;

GO

ALTER TABLE clinical_notes ADD release_status VARCHAR(20) NOT NULL DEFAULT 'not_released';

GO

ALTER TABLE clinical_notes ADD released_at DATETIMEOFFSET NULL;

GO

ALTER TABLE clinical_notes ADD released_by_user_id UNIQUEIDENTIFIER NULL;

GO

ALTER TABLE clinical_notes DROP CONSTRAINT [CK_clinical_notes_status];

GO

ALTER TABLE clinical_notes ADD CONSTRAINT [CK_clinical_notes_status] CHECK (status IN ('draft','reviewed','signed'));

GO

ALTER TABLE clinical_notes DROP CONSTRAINT [CK_clinical_notes_signed];

GO

ALTER TABLE clinical_notes ADD CONSTRAINT [CK_clinical_notes_signed] CHECK ((status = 'signed' AND signed_at IS NOT NULL) OR (status IN ('draft','reviewed') AND signed_at IS NULL));

GO

ALTER TABLE clinical_notes ADD CONSTRAINT [CK_clinical_notes_release_status] CHECK (release_status IN ('not_released','released','withheld'));

GO

ALTER TABLE clinical_notes ADD CONSTRAINT [CK_clinical_notes_released] CHECK (release_status <> 'released' OR (status = 'signed' AND patient_releasable = 1 AND released_at IS NOT NULL));

GO

ALTER TABLE clinical_notes ADD CONSTRAINT [CK_clinical_notes_origin] CHECK (origin IN ('clinician','ai_assisted'));

GO

ALTER TABLE patient_conditions ADD verification_status VARCHAR(20) NULL;

GO

ALTER TABLE patient_conditions ADD CONSTRAINT [CK_patient_conditions_verification] CHECK (verification_status IS NULL OR verification_status IN ('unconfirmed','confirmed','refuted','entered_in_error'));

GO

ALTER TABLE patient_allergies ADD verification_status VARCHAR(20) NULL;

GO

ALTER TABLE patient_allergies ADD CONSTRAINT [CK_patient_allergies_verification] CHECK (verification_status IS NULL OR verification_status IN ('unconfirmed','confirmed','refuted','entered_in_error'));

GO

ALTER TABLE patient_medications ADD verification_status VARCHAR(20) NULL;

GO

ALTER TABLE patient_medications ADD CONSTRAINT [CK_patient_medications_verification] CHECK (verification_status IS NULL OR verification_status IN ('unconfirmed','confirmed','refuted','entered_in_error'));

GO

IF NOT EXISTS (SELECT 1 FROM appointment_cancellation_reasons WHERE code = 'patient_request') INSERT INTO appointment_cancellation_reasons (id, code, initiated_by, label_en, label_ar, is_active) VALUES (NEWID(), 'patient_request', 'patient', N'Patient request', N'طلب المريض', 1);

GO

IF NOT EXISTS (SELECT 1 FROM appointment_cancellation_reasons WHERE code = 'patient_no_longer_needed') INSERT INTO appointment_cancellation_reasons (id, code, initiated_by, label_en, label_ar, is_active) VALUES (NEWID(), 'patient_no_longer_needed', 'patient', N'No longer needed', N'لم يعد مطلوباً', 1);

GO

IF NOT EXISTS (SELECT 1 FROM appointment_cancellation_reasons WHERE code = 'doctor_unavailable') INSERT INTO appointment_cancellation_reasons (id, code, initiated_by, label_en, label_ar, is_active) VALUES (NEWID(), 'doctor_unavailable', 'provider', N'Doctor unavailable', N'الطبيب غير متاح', 1);

GO

IF NOT EXISTS (SELECT 1 FROM appointment_cancellation_reasons WHERE code = 'branch_closure') INSERT INTO appointment_cancellation_reasons (id, code, initiated_by, label_en, label_ar, is_active) VALUES (NEWID(), 'branch_closure', 'provider', N'Branch closure', N'إغلاق الفرع', 1);

GO

IF NOT EXISTS (SELECT 1 FROM appointment_cancellation_reasons WHERE code = 'duplicate_booking') INSERT INTO appointment_cancellation_reasons (id, code, initiated_by, label_en, label_ar, is_active) VALUES (NEWID(), 'duplicate_booking', 'system', N'Duplicate booking', N'حجز مكرر', 1);

GO

IF NOT EXISTS (SELECT 1 FROM appointment_cancellation_reasons WHERE code = 'other') INSERT INTO appointment_cancellation_reasons (id, code, initiated_by, label_en, label_ar, is_active) VALUES (NEWID(), 'other', 'patient', N'Other', N'أخرى', 1);

GO

CREATE OR ALTER TRIGGER dbo.TR_clinical_note_versions_append_only
        ON dbo.clinical_note_versions
        AFTER UPDATE, DELETE
        AS
        BEGIN
            SET NOCOUNT ON;
            RAISERROR(N'Clinical note versions are append-only.', 16, 1);
            ROLLBACK TRANSACTION;
        END;

GO

UPDATE alembic_version SET version_num='m6a8c0e2f4b5' WHERE alembic_version.version_num = 'k5f7b9d1e3a4';

GO

-- Running upgrade m6a8c0e2f4b5 -> n7b9d1f3a5c6

CREATE TABLE data_retention_policies (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    data_class VARCHAR(60) NOT NULL, 
    jurisdiction VARCHAR(10) NOT NULL DEFAULT 'EG', 
    retention_days INTEGER NOT NULL, 
    action VARCHAR(20) NOT NULL, 
    legal_basis_note NVARCHAR(1000) NULL, 
    legal_review_status VARCHAR(30) NOT NULL DEFAULT 'pending_legal_review', 
    is_enforced BIT NOT NULL DEFAULT 0, 
    version INTEGER NOT NULL DEFAULT 1, 
    created_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_data_retention_policies_action] CHECK (action IN ('archive','delete','anonymize','review')), 
    CONSTRAINT [CK_data_retention_policies_enforced] CHECK (legal_review_status = 'approved' OR is_enforced = 0), 
    CONSTRAINT [CK_data_retention_policies_legal] CHECK (legal_review_status IN ('pending_legal_review','approved','rejected')), 
    CONSTRAINT [CK_data_retention_policies_days] CHECK (retention_days > 0), 
    CONSTRAINT [UQ_data_retention_policies_version] UNIQUE (data_class, jurisdiction, version)
);

GO

CREATE TABLE security_events (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    event_code VARCHAR(60) NOT NULL, 
    event_type VARCHAR(60) NOT NULL, 
    severity VARCHAR(10) NOT NULL, 
    http_status INTEGER NULL, 
    route VARCHAR(200) NULL, 
    method VARCHAR(10) NULL, 
    request_id VARCHAR(64) NULL, 
    actor_user_id UNIQUEIDENTIFIER NULL, 
    actor_tenant_id UNIQUEIDENTIFIER NULL, 
    occurred_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id)
);

GO

CREATE INDEX [IX_security_events_tenant] ON security_events (actor_tenant_id, occurred_at);

GO

CREATE INDEX [IX_security_events_time] ON security_events (occurred_at);

GO

CREATE TABLE external_systems (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    code VARCHAR(50) NOT NULL, 
    system_type VARCHAR(20) NOT NULL, 
    name NVARCHAR(150) NOT NULL, 
    base_url VARCHAR(300) NULL, 
    is_active BIT NOT NULL DEFAULT 1, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_external_systems_type] CHECK (system_type IN ('lis','ris','pacs','his','fhir_server','messaging','other')), 
    CONSTRAINT [FK_external_systems_provider] FOREIGN KEY(provider_id) REFERENCES providers (id), 
    CONSTRAINT [UQ_external_systems_provider_code] UNIQUE (provider_id, code)
);

GO

CREATE TABLE fhir_resource_mappings (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    local_type VARCHAR(40) NOT NULL, 
    local_id UNIQUEIDENTIFIER NOT NULL, 
    fhir_type VARCHAR(40) NOT NULL, 
    fhir_id VARCHAR(64) NOT NULL, 
    version_id INTEGER NOT NULL DEFAULT 1, 
    last_updated DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_fhir_resource_mappings_version] CHECK (version_id >= 1), 
    CONSTRAINT [FK_fhir_resource_mappings_provider] FOREIGN KEY(provider_id) REFERENCES providers (id), 
    CONSTRAINT [UQ_fhir_resource_mappings_fhir] UNIQUE (fhir_type, fhir_id), 
    CONSTRAINT [UQ_fhir_resource_mappings_local] UNIQUE (local_type, local_id)
);

GO

CREATE TABLE provider_settings (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    setting_key VARCHAR(80) NOT NULL, 
    setting_value NVARCHAR(1000) NOT NULL, 
    updated_by_user_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [FK_provider_settings_provider] FOREIGN KEY(provider_id) REFERENCES providers (id), 
    CONSTRAINT [UQ_provider_settings_key] UNIQUE (provider_id, setting_key)
);

GO

CREATE TABLE agent_tool_calls (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    conversation_id UNIQUEIDENTIFIER NULL, 
    tool_name VARCHAR(80) NOT NULL, 
    authorization_result VARCHAR(20) NOT NULL, 
    outcome VARCHAR(20) NOT NULL, 
    duration_ms INTEGER NOT NULL, 
    error_code VARCHAR(60) NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_agent_tool_calls_authz] CHECK (authorization_result IN ('allowed','denied','handoff')), 
    CONSTRAINT [CK_agent_tool_calls_outcome] CHECK (outcome IN ('success','error','timeout')), 
    CONSTRAINT [FK_agent_tool_calls_conversation] FOREIGN KEY(conversation_id) REFERENCES conversation_sessions (id), 
    CONSTRAINT [FK_agent_tool_calls_provider] FOREIGN KEY(provider_id) REFERENCES providers (id)
);

GO

CREATE INDEX [IX_agent_tool_calls_provider] ON agent_tool_calls (provider_id, created_at);

GO

CREATE TABLE conversation_messages (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    conversation_id UNIQUEIDENTIFIER NOT NULL, 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    sequence_no INTEGER NOT NULL, 
    role VARCHAR(20) NOT NULL, 
    content_ref VARCHAR(300) NULL, 
    content_sha256 VARCHAR(64) NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_conversation_messages_role] CHECK (role IN ('user','assistant','system','tool')), 
    CONSTRAINT [FK_conversation_messages_conversation] FOREIGN KEY(conversation_id) REFERENCES conversation_sessions (id), 
    CONSTRAINT [FK_conversation_messages_provider] FOREIGN KEY(provider_id) REFERENCES providers (id), 
    CONSTRAINT [UQ_conversation_messages_sequence] UNIQUE (conversation_id, sequence_no)
);

GO

CREATE TABLE data_access_requests (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    patient_id UNIQUEIDENTIFIER NOT NULL, 
    patient_account_id UNIQUEIDENTIFIER NOT NULL, 
    provider_id UNIQUEIDENTIFIER NULL, 
    request_type VARCHAR(20) NOT NULL, 
    status VARCHAR(20) NOT NULL DEFAULT 'received', 
    details NVARCHAR(2000) NULL, 
    due_by DATETIME NULL, 
    resolved_by_user_id UNIQUEIDENTIFIER NULL, 
    resolved_at DATETIMEOFFSET NULL, 
    resolution_note NVARCHAR(1000) NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    updated_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_data_access_requests_resolved] CHECK ((status IN ('completed','rejected') AND resolved_at IS NOT NULL) OR status IN ('received','in_progress')), 
    CONSTRAINT [CK_data_access_requests_correction_details] CHECK (request_type <> 'correction' OR details IS NOT NULL), 
    CONSTRAINT [CK_data_access_requests_type] CHECK (request_type IN ('access','export','correction')), 
    CONSTRAINT [CK_data_access_requests_status] CHECK (status IN ('received','in_progress','completed','rejected')), 
    CONSTRAINT [FK_data_access_requests_account] FOREIGN KEY(patient_account_id) REFERENCES patient_accounts (id), 
    CONSTRAINT [FK_data_access_requests_patient] FOREIGN KEY(patient_id) REFERENCES patients (id), 
    CONSTRAINT [FK_data_access_requests_provider] FOREIGN KEY(provider_id) REFERENCES providers (id)
);

GO

CREATE INDEX [IX_data_access_requests_patient] ON data_access_requests (patient_id, created_at);

GO

CREATE INDEX [IX_data_access_requests_provider] ON data_access_requests (provider_id, status);

GO

CREATE TABLE external_identifiers (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    external_system_id UNIQUEIDENTIFIER NOT NULL, 
    resource_type VARCHAR(30) NOT NULL, 
    local_id UNIQUEIDENTIFIER NOT NULL, 
    external_value VARCHAR(200) NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_external_identifiers_resource_type] CHECK (resource_type IN ('patient','encounter','lab_order','radiology_order','diagnostic_report','specimen')), 
    CONSTRAINT [FK_external_identifiers_system] FOREIGN KEY(external_system_id) REFERENCES external_systems (id), 
    CONSTRAINT [UQ_external_identifiers_value] UNIQUE (external_system_id, resource_type, external_value), 
    CONSTRAINT [UQ_external_identifiers_local] UNIQUE (external_system_id, resource_type, local_id)
);

GO

CREATE TABLE inbound_voice_calls (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    external_call_id VARCHAR(100) NOT NULL, 
    conversation_id UNIQUEIDENTIFIER NULL, 
    caller_number_hash VARCHAR(64) NULL, 
    status VARCHAR(20) NOT NULL, 
    started_at DATETIMEOFFSET NOT NULL, 
    ended_at DATETIMEOFFSET NULL, 
    duration_seconds INTEGER NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_inbound_voice_calls_status] CHECK (status IN ('ringing','answered','completed','abandoned','transferred')), 
    CONSTRAINT [FK_inbound_voice_calls_conversation] FOREIGN KEY(conversation_id) REFERENCES conversation_sessions (id), 
    CONSTRAINT [FK_inbound_voice_calls_provider] FOREIGN KEY(provider_id) REFERENCES providers (id), 
    CONSTRAINT [UQ_inbound_voice_calls_external] UNIQUE (provider_id, external_call_id)
);

GO

CREATE TABLE integration_credentials (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    external_system_id UNIQUEIDENTIFIER NOT NULL, 
    credential_type VARCHAR(20) NOT NULL, 
    secret_ref VARCHAR(300) NOT NULL, 
    version INTEGER NOT NULL DEFAULT 1, 
    rotated_at DATETIMEOFFSET NULL, 
    is_active BIT NOT NULL DEFAULT 1, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [CK_integration_credentials_type] CHECK (credential_type IN ('api_key','oauth_client','hmac_secret','certificate')), 
    CONSTRAINT [CK_integration_credentials_reference] CHECK (secret_ref LIKE 'vault://%' OR secret_ref LIKE 'env://%' OR secret_ref LIKE 'kms://%'), 
    CONSTRAINT [FK_integration_credentials_system] FOREIGN KEY(external_system_id) REFERENCES external_systems (id), 
    CONSTRAINT [UQ_integration_credentials_version] UNIQUE (external_system_id, credential_type, version)
);

GO

CREATE TABLE doctor_specialties (
    id UNIQUEIDENTIFIER NOT NULL DEFAULT NEWID(), 
    provider_id UNIQUEIDENTIFIER NOT NULL, 
    doctor_id UNIQUEIDENTIFIER NOT NULL, 
    specialty_id UNIQUEIDENTIFIER NOT NULL, 
    created_at DATETIMEOFFSET NOT NULL DEFAULT SYSUTCDATETIME(), 
    PRIMARY KEY (id), 
    CONSTRAINT [FK_doctor_specialties_doctor] FOREIGN KEY(doctor_id, provider_id) REFERENCES doctors (id, provider_id), 
    CONSTRAINT [FK_doctor_specialties_specialty] FOREIGN KEY(specialty_id, provider_id) REFERENCES specialties (id, provider_id), 
    CONSTRAINT [UQ_doctor_specialties_pair] UNIQUE (doctor_id, specialty_id)
);

GO

CREATE OR ALTER TRIGGER dbo.TR_staff_audit_logs_append_only
        ON dbo.staff_audit_logs
        AFTER UPDATE, DELETE
        AS
        BEGIN
            SET NOCOUNT ON;
            RAISERROR(N'Audit rows are append-only.', 16, 1);
            ROLLBACK TRANSACTION;
        END;

GO

UPDATE alembic_version SET version_num='n7b9d1f3a5c6' WHERE alembic_version.version_num = 'm6a8c0e2f4b5';

GO

COMMIT;

GO

