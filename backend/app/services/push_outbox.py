"""Transactional, consent-aware push delivery queue."""

from datetime import datetime, timezone, timedelta

from sqlalchemy import select

from app.auth.admin import get_admin_uids
from app.models.user import User
from app.models.doctor_application import DoctorApplication
from app.models.push_notification import (
    PushPreference,
    PushDevice,
    PushDelivery,
)


DEVICE_MAX_AGE = timedelta(days=30)


def utc_now():
    return datetime.now(timezone.utc)


async def enqueue_push_notification(db, notification):

    now = utc_now()

    user = await db.get(
        User,
        notification.recipient_id,
    )

    if (
        user is None
        or user.account_status != "active"
        or user.role not in {"client", "doctor"}
        or user.firebase_uid in get_admin_uids()
    ):
        return 0

    if user.role == "doctor":

        approved = await db.scalar(
            select(DoctorApplication.id).where(
                DoctorApplication.user_id == user.id,
                DoctorApplication.status == "approved",
                DoctorApplication.reviewed_at.is_not(None),
            )
        )

        if not user.is_verified or approved is None:
            return 0

    preference = await db.get(
        PushPreference,
        user.id,
    )

    if preference is None or not preference.enabled:
        return 0

    devices = (
        await db.scalars(
            select(PushDevice)
            .where(
                PushDevice.user_id == user.id,
                PushDevice.is_active.is_(True),
                PushDevice.consent_version
                == preference.consent_version,
                PushDevice.last_seen_at
                >= now - DEVICE_MAX_AGE,
            )
            .order_by(PushDevice.id)
            .limit(10)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )
    ).all()

    count = 0

    for device in devices:

        existing = await db.scalar(
            select(PushDelivery.id).where(
                PushDelivery.notification_id
                == notification.id,
                PushDelivery.device_id == device.id,
            )
        )

        if existing is not None:
            continue

        db.add(
            PushDelivery(
                notification_id=notification.id,
                device_id=device.id,
                consent_version=preference.consent_version,
                status="pending",
                attempt_count=0,
                next_attempt_at=now,
            )
        )

        count += 1

    await db.flush()

    return count
