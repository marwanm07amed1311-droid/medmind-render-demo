"""ORM-level integrity guards (defense in depth next to the SQL Server triggers).

- Audit rows are hash-chained per provider at flush time (tamper evidence):
  row_hash = SHA-256(prev_hash | canonical row fields), chain_seq increments.
  On SQL Server the chain head is read WITH (UPDLOCK, HOLDLOCK) under an
  application lock so concurrent writers cannot fork the chain.
- Audit rows, record release events and note versions are append-only.
- Released / superseded report revisions keep their content.
- Signed clinical notes keep their content (mirrors TR_clinical_notes_protect_signed).

The listeners are registered once, on import of app.models.
"""

from __future__ import annotations

import hashlib
import json
from sqlalchemy import event, func, inspect, select, text
from sqlalchemy.orm import Session

from app.models.clinical_depth import ClinicalNoteVersion
from app.models.clinical_note import ClinicalNote
from app.models.diagnostic_reports import ReportRevision
from app.models.patient_record import RecordReleaseEvent
from app.models.staff_audit_log import StaffAuditLog


class ImmutableRecordError(RuntimeError):
    """An attempt to change or delete a record that must never change."""


_CHAIN_FIELDS = (
    "id", "provider_id", "actor_type", "user_id", "membership_id", "patient_account_id", "service_name",
    "patient_id", "action", "resource_type", "resource_id", "outcome", "purpose", "branch_id",
    "correlation_id", "reason_code", "access_basis", "grant_id", "chain_seq",
)


def _canonical(row: StaffAuditLog) -> str:
    values = {}
    for name in _CHAIN_FIELDS:
        value = getattr(row, name)
        values[name] = None if value is None else str(value)
    return json.dumps(values, sort_keys=True, separators=(",", ":"))


def compute_row_hash(row: StaffAuditLog, prev_hash: str | None) -> str:
    return hashlib.sha256(((prev_hash or "GENESIS") + "|" + _canonical(row)).encode("utf-8")).hexdigest()


def _chain_head(session: Session, provider_id) -> tuple[int, str | None]:
    bind = session.get_bind()
    if bind.dialect.name == "mssql":
        session.execute(
            text(
                "DECLARE @r INT; EXEC @r = sp_getapplock @Resource = :res, @LockMode = 'Exclusive', "
                "@LockOwner = 'Transaction', @LockTimeout = 10000; IF @r < 0 THROW 51000, 'audit chain lock', 1;"
            ),
            {"res": f"audit_chain:{provider_id}"},
        )
        row = session.execute(
            text(
                "SELECT TOP 1 chain_seq, row_hash FROM staff_audit_logs WITH (UPDLOCK, HOLDLOCK) "
                "WHERE provider_id = :p AND chain_seq IS NOT NULL ORDER BY chain_seq DESC"
            ),
            {"p": provider_id},
        ).first()
    else:
        row = session.execute(
            select(StaffAuditLog.chain_seq, StaffAuditLog.row_hash)
            .where(StaffAuditLog.provider_id == provider_id, StaffAuditLog.chain_seq.is_not(None))
            .order_by(StaffAuditLog.chain_seq.desc())
            .limit(1)
        ).first()
    if row is None:
        return 0, None
    return int(row[0]), row[1]


@event.listens_for(Session, "before_flush")
def _before_flush(session: Session, flush_context, instances) -> None:
    # ---- append-only and immutability checks
    for obj in session.deleted:
        if isinstance(obj, (StaffAuditLog, RecordReleaseEvent, ClinicalNoteVersion)):
            raise ImmutableRecordError(f"{type(obj).__name__} rows are append-only.")
        if isinstance(obj, ReportRevision) and _committed(obj, "status") in ("released", "superseded"):
            raise ImmutableRecordError("Released report revisions cannot be deleted.")
        if isinstance(obj, ClinicalNote) and _committed(obj, "status") == "signed":
            raise ImmutableRecordError("Signed clinical notes cannot be deleted.")

    for obj in session.dirty:
        if not session.is_modified(obj, include_collections=False):
            continue
        if isinstance(obj, (StaffAuditLog, RecordReleaseEvent, ClinicalNoteVersion)):
            raise ImmutableRecordError(f"{type(obj).__name__} rows are append-only.")
        if isinstance(obj, ReportRevision):
            _guard_revision(obj)
        if isinstance(obj, ClinicalNote) and _committed(obj, "status") == "signed":
            changed = _changed(obj) - {"release_status", "patient_releasable", "released_at", "released_by_user_id", "updated_at"}
            if changed:
                raise ImmutableRecordError("Signed clinical notes cannot be changed. Add an addendum note instead.")

    # ---- hash chain for new audit rows, in insertion order, per provider
    new_rows = [obj for obj in session.new if isinstance(obj, StaffAuditLog) and obj.row_hash is None]
    if not new_rows:
        return
    heads: dict = {}
    for row in sorted(new_rows, key=lambda r: str(r.provider_id)):
        if row.provider_id not in heads:
            heads[row.provider_id] = _chain_head(session, row.provider_id)
        seq, prev = heads[row.provider_id]
        row.chain_seq = seq + 1
        row.prev_hash = prev
        row.row_hash = compute_row_hash(row, prev)
        heads[row.provider_id] = (row.chain_seq, row.row_hash)


def _committed(obj, attribute: str):
    history = inspect(obj).attrs[attribute].history
    if history.deleted:
        return history.deleted[0]
    return getattr(obj, attribute)


def _changed(obj) -> set[str]:
    state = inspect(obj)
    return {attr.key for attr in state.attrs if attr.history.has_changes()}


def _guard_revision(obj: ReportRevision) -> None:
    before = _committed(obj, "status")
    if before not in ("released", "superseded"):
        return
    changed = _changed(obj)
    if changed - {"status"}:
        raise ImmutableRecordError("Released report revisions cannot be changed. Amend the report instead.")
    if "status" in changed and not (before == "released" and obj.status == "superseded"):
        raise ImmutableRecordError("A released revision can only become superseded.")


def verify_chain(session: Session, provider_id) -> dict:
    """Recompute the chain of one provider. Returns {"rows", "valid", "first_broken_seq"}."""
    rows = session.scalars(
        select(StaffAuditLog)
        .where(StaffAuditLog.provider_id == provider_id, StaffAuditLog.chain_seq.is_not(None))
        .order_by(StaffAuditLog.chain_seq)
        # Always the stored values, never objects cached in this session.
        .execution_options(populate_existing=True)
    ).all()
    prev = None
    expected_seq = 1
    for row in rows:
        if row.chain_seq != expected_seq or row.prev_hash != prev or compute_row_hash(row, prev) != row.row_hash:
            return {"rows": len(rows), "valid": False, "first_broken_seq": row.chain_seq}
        prev = row.row_hash
        expected_seq += 1
    legacy = session.scalar(
        select(func.count()).select_from(StaffAuditLog).where(
            StaffAuditLog.provider_id == provider_id, StaffAuditLog.chain_seq.is_(None)
        )
    )
    return {"rows": len(rows), "valid": True, "first_broken_seq": None, "unchained_legacy_rows": int(legacy or 0)}
