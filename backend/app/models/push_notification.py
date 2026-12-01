"""Consent-based push notification infrastructure."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.security.encryption import get_data_cipher


def utc_now():
    return datetime.now(timezone.utc)


class PushPreference(Base):

    __tablename__ = "push_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )

    enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        server_default=text("false"),
        nullable=False,
    )

    consent_version: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        default=uuid.uuid4,
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )


class PushDevice(Base):


    def __init__(self, **kwargs):
        """Bind record identity before encrypting private fields."""

        if "id" in kwargs:
            identity = kwargs.pop("id")
            kwargs = {"id": identity, **kwargs}

        super().__init__(**kwargs)

    __tablename__ = "push_devices"

    __table_args__ = (
        UniqueConstraint(
            "token_hash",
            name="uq_push_device_token_hash",
        ),
        CheckConstraint(
            "platform IN ('android', 'ios')",
            name="ck_push_device_platform",
        ),
        CheckConstraint(
            "length(token_hash) = 64",
            name="ck_push_device_token_hash_length",
        ),
        Index(
            "ix_push_device_user_active",
            "user_id",
            "is_active",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )

    installation_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        unique=True,
        nullable=False,
    )

    _encrypted_token: Mapped[str] = mapped_column(
        "token",
        Text,
        nullable=False,
    )

    @property
    def token(self) -> str:
        if self.id is None:
            raise ValueError("Device identity unavailable.")

        return get_data_cipher().decrypt(
            self._encrypted_token,
            context=f"push_devices:{self.id}:token",
        )

    @token.setter
    def token(self, value: str) -> None:
        if (
            not isinstance(value, str)
            or not 20 <= len(value) <= 4096
            or not value.isascii()
            or any(ord(char) < 33 or ord(char) > 126 for char in value)
        ):
            raise ValueError("Invalid notification token.")

        if self.id is None:
            self.id = uuid.uuid4()

        self._encrypted_token = get_data_cipher().encrypt(
            value,
            context=f"push_devices:{self.id}:token",
        )

    token_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )

    platform: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
    )

    consent_version: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=False,
    )

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        server_default=text("true"),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )

    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )


class PushDelivery(Base):

    __tablename__ = "push_deliveries"

    __table_args__ = (
        UniqueConstraint(
            "notification_id",
            "device_id",
            name="uq_push_delivery_notification_device",
        ),
        CheckConstraint(
            "status IN ("
            "'pending', 'processing', 'sent', "
            "'failed', 'cancelled'"
            ")",
            name="ck_push_delivery_status",
        ),
        CheckConstraint(
            "attempt_count >= 0 AND attempt_count <= 5",
            name="ck_push_delivery_attempt_count",
        ),
        Index(
            "ix_push_delivery_pending",
            "status",
            "next_attempt_at",
        ),
        Index(
            "ix_push_delivery_device",
            "device_id",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    notification_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey(
            "notifications.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    device_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey(
            "push_devices.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    consent_version: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        default="pending",
        server_default=text("'pending'"),
        nullable=False,
    )

    attempt_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        server_default=text("0"),
        nullable=False,
    )

    next_attempt_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    lease_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=True,
    )

    lease_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )

    sent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    last_error_code: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )
