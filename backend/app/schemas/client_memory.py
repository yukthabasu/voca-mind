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


MemoryCategory = Literal[
    "preference",
    "personal_context",
    "ongoing_concern",
    "goal",
]


class MemorySettingsResponse(BaseModel):
    enabled: bool
    consent_version: UUID
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MemorySettingsUpdate(BaseModel):
    enabled: StrictBool
    consent_version: UUID

    model_config = ConfigDict(extra="forbid")


class MemoryCreate(BaseModel):
    category: MemoryCategory
    content: str = Field(min_length=1, max_length=1000)
    consent: StrictBool
    consent_version: UUID

    model_config = ConfigDict(extra="forbid")

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Memory cannot be empty")

        return value

    @field_validator("consent")
    @classmethod
    def validate_consent(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError("Explicit consent is required")

        return value


class MemoryResponse(BaseModel):
    id: UUID
    category: MemoryCategory
    content: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
