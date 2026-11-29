from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from fastapi import HTTPException
from pydantic import ValidationError

from app.schemas.appointment import (
    AppointmentCreate,
    AvailabilityCreate,
)

from app.services.appointment_service import (
    AppointmentService,
    as_utc,
    validate_slot_start,
)


def future_slot(days=1):
    return (
        datetime.now(timezone.utc)
        + timedelta(days=days)
    ).replace(
        minute=0,
        second=0,
        microsecond=0,
    )


def test_valid_future_slot():
    value = future_slot()

    assert validate_slot_start(value) == value


def test_half_hour_slot():
    value = future_slot().replace(minute=30)

    assert validate_slot_start(value) == value


def test_naive_time_rejected():
    with pytest.raises(HTTPException):
        validate_slot_start(
            future_slot().replace(tzinfo=None)
        )


def test_past_time_rejected():
    with pytest.raises(HTTPException):
        validate_slot_start(future_slot(-1))


def test_booking_horizon():
    with pytest.raises(HTTPException):
        validate_slot_start(future_slot(91))


@pytest.mark.parametrize(
    "changes",
    [
        {"minute": 15},
        {"minute": 45},
        {"second": 1},
        {"microsecond": 1},
    ],
)
def test_unaligned_time_rejected(changes):
    with pytest.raises(HTTPException):
        validate_slot_start(
            future_slot().replace(**changes)
        )


def test_timezone_normalization():
    utc = future_slot()

    ist = utc.astimezone(
        timezone(timedelta(hours=5, minutes=30))
    )

    assert validate_slot_start(ist) == utc


def test_sqlite_utc_conversion():
    utc = future_slot()

    assert as_utc(
        utc.replace(tzinfo=None)
    ) == utc


def test_valid_availability_schema():
    value = future_slot()

    payload = AvailabilityCreate(starts_at=value)

    assert payload.starts_at == value


def test_availability_rejects_naive_timestamp():
    with pytest.raises(ValidationError):
        AvailabilityCreate(
            starts_at=future_slot().replace(tzinfo=None)
        )


def test_availability_rejects_extra_fields():
    with pytest.raises(ValidationError):
        AvailabilityCreate(
            starts_at=future_slot(),
            doctor_id=uuid4(),
        )


def test_explicit_booking_consent():
    payload = AppointmentCreate(
        assignment_id=uuid4(),
        slot_id=uuid4(),
        consent=True,
    )

    assert payload.consent is True
    assert payload.consultation_mode == "messaging"


@pytest.mark.parametrize(
    "consent",
    [False, None, "true", 1],
)
def test_invalid_consent(consent):
    with pytest.raises(ValidationError):
        AppointmentCreate(
            assignment_id=uuid4(),
            slot_id=uuid4(),
            consent=consent,
        )


def test_unavailable_video_mode():
    with pytest.raises(ValidationError):
        AppointmentCreate(
            assignment_id=uuid4(),
            slot_id=uuid4(),
            consent=True,
            consultation_mode="video",
        )


def test_booking_rejects_forged_client_id():
    with pytest.raises(ValidationError):
        AppointmentCreate(
            assignment_id=uuid4(),
            slot_id=uuid4(),
            consent=True,
            client_id=uuid4(),
        )


def test_booking_rejects_forged_doctor_id():
    with pytest.raises(ValidationError):
        AppointmentCreate(
            assignment_id=uuid4(),
            slot_id=uuid4(),
            consent=True,
            doctor_id=uuid4(),
        )


def test_booking_rejects_forged_status():
    with pytest.raises(ValidationError):
        AppointmentCreate(
            assignment_id=uuid4(),
            slot_id=uuid4(),
            consent=True,
            status="confirmed",
        )


@pytest.mark.asyncio
async def test_service_requires_explicit_consent():
    with pytest.raises(HTTPException) as error:
        await AppointmentService.book(
            db=None,
            client_id=uuid4(),
            assignment_id=uuid4(),
            slot_id=uuid4(),
            consent=False,
        )

    assert error.value.status_code == 422


@pytest.mark.asyncio
async def test_service_rejects_unavailable_video():
    with pytest.raises(HTTPException) as error:
        await AppointmentService.book(
            db=None,
            client_id=uuid4(),
            assignment_id=uuid4(),
            slot_id=uuid4(),
            consent=True,
            consultation_mode="video",
        )

    assert error.value.status_code == 400
