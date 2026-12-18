# Running MedMind: frontend + backend on Windows

Read section 0 first. It is the part that will bite you.

---

## 0. What the backend needs before it will start

I checked the backend archive (`MEDMIND/01_PROJECT_SOURCE/Backend`) directly. Two hard facts:

1. **SQL Server is required.** `app/core/config.py` builds one connection string only:
   `mssql+pyodbc://...`. The models import `sqlalchemy.dialects.mssql.UNIQUEIDENTIFIER` and
   `DATETIMEOFFSET`, and tables use `server_default=text("NEWID()")`. SQLite cannot create the
   schema (I tried: SQLAlchemy fails on `UNIQUEIDENTIFIER`), so there is no SQLite shortcut.
   You need SQL Server reachable from your machine, plus the ODBC driver.

2. **Install `requirements-prod.txt`, not `requirements.txt`.** `app/main.py` imports the MedMind
   AI stack (`medmind.understanding.*`, `app.services.medmind_registry` -> `rag` -> qdrant and
   sentence-transformers) at import time, so the API process will not even start without those
   packages. `requirements-prod.txt` lists them; `requirements.txt` does not.

If SQL Server is not installed yet, install SQL Server Express plus "ODBC Driver 18 for SQL Server"
first. Nothing else here works before that.

---

## 1. Backend: install and configure

```powershell
cd "MEDMIND\01_PROJECT_SOURCE\Backend"
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements-prod.txt
```

Create `Backend\.env` (copy `.env.example` and fill it in). The values that matter:

```
APP_ENV=development
APP_NAME=MedMind
DB_SERVER=localhost\SQLEXPRESS
DB_NAME=<your MedMind database>
DB_DRIVER=ODBC Driver 18 for SQL Server
DB_TRUSTED_CONNECTION=true
DB_ENCRYPT=true
DB_TRUST_SERVER_CERTIFICATE=true
CORS_ALLOWED_ORIGINS=http://localhost:5173
```

- `DB_TRUSTED_CONNECTION=true` uses your Windows account, so no password sits in the file.
- `CORS_ALLOWED_ORIGINS` must list the exact frontend origin. It is empty by default, so the browser
  gets a CORS error on every call until you set it. Do not use `*`: the server refuses to start.
- Set `NATIONAL_ID_HASH_KEY` and `NATIONAL_ID_ENCRYPTION_KEY` to your team's existing values.
  Changing them makes the national-ID hashes already in the database unreadable.

## 2. Backend: migrations, then start

```powershell
alembic upgrade head
.\run.ps1
```

`run.ps1` is one line: `python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`.
Use port **8000**. (`run_backend.py` defaults to 8004, so pick one and stay with it.)

Check it: `http://127.0.0.1:8000/api/v1/health` and `http://127.0.0.1:8000/docs`.

## 3. Backend: create the first staff account

No API route creates the very first staff account, and the project ships no demo credentials. Run
this in SQL Server Management Studio against your database. It creates one `provider_admin` on the
provider whose `tenant_key` is `clinic-001`; change the email and the tenant if you need to.

```sql
DECLARE @uid UNIQUEIDENTIFIER = NEWID();
DECLARE @pid UNIQUEIDENTIFIER = (SELECT TOP 1 id FROM providers WHERE tenant_key = 'clinic-001');

INSERT INTO user_accounts (id, email, password_hash, is_active, created_at, updated_at)
VALUES (@uid, 'admin@clinic-001.test',
        '$2b$12$p61zHGmTcWgOGA4v5fSvQ.l/hi/i4P0SYdFDfVdWzUyTb7BjSOEo6',
        1, SYSDATETIMEOFFSET(), SYSDATETIMEOFFSET());

INSERT INTO provider_memberships (id, user_id, provider_id, role, doctor_id, is_active, created_at, updated_at)
VALUES (NEWID(), @uid, @pid, 'provider_admin', NULL, 1, SYSDATETIMEOFFSET(), SYSDATETIMEOFFSET());
```

The hash above is bcrypt for the password **`MedMind@2026!`**. I generated it with the backend's own
`app/security/passwords.hash_password`, so it verifies. Change the password after the demo.

This SQL comes from the model definitions and has **not** been executed: there is no SQL Server on
the machine I work on. If a column name differs in your database, fix it there.

If `clinic-001` does not exist, check which tenant keys are real first:
`SELECT tenant_key, name, is_active FROM providers;`

## 4. Frontend: point it at the backend

In the frontend folder create `.env.local`:

```
VITE_USE_MOCK=false
VITE_API_BASE_URL=http://127.0.0.1:8000/api/v1
VITE_TENANT_ID=clinic-001
VITE_TENANT_HEADER=X-Tenant-ID
```

```powershell
npm install
npm run dev
```

Open `http://localhost:5173/login` and sign in with `admin@clinic-001.test` / `MedMind@2026!`.

A patient signs in on the same form with their **14-digit national ID** and password; that goes to
`/patient-auth/login`.

To go back to the demo at any time: set `VITE_USE_MOCK=true` or delete `.env.local`. The demo needs
no backend at all.

## 5. Check the connection before clicking around

```powershell
$env:MM_TENANT="clinic-001"; $env:MM_EMAIL="admin@clinic-001.test"; $env:MM_PASSWORD="MedMind@2026!"
node scripts/smoke-live.mjs
```

It prints OK or the exact error for: login, `/auth/me`, `/providers/current`, `/doctors`,
`/branches`, the refresh exchange, and the public provider list. Nothing is written.

## 6. What the frontend actually reads from the backend

| Area | State |
|---|---|
| Staff sign-in, session restore, token refresh, sign-out | live |
| Patient sign-in (national ID), session restore, refresh, sign-out | live |
| Tenant header on every provider-scoped call | live |
| Patient record, reports, appointments | live |
| Doctor dashboard, schedule, reception, lab, admin, find-care, booking wizard, teleconsult, AI docs | demo data, labelled "Demo - sample data" in the sidebar |

The short reason the rest is demo: the schema lists appointments per patient only
(`GET /appointments?patient_id=`), so the doctor, provider and reception screens have no route to
read from.

## 7. The two things that break first

1. **CORS.** `CORS_ALLOWED_ORIGINS` left empty, or set to `http://127.0.0.1:5173` while the browser
   is on `http://localhost:5173`. Those are different origins.
2. **Tenant.** A `tenant_key` that is not in `providers`, or a staff row whose `provider_id` does not
   match the header. The API answers `403 STAFF_TENANT_MISMATCH`.
