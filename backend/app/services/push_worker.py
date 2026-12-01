"""Consent-aware Firebase delivery worker."""

import asyncio
import logging
import hashlib
import hmac

from datetime import datetime, timezone, timedelta
from uuid import uuid4

from sqlalchemy import select, and_, or_
from firebase_admin import messaging, exceptions

from app.database import AsyncSessionLocal
from app.auth.admin import get_admin_uids
from app.models.user import User
from app.models.notification import Notification
from app.models.doctor_application import DoctorApplication
from app.models.push_notification import (
    PushPreference,
    PushDevice,
    PushDelivery,
)
from app.services.push_transport import send_push


logger = logging.getLogger("voca_mind")

MAX_ATTEMPTS = 5
POLL_SECONDS = 15
LEASE_SECONDS = 300
SEND_TIMEOUT_SECONDS = 30
MAX_DELIVERY_AGE = timedelta(minutes=15)
MAX_DEVICE_AGE = timedelta(days=30)


def utc_now():
    return datetime.now(timezone.utc)


def as_utc(value):

    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def clear_lease(delivery):

    delivery.lease_id = None
    delivery.lease_expires_at = None


def finish(delivery, status, error=None):

    delivery.status = status
    delivery.last_error_code = error

    clear_lease(delivery)


def retry_delay(attempt):

    return min(
        30 * (2 ** max(0, attempt - 1)),
        300,
    )


async def claim_delivery(db):

    now = utc_now()

    delivery = await db.scalar(
        select(PushDelivery)
        .where(
            or_(
                and_(
                    PushDelivery.status == "pending",
                    PushDelivery.next_attempt_at <= now,
                ),
                and_(
                    PushDelivery.status == "processing",
                    PushDelivery.lease_expires_at <= now,
                ),
            )
        )
        .order_by(
            PushDelivery.next_attempt_at,
            PushDelivery.id,
        )
        .limit(1)
        .with_for_update(
            skip_locked=True,
            key_share=True,
        )
        .execution_options(populate_existing=True)
    )

    if delivery is None:
        return None

    if (
        as_utc(delivery.created_at)
        < now - MAX_DELIVERY_AGE
    ):

        finish(
            delivery,
            "cancelled",
            "delivery_expired",
        )

        await db.flush()

        return (delivery.id, None)

    if delivery.attempt_count >= MAX_ATTEMPTS:

        finish(
            delivery,
            "failed",
            "attempt_limit",
        )

        await db.flush()

        return (delivery.id, None)

    delivery.status = "processing"
    delivery.attempt_count += 1
    delivery.lease_id = uuid4()

    delivery.lease_expires_at = (
        now + timedelta(seconds=LEASE_SECONDS)
    )

    await db.flush()

    return (
        delivery.id,
        delivery.lease_id,
    )


async def eligible_token(db, delivery_id, lease_id):

    delivery = await db.get(
        PushDelivery,
        delivery_id,
    )

    if (
        delivery is None
        or delivery.status != "processing"
        or delivery.lease_id != lease_id
        or delivery.lease_expires_at is None
        or as_utc(delivery.lease_expires_at) <= utc_now()
        or as_utc(delivery.created_at)
        < utc_now() - MAX_DELIVERY_AGE
    ):
        return None

    device = await db.get(
        PushDevice,
        delivery.device_id,
    )

    notification = await db.get(
        Notification,
        delivery.notification_id,
    )

    if (
        device is None
        or notification is None
        or not device.is_active
        or notification.recipient_id != device.user_id
        or notification.read_at is not None
        or device.consent_version
        != delivery.consent_version
        or as_utc(device.last_seen_at)
        < utc_now() - MAX_DEVICE_AGE
    ):
        return None

    user = await db.get(
        User,
        device.user_id,
    )

    if (
        user is None
        or user.account_status != "active"
        or user.role not in {"client", "doctor"}
        or user.firebase_uid in get_admin_uids()
    ):
        return None

    if user.role == "doctor":

        approved = await db.scalar(
            select(DoctorApplication.id).where(
                DoctorApplication.user_id == user.id,
                DoctorApplication.status == "approved",
                DoctorApplication.reviewed_at.is_not(None),
            )
        )

        if not user.is_verified or approved is None:
            return None

    preference = await db.get(
        PushPreference,
        user.id,
    )

    if (
        preference is None
        or not preference.enabled
        or preference.consent_version
        != delivery.consent_version
    ):
        return None

    token = device.token

    actual_hash = hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()

    if not hmac.compare_digest(
        actual_hash,
        device.token_hash,
    ):
        return None

    return token


