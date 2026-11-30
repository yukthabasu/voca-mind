"""Push notification consent and device isolation tests."""

from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.services.push_service import hash_token


BASE = "/api/v1/push"


def device_payload(version, installation_id=None, token=None):

    return {
        "installation_id": str(
            installation_id or uuid4()
        ),
        "token": token or ("synthetic-token-" + uuid4().hex),
        "platform": "android",
        "consent_version": version,
    }


async def preferences(client):

    response = await client.get(
        BASE + "/preferences"
    )

    assert response.status_code == 200, response.text

    return response.json()


async def enable(client):

    old = await preferences(client)

    response = await client.put(
        BASE + "/preferences",
        json={
            "enabled": True,
            "consent_version": old["consent_version"],
        },
    )

    assert response.status_code == 200, response.text

    return response.json()["consent_version"]


async def register(client, payload):

    response = await client.post(
        BASE + "/devices",
        json=payload,
    )

    assert response.status_code == 200, response.text

    return response.json()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/preferences"),
        ("PUT", "/preferences"),
        ("GET", "/devices"),
        ("POST", "/devices"),
        ("DELETE", "/devices/" + str(uuid4())),
    ],
)
async def test_authentication_required(method, path):

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:

        response = await client.request(
            method,
            BASE + path,
        )

        assert response.status_code == 401


@pytest.mark.asyncio
async def test_disabled_by_default(auth_client_user1):

    data = await preferences(auth_client_user1)

    assert data["enabled"] is False


@pytest.mark.asyncio
async def test_enable_rotates_version(auth_client_user1):

    old = await preferences(auth_client_user1)

    version = await enable(auth_client_user1)

    assert version != old["consent_version"]


