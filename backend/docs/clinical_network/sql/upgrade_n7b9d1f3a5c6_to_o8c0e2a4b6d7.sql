-- Offline render (Alembic as_sql, mssql dialect) of revision o8c0e2a4b6d7 upgrade. NOT EXECUTED.
-- Apply with `alembic upgrade head` on an approved scratch database only.

ALTER TABLE appointments ADD cancellation_reason_code VARCHAR(40) NULL;

GO

ALTER TABLE appointments ADD CONSTRAINT [FK_appointments_cancellation_reason] FOREIGN KEY(cancellation_reason_code) REFERENCES appointment_cancellation_reasons (code);

GO

ALTER TABLE appointments ADD CONSTRAINT [CK_appointments_cancellation_code] CHECK (cancellation_reason_code IS NULL OR status='cancelled');

GO

