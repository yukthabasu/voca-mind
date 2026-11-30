"""Push delivery worker tests with simulated Firebase."""

from datetime import datetime, timezone, timedelta

import pytest

from sqlalchemy import select
from firebase_admin import messaging

from app.models.notification import Notification
from app.models.push_notification import (
    PushDelivery,
    PushPreference,
    PushDevice,
)
from app.services.push_worker import (
    process_one,
    claim_delivery,
    eligible_token,
    record_result,
    retry_delay,
)

from tests.test_push_outbox import (
    session_factory,
    get_client,
    setup_device,
    notify,
)


async def seed(factory):

    async with factory() as db:

        user = await get_client(db)

        device = await setup_device(db, user)

        await notify(db, user)

        delivery = await db.scalar(
            select(PushDelivery)
        )

        delivery_id = delivery.id
        device_id = device.id
        user_id = user.id

        await db.commit()

        return delivery_id, device_id, user_id


async def state(factory, delivery_id):

    async with factory() as db:

        row = await db.get(
            PushDelivery,
            delivery_id,
        )

        if row is None:
            return None

        return (
            row.status,
            row.attempt_count,
            row.lease_id,
            row.last_error_code,
        )


@pytest.mark.asyncio
async def test_successful_delivery(
    auth_client_user1,
    session_factory,
):

    delivery_id, _, _ = await seed(session_factory)

    sent = []

    async def sender(token):
        sent.append(token)
        return "synthetic-message-id"

    assert await process_one(
        session_factory,
        sender,
    )

    assert len(sent) == 1

    result = await state(
        session_factory,
        delivery_id,
    )

    assert result == ("sent", 1, None, None)

    assert not await process_one(
        session_factory,
        sender,
    )

    assert len(sent) == 1


@pytest.mark.asyncio
async def test_empty_queue(session_factory):

    async def sender(token):
        pytest.fail("Unexpected delivery")

    assert not await process_one(
        session_factory,
        sender,
    )


@pytest.mark.asyncio
async def test_temporary_failure(
    auth_client_user1,
    session_factory,
):

    delivery_id, _, _ = await seed(session_factory)

    async def sender(token):
        raise RuntimeError("Synthetic failure")

    await process_one(
        session_factory,
        sender,
    )

    result = await state(
        session_factory,
        delivery_id,
    )

    assert result == (
        "pending",
        1,
        None,
        "temporary_failure",
    )

    assert not await process_one(
        session_factory,
        sender,
    )


@pytest.mark.asyncio
async def test_attempt_limit(
    auth_client_user1,
    session_factory,
):

    delivery_id, _, _ = await seed(session_factory)

    async with session_factory() as db:

        row = await db.get(
            PushDelivery,
            delivery_id,
        )

        row.attempt_count = 4

        await db.commit()

    async def sender(token):
        raise RuntimeError("Synthetic failure")

    await process_one(
        session_factory,
        sender,
    )

    result = await state(
        session_factory,
        delivery_id,
    )

    assert result == (
        "failed",
        5,
        None,
        "attempt_limit",
    )


@pytest.mark.asyncio
async def test_consent_rechecked(
    auth_client_user1,
    session_factory,
):

    delivery_id, _, user_id = await seed(
        session_factory
    )

    async with session_factory() as db:

        preference = await db.get(
            PushPreference,
            user_id,
        )

        preference.enabled = False

        await db.commit()

    async def sender(token):
        pytest.fail("Consent was withdrawn")

    await process_one(
        session_factory,
        sender,
    )

    result = await state(
        session_factory,
        delivery_id,
    )

    assert result[0] == "cancelled"


@pytest.mark.asyncio
async def test_inactive_device(
    auth_client_user1,
    session_factory,
):

    delivery_id, device_id, _ = await seed(
        session_factory
    )

    async with session_factory() as db:

        device = await db.get(
            PushDevice,
            device_id,
        )

        device.is_active = False

        await db.commit()

    async def sender(token):
        pytest.fail("Inactive device")

    await process_one(
        session_factory,
        sender,
    )

    result = await state(
        session_factory,
        delivery_id,
    )

    assert result[0] == "cancelled"


@pytest.mark.asyncio
async def test_expired_delivery(
    auth_client_user1,
    session_factory,
):

    delivery_id, _, _ = await seed(
        session_factory
    )

    async with session_factory() as db:

        row = await db.get(
            PushDelivery,
            delivery_id,
        )

        row.created_at = (
            datetime.now(timezone.utc)
            - timedelta(minutes=16)
        )

        await db.commit()

    async def sender(token):
        pytest.fail("Expired delivery")

    await process_one(
        session_factory,
        sender,
    )

    result = await state(
        session_factory,
        delivery_id,
    )

    assert result == (
        "cancelled",
        0,
        None,
        "delivery_expired",
    )


@pytest.mark.asyncio
async def test_read_notification_not_sent(
    auth_client_user1,
    session_factory,
):

    delivery_id, _, _ = await seed(
        session_factory
    )

    async with session_factory() as db:

        row = await db.get(
            PushDelivery,
            delivery_id,
        )

        notification = await db.get(
            Notification,
            row.notification_id,
        )

        notification.read_at = datetime.now(
            timezone.utc
        )

        await db.commit()

    async def sender(token):
        pytest.fail("Notification already read")

    await process_one(
        session_factory,
        sender,
    )

    result = await state(
        session_factory,
        delivery_id,
    )

    assert result[0] == "cancelled"


@pytest.mark.asyncio
async def test_expired_lease_recovered(
    auth_client_user1,
    session_factory,
):

    delivery_id, _, _ = await seed(
        session_factory
    )

    async with session_factory() as db:

        first = await claim_delivery(db)

        row = await db.get(
            PushDelivery,
            delivery_id,
        )

        row.lease_expires_at = (
            datetime.now(timezone.utc)
            - timedelta(seconds=1)
        )

        await db.commit()

    async with session_factory() as db:

        second = await claim_delivery(db)

        assert first[0] == second[0]

        assert first[1] != second[1]

        await db.commit()

    async with session_factory() as db:

        assert await eligible_token(
            db,
            delivery_id,
            first[1],
        ) is None

        assert not await record_result(
            db,
            delivery_id,
            first[1],
            "sent",
        )


@pytest.mark.asyncio
async def test_invalid_token_removed(
    auth_client_user1,
    session_factory,
):

    _, device_id, _ = await seed(
        session_factory
    )

    async def sender(token):

        raise messaging.UnregisteredError(
            "Synthetic unregistered token"
        )

    await process_one(
        session_factory,
        sender,
    )

    async with session_factory() as db:

        device = await db.get(
            PushDevice,
            device_id,
        )

        assert device is None


@pytest.mark.asyncio
async def test_suspended_account(
    auth_client_user1,
    session_factory,
):

    delivery_id, _, _ = await seed(
        session_factory
    )

    async with session_factory() as db:

        user = await get_client(db)

        user.account_status = "suspended"

        await db.commit()

    async def sender(token):
        pytest.fail("Suspended account")

    await process_one(
        session_factory,
        sender,
    )

    result = await state(
        session_factory,
        delivery_id,
    )

    assert result[0] == "cancelled"


def test_retry_schedule():

    assert [
        retry_delay(i)
        for i in range(1, 6)
    ] == [30, 60, 120, 240, 300]
