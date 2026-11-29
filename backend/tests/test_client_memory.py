import pytest

BASE = "/api/v1/memory"


async def enable_memory(client):

    response = await client.get(BASE + "/settings")

    assert response.status_code == 200

    settings = response.json()

    response = await client.put(
        BASE + "/settings",
        json={
            "enabled": True,
            "consent_version": settings["consent_version"],
        },
    )

    assert response.status_code == 200

    return response.json()["consent_version"]


async def save_memory(client, version, content="Synthetic test goal"):

    return await client.post(
        BASE + "/items",
        json={
            "category": "goal",
            "content": content,
            "consent": True,
            "consent_version": version,
        },
    )


@pytest.mark.asyncio
async def test_default_disabled(auth_client_user1):

    response = await auth_client_user1.get(
        BASE + "/settings"
    )

    assert response.status_code == 200
    assert response.json()["enabled"] is False

    version = response.json()["consent_version"]

    response = await save_memory(
        auth_client_user1, version
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_enable_save_list(auth_client_user1):

    version = await enable_memory(auth_client_user1)

    response = await save_memory(
        auth_client_user1, version
    )

    assert response.status_code == 201

    response = await auth_client_user1.get(
        BASE + "/items"
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["content"] == "Synthetic test goal"
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.asyncio
async def test_explicit_consent(auth_client_user1):

    version = await enable_memory(auth_client_user1)

    response = await auth_client_user1.post(
        BASE + "/items",
        json={
            "category": "goal",
            "content": "Synthetic goal",
            "consent": False,
            "consent_version": version,
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_client_isolation(
    auth_client_user1,
    auth_client_user2,
):

    version1 = await enable_memory(auth_client_user1)
    version2 = await enable_memory(auth_client_user2)

    response = await save_memory(
        auth_client_user1, version1
    )

    assert response.status_code == 201

    memory_id = response.json()["id"]

    response = await auth_client_user2.get(
        BASE + "/items"
    )

    assert response.json() == []

    response = await auth_client_user2.delete(
        BASE + "/items/" + memory_id,
        params={"consent_version": version2},
    )

    assert response.status_code == 404

    response = await auth_client_user1.get(
        BASE + "/items"
    )

    assert len(response.json()) == 1


@pytest.mark.asyncio
async def test_disable_deletes_memory(auth_client_user1):

    version = await enable_memory(auth_client_user1)

    assert (
        await save_memory(auth_client_user1, version)
    ).status_code == 201

    response = await auth_client_user1.put(
        BASE + "/settings",
        json={
            "enabled": False,
            "consent_version": version,
        },
    )

    assert response.status_code == 200
    assert response.json()["enabled"] is False
    assert response.json()["consent_version"] != version

    response = await auth_client_user1.get(
        BASE + "/items"
    )

    assert response.json() == []

    new_version = await enable_memory(auth_client_user1)

    assert new_version != version

    response = await auth_client_user1.get(
        BASE + "/items"
    )

    assert response.json() == []

    response = await save_memory(
        auth_client_user1, version
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_clear_invalidates_old_consent(
    auth_client_user1,
):

    version = await enable_memory(auth_client_user1)

    assert (
        await save_memory(auth_client_user1, version)
    ).status_code == 201

    response = await auth_client_user1.delete(
        BASE + "/items",
        params={"consent_version": version},
    )

    assert response.status_code == 200
    assert response.json()["enabled"] is True
    assert response.json()["consent_version"] != version

    response = await save_memory(
        auth_client_user1, version
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_delete_single_memory(auth_client_user1):

    version = await enable_memory(auth_client_user1)

    response = await save_memory(
        auth_client_user1, version
    )

    assert response.status_code == 201

    memory_id = response.json()["id"]

    response = await auth_client_user1.delete(
        BASE + "/items/" + memory_id,
        params={"consent_version": version},
    )

    assert response.status_code == 204

    response = await auth_client_user1.get(
        BASE + "/items"
    )

    assert response.json() == []


@pytest.mark.asyncio
async def test_unauthenticated_access(client):

    response = await client.get(BASE + "/settings")

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_guardian_access_denied(client):

    headers = {
        "Authorization": "Bearer memory-test-guardian"
    }

    response = await client.post(
        "/api/v1/auth/register/guardian",
        headers=headers,
        json={"display_name": "Synthetic Guardian"},
    )

    assert response.status_code == 201

    response = await client.get(
        BASE + "/items",
        headers=headers,
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_reject_supplied_owner(auth_client_user1):

    version = await enable_memory(auth_client_user1)

    response = await auth_client_user1.post(
        BASE + "/items",
        json={
            "category": "goal",
            "content": "Synthetic memory",
            "consent": True,
            "consent_version": version,
            "user_id": "00000000-0000-0000-0000-000000000001",
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_single_delete_invalidates_stale_save(
    auth_client_user1,
):

    version = await enable_memory(auth_client_user1)

    first = await save_memory(
        auth_client_user1,
        version,
        "Synthetic college goal",
    )

    second = await save_memory(
        auth_client_user1,
        version,
        "Synthetic exercise goal",
    )

    assert first.status_code == 201
    assert second.status_code == 201

    response = await auth_client_user1.delete(
        BASE + "/items/" + first.json()["id"],
        params={"consent_version": version},
    )

    assert response.status_code == 204

    response = await save_memory(
        auth_client_user1,
        version,
        "Synthetic college goal",
    )

    assert response.status_code == 409

    response = await auth_client_user1.get(
        BASE + "/items"
    )

    assert len(response.json()) == 1

    assert response.json()[0]["id"] == second.json()["id"]


@pytest.mark.asyncio
async def test_doctor_memory_access_denied(client):

    headers = {
        "Authorization": "Bearer memory-test-doctor"
    }

    response = await client.post(
        "/api/v1/auth/register/doctor",
        headers=headers,
        json={
            "display_name": "Synthetic Doctor",
            "registration_number": "MEMORY-TEST-001",
            "licensing_authority": "Synthetic Authority",
            "specialization": "Psychiatry",
        },
    )

    assert response.status_code == 201

    for endpoint in ("/settings", "/items"):

        response = await client.get(
            BASE + endpoint,
            headers=headers,
        )

        assert response.status_code == 403


@pytest.mark.asyncio
async def test_admin_memory_access_denied(
    auth_client_user1,
    monkeypatch,
):

    from app.config import settings

    monkeypatch.setattr(
        settings,
        "PLATFORM_ADMIN_UIDS",
        "uid-user-1-token",
    )

    response = await auth_client_user1.get(
        BASE + "/settings"
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_strict_boolean_consent(
    auth_client_user1,
):

    version = await enable_memory(auth_client_user1)

    for invalid in ("true", 1, None):

        response = await auth_client_user1.post(
            BASE + "/items",
            json={
                "category": "goal",
                "content": "Synthetic goal",
                "consent": invalid,
                "consent_version": version,
            },
        )

        assert response.status_code == 422


@pytest.mark.asyncio
async def test_invalid_memory_content(
    auth_client_user1,
):

    version = await enable_memory(auth_client_user1)

    for invalid in ("", "   ", "x" * 1001):

        response = await save_memory(
            auth_client_user1,
            version,
            invalid,
        )

        assert response.status_code == 422


@pytest.mark.asyncio
async def test_invalid_category(
    auth_client_user1,
):

    version = await enable_memory(auth_client_user1)

    response = await auth_client_user1.post(
        BASE + "/items",
        json={
            "category": "diagnosis",
            "content": "Synthetic content",
            "consent": True,
            "consent_version": version,
        },
    )

    assert response.status_code == 422
