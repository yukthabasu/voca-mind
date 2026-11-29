"""Additional PostgreSQL appointment lifecycle race tests."""

import asyncio
from datetime import timedelta

from sqlalchemy import select, func

from app.models.user import User
from app.models.doctor_application import DoctorApplication
from app.models.doctor_assignment import DoctorAssignment
from app.models.appointment import (
    Appointment,
    ProfessionalAvailability,
)
from app.models.notification import Notification

from app.services.appointment_service import AppointmentService
from app.services.appointment_expiration import expire_due_appointments

from scripts.test_appointment_concurrency import (
    Session,
    engine,
    now,
    seed,
    publish,
    book,
    race,
    transition,
    verify_database,
)


async def revoke(data):

    async with Session() as db:

        assignment = await db.scalar(
            select(DoctorAssignment)
            .where(
                DoctorAssignment.id
                == data["assignment1"]
            )
            .with_for_update(key_share=True)
        )

        assert assignment is not None

        assignment.status = "revoked"
        assignment.ended_at = now()

        count = (
            await AppointmentService
            .cancel_assignment_appointments(
                db,
                assignment.id,
            )
        )

        await db.commit()

        return count


async def suspend(data):

    async with Session() as db:

        result = await db.execute(
            select(User, DoctorApplication)
            .join(
                DoctorApplication,
                DoctorApplication.user_id == User.id,
            )
            .where(
                User.id == data["doctor"]
            )
            .with_for_update(key_share=True)
        )

        doctor, application = result.one()

        doctor.account_status = "suspended"
        doctor.is_verified = False

        application.reviewed_at = now()

        count = (
            await AppointmentService
            .cancel_doctor_appointments(
                db,
                doctor.id,
            )
        )

        await db.commit()

        return count


async def verify_no_open_appointments(data):

    async with Session() as db:

        count = await db.scalar(
            select(func.count(Appointment.id))
            .where(
                Appointment.assignment_id
                == data["assignment1"],
                Appointment.status.in_(
                    ("requested", "confirmed")
                ),
            )
        )

        assert count == 0, count


async def verify_cancelled(appointment_id):

    async with Session() as db:

        saved = await db.get(
            Appointment,
            appointment_id,
        )

        assert saved.status == "cancelled"

        assert saved.ended_at is not None


async def test_booking_vs_revocation():

    data = await seed()

    slot = await publish(data)

    booking, revoked = await race(
        lambda: book(data, slot),
        lambda: revoke(data),
    )

    assert booking[0] in (201, 403)

    await verify_no_open_appointments(data)

    if booking[0] == 201:

        await verify_cancelled(booking[1])

    print("PASS 1: Booking versus assignment revocation")


async def test_booking_vs_suspension():

    data = await seed()

    slot = await publish(data)

    booking, suspended = await race(
        lambda: book(data, slot),
        lambda: suspend(data),
    )

    assert booking[0] in (201, 403)

    await verify_no_open_appointments(data)

    async with Session() as db:

        saved_slot = await db.get(
            ProfessionalAvailability,
            slot,
        )

        assert not saved_slot.is_available

    if booking[0] == 201:

        await verify_cancelled(booking[1])

    print("PASS 2: Booking versus professional suspension")


async def test_revocation_vs_suspension():

    data = await seed()

    slot = await publish(data)

    status, appointment_id = await book(
        data,
        slot,
    )

    assert status == 201

    results = await race(
        lambda: revoke(data),
        lambda: suspend(data),
    )

    assert sum(results) == 1

    await verify_cancelled(appointment_id)

    await verify_no_open_appointments(data)

    async with Session() as db:

        notifications = (
            await db.scalars(
                select(Notification)
                .where(
                    Notification.reference_id
                    == appointment_id,
                    Notification.event_type
                    == "appointment_cancelled",
                )
            )
        ).all()

        recipients = [
            n.recipient_id for n in notifications
        ]

        assert len(recipients) == len(
            set(recipients)
        )

        assert data["client1"] in recipients

    print("PASS 3: Revocation versus suspension")


