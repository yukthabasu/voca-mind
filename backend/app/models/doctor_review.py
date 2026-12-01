"""Professional verification audit records."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.security.encrypted_field import encrypted_field_property


class DoctorReview(Base):
    """Records administrator decisions on professional applications."""

    def __init__(self, **kwargs):
        """Bind record identity before encrypting private fields."""

        if "id" in kwargs:
            identity = kwargs.pop("id")
            kwargs = {"id": identity, **kwargs}

        super().__init__(**kwargs)


    __tablename__ = "doctor_reviews"

    __table_args__ = (
        CheckConstraint(
            "decision IN ('approved', 'rejected', 'suspended')",
            name="ck_doctor_reviews_decision",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    application_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("doctor_applications.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    reviewer_uid: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
    )

    decision: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    previous_status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )

    _encrypted_reason: Mapped[str] = mapped_column(
        "reason",
        Text,
        nullable=False,
    )

    reason = encrypted_field_property(
        "doctor_reviews",
        "reason",
        maximum=None,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
