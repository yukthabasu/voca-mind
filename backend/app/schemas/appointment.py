from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    StrictBool,
    field_validator,
)


AppointmentStatus = Literal[
    "requested",
    "confirmed",
    "rejected",
    "cancelled",
    "completed",
    "expired",
]


class AvailabilityCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    starts_at: datetime

    @field_validator("starts_at")
    @classmethod
    def validate_start(cls, value):
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("Timezone is required")

        value = value.astimezone(timezone.utc)

        if (
            value.minute not in (0, 30)
            or value.second != 0
            or value.microsecond != 0
        ):
            raise ValueError(
                "Appointments must start on a 30-minute boundary"
            )

        return value



class UTCResponseModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    @field_validator("*", mode="after")
    @classmethod
    def normalize_datetime(cls, value):
        if isinstance(value, datetime):
            if value.tzinfo is None:
                return value.replace(tzinfo=timezone.utc)

            return value.astimezone(timezone.utc)

        return value


class AvailabilityResponse(UTCResponseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    doctor_id: UUID
    starts_at: datetime
    ends_at: datetime
    is_available: bool
    created_at: datetime
    updated_at: datetime


class AppointmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    assignment_id: UUID
    slot_id: UUID
    consent: StrictBool
    consultation_mode: Literal["messaging"] = "messaging"

    @field_validator("consent")
    @classmethod
    def require_consent(cls, value):
        if value is not True:
            raise ValueError("Explicit booking consent is required")

        return value


class AppointmentResponse(UTCResponseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    assignment_id: UUID
    slot_id: UUID
    client_id: UUID
    doctor_id: UUID
    starts_at: datetime
    ends_at: datetime
    status: AppointmentStatus
    consultation_mode: Literal["messaging", "video"]
    consented_at: datetime
    confirmed_at: datetime | None
    ended_at: datetime | None
    created_at: datetime
    updated_at: datetime
