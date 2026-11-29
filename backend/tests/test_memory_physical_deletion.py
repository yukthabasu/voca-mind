import pytest

from sqlalchemy import select, func

from app.database import get_db
from app.main import app
from app.models.client_memory import ClientMemory


BASE = "/api/v1/memory"


async def enable(client):
    response = await client.get(BASE + "/settings")
    assert response.status_code == 200

    response = await client.put(
        BASE + "/settings",
        json={
            "enabled": True,
            "consent_version": response.json()["consent_version"],
        },
    )

    assert response.status_code == 200

    return response.json()["consent_version"]


async def save(client, version, content):
    response = await client.post(
        BASE + "/items",
        json={
            "category": "goal",
            "content": content,
            "consent": True,
            "consent_version": version,
        },
    )

    assert response.status_code == 201

    return response.json()["id"]


async def count_rows():
    async for db in app.dependency_overrides[get_db]():
        return await db.scalar(
            select(func.count()).select_from(ClientMemory)
        )


@pytest.mark.asyncio
async def test_disable_physically_removes_rows(
    auth_client_user1,
):
    version = await enable(auth_client_user1)

    await save(
        auth_client_user1,
        version,
        "Synthetic deletion test",
    )

    assert await count_rows() == 1

    response = await auth_client_user1.put(
        BASE + "/settings",
        json={
            "enabled": False,
            "consent_version": version,
        },
    )

    assert response.status_code == 200
    assert await count_rows() == 0


@pytest.mark.asyncio
async def test_clear_physically_removes_rows(
    auth_client_user1,
):
    version = await enable(auth_client_user1)

    await save(
        auth_client_user1,
        version,
        "Synthetic goal one",
    )

    await save(
        auth_client_user1,
        version,
        "Synthetic goal two",
    )

    assert await count_rows() == 2

    response = await auth_client_user1.delete(
        BASE + "/items",
        params={"consent_version": version},
    )

    assert response.status_code == 200
    assert response.json()["enabled"] is True
    assert await count_rows() == 0


@pytest.mark.asyncio
async def test_delete_preserves_other_account(
    auth_client_user1,
    auth_client_user2,
):
    version1 = await enable(auth_client_user1)
    version2 = await enable(auth_client_user2)

    first_id = await save(
        auth_client_user1,
        version1,
        "Synthetic first account",
    )

    second_id = await save(
        auth_client_user2,
        version2,
        "Synthetic second account",
    )

    assert await count_rows() == 2

    response = await auth_client_user1.delete(
        BASE + "/items/" + first_id,
        params={"consent_version": version1},
    )

    assert response.status_code == 204
    assert await count_rows() == 1

    response = await auth_client_user2.get(
        BASE + "/items"
    )

    assert response.status_code == 200
    assert response.json()[0]["id"] == second_id


@pytest.mark.asyncio
async def test_disable_preserves_other_account(
    auth_client_user1,
    auth_client_user2,
):
    version1 = await enable(auth_client_user1)
    version2 = await enable(auth_client_user2)

    await save(
        auth_client_user1,
        version1,
        "Synthetic first account",
    )

    await save(
        auth_client_user2,
        version2,
        "Synthetic second account",
    )

    response = await auth_client_user1.put(
        BASE + "/settings",
        json={
            "enabled": False,
            "consent_version": version1,
        },
    )

    assert response.status_code == 200
    assert await count_rows() == 1

    response = await auth_client_user2.get(
        BASE + "/items"
    )

    assert response.status_code == 200
    assert len(response.json()) == 1
