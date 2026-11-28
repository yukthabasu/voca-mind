"""Isolated cross-role platform integration tests."""

import pytest

from app.config import settings
from app.database import get_db
from app.main import app

BASE = "/api/v1"

CLIENT = "workflow-client"
DOCTOR = "workflow-doctor"
GUARDIAN = "workflow-guardian"
ADMIN = "workflow-admin"
OUTSIDER = "workflow-outsider"


@pytest.fixture(autouse=True)
def configure_workflow(monkeypatch, request):
    config = request.config.pluginmanager.get_plugin(
        str(request.config.rootpath / "tests" / "conftest.py")
    )

    assert config is not None, "Test configuration not loaded"

    override_get_db = config.override_get_db
    test_engine = config.test_engine

    assert test_engine.url.database == ":memory:"
    assert test_engine.url.get_backend_name() == "sqlite"

    assert (
        app.dependency_overrides.get(get_db)
        is override_get_db
    )

    monkeypatch.setattr(
        settings,
        "PLATFORM_ADMIN_UIDS",
        "uid-workflow-admin",
    )


async def call(
    client,
    method,
    path,
    token,
    expected=200,
    **kwargs,
):
    response = await client.request(
        method,
        BASE + path,
        headers={
            "Authorization": f"Bearer {token}"
        },
        **kwargs,
    )

    allowed = (
        expected
        if isinstance(expected, tuple)
        else (expected,)
    )

    assert response.status_code in allowed, (
        method,
        path,
        response.status_code,
        response.text,
    )

    if response.content:
        return response.json()

    return None


async def register_accounts(client):
    user = await call(
        client,
        "POST",
        "/auth/register/client",
        CLIENT,
        201,
        json={
            "display_name": "Synthetic Workflow Client",
            "date_of_birth": "2003-01-15",
        },
    )

    doctor = await call(
        client,
        "POST",
        "/auth/register/doctor",
        DOCTOR,
        201,
        json={
            "display_name": "Synthetic Professional",
            "registration_number": "WORKFLOW-TEST-001",
            "licensing_authority": "Synthetic Test Authority",
            "specialization": "Psychiatry",
        },
    )

    guardian = await call(
        client,
        "POST",
        "/auth/register/guardian",
        GUARDIAN,
        201,
        json={
            "display_name": "Synthetic Guardian",
        },
    )

    outsider = await call(
        client,
        "POST",
        "/auth/register/client",
        OUTSIDER,
        201,
        json={
            "display_name": "Synthetic Unrelated Client",
            "date_of_birth": "2003-01-15",
        },
    )

    return user, doctor, guardian, outsider


@pytest.mark.asyncio
async def test_cross_role_administrator_isolation(client):
    await register_accounts(client)

    identity = await call(
        client,
        "GET",
        "/admin/me",
        ADMIN,
    )

    assert identity["role"] == "admin"
    assert identity["authorized"] is True

    protected = [
        "/admin/me",
        "/admin/doctor-applications",
        "/admin/eligible-professionals",
        "/support/admin",
    ]

    for token in (CLIENT, DOCTOR, GUARDIAN, OUTSIDER):
        for path in protected:
            await call(
                client,
                "GET",
                path,
                token,
                403,
            )

    for path in protected:
        response = await client.get(BASE + path)
        assert response.status_code == 401

    print("ADMINISTRATOR ISOLATION: PASS")


@pytest.mark.asyncio
async def test_account_registration_workflow(client):
    user, doctor, guardian, outsider = (
        await register_accounts(client)
    )

    assert user["role"] == "client"
    assert doctor["role"] == "doctor"
    assert guardian["role"] == "guardian"

    assert user["account_status"] == "active"
    assert guardian["account_status"] == "active"
    assert doctor["account_status"] == "pending"

    assert doctor["is_verified"] is False

    assert user["id"] != outsider["id"]

    for token, account in [
        (CLIENT, user),
        (DOCTOR, doctor),
        (GUARDIAN, guardian),
        (OUTSIDER, outsider),
    ]:
        current = await call(
            client,
            "GET",
            "/auth/me",
            token,
        )

        assert current["id"] == account["id"]
        assert current["role"] == account["role"]

    await call(
        client,
        "GET",
        "/doctors/dashboard",
        DOCTOR,
        403,
    )

    print("ACCOUNT REGISTRATION WORKFLOW: PASS")


async def approve_professional(client):
    applications = await call(
        client, "GET",
        "/admin/doctor-applications", ADMIN,
    )

    assert len(applications) == 1

    application_id = applications[0]["id"]

    path = (
        f"/admin/doctor-applications/{application_id}/approve"
    )

    await call(
        client, "POST", path, CLIENT, 403,
        json={
            "reason": "Unauthorized synthetic approval attempt."
        },
    )

    approved = await call(
        client, "POST", path, ADMIN,
        json={
            "reason": "Synthetic credentials approved for isolated testing."
        },
    )

    assert approved["is_verified"] is True
    assert approved["account_status"] == "active"

    dashboard = await call(
        client, "GET", "/doctors/dashboard", DOCTOR,
    )

    assert dashboard["dashboard_access"] is True

    return application_id


