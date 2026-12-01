"""Versioned authenticated encryption for sensitive data."""

import base64
import binascii
import os
import stat

from pathlib import Path

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


CURRENT_VERSION = "v1"

PREFIX = "vmenc"

MAX_PLAINTEXT_BYTES = 1048576

MAX_ENVELOPE_LENGTH = 1500000


class EncryptionError(RuntimeError):
    """Generic encryption failure without sensitive details."""


def load_key(version=CURRENT_VERSION, key_dir=None):

    if version != CURRENT_VERSION:
        raise EncryptionError("Unsupported encryption key version.")

    directory = (
        Path(key_dir)
        if key_dir is not None
        else Path.home() / ".config/voca-mind/encryption"
    )

    path = directory / f"data-key-{version}.bin"

    try:

        descriptor = os.open(
            path,
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
        )

        with os.fdopen(descriptor, "rb") as file:

            metadata = os.fstat(file.fileno())

            if not stat.S_ISREG(metadata.st_mode):
                raise EncryptionError("Invalid encryption key file.")

            if metadata.st_uid != os.getuid():
                raise EncryptionError("Invalid encryption key owner.")

            if stat.S_IMODE(metadata.st_mode) != 0o600:
                raise EncryptionError("Unsafe encryption key permissions.")

            key = file.read(33)

        if len(key) != 32:
            raise EncryptionError("Invalid encryption key length.")

        return key

    except OSError:
        raise EncryptionError(
            "Encryption key unavailable."
        ) from None


def associated_data(context, version):

    if (
        not isinstance(context, str)
        or not context
        or len(context) > 512
    ):
        raise EncryptionError("Invalid encryption context.")

    return f"voca-mind:{version}:{context}".encode("utf-8")


class DataCipher:

    def __init__(self, key):

        if not isinstance(key, bytes) or len(key) != 32:
            raise EncryptionError("Invalid encryption key.")

        self._cipher = AESGCM(key)

    def encrypt(self, plaintext, *, context):

        if not isinstance(plaintext, str):
            raise EncryptionError("Invalid plaintext type.")

        encoded = plaintext.encode("utf-8")

        if len(encoded) > MAX_PLAINTEXT_BYTES:
            raise EncryptionError("Plaintext exceeds encryption limit.")

        nonce = os.urandom(12)

        aad = associated_data(context, CURRENT_VERSION)

        encrypted = self._cipher.encrypt(
            nonce,
            encoded,
            aad,
        )

        payload = base64.urlsafe_b64encode(
            nonce + encrypted
        ).decode("ascii")

        return f"{PREFIX}:{CURRENT_VERSION}:{payload}"

    def decrypt(self, envelope, *, context):

        if (
            not isinstance(envelope, str)
            or len(envelope) > MAX_ENVELOPE_LENGTH
        ):
            raise EncryptionError("Invalid encrypted value.")

        parts = envelope.split(":", 2)

        if (
            len(parts) != 3
            or parts[0] != PREFIX
            or parts[1] != CURRENT_VERSION
        ):
            raise EncryptionError("Invalid encrypted format.")

        aad = associated_data(context, parts[1])

        try:

            raw = base64.b64decode(
                parts[2],
                altchars=b"-_",
                validate=True,
            )

            if len(raw) < 28:
                raise EncryptionError("Invalid encrypted value.")

            nonce = raw[:12]

            ciphertext = raw[12:]

            plaintext = self._cipher.decrypt(
                nonce,
                ciphertext,
                aad,
            )

            return plaintext.decode("utf-8")

        except (
            InvalidTag,
            ValueError,
            UnicodeError,
            binascii.Error,
        ):
            raise EncryptionError(
                "Encrypted value could not be authenticated."
            ) from None


def get_data_cipher():

    return DataCipher(load_key())
