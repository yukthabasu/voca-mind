import uuid

from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.security.encrypted_content import encrypted_content_property


class ClientMemorySettings(Base):
    __tablename__ = "client_memory_settings"

    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )

    enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )

    consent_version: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        default=uuid.uuid4,
        nullable=False,
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class ClientMemory(Base):

    def __init__(self, **kwargs):
        """Bind record identity before encrypting private fields."""

        if "id" in kwargs:
            identity = kwargs.pop("id")
            kwargs = {"id": identity, **kwargs}

        super().__init__(**kwargs)

    __tablename__ = "client_memories"

    __table_args__ = (
        CheckConstraint(
            "category IN ('preference', 'personal_context', "
            "'ongoing_concern', 'goal')",
            name="ck_client_memory_category",
        ),
        CheckConstraint(
            "length(content) >= 49 AND substr(content, 1, 9) = 'vmenc:v1:'",
            name="ck_client_memory_content_length",
        ),
        Index(
            "ix_client_memories_user_created",
            "user_id",
            "created_at",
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

    category: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
    )

    _encrypted_content: Mapped[str] = mapped_column(
        "content",
        Text,
        nullable=False,
    )

    content = encrypted_content_property(
        "client_memories",
        maximum=1000,
        require_nonempty=True,
    )

    consent_version: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