async def create_assignment(client, user, doctor):
    request = await call(
        client, "POST", "/support/request",
        CLIENT, 201,
        json={
            "source": "client",
            "consent": True,
        },
    )

    pending = await call(
        client, "GET", "/support/admin", ADMIN,
    )

    assert any(
        item["id"] == request["id"]
        for item in pending
    )

    professionals = await call(
        client, "GET",
        "/admin/eligible-professionals", ADMIN,
    )

    assert any(
        item["id"] == doctor["id"]
        for item in professionals
    )

    assignment = await call(
        client, "POST", "/assignments/propose",
        ADMIN, 201,
        json={
            "client_id": user["id"],
            "doctor_id": doctor["id"],
            "support_request_id": request["id"],
        },
    )

    assert assignment["status"] == "pending"
    assert assignment["consented_at"] is None

    assignment_id = assignment["id"]

    doctor_assignments = await call(
        client, "GET", "/assignments/doctor", DOCTOR,
    )

    assert doctor_assignments == []

    await call(
        client, "GET",
        f"/professional/{assignment_id}/messages",
        DOCTOR, (403, 409),
    )

    await call(
        client, "POST",
        f"/assignments/{assignment_id}/accept",
        OUTSIDER, (403, 404),
    )

    active = await call(
        client, "POST",
        f"/assignments/{assignment_id}/accept",
        CLIENT,
    )

    assert active["status"] == "active"
    assert active["consented_at"] is not None

    print("CLIENT CONSENT AND ASSIGNMENT: PASS")

    return assignment_id, request["id"]


async def create_conversation(client):
    conversation = await call(
        client, "POST", "/conversations",
        CLIENT, 201, json={},
    )

    conversation_id = conversation["id"]

    reply = await call(
        client, "POST",
        f"/conversations/{conversation_id}/messages",
        CLIENT, (200, 201),
        json={
            "role": "user",
            "content": "Synthetic private conversation.",
        },
    )

    assert reply["assistant_reply"]["content"]
    assert reply["is_human_takeover"] is False

    return conversation_id


@pytest.mark.asyncio
async def test_complete_professional_workflow(client):
    user, doctor, guardian, outsider = (
        await register_accounts(client)
    )

    conversation_id = await create_conversation(client)

    await approve_professional(client)

    print("PROFESSIONAL VERIFICATION: PASS")

    assignment_id, request_id = await create_assignment(
        client, user, doctor
    )

    path = f"/professional/{assignment_id}/messages"

    message = await call(
        client, "POST", path, CLIENT, 201,
        json={
            "content": "Synthetic professional message."
        },
    )

    assert message["sender_role"] == "client"

    messages = await call(
        client, "GET", path, DOCTOR,
    )

    assert any(
        item["content"] == "Synthetic professional message."
        for item in messages
    )

    assert "Synthetic private conversation." not in str(messages)

    for token in (GUARDIAN, OUTSIDER, ADMIN):
        await call(
            client, "GET", path,
            token, (403, 404),
        )

    await call(
        client, "POST",
        f"{path}/{message['id']}/read",
        DOCTOR,
    )

    await call(
        client, "POST", path, DOCTOR, 201,
        json={
            "content": "Synthetic professional response."
        },
    )

    print("PRIVATE PROFESSIONAL MESSAGING: PASS")

    takeover = await call(
        client, "POST",
        f"/takeovers/{assignment_id}/request",
        CLIENT, 201,
        json={"consent": True},
    )

    assert takeover["status"] == "requested"

    takeover_id = takeover["id"]

    active = await call(
        client, "POST",
        f"/takeovers/{assignment_id}/accept",
        DOCTOR,
        params={"takeover_id": takeover_id},
    )

    assert active["status"] == "active"

    reply = await call(
        client, "POST",
        f"/conversations/{conversation_id}/messages",
        CLIENT, (200, 201),
        json={
            "role": "user",
            "content": "Synthetic follow-up during support.",
        },
    )

    assert reply["is_human_takeover"] is True

    ended = await call(
        client, "POST",
        f"/takeovers/{assignment_id}/end",
        CLIENT,
        params={"takeover_id": takeover_id},
    )

    assert ended["status"] == "ended"

    reply = await call(
        client, "POST",
        f"/conversations/{conversation_id}/messages",
        CLIENT, (200, 201),
        json={
            "role": "user",
            "content": "Synthetic follow-up after support.",
        },
    )

    assert reply["is_human_takeover"] is False

    print("HUMAN TAKEOVER AND AI RESUMPTION: PASS")

    completed = await call(
        client, "POST",
        f"/assignments/{assignment_id}/complete",
        DOCTOR,
    )

    assert completed["status"] == "completed"

    requests = await call(
        client, "GET", "/support/client", CLIENT,
    )

    linked = next(
        item for item in requests
        if item["id"] == request_id
    )

    assert linked["status"] == "closed"

    await call(
        client, "GET", path,
        DOCTOR, (403, 404, 409),
    )

    print("ASSIGNMENT CLOSURE AND ACCESS REVOCATION: PASS")
    print("COMPLETE PROFESSIONAL WORKFLOW: PASS")


