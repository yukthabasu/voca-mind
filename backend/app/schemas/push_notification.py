"""Validated push notification request and response schemas."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    field_validator,
)


class PushPreferenceUpdate(BaseModel):

    model_config = ConfigDict(extra="forbid")

    enabled: StrictBool
    consent_version: UUID


class PushPreferenceResponse(BaseModel):

    model_config = ConfigDict(from_attributes=True)

    enabled: bool
    consent_version: UUID
    updated_at: datetime


class PushDeviceRegister(BaseModel):

    model_config = ConfigDict(extra="forbid")

    installation_id: UUID

    token: str = Field(
        min_length=20,
        max_length=4096,
        strict=True,
    )

    platform: Literal["android", "ios"]

    consent_version: UUID

    @field_validator("token")
    @classmethod
    def validate_token(cls, value):

        if any(
            char.isspace() or not char.isascii()
            or not char.isprintable()
            for char in value
        ):
            raise ValueError("Invalid device token")

        return value


class PushDeviceResponse(BaseModel):

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    installation_id: UUID
    platform: str
    is_active: bool
    created_at: datetime
    last_seen_at: datetime
