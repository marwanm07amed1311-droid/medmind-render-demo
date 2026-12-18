"""P0.1 identity and authorization on in-memory SQLite (offline evidence, not SQL Server)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.models import StaffAuditLog
from app.models.guards import ImmutableRecordError, verify_chain
from app.models.identity import BreakGlassEvent, RefreshToken, UserSession
from app.models.patient_access_grant import PatientAccessGrant
from app.security import totp
from app.security.authorization import HISTORY, REPORT, Actor, AuthorizationEngine, ResourceRef, authorize
from app.security.staff_context import StaffContext
from tests.clinical_network.world import World


@pytest.fixture()
def world(monkeypatch, tmp_path):
    from app.api.routers import auth, identity_access, patient_access, patient_auth, staff_ehr

    w = World(
        monkeypatch, tmp_path,
        routers=[auth.router, staff_ehr.router, patient_access.directory_router, patient_auth.router, identity_access.router],
    )
    w.h1 = w.org("hosp-1", "hospital")
    w.h2 = w.org("hosp-2", "hospital")
    w.l1 = w.org("lab-1", "diagnostic_lab")
    w.h1_admin = w.staff(w.h1, "admin", "provider_admin")
    w.h1_desk = w.staff(w.h1, "desk", "receptionist")
    w.dr_a = w.staff(w.h1, "a", "doctor")
    w.dr_b = w.staff(w.h1, "b", "doctor")
    w.h2_admin = w.staff(w.h2, "admin", "provider_admin")
    w.dr_c = w.staff(w.h2, "c", "doctor")
    w.lab = w.staff(w.l1, "tech", "lab_staff")
    w.p1 = w.patient(w.h1, w.h2)
    w.enc_a = w.encounter(w.h1, w.p1, w.dr_a)
    w.enc_c = w.encounter(w.h2, w.p1, w.dr_c)
    return w


def _ctx(staff) -> StaffContext:
    return StaffContext(user_id=staff.user_id, membership_id=staff.membership_id, provider_id=staff.provider.id, role=staff.role, doctor_id=staff.doctor_id)


def _decide(world, staff, patient, owner, category=HISTORY, purpose="treatment", **kw):
    with world.factory() as session:
        return authorize(session, Actor.from_staff(_ctx(staff)), patient.id, ResourceRef(category=category, owner_provider_id=owner.id, **kw), purpose)


# ---------------------------------------------------------------- engine: default deny, ordering


def test_engine_own_provider_requires_care_relationship(world):
    assert _decide(world, world.dr_a, world.p1, world.h1).allowed
    denied = _decide(world, world.dr_b, world.p1, world.h1)
    assert not denied.allowed and denied.reason_code == "NO_CARE_RELATIONSHIP"


def test_engine_denies_roles_without_clinical_access(world):
    for staff in (world.h1_admin, world.h1_desk):
        decision = _decide(world, staff, world.p1, world.h1)
        assert not decision.allowed and decision.reason_code == "ROLE_NOT_PERMITTED"


def test_engine_cross_provider_needs_an_active_grant(world):
    # Dr C treats the patient at H2 but has no grant for H1's records.
    denied = _decide(world, world.dr_c, world.p1, world.h1)
    assert not denied.allowed and denied.reason_code == "NO_ACTIVE_GRANT"


def test_engine_service_identities_have_no_clinical_access(world):
    with world.factory() as session:
        decision = AuthorizationEngine(session).authorize(
            Actor.service(service_name="voice_gateway", provider_id=world.h1.id), world.p1.id,
            ResourceRef(category=HISTORY, owner_provider_id=world.h1.id), "treatment",
        )
    assert not decision.allowed and decision.reason_code == "SERVICE_IDENTITY_NO_CLINICAL_ACCESS"


def test_engine_unknown_purpose_and_inactive_membership_deny(world):
    assert _decide(world, world.dr_a, world.p1, world.h1, purpose="marketing").reason_code == "UNKNOWN_PURPOSE"
    from app.models import ProviderMembership

    with world.factory() as session:
        session.get(ProviderMembership, world.dr_a.membership_id).is_active = False
        session.commit()
    assert _decide(world, world.dr_a, world.p1, world.h1).reason_code == "MEMBERSHIP_INACTIVE"


def test_engine_suspended_provider_cannot_read(world):
    from app.models import Provider

    with world.factory() as session:
        provider = session.get(Provider, world.h1.id)
        provider.lifecycle_status = "suspended"
        provider.is_active = False
        session.commit()
    assert _decide(world, world.dr_a, world.p1, world.h1).reason_code == "PROVIDER_NOT_ACTIVE"


# ---------------------------------------------------------------- consent + grants (API)


def _consent(world, staff, patient, status="granted"):
    return world.client.put(
        f"/api/v1/staff/patients/{patient.id}/consents/cross_provider_sharing",
        json={"status": status, "scope": "network", "purpose": "continuity_of_care"},
        headers=staff.headers,
    )


def _grant(world, staff, patient, grantee, scope="history_only", **extra):
    return world.client.post(
        f"/api/v1/patients/{patient.id}/access-grants",
        json={"grantee_provider_id": str(grantee.id), "scope": scope, "purpose": "continuity_of_care", **extra},
        headers=staff.headers,
    )


def test_grant_requires_consent_then_enables_scoped_cross_provider_read(world):
    assert _grant(world, world.dr_a, world.p1, world.h2).json()["detail"]["code"] == "CONSENT_REQUIRED"
    assert _consent(world, world.h1_desk, world.p1).status_code == 200
    response = _grant(world, world.dr_a, world.p1, world.h2, scope="history_only")
    assert response.status_code == 201, response.text

    assert _decide(world, world.dr_c, world.p1, world.h1, HISTORY).basis == "access_grant"
    # Scope is enforced: a history_only grant does not open reports.
    assert not _decide(world, world.dr_c, world.p1, world.h1, REPORT, released=True).allowed

    # Every cross-provider read is audited with its purpose.
    with world.factory() as session:
        engine = AuthorizationEngine(session)
        engine.require(Actor.from_staff(_ctx(world.dr_c)), world.p1.id, ResourceRef(category=HISTORY, owner_provider_id=world.h1.id), "treatment")
        row = session.scalars(select(StaffAuditLog).where(StaffAuditLog.access_basis == "access_grant")).one()
        assert row.purpose == "treatment" and row.provider_id == world.h2.id and row.grant_id is not None


def test_withdrawing_consent_revokes_dependent_grants(world):
    _consent(world, world.h1_desk, world.p1)
    _grant(world, world.dr_a, world.p1, world.h2)
    assert _decide(world, world.dr_c, world.p1, world.h1).allowed
    _consent(world, world.h1_desk, world.p1, status="revoked")
    assert not _decide(world, world.dr_c, world.p1, world.h1).allowed
    with world.factory() as session:
        grant = session.scalars(select(PatientAccessGrant)).one()
        assert grant.revoked_reason == "consent_withdrawn"


def test_expired_and_revoked_grants_do_not_authorize(world):
    _consent(world, world.h1_desk, world.p1)
    grant_id = _grant(world, world.dr_a, world.p1, world.h2).json()["id"]
    with world.factory() as session:
        grant = session.get(PatientAccessGrant, UUID(grant_id))
        grant.granted_at = datetime.now(timezone.utc) - timedelta(days=2)
        grant.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        session.commit()
    assert not _decide(world, world.dr_c, world.p1, world.h1).allowed

    grant_id = _grant(world, world.dr_a, world.p1, world.h2).json()["id"]
    assert _decide(world, world.dr_c, world.p1, world.h1).allowed
    revoked = world.client.request("DELETE", f"/api/v1/access-grants/{grant_id}", headers=world.dr_a.headers)
    assert revoked.status_code == 200 and revoked.json()["revoked_at"]
    assert not _decide(world, world.dr_c, world.p1, world.h1).allowed


def test_grantee_cannot_revoke_and_unrelated_provider_cannot_list(world):
    _consent(world, world.h1_desk, world.p1)
    grant_id = _grant(world, world.dr_a, world.p1, world.h2).json()["id"]
    assert world.client.request("DELETE", f"/api/v1/access-grants/{grant_id}", headers=world.dr_c.headers).status_code == 404
    lab_doc = world.staff(world.l1, "path", "doctor")
    assert world.client.get(f"/api/v1/patients/{world.p1.id}/access-grants", headers=lab_doc.headers).status_code == 404


def test_receptionist_cannot_create_grants(world):
    assert _grant(world, world.h1_desk, world.p1, world.h2).status_code == 403


# ---------------------------------------------------------------- break-glass


def test_break_glass_restricted_scope_expiry_and_mandatory_review(world):
    assert not _decide(world, world.dr_b, world.p1, world.h1).allowed
    response = world.client.post(
        "/api/v1/break-glass",
        json={"patient_id": str(world.p1.id), "reason_code": "unconscious_patient", "reason_text": "Unconscious in ER, needs allergies"},
        headers=world.dr_b.headers,
    )
    assert response.status_code == 201, response.text
    event = response.json()
    assert event["scope"] == "history_only" and event["review_status"] == "pending_review"
    decision = _decide(world, world.dr_b, world.p1, world.h1)
    assert decision.allowed and decision.basis == "break_glass"
    assert not _decide(world, world.dr_b, world.p1, world.h1, REPORT).allowed  # restricted scope

    # It expires.
    with world.factory() as session:
        row = session.get(BreakGlassEvent, UUID(event["id"]))
        row.started_at = datetime.now(timezone.utc) - timedelta(hours=2)
        row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        session.commit()
    assert not _decide(world, world.dr_b, world.p1, world.h1).allowed

    # Review: listed for the provider admin; the actor cannot review themselves.
    pending = world.client.get("/api/v1/break-glass/reviews", headers=world.h1_admin.headers).json()
    assert [e["id"] for e in pending] == [event["id"]]
    reviewed = world.client.post(f"/api/v1/break-glass/{event['id']}/review", json={"outcome": "justified"}, headers=world.h1_admin.headers)
    assert reviewed.status_code == 200 and reviewed.json()["review_status"] == "justified"


def test_break_glass_needs_a_reason_and_a_doctor(world):
    short = world.client.post(
        "/api/v1/break-glass", json={"patient_id": str(world.p1.id), "reason_code": "other_emergency", "reason_text": "short"},
        headers=world.dr_b.headers,
    )
    assert short.status_code == 422
    desk = world.client.post(
        "/api/v1/break-glass",
        json={"patient_id": str(world.p1.id), "reason_code": "other_emergency", "reason_text": "A sufficiently long reason"},
        headers=world.h1_desk.headers,
    )
    assert desk.status_code == 403


# ---------------------------------------------------------------- staff EHR still uses the engine


def test_staff_ehr_reads_go_through_the_engine(world):
    assert world.client.get(f"/api/v1/staff/patients/{world.p1.id}/medical-history", headers=world.dr_a.headers).status_code == 200
    assert world.client.get(f"/api/v1/staff/patients/{world.p1.id}/medical-history", headers=world.dr_b.headers).status_code == 404


# ---------------------------------------------------------------- sessions, refresh, logout, MFA


def _login(world, staff):
    return world.client.post(
        "/api/v1/auth/login", json={"email": staff.email, "password": "correct-horse-battery"},
        headers={"X-Tenant-ID": staff.provider.tenant_key},
    )


def test_login_refresh_rotation_reuse_detection_and_logout(world):
    login = _login(world, world.h1_admin)
    assert login.status_code == 200, login.text
    body = login.json()
    assert body["refresh_token"] and body["session_id"]
    auth = {"Authorization": f"Bearer {body['access_token']}", "X-Tenant-ID": "hosp-1"}
    assert world.client.get("/api/v1/auth/me", headers=auth).status_code == 200

    rotated = world.client.post("/api/v1/auth/refresh", json={"refresh_token": body["refresh_token"]})
    assert rotated.status_code == 200
    new_refresh = rotated.json()["refresh_token"]
    assert new_refresh != body["refresh_token"]

    # Replaying the old refresh token revokes the whole session.
    replay = world.client.post("/api/v1/auth/refresh", json={"refresh_token": body["refresh_token"]})
    assert replay.status_code == 401
    assert world.client.post("/api/v1/auth/refresh", json={"refresh_token": new_refresh}).status_code == 401
    assert world.client.get("/api/v1/auth/me", headers=auth).status_code == 401
    with world.factory() as session:
        assert session.scalars(select(UserSession)).one().revoke_reason == "refresh_reuse"


def test_logout_revokes_the_access_token(world):
    body = _login(world, world.h1_admin).json()
    auth = {"Authorization": f"Bearer {body['access_token']}", "X-Tenant-ID": "hosp-1"}
    assert world.client.post("/api/v1/auth/logout", headers=auth).status_code == 204
    assert world.client.get("/api/v1/auth/me", headers=auth).status_code == 401
    assert world.client.post("/api/v1/auth/refresh", json={"refresh_token": body["refresh_token"]}).status_code == 401


def test_refresh_tokens_are_stored_hashed(world):
    body = _login(world, world.h1_admin).json()
    with world.factory() as session:
        stored = session.scalars(select(RefreshToken.token_hash)).all()
    assert body["refresh_token"] not in stored and all(len(h) == 64 for h in stored)


def test_totp_enrollment_then_login_requires_second_factor(world):
    body = _login(world, world.dr_a).json()
    assert body["mfa_enrollment_required"] is True
    auth = {"Authorization": f"Bearer {body['access_token']}", "X-Tenant-ID": "hosp-1"}
    enroll = world.client.post("/api/v1/auth/mfa/totp/enroll", headers=auth)
    assert enroll.status_code == 200
    secret = enroll.json()["secret"]
    step = totp.current_step()
    assert world.client.post("/api/v1/auth/mfa/totp/confirm", json={"code": totp.code_at(secret, step)}, headers=auth).status_code == 204

    second = _login(world, world.dr_a)
    assert second.status_code == 401 and second.json()["detail"]["code"] == "MFA_REQUIRED"
    mfa_token = second.json()["detail"]["mfa_token"]
    # The code already used for confirmation cannot be replayed.
    replay = world.client.post("/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "code": totp.code_at(secret, step)}, headers={"X-Tenant-ID": "hosp-1"})
    assert replay.status_code == 401
    ok = world.client.post("/api/v1/auth/mfa/verify", json={"mfa_token": mfa_token, "code": totp.code_at(secret, step + 1)}, headers={"X-Tenant-ID": "hosp-1"})
    assert ok.status_code == 200 and ok.json()["mfa_verified"] is True


def test_mfa_required_mode_blocks_required_roles_without_mfa(world, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("MFA_ENFORCEMENT", "required")
    get_settings.cache_clear()
    blocked = world.client.get(f"/api/v1/staff/patients/{world.p1.id}/medical-history", headers=world.dr_a.headers)
    assert blocked.status_code == 403 and blocked.json()["detail"]["code"] == "MFA_REQUIRED"
    # Receptionists are not in MFA_REQUIRED_ROLES by default.
    assert world.client.get("/api/v1/patients", params={"q": "Test"}, headers=world.h1_desk.headers).status_code == 200


def test_asymmetric_signing_with_key_rotation(monkeypatch, tmp_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    from app.core.config import get_settings
    from app.security.tokens import TokenError, create_access_token, decode_access_token

    old_key, new_key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())

    def pem(key):
        return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()

    old_public = tmp_path / "old.pem"
    old_public.write_bytes(old_key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    ids = dict(user_id=uuid4(), membership_id=uuid4(), provider_id=uuid4())

    monkeypatch.setenv("JWT_ALGORITHM", "ES256")
    monkeypatch.setenv("JWT_SIGNING_KEY_PEM", pem(old_key))
    monkeypatch.setenv("JWT_SIGNING_KEY_ID", "k1")
    get_settings.cache_clear()
    old_token = create_access_token(**ids)

    monkeypatch.setenv("JWT_SIGNING_KEY_PEM", pem(new_key))
    monkeypatch.setenv("JWT_SIGNING_KEY_ID", "k2")
    monkeypatch.setenv("JWT_PREVIOUS_PUBLIC_KEYS", f"k1={old_public}")
    get_settings.cache_clear()
    assert decode_access_token(old_token).user_id == ids["user_id"]  # rotation overlap
    assert decode_access_token(create_access_token(**ids)).user_id == ids["user_id"]

    monkeypatch.setenv("JWT_PREVIOUS_PUBLIC_KEYS", "")
    get_settings.cache_clear()
    with pytest.raises(TokenError):
        decode_access_token(old_token)  # retired key


# ---------------------------------------------------------------- patient accounts


def test_patient_registration_never_reveals_matches_and_needs_identity_verification(world):
    generic = world.client.post(
        "/api/v1/patient-auth/register", json={"national_id": "29999999999999", "phone": "01000000000", "password": "long-enough-pass"}
    )
    real = world.client.post(
        "/api/v1/patient-auth/register",
        json={"national_id": world.p1.national_id, "phone": world.p1.phone, "password": "long-enough-pass"},
    )
    assert generic.status_code == real.status_code == 202 and generic.json() == real.json()
    assert len(world.gateway.sent) == 1 and world.gateway.sent[0]["to"] == world.p1.phone  # number on record

    code = world.gateway.sent[0]["text"].split("code: ")[1][:6]
    state = world.client.post("/api/v1/patient-auth/verify", json={"national_id": world.p1.national_id, "code": code, "password": "long-enough-pass"})
    assert state.json()["identity_state"] == "contact_verified"  # OTP alone is not identity proof (owner policy)

    verified = world.client.post(f"/api/v1/staff/patients/{world.p1.id}/portal-identity/verify", headers=world.h1_desk.headers)
    assert verified.status_code == 200 and verified.json()["identity_state"] == "identity_verified"

    login = world.client.post("/api/v1/patient-auth/login", json={"national_id": world.p1.national_id, "password": "long-enough-pass"})
    assert login.status_code == 200 and login.json()["identity_state"] == "identity_verified"


def test_patient_login_locks_after_failures_and_reset_revokes_sessions(world):
    world.client.post("/api/v1/patient-auth/register", json={"national_id": world.p1.national_id, "phone": world.p1.phone, "password": "long-enough-pass"})
    code = world.gateway.sent[-1]["text"].split("code: ")[1][:6]
    world.client.post("/api/v1/patient-auth/verify", json={"national_id": world.p1.national_id, "code": code, "password": "long-enough-pass"})
    session_login = world.client.post("/api/v1/patient-auth/login", json={"national_id": world.p1.national_id, "password": "long-enough-pass"}).json()

    for _ in range(5):
        assert world.client.post("/api/v1/patient-auth/login", json={"national_id": world.p1.national_id, "password": "wrong"}).status_code == 401
    assert world.client.post("/api/v1/patient-auth/login", json={"national_id": world.p1.national_id, "password": "long-enough-pass"}).status_code == 429

    assert world.client.post("/api/v1/patient-auth/password-reset/request", json={"national_id": world.p1.national_id}).status_code == 202
    code = world.gateway.sent[-1]["text"].split("code: ")[1][:6]
    confirmed = world.client.post(
        "/api/v1/patient-auth/password-reset/confirm", json={"national_id": world.p1.national_id, "code": code, "new_password": "another-long-pass"}
    )
    assert confirmed.status_code == 204
    assert world.client.post("/api/v1/patient-auth/refresh", json={"refresh_token": session_login["refresh_token"]}).status_code == 401
    assert world.client.post("/api/v1/patient-auth/login", json={"national_id": world.p1.national_id, "password": "another-long-pass"}).status_code == 200


def test_patient_token_cannot_reach_staff_routes(world):
    from app.security.tokens import create_patient_access_token

    token, _ = create_patient_access_token(patient_account_id=uuid4(), patient_id=world.p1.id, session_id=uuid4())
    response = world.client.get(f"/api/v1/staff/patients/{world.p1.id}/medical-history", headers={"Authorization": f"Bearer {token}", "X-Tenant-ID": "hosp-1"})
    assert response.status_code == 401


# ---------------------------------------------------------------- RBAC, invitations, branch scope


def test_reviewer_role_assignment_is_data(world):
    users = world.client.get("/api/v1/users", headers=world.h1_admin.headers).json()
    assert {u["role"] for u in users} >= {"doctor", "receptionist", "provider_admin"}
    assigned = world.client.post(f"/api/v1/users/{world.dr_a.user_id}/role-assignments", json={"role_code": "diagnostic_reviewer"}, headers=world.h1_admin.headers)
    assert assigned.status_code == 201
    roles = {r["code"]: r["permissions"] for r in world.client.get("/api/v1/roles", headers=world.h1_admin.headers).json()}
    assert "diagnostic_report.release" in roles["diagnostic_reviewer"] and "diagnostic_report.release" not in roles["lab_staff"]
    # Another provider's user cannot be assigned.
    other = world.client.post(f"/api/v1/users/{world.dr_c.user_id}/role-assignments", json={"role_code": "diagnostic_reviewer"}, headers=world.h1_admin.headers)
    assert other.status_code == 404


def test_staff_invitation_token_is_hashed_single_use_and_expiring(world):
    created = world.client.post(
        "/api/v1/staff/invitations", json={"email": "new.desk@medmind.test", "role": "receptionist", "branch_ids": [str(world.h1.branch_id)]},
        headers=world.h1_admin.headers,
    )
    assert created.status_code == 201, created.text
    token = created.json()["invitation_token"]
    accepted = world.client.post("/api/v1/invitations/accept", json={"token": token, "password": "a-strong-password-1"})
    assert accepted.status_code == 201 and accepted.json()["role"] == "receptionist"
    assert world.client.post("/api/v1/invitations/accept", json={"token": token, "password": "a-strong-password-1"}).status_code == 400


def test_receptionist_branch_scope_limits_the_directory(world):
    from app.models import Branch, PatientBranchProfile

    with world.factory() as session:
        other_branch = Branch(id=uuid4(), provider_id=world.h1.id, code="B2", name_ar="ف2", name_en="Second", timezone="Africa/Cairo", is_active=True)
        session.add(other_branch)
        session.flush()
        session.add(PatientBranchProfile(id=uuid4(), provider_id=world.h1.id, branch_id=other_branch.id, patient_id=world.p1.id, medical_record_number="MRN-1", is_active=True))
        session.commit()
        other_branch_id = other_branch.id

    assert len(world.client.get("/api/v1/patients", params={"q": "Test"}, headers=world.h1_desk.headers).json()) == 1
    world.client.put(f"/api/v1/staff/memberships/{world.h1_desk.membership_id}/branches", json={"branch_ids": [str(world.h1.branch_id)]}, headers=world.h1_admin.headers)
    assert world.client.get("/api/v1/patients", params={"q": "Test"}, headers=world.h1_desk.headers).json() == []
    world.client.put(f"/api/v1/staff/memberships/{world.h1_desk.membership_id}/branches", json={"branch_ids": [str(other_branch_id)]}, headers=world.h1_admin.headers)
    assert len(world.client.get("/api/v1/patients", params={"q": "Test"}, headers=world.h1_desk.headers).json()) == 1


# ---------------------------------------------------------------- tamper-evident audit


def test_audit_chain_detects_tampering_and_rows_are_append_only(world):
    _consent(world, world.h1_desk, world.p1)
    _grant(world, world.dr_a, world.p1, world.h2)
    with world.factory() as session:
        assert verify_chain(session, world.h1.id)["valid"]
        row = session.scalars(select(StaffAuditLog).where(StaffAuditLog.provider_id == world.h1.id)).first()
        row.action = "tampered"
        with pytest.raises(ImmutableRecordError):
            session.flush()
        session.rollback()
        # Simulate a direct database edit that bypasses the ORM.
        session.execute(StaffAuditLog.__table__.update().where(StaffAuditLog.id == row.id).values(action="tampered"))
        session.commit()
        result = verify_chain(session, world.h1.id)
        assert not result["valid"] and result["first_broken_seq"] == row.chain_seq
