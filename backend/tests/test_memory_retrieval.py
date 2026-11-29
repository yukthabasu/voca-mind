import pytest
import uuid

from app.main import app
from app.database import get_db

from app.services.memory_retrieval import (
    MemoryRetrievalService,
    relevance_score,
    tokenize,
)

async def enable_memory(client):

    response = await client.get(
        "/api/v1/memory/settings"
    )

    assert response.status_code == 200

    settings = response.json()

    response = await client.put(
        "/api/v1/memory/settings",
        json={
            "enabled": True,
            "consent_version": settings["consent_version"],
        },
    )

    assert response.status_code == 200

    return response.json()["consent_version"]


async def save_memory(
    client,
    version,
    content="Synthetic test goal",
):

    return await client.post(
        "/api/v1/memory/items",
        json={
            "category": "goal",
            "content": content,
            "consent": True,
            "consent_version": version,
        },
    )



async def retrieve(user_id, query):

    dependency = app.dependency_overrides[get_db]

    async for db in dependency():

        return await MemoryRetrievalService.retrieve(
            db,
            uuid.UUID(user_id),
            query,
        )


async def get_user_id(client):

    response = await client.get("/api/v1/auth/me")

    assert response.status_code == 200

    return response.json()["id"]


def test_relevance_matching():

    assert relevance_score(
        "College assignments",
        "College assignments are stressful",
    ) > 0


def test_unrelated_memory():

    assert relevance_score(
        "College assignments",
        "Enjoys gardening",
    ) == 0


def test_case_normalization():

    assert tokenize("COLLEGE") == tokenize("college")


def test_stop_words():

    assert tokenize("I am feeling very") == set()


@pytest.mark.asyncio
async def test_retrieve_relevant_memory(
    auth_client_user1,
):

    version = await enable_memory(auth_client_user1)

    for content in (
        "College assignments cause stress",
        "Enjoys gardening",
    ):

        response = await save_memory(
            auth_client_user1,
            version,
            content,
        )

        assert response.status_code == 201

    user_id = await get_user_id(auth_client_user1)

    memories = await retrieve(
        user_id,
        "College assignments",
    )

    assert len(memories) == 1

    assert memories[0]["content"] == (
        "College assignments cause stress"
    )


@pytest.mark.asyncio
async def test_retrieval_account_isolation(
    auth_client_user1,
    auth_client_user2,
):

    version = await enable_memory(auth_client_user1)

    response = await save_memory(
        auth_client_user1,
        version,
        "Synthetic college concern",
    )

    assert response.status_code == 201

    await enable_memory(auth_client_user2)

    user_id = await get_user_id(auth_client_user2)

    assert await retrieve(
        user_id,
        "College concern",
    ) == []


@pytest.mark.asyncio
async def test_retrieval_after_disable(
    auth_client_user1,
):

    version = await enable_memory(auth_client_user1)

    response = await save_memory(
        auth_client_user1,
        version,
        "Synthetic college concern",
    )

    assert response.status_code == 201

    user_id = await get_user_id(auth_client_user1)

    response = await auth_client_user1.put(
        "/api/v1/memory/settings",
        json={
            "enabled": False,
            "consent_version": version,
        },
    )

    assert response.status_code == 200

    assert await retrieve(
        user_id,
        "College concern",
    ) == []


@pytest.mark.asyncio
async def test_retrieval_context_limit(
    auth_client_user1,
):

    version = await enable_memory(auth_client_user1)

    for index in range(8):

        response = await save_memory(
            auth_client_user1,
            version,
            f"Synthetic college goal {index}",
        )

        assert response.status_code == 201

    user_id = await get_user_id(auth_client_user1)

    memories = await retrieve(
        user_id,
        "College goal",
    )

    assert len(memories) == 4

    assert sum(
        len(memory["content"])
        for memory in memories
    ) <= 2000


@pytest.mark.asyncio
async def test_retrieval_no_consent(
    auth_client_user1,
):

    user_id = await get_user_id(auth_client_user1)

    assert await retrieve(
        user_id,
        "College stress",
    ) == []
