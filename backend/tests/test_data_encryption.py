import base64

import pytest

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.security.encryption import (
    DataCipher,
    EncryptionError,
    load_key,
)


@pytest.fixture
def cipher():

    return DataCipher(
        AESGCM.generate_key(bit_length=256)
    )


@pytest.mark.parametrize(
    "plaintext",
    [
        "",
        "Synthetic emotional wellbeing message",
        "Professional consultation message",
        "Personal memory",
        "Kannada: ನಮಸ್ಕಾರ",
        "Emoji: 😊",
        "x" * 5000,
    ],
)
def test_round_trip(cipher, plaintext):

    encrypted = cipher.encrypt(
        plaintext,
        context="messages:synthetic-id:content",
    )

    assert encrypted.startswith("vmenc:v1:")

    assert cipher.decrypt(
        encrypted,
        context="messages:synthetic-id:content",
    ) == plaintext


def test_plaintext_not_stored(cipher):

    plaintext = "Private synthetic conversation"

    encrypted = cipher.encrypt(
        plaintext,
        context="message:1",
    )

    assert plaintext not in encrypted


def test_random_nonce(cipher):

    first = cipher.encrypt(
        "same message",
        context="message:1",
    )

    second = cipher.encrypt(
        "same message",
        context="message:1",
    )

    assert first != second


def test_wrong_key_rejected(cipher):

    encrypted = cipher.encrypt(
        "synthetic",
        context="message:1",
    )

    other = DataCipher(
        AESGCM.generate_key(bit_length=256)
    )

    with pytest.raises(EncryptionError):

        other.decrypt(
            encrypted,
            context="message:1",
        )


def test_wrong_record_context_rejected(cipher):

    encrypted = cipher.encrypt(
        "synthetic",
        context="message:1",
    )

    with pytest.raises(EncryptionError):

        cipher.decrypt(
            encrypted,
            context="message:2",
        )


def test_wrong_field_context_rejected(cipher):

    encrypted = cipher.encrypt(
        "synthetic",
        context="messages:1:content",
    )

    with pytest.raises(EncryptionError):

        cipher.decrypt(
            encrypted,
            context="memory:1:content",
        )


def test_ciphertext_tampering_rejected(cipher):

    encrypted = cipher.encrypt(
        "synthetic",
        context="message:1",
    )

    prefix, version, payload = encrypted.split(":", 2)

    raw = bytearray(
        base64.urlsafe_b64decode(payload)
    )

    raw[-1] ^= 1

    modified = base64.urlsafe_b64encode(raw).decode()

    with pytest.raises(EncryptionError):

        cipher.decrypt(
            f"{prefix}:{version}:{modified}",
            context="message:1",
        )


@pytest.mark.parametrize(
    "value",
    [
        "plaintext",
        "",
        "vmenc:v9:invalid",
        "vmenc:v1:!!!",
        "vmenc:v1:YQ==",
        None,
    ],
)
def test_invalid_envelope_rejected(cipher, value):

    with pytest.raises(EncryptionError):

        cipher.decrypt(
            value,
            context="message:1",
        )


@pytest.mark.parametrize(
    "context",
    ["", None, "x" * 513],
)
def test_invalid_context(cipher, context):

    with pytest.raises(EncryptionError):

        cipher.encrypt(
            "synthetic",
            context=context,
        )


def test_invalid_key_length():

    with pytest.raises(EncryptionError):

        DataCipher(b"short")


def test_missing_key_rejected(tmp_path):

    with pytest.raises(EncryptionError):

        load_key(key_dir=tmp_path)


def test_unsafe_permissions_rejected(tmp_path):

    path = tmp_path / "data-key-v1.bin"

    path.write_bytes(
        AESGCM.generate_key(bit_length=256)
    )

    path.chmod(0o644)

    with pytest.raises(EncryptionError):

        load_key(key_dir=tmp_path)


def test_valid_key_loading(tmp_path):

    key = AESGCM.generate_key(bit_length=256)

    path = tmp_path / "data-key-v1.bin"

    path.write_bytes(key)

    path.chmod(0o600)

    assert load_key(key_dir=tmp_path) == key


def test_invalid_key_file(tmp_path):

    path = tmp_path / "data-key-v1.bin"

    path.write_bytes(b"invalid")

    path.chmod(0o600)

    with pytest.raises(EncryptionError):

        load_key(key_dir=tmp_path)


def test_unknown_key_version(tmp_path):

    with pytest.raises(EncryptionError):

        load_key(
            version="v99",
            key_dir=tmp_path,
        )


def test_oversized_plaintext(cipher):

    with pytest.raises(EncryptionError):

        cipher.encrypt(
            "x" * 1048577,
            context="message:1",
        )


def test_symlink_key_rejected(tmp_path):

    target = tmp_path / "other-key.bin"

    target.write_bytes(
        AESGCM.generate_key(bit_length=256)
    )

    target.chmod(0o600)

    path = tmp_path / "data-key-v1.bin"

    path.symlink_to(target)

    with pytest.raises(EncryptionError):

        load_key(key_dir=tmp_path)