async def record_result(
    db,
    delivery_id,
    lease_id,
    result,
    token=None,
):

    initial = await db.get(
        PushDelivery,
        delivery_id,
    )

    if initial is None:
        return False

    device = await db.scalar(
        select(PushDevice)
        .where(PushDevice.id == initial.device_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )

    delivery = await db.scalar(
        select(PushDelivery)
        .where(PushDelivery.id == delivery_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )

    if (
        delivery is None
        or delivery.status != "processing"
        or delivery.lease_id != lease_id
        or delivery.lease_expires_at is None
        or as_utc(delivery.lease_expires_at) <= utc_now()
    ):
        return False

    if (
        device is None
        or not device.is_active
        or device.consent_version != delivery.consent_version
    ):
        finish(
            delivery,
            "cancelled",
            "authorization_changed",
        )
        await db.flush()
        return True

    if token is not None:
        token_hash = hashlib.sha256(
            token.encode("utf-8")
        ).hexdigest()

        if not hmac.compare_digest(
            token_hash,
            device.token_hash,
        ):
            finish(
                delivery,
                "cancelled",
                "token_changed",
            )
            await db.flush()
            return True

    if (
        result != "sent"
        and as_utc(delivery.created_at)
        <= utc_now() - MAX_DELIVERY_AGE
    ):
        finish(
            delivery,
            "cancelled",
            "delivery_expired",
        )
        await db.flush()
        return True

    if result == "sent":

        finish(delivery, "sent")

        delivery.sent_at = utc_now()

    elif result == "ineligible":

        finish(
            delivery,
            "cancelled",
            "authorization_changed",
        )

    elif result == "invalid_token":

        finish(
            delivery,
            "failed",
            "invalid_token",
        )

        if (
            device is not None
            and device.token == token
        ):

            await db.delete(device)

    elif result == "delivery_timeout":

        finish(
            delivery,
            "failed",
            "delivery_outcome_unknown",
        )

    elif result == "permanent_error":

        finish(
            delivery,
            "failed",
            "firebase_permanent_error",
        )

    else:

        if delivery.attempt_count >= MAX_ATTEMPTS:

            finish(
                delivery,
                "failed",
                "attempt_limit",
            )

        else:

            next_attempt = (
                utc_now()
                + timedelta(
                    seconds=retry_delay(
                        delivery.attempt_count
                    )
                )
            )

            if next_attempt >= (
                as_utc(delivery.created_at)
                + MAX_DELIVERY_AGE
            ):
                finish(
                    delivery,
                    "cancelled",
                    "delivery_expired",
                )
            else:
                delivery.status = "pending"
                delivery.last_error_code = "temporary_failure"
                delivery.next_attempt_at = next_attempt

                clear_lease(delivery)

    await db.flush()

    return True


async def process_one(
    session_factory=AsyncSessionLocal,
    sender=send_push,
):

    async with session_factory() as db:

        async with db.begin():

            claimed = await claim_delivery(db)

    if claimed is None:
        return False

    delivery_id, lease_id = claimed

    if lease_id is None:
        return True

    async with session_factory() as db:

        token = await eligible_token(
            db,
            delivery_id,
            lease_id,
        )

    if token is None:

        result = "ineligible"

    else:

        try:

            await asyncio.wait_for(
                sender(token),
                timeout=SEND_TIMEOUT_SECONDS,
            )

            result = "sent"

        except asyncio.CancelledError:

            raise

        except TimeoutError:

            result = "delivery_timeout"

        except messaging.UnregisteredError:

            result = "invalid_token"

        except (
            exceptions.InvalidArgumentError,
            messaging.SenderIdMismatchError,
        ):

            result = "permanent_error"

        except Exception:

            result = "temporary_error"

    async with session_factory() as db:

        async with db.begin():

            await record_result(
                db,
                delivery_id,
                lease_id,
                result,
                token,
            )

    return True


async def push_delivery_worker():

    logger.info("Push delivery worker started.")

    try:

        while True:

            try:

                for _ in range(20):

                    processed = await process_one()

                    if not processed:
                        break

            except asyncio.CancelledError:

                raise

            except Exception as exc:

                logger.warning(
                    "Push delivery cycle failed: %s",
                    type(exc).__name__,
                )

            await asyncio.sleep(POLL_SECONDS)

    finally:

        logger.info("Push delivery worker stopped.")
