"""Database-backed RBAC (gap analysis 4.2 "roles, permissions"): permissions are data, not code.

A staff member's permissions are the union of
- the permissions of their membership role (provider_memberships.role), and
- the permissions of their active user_role_assignments at this provider
  (for example ``diagnostic_reviewer``) or at platform scope (``super_admin``).

The role -> permission map is read from role_permissions and cached per process
for PERMISSION_CACHE_SECONDS; assignments are read on every check (they change
per user). An unknown permission or an empty database denies (default deny).
"""

from __future__ import annotations

import threading
import time
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.identity import Permission, Role, RolePermission, UserRoleAssignment

PERMISSION_CACHE_SECONDS = 60

_cache_lock = threading.Lock()
_cache: tuple[float, dict[str, frozenset[str]]] | None = None


def clear_permission_cache() -> None:
    global _cache
    with _cache_lock:
        _cache = None


def role_permission_map(session: Session) -> dict[str, frozenset[str]]:
    global _cache
    with _cache_lock:
        if _cache is not None and time.monotonic() - _cache[0] < PERMISSION_CACHE_SECONDS:
            return _cache[1]
    rows = session.execute(
        select(Role.code, Permission.code)
        .join(RolePermission, RolePermission.role_id == Role.id)
        .join(Permission, Permission.id == RolePermission.permission_id)
    ).all()
    mapping: dict[str, set[str]] = {}
    for role_code, permission_code in rows:
        mapping.setdefault(role_code, set()).add(permission_code)
    frozen = {role: frozenset(perms) for role, perms in mapping.items()}
    with _cache_lock:
        _cache = (time.monotonic(), frozen)
    return frozen


def assigned_role_codes(session: Session, user_id: UUID | None, provider_id: UUID | None) -> frozenset[str]:
    if user_id is None:
        return frozenset()
    rows = session.scalars(
        select(Role.code)
        .join(UserRoleAssignment, UserRoleAssignment.role_id == Role.id)
        .where(
            UserRoleAssignment.user_id == user_id,
            UserRoleAssignment.revoked_at.is_(None),
            or_(UserRoleAssignment.provider_id == provider_id, UserRoleAssignment.provider_id.is_(None)),
        )
    ).all()
    return frozenset(rows)


def permissions_for(session: Session, user_id: UUID | None, provider_id: UUID | None, membership_role: str | None) -> frozenset[str]:
    mapping = role_permission_map(session)
    roles = set(assigned_role_codes(session, user_id, provider_id))
    if membership_role:
        roles.add(membership_role)
    result: set[str] = set()
    for role in roles:
        result |= mapping.get(role, frozenset())
    return frozenset(result)


def has_permission(session: Session, user_id: UUID | None, provider_id: UUID | None, membership_role: str | None, code: str) -> bool:
    return code in permissions_for(session, user_id, provider_id, membership_role)
