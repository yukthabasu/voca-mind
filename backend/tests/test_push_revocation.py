"""Regression tests for device removal and stale registration."""

from uuid import uuid4

import pytest

from fastapi import HTTPException
from sqlalchemy import select

from app.models.push_notification import (
    PushPreference,
    PushDevice,
    PushDelivery,
)

from app.schemas.push_notification import PushDeviceRegister
from app.services.push_service import PushService

from tests.test_push_outbox import (
    session_factory,
    get_client,
    setup_device,
    notify,
)


pytestmark = pytest.mark.asyncio


def payload(device, version, token=None):

    return PushDeviceRegister(
        installation_id=device.installation_id,
        token=token or device.token,
        platform="android",
        consent_version=version,
    )


async def test_removal_rotates_consent(
    session_factory,
    auth_client_user1,
):

    async with session_factory() as db:

        user = await get_client(db)

        await setup_device(db, user)

        device = await db.scalar(
            select(PushDevice).where(
                PushDevice.user_id == user.id
            )
        )

        preference = await db.get(
            PushPreference,
            user.id,
        )

        old_version = preference.consent_version

        installation = device.installation_id

        await PushService.remove_device(
            db,
            user.id,
            installation,
            old_version,
        )

        assert preference.enabled is True

        assert preference.consent_version != old_version

        remaining = await db.scalar(
            select(PushDevice).where(
                PushDevice.installation_id == installation
            )
        )

        assert remaining is None


async def test_delayed_registration_rejected(
    session_factory,
    auth_client_user1,
):

    async with session_factory() as db:

        user = await get_client(db)

        await setup_device(db, user)

        device = await db.scalar(
            select(PushDevice).where(
                PushDevice.user_id == user.id
            )
        )

        preference = await db.get(
            PushPreference,
            user.id,
        )

        old_version = preference.consent_version

        delayed = payload(device, old_version)

        await PushService.remove_device(
            db,
            user.id,
            device.installation_id,
            old_version,
        )

        with pytest.raises(HTTPException) as error:

            await PushService.register_device(
                db,
                user.id,
                delayed,
            )

        assert error.value.status_code == 409


async def test_other_device_preserved(
    session_factory,
    auth_client_user1,
):

    async with session_factory() as db:

        user = await get_client(db)

        await setup_device(db, user)

        first = await db.scalar(
            select(PushDevice).where(
                PushDevice.user_id == user.id
            )
        )

        preference = await db.get(
            PushPreference,
            user.id,
        )

        old_version = preference.consent_version

        second = await PushService.register_device(
            db,
            user.id,
            PushDeviceRegister(
                installation_id=uuid4(),
                token="synthetic-token-" + uuid4().hex,
                platform="android",
                consent_version=old_version,
            ),
        )

        second_id = second.id

        await PushService.remove_device(
            db,
            user.id,
            first.installation_id,
            old_version,
        )

        remaining = await db.get(
            PushDevice,
            second_id,
        )

        assert remaining is not None

        assert remaining.is_active is True

        assert remaining.consent_version == (
            preference.consent_version
        )

        assert preference.enabled is True


async def test_missing_device_revokes_inflight_request(
    session_factory,
    auth_client_user1,
):

    async with session_factory() as db:

        user = await get_client(db)

        preference = await PushService.lock_preferences(
            db,
            user.id,
        )

        preference.enabled = True

        await db.flush()

        old_version = preference.consent_version

        installation = uuid4()

        delayed = PushDeviceRegister(
            installation_id=installation,
            token="synthetic-token-" + uuid4().hex,
            platform="android",
            consent_version=old_version,
        )

        await PushService.remove_device(
            db,
            user.id,
            installation,
            old_version,
        )

        assert preference.consent_version != old_version

        with pytest.raises(HTTPException) as error:

            await PushService.register_device(
                db,
                user.id,
                delayed,
            )

        assert error.value.status_code == 409


async def test_new_version_allows_explicit_registration(
    session_factory,
    auth_client_user1,
):

    async with session_factory() as db:

        user = await get_client(db)

        await setup_device(db, user)

        device = await db.scalar(
            select(PushDevice).where(
                PushDevice.user_id == user.id
            )
        )

        preference = await db.get(
            PushPreference,
            user.id,
        )

        await PushService.remove_device(
            db,
            user.id,
            device.installation_id,
            preference.consent_version,
        )

        created = await PushService.register_device(
            db,
            user.id,
            PushDeviceRegister(
                installation_id=uuid4(),
                token="synthetic-token-" + uuid4().hex,
                platform="android",
                consent_version=preference.consent_version,
            ),
        )

        assert created.is_active is True

        assert created.user_id == user.id


async def test_stale_removal_rejected(
    session_factory,
    auth_client_user1,
):

    async with session_factory() as db:

        user = await get_client(db)

        await setup_device(db, user)

        device = await db.scalar(
            select(PushDevice).where(
                PushDevice.user_id == user.id
            )
        )

        preference = await db.get(
            PushPreference,
            user.id,
        )

        old_version = preference.consent_version

        installation = device.installation_id

        await PushService.remove_device(
            db,
            user.id,
            installation,
            old_version,
        )

        with pytest.raises(HTTPException) as error:

            await PushService.remove_device(
                db,
                user.id,
                installation,
                old_version,
            )

        assert error.value.status_code == 409
