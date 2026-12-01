import uuid

from datetime import date, datetime

import pytest

from app.models.user import User
from app.models.guardian_wellbeing import GuardianWellbeing
from app.security.encryption import EncryptionError


def test_display_name_round_trip():

    user = User(display_name="Synthetic Person")

    assert user.display_name == "Synthetic Person"

    assert user._encrypted_display_name.startswith("vmenc:v1:")

    assert "Synthetic Person" not in user._encrypted_display_name


def test_date_of_birth_round_trip():

    value = date(2003, 1, 15)

    user = User(date_of_birth=value)

    assert user.date_of_birth == value

    assert user._encrypted_date_of_birth.startswith("vmenc:v1:")


def test_nullable_identity_fields():

    user = User(
        display_name=None,
        date_of_birth=None,
    )

    assert user.display_name is None

    assert user.date_of_birth is None


def test_identity_fields_share_record_identity():

    user = User(
        display_name="Synthetic Person",
        date_of_birth=date(2003, 1, 15),
    )

    identity = user.id

    user.display_name = "Updated Person"

    assert user.id == identity

    assert user.date_of_birth == date(2003, 1, 15)


def test_display_name_cross_record_rejected():

    first = User(display_name="Synthetic Person")

    second = User(display_name="Synthetic Person")

    second._encrypted_display_name = first._encrypted_display_name

    with pytest.raises(EncryptionError):

        _ = second.display_name


def test_date_cross_record_rejected():

    first = User(date_of_birth=date(2003, 1, 15))

    second = User(date_of_birth=date(2003, 1, 15))

    second._encrypted_date_of_birth = first._encrypted_date_of_birth

    with pytest.raises(EncryptionError):

        _ = second.date_of_birth


def test_cross_field_ciphertext_rejected():

    user = User(
        display_name="Synthetic Person",
        date_of_birth=date(2003, 1, 15),
    )

    user._encrypted_display_name = user._encrypted_date_of_birth

    with pytest.raises(EncryptionError):

        _ = user.display_name


def test_unicode_display_name():

    value = "ಪರೀಕ್ಷೆ 😊"

    user = User(display_name=value)

    assert user.display_name == value


def test_display_name_length_limit():

    user = User(display_name="x" * 150)

    assert len(user.display_name) == 150

    with pytest.raises(ValueError):

        user.display_name = "x" * 151


@pytest.mark.parametrize(
    "value",
    ["2003-01-15", 2003, datetime(2003, 1, 15)],
)
def test_invalid_date_type(value):

    with pytest.raises(ValueError):

        User(date_of_birth=value)


def test_identity_fields_can_be_cleared():

    user = User(
        display_name="Synthetic Person",
        date_of_birth=date(2003, 1, 15),
    )

    user.display_name = None

    user.date_of_birth = None

    assert user._encrypted_display_name is None

    assert user._encrypted_date_of_birth is None


@pytest.mark.parametrize(
    "value",
    ["doing_well", "managing", "would_like_support"],
)
def test_wellbeing_round_trip(value):

    update = GuardianWellbeing(
        authorization_id=uuid.uuid4(),
        wellbeing=value,
    )

    assert update.wellbeing == value

    assert update._encrypted_wellbeing.startswith("vmenc:v1:")


@pytest.mark.parametrize(
    "value",
    ["invalid", "", None, 123],
)
def test_invalid_wellbeing_rejected(value):

    with pytest.raises(ValueError):

        GuardianWellbeing(
            authorization_id=uuid.uuid4(),
            wellbeing=value,
        )


def test_wellbeing_cross_authorization_rejected():

    first = GuardianWellbeing(
        authorization_id=uuid.uuid4(),
        wellbeing="managing",
    )

    second = GuardianWellbeing(
        authorization_id=uuid.uuid4(),
        wellbeing="doing_well",
    )

    second._encrypted_wellbeing = first._encrypted_wellbeing

    with pytest.raises(EncryptionError):

        _ = second.wellbeing


def test_wellbeing_replacement():

    update = GuardianWellbeing(
        authorization_id=uuid.uuid4(),
        wellbeing="managing",
    )

    before = update._encrypted_wellbeing

    update.wellbeing = "doing_well"

    assert update.wellbeing == "doing_well"

    assert update._encrypted_wellbeing != before


def test_wellbeing_requires_authorization_identity():

    with pytest.raises(EncryptionError):

        GuardianWellbeing(wellbeing="managing")
