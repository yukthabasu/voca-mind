"""Account-scoped push preferences and device registrations."""

import hashlib
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select, or_, update, func
from sqlalchemy.exc import IntegrityError

from app.auth.admin import get_admin_uids
from app.models.user import User
from app.models.doctor_application import DoctorApplication
from app.models.push_notification import (
    PushPreference,
    PushDevice,
    PushDelivery,
)


MAX_DEVICES = 10


def utc_now():
    return datetime.now(timezone.utc)


def hash_token(token: str) -> str:
    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


class PushService:

    @staticmethod
    async def lock_account(db, user_id):

        user = await db.scalar(
            select(User)
            .where(User.id == user_id)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )

        if (
            user is None
            or user.account_status != "active"
            or user.role not in {"client", "doctor"}
            or user.firebase_uid in get_admin_uids()
        ):
            raise HTTPException(
                403,
                "Push notifications unavailable",
            )

        if user.role == "doctor":

            approved = await db.scalar(
                select(DoctorApplication.id).where(
                    DoctorApplication.user_id == user.id,
                    DoctorApplication.status == "approved",
                    DoctorApplication.reviewed_at.is_not(None),
                )
            )

            if not user.is_verified or approved is None:
                raise HTTPException(
                    403,
                    "Push notifications unavailable",
                )

        return user

    @staticmethod
    async def lock_preferences(db, user_id):

        await PushService.lock_account(db, user_id)

        preference = await db.scalar(
            select(PushPreference)
            .where(PushPreference.user_id == user_id)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )

        if preference is None:

            preference = PushPreference(
                user_id=user_id,
                enabled=False,
                consent_version=uuid4(),
            )

            db.add(preference)

            await db.flush()

        return preference

    @staticmethod
    def check_version(preference, consent_version):

        if preference.consent_version != consent_version:

            raise HTTPException(
                409,
                "Notification preferences changed. Refresh and retry.",
            )

    @staticmethod
    async def cancel_deliveries(db, device_ids):

        if not device_ids:
            return

        await db.execute(
            update(PushDelivery)
            .where(
                PushDelivery.device_id.in_(device_ids),
                PushDelivery.status.in_(
                    ("pending", "processing")
                ),
            )
            .values(
                status="cancelled",
                lease_id=None,
                lease_expires_at=None,
            )
        )

    @staticmethod
    async def set_preferences(
        db,
        user_id,
        enabled,
        consent_version,
    ):

        preference = await PushService.lock_preferences(
            db,
            user_id,
        )

        PushService.check_version(
            preference,
            consent_version,
        )

        if preference.enabled != enabled or not enabled:

            preference.enabled = enabled
            preference.consent_version = uuid4()
            preference.updated_at = utc_now()

        if not enabled:

            devices = (
                await db.scalars(
                    select(PushDevice)
                    .where(PushDevice.user_id == user_id)
                    .order_by(PushDevice.id)
                    .with_for_update(key_share=True)
                )
            ).all()

            await PushService.cancel_deliveries(
                db,
                [device.id for device in devices],
            )

            for device in devices:
                await db.delete(device)

        await db.flush()

        return preference

    @staticmethod
    async def register_device(db, user_id, payload):

        preference = await PushService.lock_preferences(
            db,
            user_id,
        )

        PushService.check_version(
            preference,
            payload.consent_version,
        )

        if not preference.enabled:

            raise HTTPException(
                403,
                "Enable push notifications first",
            )

        token_hash = hash_token(payload.token)

        devices = (
            await db.scalars(
                select(PushDevice)
                .where(
                    or_(
                        PushDevice.installation_id
                        == payload.installation_id,
                        PushDevice.token_hash == token_hash,
                    )
                )
                .order_by(PushDevice.id)
                .with_for_update(key_share=True)
                .execution_options(populate_existing=True)
            )
        ).all()

        if any(
            device.user_id != user_id
            for device in devices
        ):
            raise HTTPException(
                409,
                "Device registration unavailable",
            )

        if len(devices) > 1:

            raise HTTPException(
                409,
                "Device registration unavailable",
            )

        if devices:

            device = devices[0]

            if (
                device.installation_id
                != payload.installation_id
            ):
                raise HTTPException(
                    409,
                    "Device registration unavailable",
                )

            if (
                device.token_hash != token_hash
                or device.consent_version
                != preference.consent_version
            ):

                await PushService.cancel_deliveries(
                    db,
                    [device.id],
                )

            device.token = payload.token
            device.token_hash = token_hash
            device.platform = payload.platform
            device.consent_version = preference.consent_version
            device.is_active = True
            device.updated_at = utc_now()
            device.last_seen_at = utc_now()

        else:

            count = await db.scalar(
                select(func.count(PushDevice.id))
                .where(PushDevice.user_id == user_id)
            )

            if count >= MAX_DEVICES:

                raise HTTPException(
                    409,
                    "Device registration limit reached",
                )

            device = PushDevice(
                user_id=user_id,
                installation_id=payload.installation_id,
                token=payload.token,
                token_hash=token_hash,
                platform=payload.platform,
                consent_version=preference.consent_version,
                is_active=True,
            )

            db.add(device)

        try:

            await db.flush()

        except IntegrityError:

            await db.rollback()

            raise HTTPException(
                409,
                "Device registration unavailable",
            )

        return device

    @staticmethod
    async def list_devices(db, user_id):

        await PushService.lock_account(db, user_id)

        return list(
            (
                await db.scalars(
                    select(PushDevice)
                    .where(PushDevice.user_id == user_id)
                    .order_by(PushDevice.last_seen_at.desc())
                    .limit(MAX_DEVICES)
                )
            ).all()
        )

    @staticmethod
    async def remove_device(
        db,
        user_id,
        installation_id,
        consent_version,
    ):
        preference = await PushService.lock_preferences(
            db,
            user_id,
        )

        PushService.check_version(
            preference,
            consent_version,
        )

        devices = (
            await db.scalars(
                select(PushDevice)
                .where(PushDevice.user_id == user_id)
                .order_by(PushDevice.id)
                .with_for_update(key_share=True)
                .execution_options(populate_existing=True)
            )
        ).all()

        # Invalidate requests carrying the previous version,
        # including registration requests still in transit.
        preference.consent_version = uuid4()
        preference.updated_at = utc_now()

        await PushService.cancel_deliveries(
            db,
            [device.id for device in devices],
        )

        for device in devices:

            if device.installation_id == installation_id:

                await db.delete(device)

            else:

                device.consent_version = (
                    preference.consent_version
                )

                device.updated_at = utc_now()

        await db.flush()
