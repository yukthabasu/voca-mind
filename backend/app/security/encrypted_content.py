"""Record-specific encryption for private textual content."""

import uuid

from app.security.encryption import (
    EncryptionError,
    get_data_cipher,
)


def encrypted_content_property(
    table,
    *,
    maximum=None,
    require_nonempty=True,
):

    def getter(instance):

        if instance.id is None:
            raise EncryptionError("Record identity unavailable.")

        return get_data_cipher().decrypt(
            instance._encrypted_content,
            context=f"{table}:{instance.id}:content",
        )

    def setter(instance, value):

        if not isinstance(value, str):
            raise ValueError("Invalid content type.")

        if require_nonempty and not value.strip():
            raise ValueError("Content cannot be empty.")

        if maximum is not None and len(value) > maximum:
            raise ValueError("Content exceeds permitted length.")

        if instance.id is None:
            instance.id = uuid.uuid4()

        instance._encrypted_content = get_data_cipher().encrypt(
            value,
            context=f"{table}:{instance.id}:content",
        )

    return property(getter, setter)
