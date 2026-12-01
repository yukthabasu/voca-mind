import uuid

import pytest

from app.models.message import Message
from app.models.professional_message import ProfessionalMessage
from app.models.client_memory import ClientMemory

from app.security.encryption import EncryptionError


MODELS = [
    Message,
    ProfessionalMessage,
    ClientMemory,
]


@pytest.mark.parametrize("model", MODELS)
def test_content_round_trip(model):

    plaintext = "Synthetic private emotional message"

    record = model(content=plaintext)

    assert record.id is not None

    assert record.content == plaintext

    assert record._encrypted_content.startswith("vmenc:v1:")

    assert plaintext not in record._encrypted_content


@pytest.mark.parametrize("model", MODELS)
def test_existing_identity_preserved(model):

    identity = uuid.uuid4()

    record = model(id=identity)

    record.content = "Synthetic private content"

    assert record.id == identity

    assert record.content == "Synthetic private content"


@pytest.mark.parametrize("model", MODELS)
def test_randomized_encryption(model):

    record = model(content="Same synthetic content")

    first = record._encrypted_content

    record.content = "Same synthetic content"

    assert record._encrypted_content != first


@pytest.mark.parametrize("model", MODELS)
def test_cross_record_ciphertext_rejected(model):

    first = model(content="Synthetic private content")

    second = model(content="Synthetic private content")

    second._encrypted_content = first._encrypted_content

    with pytest.raises(EncryptionError):

        _ = second.content


@pytest.mark.parametrize("model", MODELS)
def test_plaintext_storage_rejected(model):

    record = model(id=uuid.uuid4())

    record._encrypted_content = "Unexpected plaintext"

    with pytest.raises(EncryptionError):

        _ = record.content


@pytest.mark.parametrize("model", MODELS)
def test_unicode_content(model):

    plaintext = "ನಮಸ್ಕಾರ 😊 Synthetic private content"

    record = model(content=plaintext)

    assert record.content == plaintext


@pytest.mark.parametrize("model", MODELS)
def test_content_replacement(model):

    record = model(content="First synthetic message")

    identity = record.id

    record.content = "Updated synthetic message"

    assert record.id == identity

    assert record.content == "Updated synthetic message"


@pytest.mark.parametrize(
    "model,maximum",
    [
        (ProfessionalMessage, 5000),
        (ClientMemory, 1000),
    ],
)
def test_maximum_content_length(model, maximum):

    value = "x" * maximum

    record = model(content=value)

    assert record.content == value

    with pytest.raises(ValueError):

        record.content = "x" * (maximum + 1)


@pytest.mark.parametrize(
    "model",
    [ProfessionalMessage, ClientMemory],
)
@pytest.mark.parametrize(
    "value",
    ["", "   ", "\n", None],
)
def test_invalid_content_rejected(model, value):

    with pytest.raises(ValueError):

        model(content=value)


def test_cross_table_ciphertext_rejected():

    identity = uuid.uuid4()

    message = Message(
        id=identity,
        content="Synthetic private message",
    )

    memory = ClientMemory(id=identity)

    memory._encrypted_content = message._encrypted_content

    with pytest.raises(EncryptionError):

        _ = memory.content


def test_ai_empty_content_compatibility():

    record = Message(content="")

    assert record.content == ""


@pytest.mark.parametrize("model", MODELS)
def test_tampered_ciphertext_rejected(model):

    import base64

    record = model(content="Synthetic private content")

    prefix, version, payload = (
        record._encrypted_content.split(":", 2)
    )

    raw = bytearray(
        base64.urlsafe_b64decode(payload)
    )

    raw[-1] ^= 1

    modified = base64.urlsafe_b64encode(raw).decode()

    record._encrypted_content = (
        f"{prefix}:{version}:{modified}"
    )

    with pytest.raises(EncryptionError):

        _ = record.content
