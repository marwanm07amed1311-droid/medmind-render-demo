# Independent audit, verification and remediation: 21 Nov 2026

| Deliverable | File |
|---|---|
| A. Independent audit report | `A_INDEPENDENT_AUDIT_REPORT.md` |
| B. Complete traceability matrix | `B_TRACEABILITY_MATRIX.md`, `B_TRACEABILITY_MATRIX.csv` |
| C. Defect register | `C_DEFECT_REGISTER.md`, `C_DEFECT_REGISTER.csv` |
| D. Security audit report | `D_SECURITY_AUDIT_REPORT.md` |
| E. Test verification report | `E_TEST_VERIFICATION_REPORT.md` |
| F. SQL Server verification package | `F_SQLSERVER_VERIFICATION_PACKAGE.md` + `scripts/sqlserver/*.sql` + `tests/sqlserver/` |
| G. Updated project ZIP | the archive this folder ships in |
| H. Updated completion report | `H_COMPLETION_REPORT.md` |

Regression tests for every fixed defect: `tests/clinical_network/test_audit_remediation.py`.

## `tools/`: how the figures were produced (offline, no database)

The scripts run from outside the project with `python -I` and take the Backend path as an argument.

| Script | Purpose |
|---|---|
| `count_tables.py` | Mapped tables of a tree |
| `count_routes.py` | Registry and `/auth` operations |
| `deps.py` | Constraints and indexes that depend on the ALTERed columns |
| `fk_targets.py` | Foreign-key target validation |
| `render_sql.py` | Offline upgrade and downgrade SQL |
| `gen_openapi.py` | OpenAPI regeneration and operations diff |
| `junit_summary.py` | Totals and per-test-id comparison of two JUnit files |
| `registers.py` | Generates B and C, in both formats, from one source |
