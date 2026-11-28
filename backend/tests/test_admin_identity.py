import pytest

from httpx import ASGITransport, AsyncClient

from app.main import app
from app.config import settings
from app.auth.dependencies import get_firebase_identity


@pytest.mark.asyncio
async def test_admin_identity_authorized(monkeypatch):
    monkeypatch.setattr(
        settings,
        "PLATFORM_ADMIN_UIDS",
        "identity-test-admin",
    )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_firebase_identity,
        lambda: "identity-test-admin",
    )

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/api/v1/admin/me")

    assert response.status_code == 200
    assert response.json() == {
        "role": "admin",
        "authorized": True,
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "uid",
    [
        "ordinary-client",
        "ordinary-doctor",
        "ordinary-guardian",
        "identity-test-admin-fake",
        "IDENTITY-TEST-ADMIN",
    ],
)
async def test_admin_identity_denied(monkeypatch, uid):
    monkeypatch.setattr(
        settings,
        "PLATFORM_ADMIN_UIDS",
        "identity-test-admin",
    )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_firebase_identity,
        lambda: uid,
    )

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/api/v1/admin/me")

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_admin_identity_disabled(monkeypatch):
    monkeypatch.setattr(
        settings,
        "PLATFORM_ADMIN_UIDS",
        "",
    )

    monkeypatch.setitem(
        app.dependency_overrides,
        get_firebase_identity,
        lambda: "identity-test-admin",
    )

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        response = await client.get("/api/v1/admin/me")

    assert response.status_code == 403
