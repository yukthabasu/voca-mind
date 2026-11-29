"""Consent-based professional appointment scheduling."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


def utc_now():
    return datetime.now(timezone.utc)


class ProfessionalAvailability(Base):
    """Fixed-duration appointment slots published by professionals."""

    __tablename__ = "professional_availability"

    __table_args__ = (
        UniqueConstraint(
            "doctor_id",
            "starts_at",
            name="uq_professional_availability_start",
        ),
        CheckConstraint(
            "ends_at > starts_at",
            name="ck_availability_time_order",
        ),
        Index(
            "ix_availability_doctor_start",
            "doctor_id",
            "starts_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    doctor_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )

    starts_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    ends_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    is_available: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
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


class Appointment(Base):
    """Private appointment belonging to a consented assignment."""

    __tablename__ = "appointments"

    __table_args__ = (
        CheckConstraint(
            "client_id <> doctor_id",
            name="ck_appointment_distinct_users",
        ),
        CheckConstraint(
            "status IN ("
            "'requested', 'confirmed', 'rejected', "
            "'cancelled', 'completed', 'expired'"
            ")",
            name="ck_appointment_status",
        ),
        CheckConstraint(
            "ends_at > starts_at",
            name="ck_appointment_time_order",
        ),
        CheckConstraint(
            "status NOT IN ('confirmed', 'completed') "
            "OR confirmed_at IS NOT NULL",
            name="ck_appointment_confirmation",
        ),
        CheckConstraint(
            "status NOT IN ("
            "'rejected', 'cancelled', 'completed', 'expired'"
            ") OR ended_at IS NOT NULL",
            name="ck_appointment_ended",
        ),
        CheckConstraint(
            "consultation_mode IN ('messaging', 'video')",
            name="ck_appointment_consultation_mode",
        ),
        Index(
            "uq_appointment_open_slot",
            "slot_id",
            unique=True,
            postgresql_where=text(
                "status IN ('requested', 'confirmed')"
            ),
            sqlite_where=text(
                "status IN ('requested', 'confirmed')"
            ),
        ),
        Index(
            "uq_appointment_client_start",
            "client_id",
            "starts_at",
            unique=True,
            postgresql_where=text(
                "status IN ('requested', 'confirmed')"
            ),
            sqlite_where=text(
                "status IN ('requested', 'confirmed')"
            ),
        ),
        Index(
            "uq_appointment_doctor_start",
            "doctor_id",
            "starts_at",
            unique=True,
            postgresql_where=text(
                "status IN ('requested', 'confirmed')"
            ),
            sqlite_where=text(
                "status IN ('requested', 'confirmed')"
            ),
        ),
        Index(
            "ix_appointment_assignment_start",
            "assignment_id",
            "starts_at",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    assignment_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey(
            "doctor_assignments.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    slot_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey(
            "professional_availability.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    client_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    doctor_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )

    starts_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    ends_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="requested",
        server_default="requested",
    )

    consultation_mode: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="messaging",
        server_default="messaging",
    )

    consented_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    confirmed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    ended_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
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
