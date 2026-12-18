"""Platform provider administration, provider relationships and conversations.

Real routers/services over the in-memory SQLite copy of the ORM models.
"""

from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.api.routers import admin_providers, conversations, provider_relationships
from app.models import (
    Branch,
    ConversationSession,
    HumanEscalation,
    Provider,
    ProviderMembership,
    ProviderRelationship,
    ProviderStatusHistory,
    StaffAuditLog,
    UserAccount,
)
from app.security.passwords import hash_password, verify_password
from app.security.tokens import create_access_token
from app.services.ai_chat_session_registry import get_session_registry
from tests.weekly_sqlite import (
    MCP_TOKEN,
    add_provider,
    build_client,
    gateway_headers,
    make_session_factory,
    set_service_env,
    staff_context,
)

ADMIN_EMAIL = "platform.admin@medmind.test"


def _ns(provider):
    return SimpleNamespace(id=provider.id, tenant_key=provider.tenant_key, timezone="Africa/Cairo")


@pytest.fixture()
def world(monkeypatch):
    engine, factory = make_session_factory()
    set_service_env(monkeypatch, "clinic-001")
    monkeypatch.setenv("PLATFORM_ADMIN_EMAILS", f" {ADMIN_EMAIL.upper()} , other@x.test")
    from app.core.config import get_settings

    get_settings.cache_clear()

    with factory() as session:
        home = add_provider(session, tenant_key="clinic-001")
        lab = add_provider(session, tenant_key="lab-001", org_type="diagnostic_lab")
        sleeping = add_provider(session, tenant_key="hosp-009", org_type="hospital", active=False, verification="pending")

        def account(email, active=True, role="provider_admin"):
            user = UserAccount(id=uuid4(), email=email, password_hash=hash_password("correct-horse-battery"), is_active=active)
            session.add(user)
            session.flush()
            membership = ProviderMembership(
                id=uuid4(), user_id=user.id, provider_id=home.id, role=role, is_active=True
            )
            session.add(membership)
            session.commit()
            return user, membership

        admin_user, admin_membership = account(ADMIN_EMAIL)
        plain_user, plain_membership = account("plain.admin@medmind.test")
        lab_user, lab_membership = account("lab.staff@medmind.test", role="lab_staff")
        desk_user, desk_membership = account("desk@medmind.test", role="receptionist")

        def token(user, membership):
            return create_access_token(user_id=user.id, membership_id=membership.id, provider_id=home.id)

        tokens = {
            "platform": {"Authorization": f"Bearer {token(admin_user, admin_membership)}"},
            "plain": {"Authorization": f"Bearer {token(plain_user, plain_membership)}"},
            "lab_staff": {"Authorization": f"Bearer {token(lab_user, lab_membership)}"},
            "receptionist": {"Authorization": f"Bearer {token(desk_user, desk_membership)}"},
        }
        ids = SimpleNamespace(home=home.id, lab=lab.id, sleeping=sleeping.id, admin_user=admin_user.id)
        home_ns, lab_ns = _ns(home), _ns(lab)

    client = build_client(
        factory, (admin_providers.router, provider_relationships.router, conversations.router),
        provider=home_ns, staff=staff_context(home_ns),
    )
    return SimpleNamespace(factory=factory, client=client, tokens=tokens, ids=ids, home=home_ns, lab=lab_ns)


PROVIDER_BODY = {
    "tenant_key": "clinic-777", "name": "Nile Clinic", "slug": "nile-clinic",
    "org_type": "clinic", "timezone": "Africa/Cairo",
}


def as_platform(world):
    return world.tokens["platform"]


# -------------------------------------------------------------- platform admin auth


def test_admin_provider_routes_need_a_token(world):
    for method, path in [("get", "/api/v1/admin/providers"), ("post", "/api/v1/admin/providers")]:
        response = getattr(world.client, method)(path)
        assert response.status_code == 401
        assert response.json()["detail"]["code"] == "STAFF_AUTH_REQUIRED"


def test_a_provider_admin_who_is_not_a_platform_admin_is_403(world):
    response = world.client.post("/api/v1/admin/providers", json=PROVIDER_BODY, headers=world.tokens["plain"])

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "PLATFORM_ADMIN_REQUIRED"
    with world.factory() as session:
        assert session.query(Provider).filter_by(tenant_key="clinic-777").count() == 0