@pytest.mark.asyncio
async def test_professional_suspension_workflow(client):
    user, doctor, guardian, outsider = (
        await register_accounts(client)
    )

    application_id = await approve_professional(client)

    assignment_id, request_id = await create_assignment(
        client, user, doctor
    )

    suspended = await call(
        client, "POST",
        f"/admin/doctor-applications/{application_id}/suspend",
        ADMIN,
        json={
            "reason": "Synthetic suspension for security testing."
        },
    )

    assert suspended["account_status"] == "suspended"
    assert suspended["is_verified"] is False

    professionals = await call(
        client, "GET",
        "/admin/eligible-professionals", ADMIN,
    )

    assert professionals == []

    await call(
        client, "GET",
        "/doctors/dashboard", DOCTOR, 403,
    )

    await call(
        client, "GET",
        f"/professional/{assignment_id}/messages",
        DOCTOR, 403,
    )

    revoked = await call(
        client, "POST",
        f"/assignments/{assignment_id}/revoke",
        CLIENT,
    )

    assert revoked["status"] == "revoked"

    print("PROFESSIONAL SUSPENSION WORKFLOW: PASS")


@pytest.mark.asyncio
async def test_complete_guardian_workflow(client):
    user, doctor, guardian, outsider = (
        await register_accounts(client)
    )

    conversation_id = await create_conversation(client)

    dashboard = await call(
        client, "GET",
        "/guardians/dashboard", GUARDIAN,
    )

    assert dashboard == []

    await call(
        client, "POST",
        "/guardians/authorizations", CLIENT, 422,
        json={
            "guardian_id": guardian["id"],
            "consent": False,
        },
    )

    authorization = await call(
        client, "POST",
        "/guardians/authorizations", CLIENT,
        (200, 201),
        json={
            "guardian_id": guardian["id"],
            "consent": True,
        },
    )

    authorization_id = authorization["id"]
    version = authorization["consent_version"]

    path = f"/guardians/authorizations/{authorization_id}"

    dashboard = await call(
        client, "GET",
        "/guardians/dashboard", GUARDIAN,
    )

    assert len(dashboard) == 1
    assert dashboard[0]["wellbeing"] is None

    print("EXPLICIT GUARDIAN AUTHORIZATION: PASS")

    await call(
        client, "POST",
        f"{path}/wellbeing", CLIENT, 422,
        params={"consent_version": version},
        json={
            "wellbeing": "managing",
            "consent": False,
        },
    )

    await call(
        client, "POST",
        f"{path}/wellbeing", CLIENT,
        (200, 201),
        params={"consent_version": version},
        json={
            "wellbeing": "managing",
            "consent": True,
        },
    )

    dashboard = await call(
        client, "GET",
        "/guardians/dashboard", GUARDIAN,
    )

    assert dashboard[0]["wellbeing"] == "managing"

    assert "Synthetic private conversation." not in str(
        dashboard
    )

    assert set(dashboard[0]) <= {
        "authorization_id",
        "client_display_name",
        "wellbeing",
        "shared_at",
    }

    print("CONSENT-BASED WELLBEING SHARING: PASS")

    for token in (GUARDIAN, OUTSIDER, DOCTOR, ADMIN):
        await call(
            client, "GET",
            f"/conversations/{conversation_id}",
            token, (403, 404),
        )

    print("PRIVATE AI CONVERSATION ISOLATION: PASS")

    await call(
        client, "POST",
        f"{path}/wellbeing", OUTSIDER,
        (403, 404),
        params={"consent_version": version},
        json={
            "wellbeing": "doing_well",
            "consent": True,
        },
    )

    await call(
        client, "DELETE",
        f"{path}/wellbeing", CLIENT, 204,
        params={"consent_version": version},
    )

    dashboard = await call(
        client, "GET",
        "/guardians/dashboard", GUARDIAN,
    )

    assert dashboard[0]["wellbeing"] is None

    print("WELLBEING WITHDRAWAL: PASS")

    await call(
        client, "POST",
        f"{path}/revoke", CLIENT,
        (200, 204),
        params={"consent_version": version},
    )

    dashboard = await call(
        client, "GET",
        "/guardians/dashboard", GUARDIAN,
    )

    assert dashboard == []

    print("GUARDIAN ACCESS REVOCATION: PASS")

    renewed = await call(
        client, "POST",
        "/guardians/authorizations", CLIENT,
        (200, 201),
        json={
            "guardian_id": guardian["id"],
            "consent": True,
        },
    )

    new_version = renewed["consent_version"]

    assert new_version != version

    new_path = (
        f"/guardians/authorizations/{renewed['id']}"
    )

    await call(
        client, "POST",
        f"{new_path}/wellbeing", CLIENT, 409,
        params={"consent_version": version},
        json={
            "wellbeing": "doing_well",
            "consent": True,
        },
    )

    dashboard = await call(
        client, "GET",
        "/guardians/dashboard", GUARDIAN,
    )

    assert dashboard[0]["wellbeing"] is None

    print("STALE CONSENT PROTECTION: PASS")
    print("COMPLETE GUARDIAN WORKFLOW: PASS")
