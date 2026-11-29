"""Isolated PostgreSQL appointment concurrency integration tests."""

import asyncio
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import HTTPException

from sqlalchemy import select, func, text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import (
    create_async_engine,
    async_sessionmaker,
)

from app.config import settings
import app.models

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


TEST_DATABASE = "voca_mind_appointment_test"

primary_url = make_url(str(settings.DATABASE_URL))

assert primary_url.database == "voca_mind"

test_url = primary_url.set(database=TEST_DATABASE)

assert test_url.database == TEST_DATABASE

engine = create_async_engine(
    test_url,
    echo=False,
    hide_parameters=True,
    pool_pre_ping=True,
    connect_args={
        "server_settings": {
            "statement_timeout": "15000",
            "lock_timeout": "10000",
        }
    },
)

Session = async_sessionmaker(
    engine,
    expire_on_commit=False,
    autoflush=False,
)


def now():
    return datetime.now(timezone.utc)


async def verify_database():

    async with Session() as db:

        name = await db.scalar(
            text("SELECT current_database()")
        )

        assert name == TEST_DATABASE

    print("Isolated database safety check: PASS")


async def seed():

    tag = uuid4().hex

    async with Session() as db:

        doctor = User(
            firebase_uid=f"synthetic-doctor-{tag}",
            display_name="Synthetic Professional",
            role="doctor",
            account_status="active",
            is_verified=True,
        )

        client1 = User(
            firebase_uid=f"synthetic-client1-{tag}",
            display_name="Synthetic Client One",
            role="client",
            account_status="active",
            is_verified=False,
        )

        client2 = User(
            firebase_uid=f"synthetic-client2-{tag}",
            display_name="Synthetic Client Two",
            role="client",
            account_status="active",
            is_verified=False,
        )

        db.add_all([doctor, client1, client2])

        await db.flush()

        application = DoctorApplication(
            user_id=doctor.id,
            registration_number=f"TEST-{tag[:16]}",
            licensing_authority="Synthetic Test Authority",
            specialization="Psychology",
            status="approved",
            reviewed_at=now(),
        )

        db.add(application)

        assignment1 = DoctorAssignment(
            client_id=client1.id,
            doctor_id=doctor.id,
            assigned_by_uid="synthetic-admin",
            status="active",
            consented_at=now(),
        )

        assignment2 = DoctorAssignment(
            client_id=client2.id,
            doctor_id=doctor.id,
            assigned_by_uid="synthetic-admin",
            status="active",
            consented_at=now(),
        )

        db.add_all([assignment1, assignment2])

        await db.commit()

        return {
            "doctor": doctor.id,
            "client1": client1.id,
            "client2": client2.id,
            "assignment1": assignment1.id,
            "assignment2": assignment2.id,
        }


async def publish(data, offset=2):

    start = (
        now() + timedelta(days=offset)
    ).replace(
        minute=0,
        second=0,
        microsecond=0,
    )

    async with Session() as db:

        slot = await AppointmentService.publish_slot(
            db,
            data["doctor"],
            start,
        )

        await db.commit()

        return slot.id


async def book(data, slot_id, client=1):

    async with Session() as db:

        try:

            appointment = await AppointmentService.book(
                db=db,
                client_id=data[f"client{client}"],
                assignment_id=data[f"assignment{client}"],
                slot_id=slot_id,
                consent=True,
                consultation_mode="messaging",
            )

            await db.commit()

            return 201, appointment.id

        except HTTPException as exc:

            await db.rollback()

            return exc.status_code, None


async def transition(
    data,
    appointment_id,
    actor,
    action,
):

    async with Session() as db:

        try:

            appointment = await AppointmentService.transition(
                db=db,
                appointment_id=appointment_id,
                actor_id=data[actor],
                action=action,
            )

            await db.commit()

            return 200, appointment.status

        except HTTPException as exc:

            await db.rollback()

            return exc.status_code, None


async def withdraw(data, slot_id):

    async with Session() as db:

        try:

            await AppointmentService.withdraw_slot(
                db,
                data["doctor"],
                slot_id,
            )

            await db.commit()

            return 200

        except HTTPException as exc:

            await db.rollback()

            return exc.status_code


async def race(*operations):

    gate = asyncio.Event()

    async def runner(operation):

        await gate.wait()

        return await operation()

    tasks = [
        asyncio.create_task(runner(operation))
        for operation in operations
    ]

    await asyncio.sleep(0)

    gate.set()

    return await asyncio.wait_for(
        asyncio.gather(*tasks),
        timeout=35,
    )


async def verify_single_booking(slot_id):

    async with Session() as db:

        count = await db.scalar(
            select(func.count(Appointment.id))
            .where(
                Appointment.slot_id == slot_id,
                Appointment.status.in_(
                    ("requested", "confirmed")
                ),
            )
        )

        assert count == 1, count


async def test_same_client_double_booking():

    data = await seed()

    slot = await publish(data)

    results = await race(
        lambda: book(data, slot),
        lambda: book(data, slot),
    )

    assert sorted(
        result[0] for result in results
    ) == [201, 409], results

    await verify_single_booking(slot)

    print("PASS 1: Same-client double booking")


