"""Private, consent-controlled appointment scheduling."""

from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.exc import IntegrityError

from app.models.appointment import (
    Appointment,
    ProfessionalAvailability,
)
from app.models.doctor_assignment import DoctorAssignment
from app.models.doctor_application import DoctorApplication
from app.models.user import User
from app.auth.admin import get_admin_uids
from app.services.notification_service import create_notification


OPEN_STATUSES = ("requested", "confirmed")

SLOT_DURATION = timedelta(minutes=30)
BOOKING_HORIZON = timedelta(days=90)


def utc_now():
    return datetime.now(timezone.utc)


def as_utc(value: datetime) -> datetime:
    # SQLite may return stored UTC timestamps without tzinfo.
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)

    return value.astimezone(timezone.utc)


def validate_slot_start(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise HTTPException(422, "Timezone is required")

    value = value.astimezone(timezone.utc)
    now = utc_now()

    if (
        value.minute not in (0, 30)
        or value.second != 0
        or value.microsecond != 0
    ):
        raise HTTPException(
            422,
            "Start time must align with a 30-minute boundary",
        )

    if value <= now:
        raise HTTPException(400, "Appointment must be in the future")

    if value > now + BOOKING_HORIZON:
        raise HTTPException(
            400,
            "Appointments may be scheduled up to 90 days ahead",
        )

    return value


class AppointmentService:

    @staticmethod
    async def lock_user(
        db: AsyncSession,
        user_id: UUID,
    ) -> User:

        user = await db.scalar(
            select(User)
            .where(User.id == user_id)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )

        if user is None or user.account_status != "active":
            raise HTTPException(403, "Account is unavailable")

        if user.firebase_uid in get_admin_uids():
            raise HTTPException(403, "Account is not eligible")

        return user

    @classmethod
    async def eligible_doctor(
        cls,
        db: AsyncSession,
        doctor_id: UUID,
    ) -> User:

        doctor = await db.scalar(
            select(User)
            .join(
                DoctorApplication,
                DoctorApplication.user_id == User.id,
            )
            .where(
                User.id == doctor_id,
                User.role == "doctor",
                User.account_status == "active",
                User.is_verified.is_(True),
                DoctorApplication.status == "approved",
                DoctorApplication.reviewed_at.is_not(None),
            )
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )

        if doctor is None:
            raise HTTPException(
                403, "Verified professional required"
            )

        if doctor.firebase_uid in get_admin_uids():
            raise HTTPException(
                403, "Account is not eligible"
            )

        return doctor

    @classmethod
    async def authorize_assignment(
        cls,
        db: AsyncSession,
        assignment_id: UUID,
        actor_id: UUID,
    ) -> DoctorAssignment:

        assignment = await db.scalar(
            select(DoctorAssignment)
            .where(DoctorAssignment.id == assignment_id)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )

        if assignment is None:
            raise HTTPException(404, "Assignment not found")

        if actor_id not in (
            assignment.client_id,
            assignment.doctor_id,
        ):
            raise HTTPException(404, "Assignment not found")

        if (
            assignment.status != "active"
            or assignment.consented_at is None
            or assignment.ended_at is not None
        ):
            raise HTTPException(403, "Active consented assignment required")

        client = await cls.lock_user(
            db,
            assignment.client_id,
        )

        if client.role != "client":
            raise HTTPException(403, "Client account required")

        await cls.eligible_doctor(
            db,
            assignment.doctor_id,
        )

        return assignment

    @staticmethod
    async def flush_or_conflict(db: AsyncSession):
        try:
            await db.flush()

        except IntegrityError:
            await db.rollback()

            raise HTTPException(
                409,
                "Scheduling conflict. Refresh and try again.",
            )

    @classmethod
    async def publish_slot(
        cls,
        db: AsyncSession,
        doctor_id: UUID,
        starts_at: datetime,
    ) -> ProfessionalAvailability:

        starts_at = validate_slot_start(starts_at)

        await cls.eligible_doctor(db, doctor_id)

        starts_at = validate_slot_start(starts_at)

        ends_at = starts_at + SLOT_DURATION

        existing = await db.scalar(
            select(ProfessionalAvailability)
            .where(
                ProfessionalAvailability.doctor_id == doctor_id,
                ProfessionalAvailability.starts_at == starts_at,
            )
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )

        if existing is not None:

            if existing.is_available:
                raise HTTPException(409, "Slot already exists")

            if as_utc(existing.ends_at) != ends_at:
                raise HTTPException(409, "Existing slot is invalid")

            existing.is_available = True

            await cls.flush_or_conflict(db)

            return existing

        overlap = await db.scalar(
            select(ProfessionalAvailability.id)
            .where(
                ProfessionalAvailability.doctor_id == doctor_id,
                ProfessionalAvailability.starts_at < ends_at,
                ProfessionalAvailability.ends_at > starts_at,
            )
            .limit(1)
        )

        if overlap is not None:
            raise HTTPException(409, "Overlapping availability slot")

        slot = ProfessionalAvailability(
            doctor_id=doctor_id,
            starts_at=starts_at,
            ends_at=ends_at,
            is_available=True,
        )

        db.add(slot)

        await cls.flush_or_conflict(db)

        return slot

    @classmethod
    async def withdraw_slot(
        cls,
        db: AsyncSession,
        doctor_id: UUID,
        slot_id: UUID,
    ) -> ProfessionalAvailability:

        await cls.eligible_doctor(db, doctor_id)

        slot = await db.scalar(
            select(ProfessionalAvailability)
            .where(
                ProfessionalAvailability.id == slot_id,
                ProfessionalAvailability.doctor_id == doctor_id,
            )
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )

        if slot is None:
            raise HTTPException(404, "Availability slot not found")

        booked = await db.scalar(
            select(Appointment.id)
            .where(
                Appointment.slot_id == slot_id,
                Appointment.status.in_(OPEN_STATUSES),
            )
            .limit(1)
        )

        if booked is not None:
            raise HTTPException(
                409,
                "Resolve the existing appointment first",
            )

        slot.is_available = False

        await cls.flush_or_conflict(db)

        return slot

    @classmethod
    async def book(
        cls,
        db: AsyncSession,
        client_id: UUID,
        assignment_id: UUID,
        slot_id: UUID,
        consent: bool,
        consultation_mode: str = "messaging",
    ) -> Appointment:

        if consent is not True:
            raise HTTPException(422, "Explicit consent is required")

        if consultation_mode != "messaging":
            raise HTTPException(
                400,
                "Consultation mode is not available",
            )

        assignment = await cls.authorize_assignment(
            db,
            assignment_id,
            client_id,
        )

        if assignment.client_id != client_id:
            raise HTTPException(403, "Client booking required")

        slot = await db.scalar(
            select(ProfessionalAvailability)
            .where(
                ProfessionalAvailability.id == slot_id,
                ProfessionalAvailability.doctor_id
                == assignment.doctor_id,
            )
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )

        if slot is None:
            raise HTTPException(404, "Availability slot not found")

        if not slot.is_available:
            raise HTTPException(409, "Slot is unavailable")

        starts_at = validate_slot_start(
            as_utc(slot.starts_at)
        )

        ends_at = as_utc(slot.ends_at)

        if ends_at != starts_at + SLOT_DURATION:
            raise HTTPException(409, "Invalid slot duration")

        conflict = await db.scalar(
            select(Appointment.id)
            .where(
                Appointment.status.in_(OPEN_STATUSES),
                Appointment.starts_at < ends_at,
                Appointment.ends_at > starts_at,
                or_(
                    Appointment.slot_id == slot_id,
                    Appointment.client_id == client_id,
                    Appointment.doctor_id == assignment.doctor_id,
                ),
            )
            .limit(1)
        )

        if conflict is not None:
            raise HTTPException(409, "Appointment conflict")

        appointment = Appointment(
            assignment_id=assignment.id,
            slot_id=slot.id,
            client_id=client_id,
            doctor_id=assignment.doctor_id,
            starts_at=starts_at,
            ends_at=ends_at,
            status="requested",
            consultation_mode=consultation_mode,
            consented_at=utc_now(),
        )

        db.add(appointment)

        await cls.flush_or_conflict(db)

        await create_notification(
            db,
            recipient_id=appointment.doctor_id,
            event_type="appointment_requested",
            reference_id=appointment.id,
        )

        return appointment

    @classmethod
    async def transition(
        cls,
        db: AsyncSession,
        appointment_id: UUID,
        actor_id: UUID,
        action: str,
    ) -> Appointment:

        initial = await db.scalar(
            select(Appointment)
            .where(
                Appointment.id == appointment_id,
                or_(
                    Appointment.client_id == actor_id,
                    Appointment.doctor_id == actor_id,
                ),
            )
        )

        if initial is None:
            raise HTTPException(404, "Appointment not found")

        assignment = await cls.authorize_assignment(
            db,
            initial.assignment_id,
            actor_id,
        )

        appointment = await db.scalar(
            select(Appointment)
            .where(Appointment.id == appointment_id)
            .with_for_update(key_share=True)
            .execution_options(populate_existing=True)
        )

        if (
            appointment is None
            or appointment.assignment_id != assignment.id
            or appointment.client_id != assignment.client_id
            or appointment.doctor_id != assignment.doctor_id
        ):
            raise HTTPException(409, "Appointment is inconsistent")

        is_doctor = actor_id == appointment.doctor_id
        now = utc_now()

        starts_at = as_utc(appointment.starts_at)
        ends_at = as_utc(appointment.ends_at)

        if action == "confirm":

            if not is_doctor:
                raise HTTPException(403, "Professional action required")

            if appointment.status != "requested":
                raise HTTPException(409, "Appointment is not pending")

            if starts_at <= now:
                raise HTTPException(409, "Appointment has already started")

            appointment.status = "confirmed"
            appointment.confirmed_at = now

        elif action == "reject":

            if not is_doctor:
                raise HTTPException(403, "Professional action required")

            if appointment.status != "requested":
                raise HTTPException(409, "Appointment is not pending")

            appointment.status = "rejected"
            appointment.ended_at = now

        elif action == "cancel":

            if appointment.status not in OPEN_STATUSES:
                raise HTTPException(409, "Appointment is already closed")

            appointment.status = "cancelled"
            appointment.ended_at = now

        elif action == "complete":

            if not is_doctor:
                raise HTTPException(403, "Professional action required")

            if appointment.status != "confirmed":
                raise HTTPException(409, "Confirmed appointment required")

            if now < ends_at:
                raise HTTPException(
                    409,
                    "Appointment has not ended",
                )

            appointment.status = "completed"
            appointment.ended_at = now

        elif action == "expire":

            if appointment.status != "requested":
                raise HTTPException(409, "Pending appointment required")

            if now < starts_at:
                raise HTTPException(409, "Appointment has not expired")

            appointment.status = "expired"
            appointment.ended_at = now

        else:
            raise HTTPException(400, "Unsupported appointment action")

        await cls.flush_or_conflict(db)

        recipient_id = (
            appointment.client_id
            if is_doctor
            else appointment.doctor_id
        )

        await create_notification(
            db,
            recipient_id=recipient_id,
            event_type=f"appointment_{appointment.status}",
            reference_id=appointment.id,
        )

        return appointment

    @staticmethod
    async def cancel_assignment_appointments(
        db: AsyncSession,
        assignment_id: UUID,
    ) -> int:

        # Caller must already hold the assignment lock.
        appointments = (
            await db.scalars(
                select(Appointment)
                .where(
                    Appointment.assignment_id == assignment_id,
                    Appointment.status.in_(OPEN_STATUSES),
                )
                .with_for_update(key_share=True)
                .execution_options(populate_existing=True)
            )
        ).all()

        now = utc_now()

        for appointment in appointments:
            appointment.status = "cancelled"
            appointment.ended_at = now

            for recipient_id in (
                appointment.client_id,
                appointment.doctor_id,
            ):
                await create_notification(
                    db,
                    recipient_id=recipient_id,
                    event_type="appointment_cancelled",
                    reference_id=appointment.id,
                )

        await db.flush()

        return len(appointments)

    @staticmethod
    async def cancel_doctor_appointments(
        db: AsyncSession,
        doctor_id: UUID,
    ) -> int:

        # Caller holds the professional account/application lock.
        # Do not acquire assignment locks from this operation.

        appointments = (
            await db.scalars(
                select(Appointment)
                .where(
                    Appointment.doctor_id == doctor_id,
                    Appointment.status.in_(OPEN_STATUSES),
                )
                .order_by(Appointment.id)
                .with_for_update(key_share=True)
                .execution_options(populate_existing=True)
            )
        ).all()

        now = utc_now()

        for appointment in appointments:
            appointment.status = "cancelled"
            appointment.ended_at = now

            await create_notification(
                db,
                recipient_id=appointment.client_id,
                event_type="appointment_cancelled",
                reference_id=appointment.id,
            )

        slots = (
            await db.scalars(
                select(ProfessionalAvailability)
                .where(
                    ProfessionalAvailability.doctor_id
                    == doctor_id,
                    ProfessionalAvailability.is_available.is_(True),
                )
                .with_for_update(key_share=True)
                .execution_options(populate_existing=True)
            )
        ).all()

        for slot in slots:
            slot.is_available = False

        await db.flush()

        return len(appointments)
