"""FastAPI dependencies for database-backed permissions (see app/security/permissions.py)."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, HTTPException, status

from app.api.dependencies import CurrentStaff, DatabaseSession
from app.security.permissions import has_permission
from app.security.staff_context import StaffContext


def permission_denied() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={"code": "STAFF_PERMISSION_DENIED", "message": "This staff role is not allowed to perform this operation."},
    )


def require_permission(code: str):
    def dependency(staff: CurrentStaff, session: DatabaseSession) -> StaffContext:
        if not has_permission(session, staff.user_id, staff.provider_id, staff.role, code):
            raise permission_denied()
        return staff

    dependency.__name__ = f"require_permission_{code.replace('.', '_')}"
    return dependency


def StaffWith(code: str):  # noqa: N802 - reads like a type in route signatures
    return Annotated[StaffContext, Depends(require_permission(code))]