async def test_two_clients_same_slot():

    data = await seed()

    slot = await publish(data)

    results = await race(
        lambda: book(data, slot, 1),
        lambda: book(data, slot, 2),
    )

    assert sorted(
        result[0] for result in results
    ) == [201, 409], results

    await verify_single_booking(slot)

    print("PASS 2: Different clients competing for one slot")


async def test_booking_and_withdrawal():

    data = await seed()

    slot = await publish(data)

    booking, withdrawal = await race(
        lambda: book(data, slot),
        lambda: withdraw(data, slot),
    )

    assert (
        booking[0], withdrawal
    ) in (
        (201, 409),
        (409, 200),
    ), (booking, withdrawal)

    async with Session() as db:

        saved_slot = await db.get(
            ProfessionalAvailability,
            slot,
        )

        count = await db.scalar(
            select(func.count(Appointment.id))
            .where(Appointment.slot_id == slot)
        )

        if booking[0] == 201:

            assert saved_slot.is_available
            assert count == 1

        else:

            assert not saved_slot.is_available
            assert count == 0

    print("PASS 3: Booking versus slot withdrawal")


async def test_duplicate_confirmation():

    data = await seed()

    slot = await publish(data)

    status, appointment_id = await book(data, slot)

    assert status == 201

    results = await race(
        lambda: transition(
            data,
            appointment_id,
            "doctor",
            "confirm",
        ),
        lambda: transition(
            data,
            appointment_id,
            "doctor",
            "confirm",
        ),
    )

    assert sorted(
        result[0] for result in results
    ) == [200, 409], results

    async with Session() as db:

        count = await db.scalar(
            select(func.count(Notification.id))
            .where(
                Notification.reference_id == appointment_id,
                Notification.event_type
                == "appointment_confirmed",
            )
        )

        assert count == 1

    print("PASS 4: Duplicate confirmation prevention")


async def test_confirmation_and_cancellation():

    data = await seed()

    slot = await publish(data)

    status, appointment_id = await book(data, slot)

    assert status == 201

    confirmed, cancelled = await race(
        lambda: transition(
            data,
            appointment_id,
            "doctor",
            "confirm",
        ),
        lambda: transition(
            data,
            appointment_id,
            "client1",
            "cancel",
        ),
    )

    assert cancelled[0] == 200

    assert confirmed[0] in (200, 409)

    async with Session() as db:

        saved = await db.get(
            Appointment,
            appointment_id,
        )

        assert saved.status == "cancelled"

    print("PASS 5: Confirmation versus cancellation")


async def test_concurrent_expiration():

    data = await seed()

    slot = await publish(data)

    status, appointment_id = await book(data, slot)

    assert status == 201

    async with Session() as db:

        saved = await db.get(
            Appointment,
            appointment_id,
        )

        saved_slot = await db.get(
            ProfessionalAvailability,
            slot,
        )

        start = (
            now() - timedelta(hours=2)
        ).replace(
            minute=0,
            second=0,
            microsecond=0,
        )

        end = start + timedelta(minutes=30)

        saved.starts_at = start
        saved.ends_at = end

        saved_slot.starts_at = start
        saved_slot.ends_at = end

        await db.commit()

    async def expire():

        async with Session() as db:

            count = await expire_due_appointments(db)

            await db.commit()

            return count

    results = await race(expire, expire)

    assert sorted(results) == [0, 1], results

    async with Session() as db:

        saved = await db.get(
            Appointment,
            appointment_id,
        )

        assert saved.status == "expired"

        notifications = (
            await db.scalars(
                select(Notification).where(
                    Notification.reference_id == appointment_id,
                    Notification.event_type
                    == "appointment_expired",
                )
            )
        ).all()

        assert len(notifications) == 2

        assert {
            n.recipient_id for n in notifications
        } == {
            data["client1"],
            data["doctor"],
        }

    print("PASS 6: Concurrent expiration workers")


async def test_parallel_independent_bookings():

    data1 = await seed()

    data2 = await seed()

    slot1 = await publish(data1)

    slot2 = await publish(data2)

    results = await race(
        lambda: book(data1, slot1),
        lambda: book(data2, slot2),
    )

    assert [
        result[0] for result in results
    ] == [201, 201], results

    print("PASS 7: Independent bookings succeed concurrently")


async def test_repeated_booking_races():

    for index in range(10):

        data = await seed()

        slot = await publish(data)

        results = await race(
            lambda: book(data, slot, 1),
            lambda: book(data, slot, 2),
        )

        assert sorted(
            result[0] for result in results
        ) == [201, 409], results

        await verify_single_booking(slot)

        print(f"  Stress iteration {index + 1}/10: PASS")

    print("PASS 8: Repeated concurrent booking stress test")


async def main():

    try:

        await verify_database()

        await test_same_client_double_booking()

        await test_two_clients_same_slot()

        await test_booking_and_withdrawal()

        await test_duplicate_confirmation()

        await test_confirmation_and_cancellation()

        await test_concurrent_expiration()

        await test_parallel_independent_bookings()

        await test_repeated_booking_races()

        print()
        print("ALL 8 POSTGRESQL CONCURRENCY SCENARIOS PASSED")

    finally:

        await engine.dispose()


if __name__ == "__main__":

    asyncio.run(main())
