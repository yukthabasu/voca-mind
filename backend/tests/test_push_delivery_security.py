"""Security regression checks for notification delivery."""

import asyncio
import time

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest

from app.services import push_worker
from app.services import push_transport


def test_android_short_expiration():

    message = push_transport.build_push_message(
        "synthetic-notification-token-123456789"
    )

    assert message.android.ttl == timedelta(seconds=60)


def test_ios_short_expiration():

    before = int(time.time())

    message = push_transport.build_push_message(
        "synthetic-notification-token-123456789"
    )

    expiration = int(
        message.apns.headers["apns-expiration"]
    )

    assert before + 60 <= expiration

    assert expiration <= int(time.time()) + 60


def test_notification_remains_generic():

    message = push_transport.build_push_message(
        "synthetic-notification-token-123456789"
    )

    assert message.notification.title == "VocaMind"

    assert message.notification.body == (
        "You have a new update. Open the app to view it."
    )

    assert not message.data


def test_private_android_visibility():

    message = push_transport.build_push_message(
        "synthetic-notification-token-123456789"
    )

    assert message.android.notification.visibility == "private"


def test_timeout_shorter_than_lease():

    assert (
        0
        < push_worker.SEND_TIMEOUT_SECONDS
        < push_worker.LEASE_SECONDS
    )


def make_delivery(**overrides):

    values = {
        "id": uuid4(),
        "device_id": uuid4(),
        "status": "processing",
        "lease_id": uuid4(),
        "lease_expires_at": (
            push_worker.utc_now() + timedelta(seconds=300)
        ),
        "created_at": push_worker.utc_now(),
        "consent_version": uuid4(),
        "attempt_count": 1,
        "last_error_code": None,
    }

    values.update(overrides)

    return SimpleNamespace(**values)


def make_device(delivery, **overrides):

    import hashlib

    token = "synthetic-notification-token-123456789"

    values = {
        "is_active": True,
        "consent_version": delivery.consent_version,
        "token": token,
        "token_hash": hashlib.sha256(
            token.encode()
        ).hexdigest(),
    }

    values.update(overrides)

    return SimpleNamespace(**values)


def make_db(delivery, device):

    db = AsyncMock()

    db.get.return_value = delivery

    db.scalar.side_effect = [
        device,
        delivery,
    ]

    return db


@pytest.mark.asyncio
async def test_expired_lease_result_rejected():

    delivery = make_delivery(
        lease_expires_at=(
            push_worker.utc_now() - timedelta(seconds=1)
        )
    )

    device = make_device(delivery)

    db = make_db(delivery, device)

    result = await push_worker.record_result(
        db,
        delivery.id,
        delivery.lease_id,
        "sent",
        device.token,
    )

    assert result is False

    assert delivery.status == "processing"

    db.flush.assert_not_awaited()


@pytest.mark.asyncio
async def test_stale_lease_result_rejected():

    delivery = make_delivery()

    device = make_device(delivery)

    db = make_db(delivery, device)

    result = await push_worker.record_result(
        db,
        delivery.id,
        uuid4(),
        "sent",
        device.token,
    )

    assert result is False

    assert delivery.status == "processing"


@pytest.mark.asyncio
async def test_rotated_token_not_deleted():

    delivery = make_delivery()

    device = make_device(delivery)

    db = make_db(delivery, device)

    result = await push_worker.record_result(
        db,
        delivery.id,
        delivery.lease_id,
        "invalid_token",
        "previous-synthetic-token-123456789",
    )

    assert result is True

    assert delivery.status == "cancelled"

    assert delivery.last_error_code == "token_changed"

    db.delete.assert_not_awaited()


@pytest.mark.asyncio
async def test_changed_consent_cancels_result():

    delivery = make_delivery()

    device = make_device(
        delivery,
        consent_version=uuid4(),
    )

    db = make_db(delivery, device)

    result = await push_worker.record_result(
        db,
        delivery.id,
        delivery.lease_id,
        "sent",
        device.token,
    )

    assert result is True

    assert delivery.status == "cancelled"

    assert delivery.last_error_code == (
        "authorization_changed"
    )


@pytest.mark.asyncio
async def test_timeout_does_not_retry_unknown_delivery():

    delivery = make_delivery()

    device = make_device(delivery)

    db = make_db(delivery, device)

    result = await push_worker.record_result(
        db,
        delivery.id,
        delivery.lease_id,
        "delivery_timeout",
        device.token,
    )

    assert result is True

    assert delivery.status == "failed"

    assert delivery.last_error_code == (
        "delivery_outcome_unknown"
    )

    assert delivery.lease_id is None


@pytest.mark.asyncio
async def test_retry_cannot_exceed_delivery_lifetime():

    delivery = make_delivery(
        created_at=(
            push_worker.utc_now()
            - timedelta(minutes=14, seconds=50)
        )
    )

    device = make_device(delivery)

    db = make_db(delivery, device)

    result = await push_worker.record_result(
        db,
        delivery.id,
        delivery.lease_id,
        "temporary_error",
        device.token,
    )

    assert result is True

    assert delivery.status == "cancelled"

    assert delivery.last_error_code == "delivery_expired"


@pytest.mark.asyncio
async def test_inactive_device_result_cancelled():

    delivery = make_delivery()

    device = make_device(
        delivery,
        is_active=False,
    )

    db = make_db(delivery, device)

    result = await push_worker.record_result(
        db,
        delivery.id,
        delivery.lease_id,
        "sent",
        device.token,
    )

    assert result is True

    assert delivery.status == "cancelled"


@pytest.mark.asyncio
async def test_missing_device_result_cancelled():

    delivery = make_delivery()

    db = make_db(delivery, None)

    result = await push_worker.record_result(
        db,
        delivery.id,
        delivery.lease_id,
        "sent",
    )

    assert result is True

    assert delivery.status == "cancelled"


@pytest.mark.asyncio
async def test_successful_current_result():

    delivery = make_delivery()

    device = make_device(delivery)

    db = make_db(delivery, device)

    result = await push_worker.record_result(
        db,
        delivery.id,
        delivery.lease_id,
        "sent",
        device.token,
    )

    assert result is True

    assert delivery.status == "sent"

    assert delivery.sent_at is not None

    assert delivery.lease_id is None


@pytest.mark.asyncio
async def test_valid_invalid_token_cleanup():

    delivery = make_delivery()

    device = make_device(delivery)

    db = make_db(delivery, device)

    result = await push_worker.record_result(
        db,
        delivery.id,
        delivery.lease_id,
        "invalid_token",
        device.token,
    )

    assert result is True

    assert delivery.status == "failed"

    db.delete.assert_awaited_once_with(device)
