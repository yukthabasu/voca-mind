"""Isolated PostgreSQL push notification concurrency tests.

No real Firebase messages are transmitted.
"""

import asyncio
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException

from sqlalchemy import select, text, func
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    async_sessionmaker,
)

from app.config import settings

from app.models.user import User

from app.models.push_notification import (
    PushPreference,
    PushDevice,
    PushDelivery,
)

from app.schemas.push_notification import PushDeviceRegister

from app.services.push_service import PushService

from app.services.notification_service import create_notification

from app.services.push_worker import claim_delivery


url = make_url(str(settings.DATABASE_URL))

assert url.database == "voca_mind"

test_url = url.set(
    database="voca_mind_push_test"
)

engine = create_async_engine(
    test_url,
    hide_parameters=True,
    pool_pre_ping=True,
    connect_args={
        "server_settings": {
            "statement_timeout": "15000",
            "lock_timeout": "10000",
        }
    },
)

Session = async_sessionmaker(
    engine,
    expire_on_commit=False,
    autoflush=False,
)


async def verify_database():

    async with Session() as db:

        name = await db.scalar(
            text("SELECT current_database()")
        )

        assert name == "voca_mind_push_test"

        print("Database isolation: PASS")


async def seed():

    async with Session() as db:

        user = User(
            firebase_uid="push-test-" + uuid4().hex,
            display_name="Synthetic Push Test",
            role="client",
            account_status="active",
            is_verified=False,
        )

        db.add(user)

        await db.flush()

        preference = PushPreference(
            user_id=user.id,
            enabled=True,
            consent_version=uuid4(),
        )

        db.add(preference)

        await db.commit()

        return user.id, preference.consent_version


def registration(version, installation=None, token=None):

    return PushDeviceRegister(
        installation_id=installation or uuid4(),
        token=token or ("synthetic-token-" + uuid4().hex),
        platform="android",
        consent_version=version,
    )


async def register(user_id, payload):

    async with Session() as db:

        try:

            device = await PushService.register_device(
                db,
                user_id,
                payload,
            )

            device_id = device.id

            await db.commit()

            return 200, device_id

        except HTTPException as error:

            await db.rollback()

            return error.status_code, None


async def remove(user_id, installation, version):

    async with Session() as db:

        try:

            await PushService.remove_device(
                db,
                user_id,
                installation,
                version,
            )

            await db.commit()

            return 204

        except HTTPException as error:

            await db.rollback()

            return error.status_code


async def race(*operations):

    gate = asyncio.Event()

    async def execute(operation):

        await gate.wait()

        return await operation()

    tasks = [
        asyncio.create_task(execute(operation))
        for operation in operations
    ]

    await asyncio.sleep(0)

    gate.set()

    return await asyncio.wait_for(
        asyncio.gather(*tasks),
        timeout=35,
    )


async def count_devices(user_id):

    async with Session() as db:

        return await db.scalar(
            select(func.count())
            .select_from(PushDevice)
            .where(PushDevice.user_id == user_id)
        )


async def test_duplicate_registration():

    user, version = await seed()

    payload = registration(version)

    first, second = await race(
        lambda: register(user, payload),
        lambda: register(user, payload),
    )

    assert first[0] == 200, first[0]

    assert second[0] == 200, second[0]

    assert first[1] == second[1]

    assert await count_devices(user) == 1

    print("PASS: Concurrent duplicate registration")


async def test_independent_devices():

    user, version = await seed()

    first = registration(version)

    second = registration(version)

    results = await race(
        lambda: register(user, first),
        lambda: register(user, second),
    )

    assert all(result[0] == 200 for result in results)

    assert await count_devices(user) == 2

    print("PASS: Concurrent independent devices")


async def test_cross_account_token():

    user1, version1 = await seed()

    user2, version2 = await seed()

    token = "shared-test-token-" + uuid4().hex

    first = registration(version1, token=token)

    second = registration(version2, token=token)

    results = await race(
        lambda: register(user1, first),
        lambda: register(user2, second),
    )

    assert sorted(
        result[0] for result in results
    ) == [200, 409], results

    assert (
        await count_devices(user1)
        + await count_devices(user2)
    ) == 1

    print("PASS: Cross-account token ownership")


