"""Transactional push outbox and payload privacy tests."""

from datetime import datetime, timezone, timedelta
from uuid import uuid4

import pytest

from sqlalchemy import select

from app.models.user import User
from app.models.push_notification import (
    PushPreference,
    PushDevice,
    PushDelivery,
)
from app.services.notification_service import (
    create_notification,
)
from app.services.push_outbox import (
    enqueue_push_notification,
)
from app.services.push_service import hash_token
from app.services.push_transport import (
    build_push_message,
)


@pytest.fixture
def session_factory(request):

    plugin = request.config.pluginmanager.get_plugin(
        str(request.config.rootpath / "tests" / "conftest.py")
    )

    return plugin.TestAsyncSessionLocal


async def get_client(db):

    return await db.scalar(
        select(User).where(
            User.firebase_uid == "uid-user-1-token"
        )
    )


async def setup_device(
    db,
    user,
    enabled=True,
    active=True,
    stale=False,
    mismatched=False,
):

    version = uuid4()

    preference = PushPreference(
        user_id=user.id,
        enabled=enabled,
        consent_version=version,
    )

    token = "synthetic-token-" + uuid4().hex

    device = PushDevice(
        user_id=user.id,
        installation_id=uuid4(),
        token=token,
        token_hash=hash_token(token),
        platform="android",
        consent_version=uuid4() if mismatched else version,
        is_active=active,
        last_seen_at=(
            datetime.now(timezone.utc)
            - timedelta(days=31 if stale else 0)
        ),
    )

    db.add_all([preference, device])

    await db.flush()

    return device


async def notify(db, user):

    return await create_notification(
        db,
        recipient_id=user.id,
        event_type="appointment_requested",
        reference_id=uuid4(),
    )


async def deliveries(db):

    return list(
        (await db.scalars(select(PushDelivery))).all()
    )


@pytest.mark.asyncio
async def test_no_preference_no_delivery(
    auth_client_user1,
    session_factory,
):

    async with session_factory() as db:

        user = await get_client(db)

        await notify(db, user)

        assert await deliveries(db) == []


@pytest.mark.asyncio
async def test_enabled_device_receives_queue_entry(
    auth_client_user1,
    session_factory,
):

    async with session_factory() as db:

        user = await get_client(db)

        device = await setup_device(db, user)

        notification = await notify(db, user)

        rows = await deliveries(db)

        assert len(rows) == 1

        assert rows[0].device_id == device.id

        assert rows[0].notification_id == notification.id

        assert rows[0].status == "pending"

        assert rows[0].attempt_count == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "options",
    [
        {"enabled": False},
        {"active": False},
        {"stale": True},
        {"mismatched": True},
    ],
)
async def test_ineligible_device_not_queued(
    auth_client_user1,
    session_factory,
    options,
):

    async with session_factory() as db:

        user = await get_client(db)

        await setup_device(db, user, **options)

        await notify(db, user)

        assert await deliveries(db) == []


@pytest.mark.asyncio
async def test_duplicate_queue_prevention(
    auth_client_user1,
    session_factory,
):

    async with session_factory() as db:

        user = await get_client(db)

        await setup_device(db, user)

        notification = await notify(db, user)

        count = await enqueue_push_notification(
            db,
            notification,
        )

        assert count == 0

        assert len(await deliveries(db)) == 1


@pytest.mark.asyncio
async def test_transaction_rollback(
    auth_client_user1,
    session_factory,
):

    async with session_factory() as db:

        user = await get_client(db)

        await setup_device(db, user)

        await db.commit()

        await notify(db, user)

        assert len(await deliveries(db)) == 1

        await db.rollback()

        assert await deliveries(db) == []


@pytest.mark.asyncio
async def test_other_account_device_not_queued(
    auth_client_user1,
    auth_client_user2,
    session_factory,
):

    async with session_factory() as db:

        user = await get_client(db)

        other = await db.scalar(
            select(User).where(
                User.firebase_uid == "uid-user-2-token"
            )
        )

        await setup_device(db, other)

        await notify(db, user)

        assert await deliveries(db) == []


@pytest.mark.asyncio
async def test_suspended_account_not_queued(
    auth_client_user1,
    session_factory,
):

    async with session_factory() as db:

        user = await get_client(db)

        await setup_device(db, user)

        user.account_status = "suspended"

        await db.flush()

        await notify(db, user)

        assert await deliveries(db) == []


def test_generic_push_payload():

    message = build_push_message(
        "synthetic-token"
    )

    assert message.notification.title == "VocaMind"

    assert message.notification.body == (
        "You have a new update. Open the app to view it."
    )

    assert not message.data

    assert message.android.notification.visibility == "private"

    assert message.android.ttl == timedelta(seconds=300)


def test_push_contains_no_sensitive_metadata():

    message = build_push_message(
        "synthetic-token"
    )

    assert message.data is None

    assert message.notification.image is None

    assert message.android.collapse_key == "voca_update"