@pytest.mark.asyncio
async def test_stale_consent_rejected(auth_client_user1):

    old = await preferences(auth_client_user1)

    await enable(auth_client_user1)

    response = await auth_client_user1.put(
        BASE + "/preferences",
        json={
            "enabled": False,
            "consent_version": old["consent_version"],
        },
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_registration_requires_consent(auth_client_user1):

    data = await preferences(auth_client_user1)

    response = await auth_client_user1.post(
        BASE + "/devices",
        json=device_payload(data["consent_version"]),
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_register_device(auth_client_user1):

    version = await enable(auth_client_user1)

    payload = device_payload(version)

    device = await register(auth_client_user1, payload)

    assert device["is_active"] is True

    assert device["installation_id"] == payload["installation_id"]

    assert "token" not in device

    assert "token_hash" not in device

    assert "user_id" not in device


@pytest.mark.asyncio
async def test_idempotent_registration(auth_client_user1):

    version = await enable(auth_client_user1)

    payload = device_payload(version)

    first = await register(auth_client_user1, payload)

    second = await register(auth_client_user1, payload)

    assert first["id"] == second["id"]

    response = await auth_client_user1.get(
        BASE + "/devices"
    )

    assert len(response.json()) == 1


@pytest.mark.asyncio
async def test_token_refresh(auth_client_user1):

    version = await enable(auth_client_user1)

    payload = device_payload(version)

    first = await register(auth_client_user1, payload)

    payload["token"] = "replacement-token-" + uuid4().hex

    second = await register(auth_client_user1, payload)

    assert first["id"] == second["id"]


@pytest.mark.asyncio
async def test_devices_are_private(
    auth_client_user1,
    auth_client_user2,
):

    version = await enable(auth_client_user1)

    await register(
        auth_client_user1,
        device_payload(version),
    )

    response = await auth_client_user2.get(
        BASE + "/devices"
    )

    assert response.status_code == 200

    assert response.json() == []


@pytest.mark.asyncio
async def test_cross_account_token_rejected(
    auth_client_user1,
    auth_client_user2,
):

    first_version = await enable(auth_client_user1)

    second_version = await enable(auth_client_user2)

    payload = device_payload(first_version)

    await register(auth_client_user1, payload)

    other = device_payload(
        second_version,
        token=payload["token"],
    )

    response = await auth_client_user2.post(
        BASE + "/devices",
        json=other,
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_cross_account_installation_rejected(
    auth_client_user1,
    auth_client_user2,
):

    first_version = await enable(auth_client_user1)

    second_version = await enable(auth_client_user2)

    payload = device_payload(first_version)

    await register(auth_client_user1, payload)

    other = device_payload(
        second_version,
        installation_id=payload["installation_id"],
    )

    response = await auth_client_user2.post(
        BASE + "/devices",
        json=other,
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_remove_device(auth_client_user1):

    version = await enable(auth_client_user1)

    payload = device_payload(version)

    await register(auth_client_user1, payload)

    response = await auth_client_user1.delete(
        BASE + "/devices/" + payload["installation_id"],
        params={"consent_version": version},
    )

    assert response.status_code == 204

    response = await auth_client_user1.get(
        BASE + "/devices"
    )

    assert response.json() == []


@pytest.mark.asyncio
async def test_cross_account_delete_isolated(
    auth_client_user1,
    auth_client_user2,
):

    version = await enable(auth_client_user1)

    other_version = await enable(auth_client_user2)

    payload = device_payload(version)

    await register(auth_client_user1, payload)

    response = await auth_client_user2.delete(
        BASE + "/devices/" + payload["installation_id"],
        params={"consent_version": other_version},
    )

    assert response.status_code == 204

    response = await auth_client_user1.get(
        BASE + "/devices"
    )

    assert len(response.json()) == 1


@pytest.mark.asyncio
async def test_disable_removes_devices(auth_client_user1):

    version = await enable(auth_client_user1)

    await register(
        auth_client_user1,
        device_payload(version),
    )

    response = await auth_client_user1.put(
        BASE + "/preferences",
        json={
            "enabled": False,
            "consent_version": version,
        },
    )

    assert response.status_code == 200

    assert response.json()["enabled"] is False

    assert response.json()["consent_version"] != version

    response = await auth_client_user1.get(
        BASE + "/devices"
    )

    assert response.json() == []


@pytest.mark.asyncio
async def test_stale_registration_rejected(auth_client_user1):

    version = await enable(auth_client_user1)

    await auth_client_user1.put(
        BASE + "/preferences",
        json={
            "enabled": False,
            "consent_version": version,
        },
    )

    response = await auth_client_user1.post(
        BASE + "/devices",
        json=device_payload(version),
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_device_limit(auth_client_user1):

    version = await enable(auth_client_user1)

    for _ in range(10):

        await register(
            auth_client_user1,
            device_payload(version),
        )

    response = await auth_client_user1.post(
        BASE + "/devices",
        json=device_payload(version),
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_no_store(auth_client_user1):

    response = await auth_client_user1.get(
        BASE + "/preferences"
    )

    assert response.headers["cache-control"] == "no-store"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "invalid",
    ["", "short", " " * 25, "a" * 4097, "a" * 25 + "\n"],
)
async def test_invalid_token(auth_client_user1, invalid):

    version = await enable(auth_client_user1)

    payload = device_payload(version)

    payload["token"] = invalid

    response = await auth_client_user1.post(
        BASE + "/devices",
        json=payload,
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_invalid_platform(auth_client_user1):

    version = await enable(auth_client_user1)

    payload = device_payload(version)

    payload["platform"] = "unknown"

    response = await auth_client_user1.post(
        BASE + "/devices",
        json=payload,
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_forged_user_id_rejected(auth_client_user1):

    version = await enable(auth_client_user1)

    payload = device_payload(version)

    payload["user_id"] = str(uuid4())

    response = await auth_client_user1.post(
        BASE + "/devices",
        json=payload,
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_strict_boolean(auth_client_user1):

    data = await preferences(auth_client_user1)

    response = await auth_client_user1.put(
        BASE + "/preferences",
        json={
            "enabled": "true",
            "consent_version": data["consent_version"],
        },
    )

    assert response.status_code == 422


def test_token_hash():

    value = hash_token("synthetic-token")

    assert len(value) == 64

    assert value != "synthetic-token"

    assert value == hash_token("synthetic-token")