def test_with_no_platform_admins_configured_nobody_qualifies(world, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setenv("PLATFORM_ADMIN_EMAILS", "")
    get_settings.cache_clear()

    response = world.client.get("/api/v1/admin/providers", headers=as_platform(world))

    assert response.status_code == 403


def test_a_deactivated_platform_admin_is_refused(world):
    with world.factory() as session:
        user = session.get(UserAccount, world.ids.admin_user)
        user.is_active = False
        session.commit()

    assert world.client.get("/api/v1/admin/providers", headers=as_platform(world)).status_code == 403


def test_garbage_token_is_401(world):
    response = world.client.get("/api/v1/admin/providers", headers={"Authorization": "Bearer nonsense"})

    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "INVALID_ACCESS_TOKEN"


# ---------------------------------------------------------------- provider lifecycle


def test_platform_admin_creates_an_inactive_unverified_provider(world):
    response = world.client.post("/api/v1/admin/providers", json=PROVIDER_BODY, headers=as_platform(world))

    assert response.status_code == 201
    body = response.json()
    assert body["is_active"] is False and body["verification_status"] == "pending"
    assert body["tenant_key"] == "clinic-777" and body["currency_code"] == "EGP"
    with world.factory() as session:
        audit = session.scalars(select(StaffAuditLog).where(StaffAuditLog.action == "provider.create")).one()
    assert str(audit.provider_id) == body["id"] == audit.resource_id
    assert audit.user_id == world.ids.admin_user


def test_duplicate_tenant_key_or_slug_is_409(world):
    world.client.post("/api/v1/admin/providers", json=PROVIDER_BODY, headers=as_platform(world))

    same_key = world.client.post("/api/v1/admin/providers", json={**PROVIDER_BODY, "slug": "other-slug"}, headers=as_platform(world))
    same_slug = world.client.post("/api/v1/admin/providers", json={**PROVIDER_BODY, "tenant_key": "clinic-778"}, headers=as_platform(world))

    assert same_key.status_code == same_slug.status_code == 409
    assert same_key.json()["detail"]["code"] == "PROVIDER_ALREADY_EXISTS"


@pytest.mark.parametrize("patch", [
    {"tenant_key": "Bad Key!"}, {"slug": "-x"}, {"org_type": "spaceship"}, {"timezone": "Mars/Base"}, {"name": "x"},
])
def test_invalid_provider_payload_is_422(world, patch):
    response = world.client.post("/api/v1/admin/providers", json={**PROVIDER_BODY, **patch}, headers=as_platform(world))

    assert response.status_code == 422


def test_activate_marks_verified_and_active_and_is_idempotent(world):
    path = f"/api/v1/admin/providers/{world.ids.sleeping}/activate"

    first = world.client.post(path, json={"reason": "documents checked"}, headers=as_platform(world))
    again = world.client.post(path, headers=as_platform(world))

    assert first.status_code == again.status_code == 200
    assert first.json()["is_active"] is True and first.json()["verification_status"] == "verified"
    with world.factory() as session:
        history = session.scalars(select(ProviderStatusHistory).where(ProviderStatusHistory.provider_id == world.ids.sleeping)).all()
    assert len(history) == 1  # the repeat changed nothing
    assert (history[0].from_active, history[0].to_active, history[0].reason) == (False, True, "documents checked")


def test_suspend_hides_the_provider_and_records_history(world):
    suspended = world.client.post(
        f"/api/v1/admin/providers/{world.ids.lab}/suspend", json={"reason": "licence expired"}, headers=as_platform(world)
    )

    assert suspended.status_code == 200 and suspended.json()["is_active"] is False
    with world.factory() as session:
        history = session.scalars(select(ProviderStatusHistory)).all()
        actions = [r.action for r in session.scalars(select(StaffAuditLog))]
    assert [(h.from_active, h.to_active) for h in history] == [(True, False)]
    assert "provider.suspend" in actions


def test_unknown_provider_is_404(world):
    for method, path in [("get", ""), ("post", "/activate"), ("post", "/suspend")]:
        response = getattr(world.client, method)(f"/api/v1/admin/providers/{uuid4()}{path}", headers=as_platform(world))
        assert response.status_code == 404
        assert response.json()["detail"]["code"] == "PROVIDER_NOT_FOUND"


def test_list_filters_and_patch(world):
    active = world.client.get("/api/v1/admin/providers?is_active=true", headers=as_platform(world)).json()
    labs = world.client.get("/api/v1/admin/providers?org_type=diagnostic_lab", headers=as_platform(world)).json()
    assert {p["tenant_key"] for p in active} == {"clinic-001", "lab-001"}
    assert [p["tenant_key"] for p in labs] == ["lab-001"]

    patched = world.client.patch(
        f"/api/v1/admin/providers/{world.ids.lab}", json={"name": "Renamed Lab", "phone": "0233333333"}, headers=as_platform(world)
    )
    assert patched.status_code == 200 and patched.json()["name"] == "Renamed Lab"
    assert patched.json()["tenant_key"] == "lab-001"  # identity fields cannot change

    assert world.client.patch(f"/api/v1/admin/providers/{world.ids.lab}", json={}, headers=as_platform(world)).status_code == 422
    # tenant_key is not an updatable field: it is ignored, never applied.
    world.client.patch(f"/api/v1/admin/providers/{world.ids.lab}", json={"name": "Again", "tenant_key": "hijack"}, headers=as_platform(world))
    with world.factory() as session:
        assert session.get(Provider, world.ids.lab).tenant_key == "lab-001"


def test_branches_are_created_per_provider(world):
    body = {"code": "MAIN", "mrn_code": "MAN", "name_ar": "الفرع الرئيسي", "name_en": "Main branch"}
    path = f"/api/v1/admin/providers/{world.ids.lab}/branches"

    created = world.client.post(path, json=body, headers=as_platform(world))
    duplicate = world.client.post(path, json={**body, "mrn_code": "ZZZ"}, headers=as_platform(world))
    duplicate_mrn = world.client.post(path, json={**body, "code": "B2"}, headers=as_platform(world))

    assert created.status_code == 201
    assert created.json()["provider_id"] == str(world.ids.lab) and created.json()["timezone"] == "Africa/Cairo"
    assert duplicate.status_code == duplicate_mrn.status_code == 409
    assert duplicate.json()["detail"]["code"] == "BRANCH_ALREADY_EXISTS"
    with world.factory() as session:
        assert session.query(Branch).filter_by(provider_id=world.ids.home).count() == 0


def test_adding_a_provider_admin_creates_a_hashed_account_once(world):
    path = f"/api/v1/admin/providers/{world.ids.lab}/admins"
    body = {"email": "New.Admin@Lab.Test", "password": "a-long-initial-pass"}

    created = world.client.post(path, json=body, headers=as_platform(world))
    repeat = world.client.post(path, json=body, headers=as_platform(world))

    assert created.status_code == 201
    out = created.json()
    assert out["email"] == "new.admin@lab.test" and out["role"] == "provider_admin" and out["account_created"] is True
    assert "password" not in created.text
    assert repeat.status_code == 409
    assert repeat.json()["detail"]["code"] == "PROVIDER_ADMIN_ALREADY_EXISTS"
    with world.factory() as session:
        user = session.scalars(select(UserAccount).where(UserAccount.email == "new.admin@lab.test")).one()
        assert user.password_hash != "a-long-initial-pass" and verify_password("a-long-initial-pass", user.password_hash)
        membership = session.scalars(select(ProviderMembership).where(ProviderMembership.user_id == user.id)).one()
        assert (membership.provider_id, membership.role) == (world.ids.lab, "provider_admin")


def test_an_existing_account_keeps_its_password_when_given_a_second_provider(world):
    path = f"/api/v1/admin/providers/{world.ids.lab}/admins"

    response = world.client.post(
        path, json={"email": "plain.admin@medmind.test", "password": "completely-different-pw"}, headers=as_platform(world)
    )

    assert response.status_code == 201 and response.json()["account_created"] is False
    with world.factory() as session:
        user = session.scalars(select(UserAccount).where(UserAccount.email == "plain.admin@medmind.test")).one()
        assert verify_password("correct-horse-battery", user.password_hash)


def test_short_initial_password_is_422(world):
    response = world.client.post(
        f"/api/v1/admin/providers/{world.ids.lab}/admins", json={"email": "a@b.test", "password": "short"}, headers=as_platform(world)
    )
    assert response.status_code == 422


# ------------------------------------------------------------ provider relationships


def test_relationship_is_created_from_the_callers_own_provider(world):
    body = {"related_provider_id": str(world.ids.lab), "relationship_type": "lab_partner"}

    created = world.client.post("/api/v1/provider-relationships", json=body)
    repeat = world.client.post("/api/v1/provider-relationships", json=body)

    assert (created.status_code, repeat.status_code) == (201, 200)
    assert created.json()["provider_id"] == str(world.ids.home)  # always the caller's tenant
    assert repeat.json()["id"] == created.json()["id"]
    listed = world.client.get("/api/v1/provider-relationships").json()
    assert [r["related_provider_id"] for r in listed] == [str(world.ids.lab)]
    with world.factory() as session:
        assert session.query(ProviderRelationship).count() == 1
        assert session.scalars(select(StaffAuditLog).where(StaffAuditLog.action == "provider_relationship.create")).one()


def test_relationship_with_self_unknown_or_inactive_provider_is_refused(world):
    own = world.client.post("/api/v1/provider-relationships", json={"related_provider_id": str(world.ids.home), "relationship_type": "referral"})
    unknown = world.client.post("/api/v1/provider-relationships", json={"related_provider_id": str(uuid4()), "relationship_type": "referral"})
    inactive = world.client.post("/api/v1/provider-relationships", json={"related_provider_id": str(world.ids.sleeping), "relationship_type": "referral"})

    assert own.status_code == 422 and own.json()["detail"]["code"] == "INVALID_RELATIONSHIP"
    assert unknown.status_code == inactive.status_code == 404
    assert unknown.json() == inactive.json()  # the two cases are indistinguishable


@pytest.mark.parametrize("role", ["receptionist", "doctor", "lab_staff"])
def test_only_a_provider_admin_may_link_providers(world, role):
    client = build_client(
        world.factory, (provider_relationships.router,), provider=world.home, staff=staff_context(world.home, role)
    )

    response = client.post("/api/v1/provider-relationships", json={"related_provider_id": str(world.ids.lab), "relationship_type": "referral"})

    assert response.status_code == 403


def test_relationships_are_not_visible_to_another_tenant(world):
    world.client.post("/api/v1/provider-relationships", json={"related_provider_id": str(world.ids.lab), "relationship_type": "referral"})
    lab_client = build_client(world.factory, (provider_relationships.router,), provider=world.lab, staff=staff_context(world.lab))

    assert lab_client.get("/api/v1/provider-relationships").json() == []


# ------------------------------------------------------------------- conversations


@pytest.fixture()
def convo(world, monkeypatch):
    """A live AI chat session for voice_gateway at clinic-001."""
    set_service_env(monkeypatch, "clinic-001")
    monkeypatch.setenv("PLATFORM_ADMIN_EMAILS", ADMIN_EMAIL)
    from app.core.config import get_settings

    get_settings.cache_clear()
    registry = get_session_registry(world.client.app.state, idle_timeout_seconds=3600)
    live = registry.create(provider_id=world.ids.home, service_name="voice_gateway", channel="voice")
    return SimpleNamespace(registry=registry, session_id=live.session_id)


def register(world, convo, headers=None):
    return world.client.post(
        "/api/v1/conversations", json={"session_id": convo.session_id}, headers=headers or gateway_headers()
    )


def test_registering_a_live_session_stores_only_a_hash(world, convo):
    created = register(world, convo)
    again = register(world, convo)

    assert (created.status_code, again.status_code) == (201, 200)
    assert created.json()["id"] == again.json()["id"]
    assert created.json()["channel"] == "voice" and created.json()["status"] == "active"
    with world.factory() as session:
        row = session.scalars(select(ConversationSession)).one()
    assert convo.session_id not in (row.ai_session_hash, str(row.id)) and len(row.ai_session_hash) == 64


def test_unknown_or_foreign_session_is_404(world, convo):
    response = world.client.post("/api/v1/conversations", json={"session_id": "mms_" + "z" * 30}, headers=gateway_headers())
    assert response.status_code == 404 and response.json()["detail"]["code"] == "CHAT_SESSION_NOT_FOUND"


def test_conversation_routes_reject_missing_wrong_and_booking_only_tokens(world, convo):
    assert world.client.post("/api/v1/conversations", json={"session_id": convo.session_id}).status_code == 401
    assert register(world, convo, gateway_headers("x" * 40)).status_code == 401
    assert register(world, convo, gateway_headers(MCP_TOKEN)).status_code == 403


def test_gateway_reads_and_escalates_its_own_conversation(world, convo):
    conversation_id = register(world, convo).json()["id"]

    first = world.client.post(
        f"/api/v1/conversations/{conversation_id}/escalate",
        json={"reason": "patient_request", "priority": "urgent", "note": "wants a human"},
        headers=gateway_headers(),
    )
    again = world.client.post(
        f"/api/v1/conversations/{conversation_id}/escalate", json={"reason": "other"}, headers=gateway_headers()
    )
    read = world.client.get(f"/api/v1/conversations/{conversation_id}", headers=gateway_headers())

    assert (first.status_code, again.status_code, read.status_code) == (201, 200, 200)
    assert first.json()["status"] == "escalated"
    assert len(read.json()["escalations"]) == 1  # asking twice does not open a second one
    assert read.json()["escalations"][0]["priority"] == "urgent"
    with world.factory() as session:
        assert session.query(HumanEscalation).count() == 1


def test_staff_can_read_but_not_escalate(world, convo):
    conversation_id = register(world, convo).json()["id"]

    for role in ("plain", "receptionist"):  # provider_admin and receptionist
        read = world.client.get(f"/api/v1/conversations/{conversation_id}", headers=world.tokens[role])
        assert read.status_code == 200, role

    escalate = world.client.post(
        f"/api/v1/conversations/{conversation_id}/escalate", json={"reason": "other"}, headers=world.tokens["plain"]
    )

    assert escalate.status_code == 401  # a staff token is not the gateway credential
    with world.factory() as session:
        assert session.query(StaffAuditLog).filter_by(action="conversation.read").count() == 2


def test_other_staff_roles_cannot_read_a_conversation(world, convo):
    conversation_id = register(world, convo).json()["id"]

    response = world.client.get(f"/api/v1/conversations/{conversation_id}", headers=world.tokens["lab_staff"])

    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "STAFF_PERMISSION_DENIED"


def test_a_conversation_read_with_no_credentials_is_401(world, convo):
    conversation_id = register(world, convo).json()["id"]

    assert world.client.get(f"/api/v1/conversations/{conversation_id}").status_code == 401


def test_both_credentials_at_once_is_400(world, convo):
    conversation_id = register(world, convo).json()["id"]

    response = world.client.get(
        f"/api/v1/conversations/{conversation_id}", headers={**gateway_headers(), **world.tokens["plain"]}
    )

    assert response.status_code == 400 and response.json()["detail"]["code"] == "MULTIPLE_CREDENTIALS"


def test_another_tenant_cannot_see_or_escalate_a_conversation(world, convo, monkeypatch):
    conversation_id = register(world, convo).json()["id"]
    set_service_env(monkeypatch, "clinic-001", "lab-001")
    lab_client = build_client(world.factory, (conversations.router,), provider=world.lab, staff=staff_context(world.lab))

    read = lab_client.get(f"/api/v1/conversations/{conversation_id}", headers=gateway_headers())
    escalate = lab_client.post(f"/api/v1/conversations/{conversation_id}/escalate", json={"reason": "other"}, headers=gateway_headers())

    assert read.status_code == escalate.status_code == 404
    assert read.json()["detail"]["code"] == "CONVERSATION_NOT_FOUND"


def test_invalid_escalation_payload_is_422(world, convo):
    conversation_id = register(world, convo).json()["id"]

    for body in ({"reason": "bored"}, {"reason": "other", "priority": "asap"}, {"reason": "other", "note": "x" * 501}):
        assert world.client.post(f"/api/v1/conversations/{conversation_id}/escalate", json=body, headers=gateway_headers()).status_code == 422
