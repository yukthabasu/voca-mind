from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


BASE = "/api/v1/appointments"


@pytest.fixture
async def anonymous_client():
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield client


@pytest.mark.parametrize(
    "method,path",
    [
        ("POST", "/availability"),
        ("GET", "/availability/doctor"),
        ("GET", "/availability/client/" + str(uuid4())),
        ("DELETE", "/availability/" + str(uuid4())),
        ("POST", "/book"),
        ("GET", "/client"),
        ("GET", "/doctor"),
        ("POST", "/" + str(uuid4()) + "/doctor/confirm"),
        ("POST", "/" + str(uuid4()) + "/client/cancel"),
    ],
)
@pytest.mark.asyncio
async def test_authentication_required(
    anonymous_client,
    method,
    path,
):

    payload = {}

    if path == "/availability":
        payload = {
            "starts_at": (
                datetime.now(timezone.utc)
                + timedelta(days=1)
            ).replace(
                minute=0,
                second=0,
                microsecond=0,
            ).isoformat()
        }

    elif path == "/book":
        payload = {
            "assignment_id": str(uuid4()),
            "slot_id": str(uuid4()),
            "consent": True,
        }

    response = await anonymous_client.request(
        method,
        BASE + path,
        json=payload,
    )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_client_appointment_history(
    auth_client_user1,
):

    response = await auth_client_user1.get(
        BASE + "/client"
    )

    assert response.status_code == 200
    assert response.json() == []
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.asyncio
async def test_client_cannot_publish_availability(
    auth_client_user1,
):

    starts_at = (
        datetime.now(timezone.utc)
        + timedelta(days=1)
    ).replace(
        minute=0,
        second=0,
        microsecond=0,
    )

    response = await auth_client_user1.post(
        BASE + "/availability",
        json={"starts_at": starts_at.isoformat()},
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_client_cannot_access_doctor_history(
    auth_client_user1,
):

    response = await auth_client_user1.get(
        BASE + "/doctor"
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_client_cannot_access_doctor_availability(
    auth_client_user1,
):

    response = await auth_client_user1.get(
        BASE + "/availability/doctor"
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_client_cannot_confirm_appointment(
    auth_client_user1,
):

    response = await auth_client_user1.post(
        BASE + "/" + str(uuid4()) + "/doctor/confirm"
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_unknown_assignment_booking(
    auth_client_user1,
):

    response = await auth_client_user1.post(
        BASE + "/book",
        json={
            "assignment_id": str(uuid4()),
            "slot_id": str(uuid4()),
            "consent": True,
        },
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_unknown_assignment_availability(
    auth_client_user1,
):

    response = await auth_client_user1.get(
        BASE + "/availability/client/" + str(uuid4())
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_unknown_appointment_cancellation(
    auth_client_user1,
):

    response = await auth_client_user1.post(
        BASE + "/" + str(uuid4()) + "/client/cancel"
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_booking_requires_consent(
    auth_client_user1,
):

    response = await auth_client_user1.post(
        BASE + "/book",
        json={
            "assignment_id": str(uuid4()),
            "slot_id": str(uuid4()),
            "consent": False,
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_booking_rejects_video(
    auth_client_user1,
):

    response = await auth_client_user1.post(
        BASE + "/book",
        json={
            "assignment_id": str(uuid4()),
            "slot_id": str(uuid4()),
            "consent": True,
            "consultation_mode": "video",
        },
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_pagination_limit(
    auth_client_user1,
):

    response = await auth_client_user1.get(
        BASE + "/client",
        params={"limit": 10000},
    )

    assert response.status_code == 422


def test_appointment_routes_registered():

    paths = app.openapi()["paths"]

    expected = {
        BASE + "/availability",
        BASE + "/availability/doctor",
        BASE + "/availability/client/{assignment_id}",
        BASE + "/availability/{slot_id}",
        BASE + "/book",
        BASE + "/client",
        BASE + "/doctor",
        BASE + "/{appointment_id}/doctor/{action}",
        BASE + "/{appointment_id}/client/{action}",
    }

    assert expected.issubset(paths)
