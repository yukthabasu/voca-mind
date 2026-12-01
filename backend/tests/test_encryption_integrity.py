import uuid

from datetime import date

import pytest

from app.models.user import User
from app.models.message import Message
from app.models.professional_message import ProfessionalMessage
from app.models.client_memory import ClientMemory
from app.models.doctor_application import DoctorApplication
from app.models.doctor_review import DoctorReview
from app.models.guardian_wellbeing import GuardianWellbeing
from app.models.push_notification import PushDevice

from app.security.encryption import (
    EncryptionError,
    get_data_cipher,
)


TARGETS = [
    (User, "id", "display_name", "Synthetic Person"),
    (User, "id", "date_of_birth", date(2003, 1, 15)),
    (Message, "id", "content", "Synthetic message"),
    (
        ProfessionalMessage,
        "id",
        "content",
        "Synthetic professional message",
    ),
    (ClientMemory, "id", "content", "Synthetic memory"),
    (
        DoctorApplication,
        "id",
        "registration_number",
        "SYNTHETIC-REG-001",
    ),
    (
        DoctorApplication,
        "id",
        "licensing_authority",
        "Synthetic Authority",
    ),
    (
        DoctorApplication,
        "id",
        "specialization",
        "Synthetic Specialization",
    ),
    (
        DoctorReview,
        "id",
        "reason",
        "Synthetic verification",
    ),
    (
        GuardianWellbeing,
        "authorization_id",
        "wellbeing",
        "managing",
    ),
    (
        PushDevice,
        "id",
        "token",
        "synthetic-push-token-123456789",
    ),
]


@pytest.mark.parametrize(
    "model,identity_field,field,value",
    TARGETS,
)
def test_private_field_before_identity(
    model,
    identity_field,
    field,
    value,
):

    identity = uuid.uuid4()

    record = model(
        **{
            field: value,
            identity_field: identity,
        }
    )

    assert getattr(record, identity_field) == identity

    assert getattr(record, field) == value


@pytest.mark.parametrize(
    "model,identity_field,field,value",
    TARGETS,
)
def test_identity_before_private_field(
    model,
    identity_field,
    field,
    value,
):

    identity = uuid.uuid4()

    record = model(
        **{
            identity_field: identity,
            field: value,
        }
    )

    assert getattr(record, identity_field) == identity

    assert getattr(record, field) == value


@pytest.mark.parametrize(
    "model,identity_field,field,value",
    TARGETS,
)
def test_identity_change_invalidates_ciphertext(
    model,
    identity_field,
    field,
    value,
):

    record = model(
        **{
            identity_field: uuid.uuid4(),
            field: value,
        }
    )

    setattr(record, identity_field, uuid.uuid4())

    with pytest.raises(EncryptionError):

        getattr(record, field)


def test_multiple_professional_fields_before_identity():

    identity = uuid.uuid4()

    record = DoctorApplication(
        registration_number="SYNTHETIC-REG-001",
        licensing_authority="Synthetic Authority",
        specialization="Synthetic Specialization",
        id=identity,
    )

    assert record.id == identity

    assert record.registration_number == "SYNTHETIC-REG-001"

    assert record.licensing_authority == "Synthetic Authority"

    assert record.specialization == "Synthetic Specialization"


def test_multiple_user_fields_before_identity():

    identity = uuid.uuid4()

    record = User(
        display_name="Synthetic Person",
        date_of_birth=date(2003, 1, 15),
        id=identity,
    )

    assert record.id == identity

    assert record.display_name == "Synthetic Person"

    assert record.date_of_birth == date(2003, 1, 15)


def test_wrong_encryption_context_rejected():

    cipher = get_data_cipher()

    envelope = cipher.encrypt(
        "Synthetic private value",
        context="messages:record-one:content",
    )

    with pytest.raises(EncryptionError):

        cipher.decrypt(
            envelope,
            context="messages:record-two:content",
        )


def test_large_unicode_round_trip():

    cipher = get_data_cipher()

    value = "ನಮಸ್ಕಾರ 😊" * 1000

    encrypted = cipher.encrypt(
        value,
        context="synthetic:unicode:verification",
    )

    assert cipher.decrypt(
        encrypted,
        context="synthetic:unicode:verification",
    ) == value


def test_fifo_key_file_rejected(tmp_path):

    import os

    from app.security.encryption import load_key

    path = tmp_path / "data-key-v1.bin"

    os.mkfifo(path, 0o600)

    with pytest.raises(EncryptionError):

        load_key(key_dir=tmp_path)
