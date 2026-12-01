
"""Professional verification applications for Voca Mind."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.security.encrypted_field import encrypted_field_property


class DoctorApplication(Base):
    """Stores professional credentials pending platform review."""

    def __init__(self, **kwargs):
        """Bind record identity before encrypting private fields."""

        if "id" in kwargs:
            identity = kwargs.pop("id")
            kwargs = {"id": identity, **kwargs}

        super().__init__(**kwargs)


    __tablename__ = "doctor_applications"

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            name="uq_doctor_applications_user_id",
        ),
        CheckConstraint(
            "status IN ('pending', 'approved', 'rejected')",
            name="ck_doctor_applications_status",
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
        index=True,
    )

    _encrypted_registration_number: Mapped[str] = mapped_column(
        "registration_number",
        Text,
        nullable=False,
    )

    registration_number = encrypted_field_property(
        "doctor_applications",
        "registration_number",
        maximum=100,
    )

    _encrypted_licensing_authority: Mapped[str] = mapped_column(
        "licensing_authority",
        Text,
        nullable=False,
    )

    licensing_authority = encrypted_field_property(
        "doctor_applications",
        "licensing_authority",
        maximum=150,
    )

    _encrypted_specialization: Mapped[str] = mapped_column(
        "specialization",
        Text,
        nullable=False,
    )

    specialization = encrypted_field_property(
        "doctor_applications",
        "specialization",
        maximum=150,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="pending",
        server_default="pending",
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    reviewed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
