/*
  MedMind clinical network: PRE-FLIGHT target validation (audit package F, 21 Nov 2026).
  STATUS: prepared, NOT EXECUTED. Read-only. Run BEFORE any `alembic upgrade` or test run:

    sqlcmd -S <scratch-server> -E -d MedMind_Scratch_WP10 -v Expected="MedMind_Scratch_WP10" -i validate_target.sql -b

  It stops (non-zero exit) unless the connection really is the expected, isolated scratch copy.
*/
:on error exit
SET NOCOUNT ON;

/* 1. Identity of the connected database (not only the name typed on the command line). */
IF UPPER(DB_NAME()) = 'MEDMIND_BOOKING_DB' OR UPPER('$(Expected)') = 'MEDMIND_BOOKING_DB'
    THROW 50000, 'Refusing the protected production database MedMind_Booking_DB.', 1;
IF DB_NAME() <> '$(Expected)'
    THROW 50001, 'Connected database differs from the expected scratch database.', 1;
IF UPPER(DB_NAME()) = 'MEDMIND_AUDIT_FINAL2'
    PRINT 'WARNING: MedMind_Audit_Final2 is the audit baseline. Continue only after an independent isolation check.';

/* 2. Operator marker (created deliberately on scratch copies only). */
IF OBJECT_ID(N'dbo.medmind_scratch_marker', N'U') IS NULL
    THROW 50002, 'dbo.medmind_scratch_marker is missing: this is not a prepared scratch database.', 1;

/* 3. Engine features the migrations need: filtered indexes, THROW, CREATE OR ALTER TRIGGER,
      DROP ... IF EXISTS (SQL Server 2016 SP1 / compatibility level 130 or later). */
DECLARE @major INT = CAST(PARSENAME(CAST(SERVERPROPERTY('ProductVersion') AS NVARCHAR(50)), 4) AS INT);
DECLARE @compat INT = (SELECT compatibility_level FROM sys.databases WHERE name = DB_NAME());
IF @major < 13 THROW 50003, 'SQL Server 2016 SP1 or later is required.', 1;
IF @compat < 130 THROW 50004, 'Database compatibility level 130 or later is required.', 1;

/* 4. Where the migration chain stands. */
IF OBJECT_ID(N'dbo.alembic_version', N'U') IS NULL THROW 50005, 'No alembic_version table: not a MedMind schema.', 1;
SELECT version_num AS alembic_version,
       CASE version_num WHEN 'g1b7d4c9e2a8' THEN 'ready for upgrade' WHEN 'n7b9d1f3a5c6' THEN 'at P1: run alembic upgrade head (closure revision)' WHEN 'o8c0e2a4b6d7' THEN 'already at head'
            ELSE 'UNEXPECTED: stop and investigate' END AS state
FROM dbo.alembic_version;

/* 5. Facts to record in the verification log (no decision taken here). */
SELECT @@SERVERNAME AS server_name, DB_NAME() AS database_name, SERVERPROPERTY('ProductVersion') AS product_version,
       SERVERPROPERTY('Edition') AS edition, @compat AS compatibility_level,
       (SELECT recovery_model_desc FROM sys.databases WHERE name = DB_NAME()) AS recovery_model,
       (SELECT is_read_committed_snapshot_on FROM sys.databases WHERE name = DB_NAME()) AS rcsi_on,
       (SELECT COUNT(*) FROM sys.dm_exec_sessions WHERE database_id = DB_ID() AND session_id <> @@SPID) AS other_sessions,
       SYSUTCDATETIME() AS checked_at_utc;

/* 6. Data volume of the tables the upgrade alters (lossy-downgrade and runtime planning). */
SELECT t.name AS table_name, SUM(p.rows) AS row_count
FROM sys.tables t JOIN sys.partitions p ON p.object_id = t.object_id AND p.index_id IN (0, 1)
WHERE t.name IN (N'patients', N'providers', N'provider_relationships', N'patient_consents', N'patient_access_grants',
                 N'staff_audit_logs', N'services', N'lab_reports', N'clinical_notes', N'patient_conditions',
                 N'patient_allergies', N'patient_medications', N'ehr_encounters', N'provider_status_history')
GROUP BY t.name ORDER BY t.name;

PRINT 'Pre-flight PASSED for ' + DB_NAME() + '. Record the result sets above in the verification log.';