async def test_confirmation_vs_suspension():

    data = await seed()

    slot = await publish(data)

    status, appointment_id = await book(
        data,
        slot,
    )

    assert status == 201

    confirmed, suspended = await race(
        lambda: transition(
            data,
            appointment_id,
            "doctor",
            "confirm",
        ),
        lambda: suspend(data),
    )

    assert confirmed[0] in (200, 403)

    await verify_cancelled(appointment_id)

    await verify_no_open_appointments(data)

    print("PASS 4: Confirmation versus suspension")


async def make_due(slot_id, appointment_id):

    async with Session() as db:

        appointment = await db.get(
            Appointment,
            appointment_id,
        )

        slot = await db.get(
            ProfessionalAvailability,
            slot_id,
        )

        start = (
            now() - timedelta(hours=2)
        ).replace(
            minute=0,
            second=0,
            microsecond=0,
        )

        end = start + timedelta(minutes=30)

        appointment.starts_at = start
        appointment.ends_at = end

        slot.starts_at = start
        slot.ends_at = end

        await db.commit()


async def test_successful_completion():

    data = await seed()

    slot = await publish(data)

    status, appointment_id = await book(
        data,
        slot,
    )

    assert status == 201

    result = await transition(
        data,
        appointment_id,
        "doctor",
        "confirm",
    )

    assert result == (200, "confirmed")

    await make_due(slot, appointment_id)

    result = await transition(
        data,
        appointment_id,
        "doctor",
        "complete",
    )

    assert result == (200, "completed")

    async with Session() as db:

        saved = await db.get(
            Appointment,
            appointment_id,
        )

        assert saved.confirmed_at is not None
        assert saved.ended_at is not None

        count = await db.scalar(
            select(func.count(Notification.id))
            .where(
                Notification.reference_id
                == appointment_id,
                Notification.event_type
                == "appointment_completed",
                Notification.recipient_id
                == data["client1"],
            )
        )

        assert count == 1

    print("PASS 5: Successful appointment completion")


async def test_manual_expiration():

    data = await seed()

    slot = await publish(data)

    status, appointment_id = await book(
        data,
        slot,
    )

    assert status == 201

    await make_due(slot, appointment_id)

    result = await transition(
        data,
        appointment_id,
        "client1",
        "expire",
    )

    assert result == (200, "expired")

    await verify_no_open_appointments(data)

    print("PASS 6: Successful manual expiration")


async def test_expiration_vs_revocation():

    data = await seed()

    slot = await publish(data)

    status, appointment_id = await book(
        data,
        slot,
    )

    assert status == 201

    await make_due(slot, appointment_id)

    async def expire():

        async with Session() as db:

            count = await expire_due_appointments(db)

            await db.commit()

            return count

    await race(
        expire,
        lambda: revoke(data),
    )

    async with Session() as db:

        saved = await db.get(
            Appointment,
            appointment_id,
        )

        assert saved.status in (
            "expired",
            "cancelled",
        )

        notifications = (
            await db.scalars(
                select(Notification)
                .where(
                    Notification.reference_id
                    == appointment_id,
                    Notification.event_type.in_(
                        (
                            "appointment_expired",
                            "appointment_cancelled",
                        )
                    ),
                )
            )
        ).all()

        assert len(notifications) == 2

        assert len({
            n.event_type for n in notifications
        }) == 1

        assert len({
            n.recipient_id for n in notifications
        }) == 2

    print("PASS 7: Expiration versus revocation")


async def main():

    try:

        await verify_database()

        await test_booking_vs_revocation()

        await test_booking_vs_suspension()

        await test_revocation_vs_suspension()

        await test_confirmation_vs_suspension()

        await test_successful_completion()

        await test_manual_expiration()

        await test_expiration_vs_revocation()

        print()
        print("ALL 7 ADDITIONAL LIFECYCLE SCENARIOS PASSED")

    finally:

        await engine.dispose()


if __name__ == "__main__":

    asyncio.run(main())
