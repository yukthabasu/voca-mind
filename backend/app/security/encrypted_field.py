"""Authenticated encryption for individual private fields."""

import uuid

from app.security.encryption import (
    EncryptionError,
    get_data_cipher,
)


def encrypted_field_property(
    table,
    field,
    *,
    maximum=None,
    nullable=False,
    identity_field="id",
):

    storage_field = f"_encrypted_{field}"

    def getter(instance):

        encrypted = getattr(instance, storage_field)

        if encrypted is None and nullable:
            return None

        identity = getattr(instance, identity_field)

        if identity is None:
            raise EncryptionError("Record identity unavailable.")

        return get_data_cipher().decrypt(
            encrypted,
            context=f"{table}:{identity}:{field}",
        )

    def setter(instance, value):

        if value is None and nullable:

            setattr(instance, storage_field, None)

            return

        if not isinstance(value, str):
            raise ValueError("Invalid private field type.")

        if maximum is not None and len(value) > maximum:
            raise ValueError("Private field exceeds permitted length.")

        identity = getattr(instance, identity_field)

        if identity is None:

            if identity_field != "id":
                raise EncryptionError("Record identity unavailable.")

            identity = uuid.uuid4()

            setattr(instance, identity_field, identity)

        encrypted = get_data_cipher().encrypt(
            value,
            context=f"{table}:{identity}:{field}",
        )

        setattr(instance, storage_field, encrypted)

    return property(getter, setter)


def encrypted_date_property(table, field):

    from datetime import date

    text_property = encrypted_field_property(
        table,
        field,
        maximum=10,
        nullable=True,
    )

    def getter(instance):

        value = text_property.fget(instance)

        if value is None:
            return None

        try:
            return date.fromisoformat(value)
        except ValueError:
            raise EncryptionError("Invalid encrypted date.") from None

    def setter(instance, value):

        if value is None:

            text_property.fset(instance, None)

            return

        if type(value) is not date:

            raise ValueError("Invalid date type.")

        text_property.fset(
            instance,
            value.isoformat(),
        )

    return property(getter, setter)


def encrypted_wellbeing_property():

    allowed = {
        "doing_well",
        "managing",
        "would_like_support",
    }

    text_property = encrypted_field_property(
        "guardian_wellbeing",
        "wellbeing",
        maximum=30,
        identity_field="authorization_id",
    )

    def getter(instance):

        value = text_property.fget(instance)

        if value not in allowed:

            raise EncryptionError("Invalid wellbeing value.")

        return value

    def setter(instance, value):

        if not isinstance(value, str) or value not in allowed:

            raise ValueError("Invalid wellbeing value.")

        text_property.fset(instance, value)

    return property(getter, setter)
