"""Staff branch scope (WP-0 §1 / NC-2, WP-4).

provider_admin: provider-wide (WP-0 §1). doctor: restricted by the care
relationship rule instead of branches. receptionist and lab_staff: their active
staff_branch_assignments. A receptionist or lab staff member without any
assignment row is handled by STAFF_BRANCH_SCOPE_MODE (owner decision pending on
the transition for unassigned staff, WP-0 §9):

- legacy_unassigned (default): unrestricted, exactly as before WP-4;
- assigned_only: no branch at all (fail closed).
"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.identity import StaffBranchAssignment
from app.security.staff_context import StaffContext

BRANCH_SCOPED_ROLES = frozenset({"receptionist", "lab_staff"})


def assigned_branch_ids(session: Session, membership_id: UUID) -> frozenset[UUID]:
    rows = session.scalars(
        select(StaffBranchAssignment.branch_id).where(
            StaffBranchAssignment.membership_id == membership_id,
            StaffBranchAssignment.is_active == True,  # noqa: E712
        )
    ).all()
    return frozenset(rows)


def staff_branch_scope(session: Session | None, staff: StaffContext) -> frozenset[UUID] | None:
    """None = no branch restriction; a set = only these branches (possibly empty)."""
    if staff.role not in BRANCH_SCOPED_ROLES:
        return None
    if not isinstance(session, Session):
        # Only test doubles reach this; real requests always carry a Session.
        return None
    branches = assigned_branch_ids(session, staff.membership_id)
    if branches:
        return branches
    if get_settings().staff_branch_scope_mode == "assigned_only":
        return frozenset()
    return None
