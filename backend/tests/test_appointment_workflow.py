from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.main import app
from app.models.user import User
from app.models.doctor_application import DoctorApplication
from app.models.doctor_assignment import DoctorAssignment


BASE = "/api/v1/appointments"


def now():
    return datetime.now(timezone.utc)


def future_slot():
    return (
        now() + timedelta(days=2)
    ).replace(
        minute=0,
        second=0,
        microsecond=0,
    )


@pytest.fixture
async def workflow(
    request,
    auth_client_user1,
    auth_client_user2,
):
    plugin = request.config.pluginmanager.get_plugin(
        str(request.config.rootpath / "tests" / "conftest.py")
    )

    assert plugin is not None

    session_factory = plugin.TestAsyncSessionLocal

    doctor_uid = "uid-appointment-doctor"

    async with session_factory() as db:

        client = await db.scalar(
            select(User).where(
                User.firebase_uid == "uid-user-1-token"
            )
        )

        assert client is not None

        doctor = User(
            firebase_uid=doctor_uid,
            display_name="Synthetic Appointment Professional",
            role="doctor",
            account_status="active",
            is_verified=True,
        )

        db.add(doctor)

        await db.flush()

        application = DoctorApplication(
            user_id=doctor.id,
            registration_number="TEST-APPOINTMENT-001",
            licensing_authority="Synthetic Test Authority",
            specialization="Psychology",
            status="approved",
            reviewed_at=now(),
        )

        db.add(application)

        assignment = DoctorAssignment(
            client_id=client.id,
            doctor_id=doctor.id,
            assigned_by_uid="uid-test-admin",
            status="active",
            consented_at=now(),
        )

        db.add(assignment)

        await db.flush()

        assignment_id = str(assignment.id)
        doctor_id = str(doctor.id)
        client_id = str(client.id)

        await db.commit()

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={
            "Authorization": f"Bearer {doctor_uid}"
        },
    ) as doctor_client:

        yield {
            "client": auth_client_user1,
            "other_client": auth_client_user2,
            "doctor": doctor_client,
            "assignment_id": assignment_id,
            "doctor_id": doctor_id,
            "client_id": client_id,
            "session_factory": session_factory,
        }


async def publish(workflow, starts_at=None):

    response = await workflow["doctor"].post(
        BASE + "/availability",
        json={
            "starts_at": (
                starts_at or future_slot()
            ).isoformat()
        },
    )

    assert response.status_code == 201, response.text

    return response.json()


async def book(workflow, slot_id):

    response = await workflow["client"].post(
        BASE + "/book",
        json={
            "assignment_id": workflow["assignment_id"],
            "slot_id": slot_id,
            "consent": True,
        },
    )

    assert response.status_code == 201, response.text

    return response.json()


async def action(workflow, appointment_id, role, name):

    return await workflow[role].post(
        BASE + f"/{appointment_id}/{role}/{name}"
    )


@pytest.mark.asyncio
async def test_professional_publishes_slot(workflow):

    slot = await publish(workflow)

    assert slot["doctor_id"] == workflow["doctor_id"]
    assert slot["is_available"] is True

    start = datetime.fromisoformat(slot["starts_at"])
    end = datetime.fromisoformat(slot["ends_at"])

    assert end - start == timedelta(minutes=30)


@pytest.mark.asyncio
async def test_doctor_lists_own_availability(workflow):

    slot = await publish(workflow)

    response = await workflow["doctor"].get(
        BASE + "/availability/doctor"
    )

    assert response.status_code == 200

    assert slot["id"] in {
        item["id"] for item in response.json()
    }


@pytest.mark.asyncio
async def test_client_lists_assigned_doctor_slots(workflow):

    slot = await publish(workflow)

    response = await workflow["client"].get(
        BASE + "/availability/client/"
        + workflow["assignment_id"]
    )

    assert response.status_code == 200

    assert slot["id"] in {
        item["id"] for item in response.json()
    }


