import uuid

import pytest

from sqlalchemy import select, text

from app.models.push_notification import PushDevice
from app.security.encryption import EncryptionError
from app.services.push_service import hash_token


TOKEN = "synthetic-notification-token-123456789"


def test_token_round_trip():

    device = PushDevice(token=TOKEN)

    assert device.id is not None

    assert device.token == TOKEN

    assert device._encrypted_token.startswith("vmenc:v1:")

    assert TOKEN not in device._encrypted_token


def test_existing_device_identity_preserved():

    identity = uuid.uuid4()

    device = PushDevice(id=identity)

    device.token = TOKEN

    assert device.id == identity

    assert device.token == TOKEN


def test_token_replacement():

    device = PushDevice(token=TOKEN)

    replacement = TOKEN + "-replacement"

    device.token = replacement

    assert device.token == replacement

    assert replacement not in device._encrypted_token


def test_randomized_token_encryption():

    device = PushDevice(token=TOKEN)

    first = device._encrypted_token

    device.token = TOKEN

    assert first != device._encrypted_token


def test_cross_device_ciphertext_rejected():

    first = PushDevice(token=TOKEN)

    second = PushDevice(token=TOKEN)

    second._encrypted_token = first._encrypted_token

    with pytest.raises(EncryptionError):

        _ = second.token


def test_plaintext_storage_rejected():

    device = PushDevice(id=uuid.uuid4())

    device._encrypted_token = TOKEN

    with pytest.raises(EncryptionError):

        _ = device.token


@pytest.mark.parametrize(
    "token",
    [
        "",
        "short",
        "x" * 4097,
        "x" * 30 + " ",
        "x" * 30 + "\n",
        "x" * 30 + "😊",
        None,
    ],
)
def test_invalid_token_rejected(token):

    with pytest.raises(ValueError):

        PushDevice(token=token)


def test_maximum_token_length():

    token = "x" * 4096

    device = PushDevice(token=token)

    assert device.token == token

    assert len(device._encrypted_token) > 4096


def test_token_hash_remains_stable():

    first = PushDevice(token=TOKEN)

    second = PushDevice(token=TOKEN)

    assert first._encrypted_token != second._encrypted_token

    assert hash_token(first.token) == hash_token(second.token)


@pytest.mark.asyncio
async def test_database_contains_ciphertext(
    request,
    auth_client_user1,
):

    plugin = request.config.pluginmanager.get_plugin(
        str(request.config.rootpath / "tests" / "conftest.py")
    )

    from tests.test_push_outbox import get_client, setup_device

    async with plugin.TestAsyncSessionLocal() as db:

        user = await get_client(db)

        assert user is not None, "Synthetic user unavailable."

        await setup_device(db, user)

        await db.commit()

        device = (
            await db.execute(
                select(PushDevice).where(
                    PushDevice.user_id == user.id
                )
            )
        ).scalar_one()

        stored = (
            await db.execute(
                text("SELECT token FROM push_devices")
            )
        ).scalar_one()

        assert stored.startswith("vmenc:v1:")

        assert stored != device.token

        assert hash_token(device.token) == device.token_hash