async def test_registration_vs_removal():

    user, version = await seed()

    payload = registration(version)

    result = await register(user, payload)

    assert result[0] == 200

    registered, removed = await race(
        lambda: register(user, payload),
        lambda: remove(
            user,
            payload.installation_id,
            version,
        ),
    )

    assert registered[0] in (200, 409)

    assert removed == 204

    assert await count_devices(user) == 0

    delayed = await register(user, payload)

    assert delayed[0] == 409

    print("PASS: Registration versus device removal")


async def test_duplicate_removal():

    user, version = await seed()

    payload = registration(version)

    assert (await register(user, payload))[0] == 200

    results = await race(
        lambda: remove(
            user,
            payload.installation_id,
            version,
        ),
        lambda: remove(
            user,
            payload.installation_id,
            version,
        ),
    )

    assert sorted(results) == [204, 409], results

    assert await count_devices(user) == 0

    print("PASS: Concurrent duplicate removal")


async def test_other_device_preserved():

    user, version = await seed()

    first = registration(version)

    second = registration(version)

    assert (await register(user, first))[0] == 200

    assert (await register(user, second))[0] == 200

    assert await remove(
        user,
        first.installation_id,
        version,
    ) == 204

    async with Session() as db:

        preference = await db.get(
            PushPreference,
            user,
        )

        remaining = await db.scalar(
            select(PushDevice).where(
                PushDevice.user_id == user
            )
        )

        assert preference.enabled

        assert preference.consent_version != version

        assert remaining.installation_id == (
            second.installation_id
        )

        assert remaining.consent_version == (
            preference.consent_version
        )

    print("PASS: Remaining device and consent preserved")


async def test_delivery_claim():

    user, version = await seed()

    payload = registration(version)

    assert (await register(user, payload))[0] == 200

    async with Session() as db:

        notification = await create_notification(
            db,
            recipient_id=user,
            event_type="appointment_requested",
            reference_id=uuid4(),
        )

        notification_id = notification.id

        await db.commit()

    async def claim():

        async with Session() as db:

            result = await claim_delivery(db)

            await db.commit()

            return result

    results = await race(claim, claim)

    claimed = [
        result for result in results
        if result is not None
    ]

    assert len(claimed) == 1, results

    async with Session() as db:

        delivery = await db.scalar(
            select(PushDelivery).where(
                PushDelivery.notification_id
                == notification_id
            )
        )

        assert delivery is not None

        assert delivery.status == "processing"

        assert delivery.attempt_count == 1

        assert delivery.lease_id is not None

    print("PASS: Concurrent worker delivery claim")


async def test_delivery_revocation():

    user, version = await seed()

    payload = registration(version)

    assert (await register(user, payload))[0] == 200

    async with Session() as db:

        notification = await create_notification(
            db,
            recipient_id=user,
            event_type="appointment_requested",
            reference_id=uuid4(),
        )

        notification_id = notification.id

        await db.commit()

    assert await remove(
        user,
        payload.installation_id,
        version,
    ) == 204

    async with Session() as db:

        count = await db.scalar(
            select(func.count())
            .select_from(PushDelivery)
            .where(
                PushDelivery.notification_id
                == notification_id,
                PushDelivery.status.in_(
                    ["pending", "processing"]
                ),
            )
        )

        assert count == 0

    print("PASS: Outstanding delivery revoked")


async def clear_test_deliveries():

    async with Session() as db:

        # This operation is restricted to the isolated database.
        assert await db.scalar(
            text("SELECT current_database()")
        ) == "voca_mind_push_test"

        await db.execute(
            text("DELETE FROM push_deliveries")
        )

        await db.commit()


async def main():

    try:

        await verify_database()

        await clear_test_deliveries()

        await test_duplicate_registration()

        await test_independent_devices()

        await test_cross_account_token()

        await test_registration_vs_removal()

        await test_duplicate_removal()

        await test_other_device_preserved()

        await test_delivery_claim()

        await test_delivery_revocation()

        for _ in range(10):

            await test_registration_vs_removal()

        await clear_test_deliveries()

        print("18 concurrency and lifecycle checks passed.")

        print("No real Firebase messages transmitted.")

    finally:

        await engine.dispose()


if __name__ == "__main__":

    asyncio.run(main())
