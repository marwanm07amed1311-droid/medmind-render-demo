"""The seeded RBAC catalog (roles, permissions, role -> permissions).

The P0.1 migration (h2c4e6a8b0d1) inserts exactly this data with deterministic
ids; tests/clinical_network/test_migration_alignment.py checks they agree.
Changing who may do what after deployment is a data change (role_permissions),
not a code change.
"""

from __future__ import annotations

import uuid

from sqlalchemy.orm import Session

NAMESPACE = uuid.UUID("5d0c1b3e-6f2a-4c55-9a1e-6d3b2f0a9e11")


def uid(name: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, name)


ROLES = [
    ("super_admin", "Super Admin", "platform"),
    ("provider_admin", "Provider administrator", "provider"),
    ("doctor", "Doctor", "provider"),
    ("receptionist", "Receptionist", "provider"),
    ("lab_staff", "Laboratory staff", "provider"),
    ("diagnostic_reviewer", "Qualified diagnostic reviewer", "provider"),
    ("patient", "Patient", "patient"),
]
PERMISSIONS = {
    "provider.manage": "Create, activate and suspend providers (platform).",
    "patient.directory.read": "Search this provider's patient directory.",
    "patient.chart.read": "Read a patient's chart under the authorization engine.",
    "patient.chart.write": "Record clinical data for a patient in care.",
    "clinical_note.write": "Write clinical notes.",
    "clinical_note.sign": "Sign own clinical notes (human clinicians only).",
    "clinical_note.release": "Release a signed note to the patient portal.",
    "access_grant.manage": "Create and revoke cross-provider access grants with patient consent.",
    "break_glass.invoke": "Start emergency access (reason, short expiry, review).",
    "break_glass.review": "Review emergency access events.",
    "service_request.create": "Order a service for a patient in care.",
    "referral.create": "Refer a service request to a partner provider.",
    "referral.receive": "Accept or reject incoming referrals.",
    "lab_order.process": "Process authorized laboratory and imaging orders.",
    "specimen.collect": "Record specimen collection.",
    "lab_result.enter": "Enter structured results as drafts.",
    "diagnostic_report.read": "Read diagnostic reports within scope.",
    "diagnostic_report.submit": "Submit a draft report for review.",
    "diagnostic_report.amend": "Start an amendment of a released report.",
    "diagnostic_report.review": "Approve or reject a report revision.",
    "diagnostic_report.release": "Release an approved report revision.",
    "service_agreement.manage": "Create and activate provider service agreements.",
    "staff.invite": "Invite staff members.",
    "staff.branch_assign": "Assign staff to branches.",
    "role.assign": "Assign provider-scoped roles.",
    "provider.settings.manage": "Manage provider settings and integrations.",
    "consultation.manage": "Run consultations and transcripts.",
    "soap.review": "Review AI-assisted SOAP drafts.",
    "audit.read": "Read audit logs.",
    "ops.monitor": "Read queue, retry and dead-letter monitoring.",
    "fhir.read": "Read through the FHIR R4 API within scope.",
    "compliance.manage": "Process data-subject requests and retention policies.",
    "patient.portal": "Use the patient portal for own records.",
}
ROLE_PERMISSIONS = {
    "super_admin": ["provider.manage", "ops.monitor", "compliance.manage", "audit.read"],
    "provider_admin": [
        "patient.directory.read", "access_grant.manage", "break_glass.review", "service_agreement.manage",
        "staff.invite", "staff.branch_assign", "role.assign", "provider.settings.manage", "audit.read",
        "ops.monitor", "compliance.manage",
    ],
    "doctor": [
        "patient.chart.read", "patient.chart.write", "clinical_note.write", "clinical_note.sign",
        "clinical_note.release", "access_grant.manage", "break_glass.invoke", "service_request.create",
        "referral.create", "diagnostic_report.read", "consultation.manage", "soap.review", "fhir.read",
    ],
    "receptionist": ["patient.directory.read"],
    "lab_staff": [
        "referral.receive", "lab_order.process", "specimen.collect", "lab_result.enter",
        "diagnostic_report.submit", "diagnostic_report.amend", "diagnostic_report.read",
    ],
    "diagnostic_reviewer": ["diagnostic_report.review", "diagnostic_report.release", "diagnostic_report.read"],
    "patient": ["patient.portal"],
}




def seed_rbac(session: Session) -> None:
    """Insert the catalog (used by tests and local scratch databases; production uses the migration)."""
    from app.models.identity import Permission, Role, RolePermission

    for code, name, scope in ROLES:
        if session.get(Role, uid("role:" + code)) is None:
            session.add(Role(id=uid("role:" + code), code=code, name=name, scope=scope, is_system=True))
    for code, description in PERMISSIONS.items():
        if session.get(Permission, uid("perm:" + code)) is None:
            session.add(Permission(id=uid("perm:" + code), code=code, description=description))
    session.flush()
    for role, perms in ROLE_PERMISSIONS.items():
        for perm in perms:
            if session.get(RolePermission, uid(f"rp:{role}:{perm}")) is None:
                session.add(RolePermission(id=uid(f"rp:{role}:{perm}"), role_id=uid("role:" + role), permission_id=uid("perm:" + perm)))
    session.commit()
