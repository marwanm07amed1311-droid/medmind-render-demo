/*
  MedMind backup / restore verification (gap analysis 5.9 and acceptance scenario 14).
  STATUS: prepared, NOT EXECUTED in this delivery.

  Run with sqlcmd against the SCRATCH instance only, never against MedMind_Booking_DB:
    sqlcmd -S <scratch-server> -E -v SourceDb="MedMind_Scratch_WP10" RestoreDb="MedMind_Scratch_WP10_Restore" ^
           BackupFile="D:\scratch\wp10.bak" -i verify_backup_restore.sql -b
*/
:on error exit
IF UPPER('$(SourceDb)') IN ('MEDMIND_BOOKING_DB') OR UPPER('$(RestoreDb)') IN ('MEDMIND_BOOKING_DB')
    THROW 50000, 'Refusing the protected production database.', 1;
IF DB_ID('$(RestoreDb)') IS NOT NULL
    THROW 50001, 'The restore target already exists; choose a new name.', 1;

BACKUP DATABASE [$(SourceDb)] TO DISK = N'$(BackupFile)' WITH COPY_ONLY, CHECKSUM, INIT, FORMAT;
RESTORE VERIFYONLY FROM DISK = N'$(BackupFile)' WITH CHECKSUM;

DECLARE @data NVARCHAR(260), @log NVARCHAR(260), @ldata SYSNAME, @llog SYSNAME;
DECLARE @files TABLE (LogicalName SYSNAME, PhysicalName NVARCHAR(260), Type CHAR(1), FileGroupName SYSNAME NULL, Size BIGINT, MaxSize BIGINT,
    FileId BIGINT, CreateLSN NUMERIC(25,0), DropLSN NUMERIC(25,0), UniqueId UNIQUEIDENTIFIER, ReadOnlyLSN NUMERIC(25,0), ReadWriteLSN NUMERIC(25,0),
    BackupSizeInBytes BIGINT, SourceBlockSize INT, FileGroupId INT, LogGroupGUID UNIQUEIDENTIFIER NULL, DifferentialBaseLSN NUMERIC(25,0),
    DifferentialBaseGUID UNIQUEIDENTIFIER, IsReadOnly BIT, IsPresent BIT, TDEThumbprint VARBINARY(32), SnapshotUrl NVARCHAR(360));
INSERT INTO @files EXEC ('RESTORE FILELISTONLY FROM DISK = N''$(BackupFile)''');
SELECT @ldata = LogicalName FROM @files WHERE Type = 'D';
SELECT @llog = LogicalName FROM @files WHERE Type = 'L';
SET @data = CAST(SERVERPROPERTY('InstanceDefaultDataPath') AS NVARCHAR(200)) + N'$(RestoreDb).mdf';
SET @log = CAST(SERVERPROPERTY('InstanceDefaultLogPath') AS NVARCHAR(200)) + N'$(RestoreDb)_log.ldf';
DECLARE @sql NVARCHAR(MAX) = N'RESTORE DATABASE [$(RestoreDb)] FROM DISK = N''$(BackupFile)'' WITH CHECKSUM, MOVE N''' + @ldata + ''' TO N''' + @data
    + ''', MOVE N''' + @llog + ''' TO N''' + @log + '''';
EXEC (@sql);

/* Compare row counts and the Alembic head between source and restored copy. */
DECLARE @tables TABLE (name SYSNAME);
INSERT INTO @tables VALUES (N'alembic_version'), (N'patients'), (N'diagnostic_reports'), (N'report_revisions'), (N'record_release_events'),
    (N'patient_record_index'), (N'outbox_events'), (N'notification_jobs'), (N'staff_audit_logs');
DECLARE @t SYSNAME, @a BIGINT, @b BIGINT, @q NVARCHAR(MAX);
DECLARE c CURSOR LOCAL FAST_FORWARD FOR SELECT name FROM @tables;
OPEN c; FETCH NEXT FROM c INTO @t;
WHILE @@FETCH_STATUS = 0
BEGIN
    SET @q = N'SELECT @n = COUNT_BIG(*) FROM [$(SourceDb)].dbo.' + QUOTENAME(@t); EXEC sp_executesql @q, N'@n BIGINT OUTPUT', @a OUTPUT;
    SET @q = N'SELECT @n = COUNT_BIG(*) FROM [$(RestoreDb)].dbo.' + QUOTENAME(@t); EXEC sp_executesql @q, N'@n BIGINT OUTPUT', @b OUTPUT;
    IF @a <> @b THROW 50002, 'Row counts differ after restore.', 1;
    PRINT CONCAT(@t, N': ', @a, N' rows match');
    FETCH NEXT FROM c INTO @t;
END
CLOSE c; DEALLOCATE c;
DBCC CHECKDB ([$(RestoreDb)]) WITH NO_INFOMSGS;
PRINT N'Backup and restore verified. Run GET /api/v1/ops/audit-chain/verify against an API pointed at the restored copy to confirm the hash chain.';
