import uuid

import pytest

from app.models.doctor_review import DoctorReview
from app.models.doctor_application import DoctorApplication
from app.security.encryption import EncryptionError


FIELDS = [
    (DoctorReview, "reason"),
    (DoctorApplication, "registration_number"),
    (DoctorApplication, "licensing_authority"),
    (DoctorApplication, "specialization"),
]


@pytest.mark.parametrize("model,field", FIELDS)
def test_private_field_round_trip(model, field):

    value = "Synthetic private information"

    record = model(**{field: value})

    encrypted = getattr(record, f"_encrypted_{field}")

    assert record.id is not None

    assert getattr(record, field) == value

    assert encrypted.startswith("vmenc:v1:")

    assert value not in encrypted


@pytest.mark.parametrize("model,field", FIELDS)
def test_private_field_replacement(model, field):

    record = model(**{field: "Original synthetic value"})

    identity = record.id

    setattr(record, field, "Updated synthetic value")

    assert record.id == identity

    assert getattr(record, field) == "Updated synthetic value"


@pytest.mark.parametrize("model,field", FIELDS)
def test_randomized_field_encryption(model, field):

    record = model(**{field: "Synthetic value"})

    before = getattr(record, f"_encrypted_{field}")

    setattr(record, field, "Synthetic value")

    after = getattr(record, f"_encrypted_{field}")

    assert before != after


@pytest.mark.parametrize("model,field", FIELDS)
def test_cross_record_field_rejected(model, field):

    first = model(**{field: "Synthetic value"})

    second = model(**{field: "Synthetic value"})

    setattr(
        second,
        f"_encrypted_{field}",
        getattr(first, f"_encrypted_{field}"),
    )

    with pytest.raises(EncryptionError):

        getattr(second, field)


@pytest.mark.parametrize("model,field", FIELDS)
def test_plaintext_field_rejected(model, field):

    record = model(id=uuid.uuid4())

    setattr(
        record,
        f"_encrypted_{field}",
        "Unexpected plaintext",
    )

    with pytest.raises(EncryptionError):

        getattr(record, field)


@pytest.mark.parametrize(
    "field,maximum",
    [
        ("registration_number", 100),
        ("licensing_authority", 150),
        ("specialization", 150),
    ],
)
def test_field_length_validation(field, maximum):

    record = DoctorApplication(
        **{field: "x" * maximum}
    )

    assert len(getattr(record, field)) == maximum

    with pytest.raises(ValueError):

        setattr(record, field, "x" * (maximum + 1))


def test_cross_field_ciphertext_rejected():

    record = DoctorApplication(
        registration_number="Synthetic registration",
        licensing_authority="Synthetic authority",
        specialization="Synthetic specialization",
    )

    record._encrypted_specialization = (
        record._encrypted_registration_number
    )

    with pytest.raises(EncryptionError):

        _ = record.specialization


def test_multiple_encrypted_fields_share_identity():

    record = DoctorApplication(
        registration_number="Synthetic registration",
        licensing_authority="Synthetic authority",
        specialization="Synthetic specialization",
    )

    assert record.registration_number == "Synthetic registration"

    assert record.licensing_authority == "Synthetic authority"

    assert record.specialization == "Synthetic specialization"


@pytest.mark.parametrize("model,field", FIELDS)
def test_null_field_rejected(model, field):

    with pytest.raises(ValueError):

        model(**{field: None})
