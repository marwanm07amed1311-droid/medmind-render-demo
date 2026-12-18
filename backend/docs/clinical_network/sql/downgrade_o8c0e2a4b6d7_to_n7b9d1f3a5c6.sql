-- Offline render (Alembic as_sql, mssql dialect) of revision o8c0e2a4b6d7 downgrade. NOT EXECUTED.
-- Apply with `alembic downgrade n7b9d1f3a5c6` on an approved scratch database only.

IF EXISTS (SELECT 1 FROM appointments WHERE cancellation_reason_code IS NOT NULL) THROW 50001, N'Downgrade refused: appointments carry coded cancellation reasons.', 1;;

GO

ALTER TABLE appointments DROP CONSTRAINT [CK_appointments_cancellation_code];

GO

ALTER TABLE appointments DROP CONSTRAINT [FK_appointments_cancellation_reason];

GO

ALTER TABLE appointments DROP COLUMN cancellation_reason_code;

GO