@pytest.mark.asyncio
async def test_duplicate_availability_rejected(workflow):

    start = future_slot()

    await publish(workflow, start)

    response = await workflow["doctor"].post(
        BASE + "/availability",
        json={"starts_at": start.isoformat()},
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_client_books_appointment(workflow):

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    assert appointment["status"] == "requested"
    assert appointment["client_id"] == workflow["client_id"]
    assert appointment["doctor_id"] == workflow["doctor_id"]
    assert appointment["consented_at"] is not None
    assert appointment["confirmed_at"] is None
    assert appointment["consultation_mode"] == "messaging"


@pytest.mark.asyncio
async def test_duplicate_booking_rejected(workflow):

    slot = await publish(workflow)

    await book(workflow, slot["id"])

    response = await workflow["client"].post(
        BASE + "/book",
        json={
            "assignment_id": workflow["assignment_id"],
            "slot_id": slot["id"],
            "consent": True,
        },
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_booked_slot_hidden_from_client(workflow):

    slot = await publish(workflow)

    await book(workflow, slot["id"])

    response = await workflow["client"].get(
        BASE + "/availability/client/"
        + workflow["assignment_id"]
    )

    assert response.status_code == 200

    assert slot["id"] not in {
        item["id"] for item in response.json()
    }


@pytest.mark.asyncio
async def test_doctor_confirms_appointment(workflow):

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    response = await action(
        workflow,
        appointment["id"],
        "doctor",
        "confirm",
    )

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "confirmed"
    assert response.json()["confirmed_at"] is not None


@pytest.mark.asyncio
async def test_duplicate_confirmation_rejected(workflow):

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    first = await action(
        workflow, appointment["id"], "doctor", "confirm"
    )

    assert first.status_code == 200

    second = await action(
        workflow, appointment["id"], "doctor", "confirm"
    )

    assert second.status_code == 409


@pytest.mark.asyncio
async def test_client_cancels_requested_appointment(workflow):

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    response = await action(
        workflow, appointment["id"], "client", "cancel"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"
    assert response.json()["ended_at"] is not None


@pytest.mark.asyncio
async def test_client_cancels_confirmed_appointment(workflow):

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    response = await action(
        workflow, appointment["id"], "doctor", "confirm"
    )

    assert response.status_code == 200

    response = await action(
        workflow, appointment["id"], "client", "cancel"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "cancelled"


@pytest.mark.asyncio
async def test_doctor_rejects_appointment(workflow):

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    response = await action(
        workflow, appointment["id"], "doctor", "reject"
    )

    assert response.status_code == 200
    assert response.json()["status"] == "rejected"


@pytest.mark.asyncio
async def test_cancelled_slot_can_be_booked_again(workflow):

    slot = await publish(workflow)

    first = await book(workflow, slot["id"])

    response = await action(
        workflow, first["id"], "client", "cancel"
    )

    assert response.status_code == 200

    second = await book(workflow, slot["id"])

    assert second["id"] != first["id"]
    assert second["status"] == "requested"


@pytest.mark.asyncio
async def test_booked_slot_cannot_be_withdrawn(workflow):

    slot = await publish(workflow)

    await book(workflow, slot["id"])

    response = await workflow["doctor"].delete(
        BASE + "/availability/" + slot["id"]
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_withdrawn_slot_cannot_be_booked(workflow):

    slot = await publish(workflow)

    response = await workflow["doctor"].delete(
        BASE + "/availability/" + slot["id"]
    )

    assert response.status_code == 200
    assert response.json()["is_available"] is False

    response = await workflow["client"].post(
        BASE + "/book",
        json={
            "assignment_id": workflow["assignment_id"],
            "slot_id": slot["id"],
            "consent": True,
        },
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_withdrawn_slot_can_be_republished(workflow):

    start = future_slot()

    slot = await publish(workflow, start)

    response = await workflow["doctor"].delete(
        BASE + "/availability/" + slot["id"]
    )

    assert response.status_code == 200

    republished = await publish(workflow, start)

    assert republished["id"] == slot["id"]
    assert republished["is_available"] is True


@pytest.mark.asyncio
async def test_other_client_cannot_view_availability(workflow):

    await publish(workflow)

    response = await workflow["other_client"].get(
        BASE + "/availability/client/"
        + workflow["assignment_id"]
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_other_client_cannot_book_assignment(workflow):

    slot = await publish(workflow)

    response = await workflow["other_client"].post(
        BASE + "/book",
        json={
            "assignment_id": workflow["assignment_id"],
            "slot_id": slot["id"],
            "consent": True,
        },
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_other_client_cannot_cancel_appointment(workflow):

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    response = await workflow["other_client"].post(
        BASE + "/" + appointment["id"] + "/client/cancel"
    )

    assert response.status_code == 404


@pytest.mark.asyncio
async def test_appointment_history_is_private(workflow):

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    client_history = await workflow["client"].get(
        BASE + "/client"
    )

    doctor_history = await workflow["doctor"].get(
        BASE + "/doctor"
    )

    other_history = await workflow["other_client"].get(
        BASE + "/client"
    )

    assert client_history.status_code == 200
    assert doctor_history.status_code == 200
    assert other_history.status_code == 200

    assert appointment["id"] in {
        item["id"] for item in client_history.json()
    }

    assert appointment["id"] in {
        item["id"] for item in doctor_history.json()
    }

    assert other_history.json() == []


@pytest.mark.asyncio
async def test_early_completion_rejected(workflow):

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    response = await action(
        workflow, appointment["id"], "doctor", "confirm"
    )

    assert response.status_code == 200

    response = await action(
        workflow, appointment["id"], "doctor", "complete"
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_early_expiration_rejected(workflow):

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    response = await action(
        workflow, appointment["id"], "client", "expire"
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_closed_appointment_cannot_be_confirmed(workflow):

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    response = await action(
        workflow, appointment["id"], "client", "cancel"
    )

    assert response.status_code == 200

    response = await action(
        workflow, appointment["id"], "doctor", "confirm"
    )

    assert response.status_code == 409


@pytest.mark.asyncio
async def test_suspended_professional_cannot_publish(workflow):

    async with workflow["session_factory"]() as db:

        doctor = await db.get(
            User, UUID(workflow["doctor_id"])
        )

        doctor.account_status = "suspended"

        await db.commit()

    response = await workflow["doctor"].post(
        BASE + "/availability",
        json={"starts_at": future_slot().isoformat()},
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_unverified_professional_cannot_publish(workflow):

    async with workflow["session_factory"]() as db:

        doctor = await db.get(
            User, UUID(workflow["doctor_id"])
        )

        doctor.is_verified = False

        await db.commit()

    response = await workflow["doctor"].post(
        BASE + "/availability",
        json={"starts_at": future_slot().isoformat()},
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_revoked_assignment_cannot_book(workflow):

    slot = await publish(workflow)

    async with workflow["session_factory"]() as db:

        assignment = await db.get(
            DoctorAssignment,
            UUID(workflow["assignment_id"]),
        )

        assignment.status = "revoked"
        assignment.ended_at = now()

        await db.commit()

    response = await workflow["client"].post(
        BASE + "/book",
        json={
            "assignment_id": workflow["assignment_id"],
            "slot_id": slot["id"],
            "consent": True,
        },
    )

    assert response.status_code == 403


@pytest.mark.asyncio
async def test_booking_creates_private_notification(workflow):

    from app.models.notification import Notification

    slot = await publish(workflow)
    appointment = await book(workflow, slot["id"])

    async with workflow["session_factory"]() as db:

        notifications = (
            await db.scalars(
                select(Notification).where(
                    Notification.reference_id
                    == UUID(appointment["id"])
                )
            )
        ).all()

        assert len(notifications) == 1

        notification = notifications[0]

        assert notification.event_type == "appointment_requested"
        assert str(notification.recipient_id) == workflow["doctor_id"]


@pytest.mark.asyncio
async def test_confirmation_notifies_client(workflow):

    from app.models.notification import Notification

    slot = await publish(workflow)
    appointment = await book(workflow, slot["id"])

    response = await action(
        workflow, appointment["id"], "doctor", "confirm"
    )

    assert response.status_code == 200, response.text

    async with workflow["session_factory"]() as db:

        notification = await db.scalar(
            select(Notification).where(
                Notification.reference_id
                == UUID(appointment["id"]),
                Notification.event_type
                == "appointment_confirmed",
            )
        )

        assert notification is not None
        assert str(notification.recipient_id) == workflow["client_id"]


@pytest.mark.asyncio
async def test_client_cancellation_notifies_doctor(workflow):

    from app.models.notification import Notification

    slot = await publish(workflow)
    appointment = await book(workflow, slot["id"])

    response = await action(
        workflow, appointment["id"], "client", "cancel"
    )

    assert response.status_code == 200, response.text

    async with workflow["session_factory"]() as db:

        notification = await db.scalar(
            select(Notification).where(
                Notification.reference_id
                == UUID(appointment["id"]),
                Notification.event_type
                == "appointment_cancelled",
            )
        )

        assert notification is not None
        assert str(notification.recipient_id) == workflow["doctor_id"]


@pytest.mark.asyncio
async def test_assignment_revocation_cancels_appointments(workflow):

    from app.models.appointment import Appointment
    from app.models.notification import Notification

    slot = await publish(workflow)
    appointment = await book(workflow, slot["id"])

    response = await workflow["client"].post(
        "/api/v1/assignments/"
        + workflow["assignment_id"]
        + "/revoke"
    )

    assert response.status_code == 200, response.text

    async with workflow["session_factory"]() as db:

        saved = await db.get(
            Appointment, UUID(appointment["id"])
        )

        assert saved.status == "cancelled"
        assert saved.ended_at is not None

        notifications = (
            await db.scalars(
                select(Notification).where(
                    Notification.reference_id == saved.id,
                    Notification.event_type
                    == "appointment_cancelled",
                )
            )
        ).all()

        assert {
            str(item.recipient_id)
            for item in notifications
        } == {
            workflow["client_id"],
            workflow["doctor_id"],
        }


@pytest.mark.asyncio
async def test_assignment_completion_cancels_appointments(workflow):

    from app.models.appointment import Appointment

    slot = await publish(workflow)
    appointment = await book(workflow, slot["id"])

    response = await action(
        workflow, appointment["id"], "doctor", "confirm"
    )

    assert response.status_code == 200

    response = await workflow["doctor"].post(
        "/api/v1/assignments/"
        + workflow["assignment_id"]
        + "/complete"
    )

    assert response.status_code == 200, response.text

    async with workflow["session_factory"]() as db:

        saved = await db.get(
            Appointment, UUID(appointment["id"])
        )

        assert saved.status == "cancelled"
        assert saved.ended_at is not None


@pytest.mark.asyncio
async def test_suspension_cancels_and_withdraws_slots(
    workflow,
    monkeypatch,
):

    from app.config import settings
    from app.models.appointment import (
        Appointment,
        ProfessionalAvailability,
    )

    monkeypatch.setattr(
        settings,
        "PLATFORM_ADMIN_UIDS",
        "uid-appointment-test-admin",
    )

    slot = await publish(workflow)
    appointment = await book(workflow, slot["id"])

    spare_slot = await publish(
        workflow,
        future_slot() + timedelta(hours=1),
    )

    async with workflow["session_factory"]() as db:

        application = await db.scalar(
            select(DoctorApplication).where(
                DoctorApplication.user_id
                == UUID(workflow["doctor_id"])
            )
        )

        application_id = str(application.id)

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={
            "Authorization":
            "Bearer uid-appointment-test-admin"
        },
    ) as admin:

        response = await admin.post(
            "/api/v1/admin/doctor-applications/"
            + application_id
            + "/suspend",
            json={
                "reason": "Synthetic lifecycle suspension test"
            },
        )

    assert response.status_code == 200, response.text

    async with workflow["session_factory"]() as db:

        saved = await db.get(
            Appointment, UUID(appointment["id"])
        )

        assert saved.status == "cancelled"
        assert saved.ended_at is not None

        for slot_id in (slot["id"], spare_slot["id"]):

            availability = await db.get(
                ProfessionalAvailability,
                UUID(slot_id),
            )

            assert availability.is_available is False


@pytest.mark.asyncio
async def test_closed_appointments_preserved_on_revocation(workflow):

    from app.models.appointment import Appointment

    slot = await publish(workflow)
    appointment = await book(workflow, slot["id"])

    response = await action(
        workflow, appointment["id"], "doctor", "reject"
    )

    assert response.status_code == 200

    response = await workflow["client"].post(
        "/api/v1/assignments/"
        + workflow["assignment_id"]
        + "/revoke"
    )

    assert response.status_code == 200

    async with workflow["session_factory"]() as db:

        saved = await db.get(
            Appointment, UUID(appointment["id"])
        )

        assert saved.status == "rejected"


@pytest.mark.asyncio
async def test_duplicate_booking_does_not_duplicate_notification(workflow):

    from app.models.notification import Notification

    slot = await publish(workflow)
    appointment = await book(workflow, slot["id"])

    response = await workflow["client"].post(
        BASE + "/book",
        json={
            "assignment_id": workflow["assignment_id"],
            "slot_id": slot["id"],
            "consent": True,
        },
    )

    assert response.status_code == 409

    async with workflow["session_factory"]() as db:

        notifications = (
            await db.scalars(
                select(Notification).where(
                    Notification.reference_id
                    == UUID(appointment["id"]),
                    Notification.event_type
                    == "appointment_requested",
                )
            )
        ).all()

        assert len(notifications) == 1


async def make_appointment_due(
    workflow,
    appointment_id,
):

    from app.models.appointment import Appointment

    async with workflow["session_factory"]() as db:

        appointment = await db.get(
            Appointment,
            UUID(appointment_id),
        )

        assert appointment is not None

        appointment.starts_at = now() - timedelta(
            minutes=60
        )

        appointment.ends_at = now() - timedelta(
            minutes=30
        )

        await db.commit()


@pytest.mark.asyncio
async def test_worker_expires_due_appointment(workflow):

    from app.models.appointment import Appointment
    from app.services.appointment_expiration import (
        expire_due_appointments,
    )

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    await make_appointment_due(
        workflow,
        appointment["id"],
    )

    async with workflow["session_factory"]() as db:

        count = await expire_due_appointments(db)

        assert count == 1

        await db.commit()

    async with workflow["session_factory"]() as db:

        saved = await db.get(
            Appointment,
            UUID(appointment["id"]),
        )

        assert saved.status == "expired"
        assert saved.ended_at is not None


@pytest.mark.asyncio
async def test_worker_preserves_future_requests(workflow):

    from app.models.appointment import Appointment
    from app.services.appointment_expiration import (
        expire_due_appointments,
    )

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    async with workflow["session_factory"]() as db:

        assert await expire_due_appointments(db) == 0

        saved = await db.get(
            Appointment,
            UUID(appointment["id"]),
        )

        assert saved.status == "requested"


@pytest.mark.asyncio
async def test_worker_preserves_confirmed_appointments(
    workflow,
):

    from app.models.appointment import Appointment
    from app.services.appointment_expiration import (
        expire_due_appointments,
    )

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    response = await action(
        workflow,
        appointment["id"],
        "doctor",
        "confirm",
    )

    assert response.status_code == 200

    await make_appointment_due(
        workflow,
        appointment["id"],
    )

    async with workflow["session_factory"]() as db:

        assert await expire_due_appointments(db) == 0

        saved = await db.get(
            Appointment,
            UUID(appointment["id"]),
        )

        assert saved.status == "confirmed"


@pytest.mark.asyncio
async def test_worker_notifies_both_participants_once(
    workflow,
):

    from app.models.notification import Notification
    from app.services.appointment_expiration import (
        expire_due_appointments,
    )

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    await make_appointment_due(
        workflow,
        appointment["id"],
    )

    async with workflow["session_factory"]() as db:

        assert await expire_due_appointments(db) == 1

        await db.commit()

    async with workflow["session_factory"]() as db:

        assert await expire_due_appointments(db) == 0

        await db.commit()

        notifications = (
            await db.scalars(
                select(Notification).where(
                    Notification.reference_id
                    == UUID(appointment["id"]),
                    Notification.event_type
                    == "appointment_expired",
                )
            )
        ).all()

        assert len(notifications) == 2

        assert {
            str(n.recipient_id)
            for n in notifications
        } == {
            workflow["client_id"],
            workflow["doctor_id"],
        }


@pytest.mark.asyncio
async def test_worker_preserves_cancelled_appointments(
    workflow,
):

    from app.models.appointment import Appointment
    from app.services.appointment_expiration import (
        expire_due_appointments,
    )

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    response = await action(
        workflow,
        appointment["id"],
        "client",
        "cancel",
    )

    assert response.status_code == 200

    await make_appointment_due(
        workflow,
        appointment["id"],
    )

    async with workflow["session_factory"]() as db:

        assert await expire_due_appointments(db) == 0

        saved = await db.get(
            Appointment,
            UUID(appointment["id"]),
        )

        assert saved.status == "cancelled"


@pytest.mark.asyncio
async def test_expiration_transaction_rollback(workflow):

    from app.models.appointment import Appointment
    from app.models.notification import Notification
    from app.services.appointment_expiration import (
        expire_due_appointments,
    )

    slot = await publish(workflow)

    appointment = await book(workflow, slot["id"])

    await make_appointment_due(
        workflow,
        appointment["id"],
    )

    async with workflow["session_factory"]() as db:

        assert await expire_due_appointments(db) == 1

        await db.rollback()

    async with workflow["session_factory"]() as db:

        saved = await db.get(
            Appointment,
            UUID(appointment["id"]),
        )

        assert saved.status == "requested"

        notifications = (
            await db.scalars(
                select(Notification).where(
                    Notification.reference_id
                    == UUID(appointment["id"]),
                    Notification.event_type
                    == "appointment_expired",
                )
            )
        ).all()

        assert notifications == []
