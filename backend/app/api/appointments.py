"""Authenticated professional appointment scheduling endpoints."""

from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Response,
)

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import (
    require_role,
    require_verified_doctor,
)
from app.auth.admin import get_admin_uids
from app.database import get_db

from app.models.user import User
from app.models.appointment import (
    Appointment,
    ProfessionalAvailability,
)

from app.schemas.appointment import (
    AppointmentCreate,
    AppointmentResponse,
    AvailabilityCreate,
    AvailabilityResponse,
)

from app.services.appointment_service import (
    AppointmentService,
    OPEN_STATUSES,
)


router = APIRouter(
    prefix="/appointments",
    tags=["Appointments"],
)

get_client = require_role(["client"])


def private_response(response: Response):
    response.headers["Cache-Control"] = "no-store"


def reject_admin_account(user: User):
    if user.firebase_uid in get_admin_uids():
        raise HTTPException(403, "Account is not eligible")


async def appointment_client(
    user: User = Depends(get_client),
) -> User:

    reject_admin_account(user)

    return user


async def appointment_doctor(
    user: User = Depends(require_verified_doctor()),
) -> User:

    reject_admin_account(user)

    return user


@router.post(
    "/availability",
    response_model=AvailabilityResponse,
    status_code=201,
)
async def publish_availability(
    payload: AvailabilityCreate,
    response: Response,
    doctor: User = Depends(appointment_doctor),
    db: AsyncSession = Depends(get_db),
):

    slot = await AppointmentService.publish_slot(
        db,
        doctor.id,
        payload.starts_at,
    )

    await db.commit()
    await db.refresh(slot)

    private_response(response)

    return slot


@router.get(
    "/availability/doctor",
    response_model=list[AvailabilityResponse],
)
async def list_doctor_availability(
    response: Response,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    doctor: User = Depends(appointment_doctor),
    db: AsyncSession = Depends(get_db),
):

    await AppointmentService.eligible_doctor(
        db,
        doctor.id,
    )

    slots = (
        await db.scalars(
            select(ProfessionalAvailability)
            .where(
                ProfessionalAvailability.doctor_id
                == doctor.id,
                ProfessionalAvailability.starts_at
                > datetime.now(timezone.utc),
            )
            .order_by(
                ProfessionalAvailability.starts_at,
                ProfessionalAvailability.id,
            )
            .limit(limit)
            .offset(offset)
        )
    ).all()

    private_response(response)

    return slots


@router.get(
    "/availability/client/{assignment_id}",
    response_model=list[AvailabilityResponse],
)
async def list_client_availability(
    assignment_id: UUID,
    response: Response,
    limit: int = Query(100, ge=1, le=200),
    offset: int = Query(0, ge=0),
    client: User = Depends(appointment_client),
    db: AsyncSession = Depends(get_db),
):

    assignment = await AppointmentService.authorize_assignment(
        db,
        assignment_id,
        client.id,
    )

    if assignment.client_id != client.id:
        raise HTTPException(404, "Assignment not found")

    booked = (
        select(Appointment.id)
        .where(
            Appointment.status.in_(OPEN_STATUSES),
            Appointment.slot_id
            == ProfessionalAvailability.id,
        )
        .exists()
    )

    slots = (
        await db.scalars(
            select(ProfessionalAvailability)
            .where(
                ProfessionalAvailability.doctor_id
                == assignment.doctor_id,
                ProfessionalAvailability.is_available.is_(True),
                ProfessionalAvailability.starts_at
                > datetime.now(timezone.utc),
                ~booked,
            )
            .order_by(
                ProfessionalAvailability.starts_at,
                ProfessionalAvailability.id,
            )
            .limit(limit)
            .offset(offset)
        )
    ).all()

    private_response(response)

    return slots


@router.delete(
    "/availability/{slot_id}",
    response_model=AvailabilityResponse,
)
async def withdraw_availability(
    slot_id: UUID,
    response: Response,
    doctor: User = Depends(appointment_doctor),
    db: AsyncSession = Depends(get_db),
):

    slot = await AppointmentService.withdraw_slot(
        db,
        doctor.id,
        slot_id,
    )

    await db.commit()
    await db.refresh(slot)

    private_response(response)

    return slot


@router.post(
    "/book",
    response_model=AppointmentResponse,
    status_code=201,
)
async def book_appointment(
    payload: AppointmentCreate,
    response: Response,
    client: User = Depends(appointment_client),
    db: AsyncSession = Depends(get_db),
):

    appointment = await AppointmentService.book(
        db=db,
        client_id=client.id,
        assignment_id=payload.assignment_id,
        slot_id=payload.slot_id,
        consent=payload.consent,
        consultation_mode=payload.consultation_mode,
    )

    await db.commit()
    await db.refresh(appointment)

    private_response(response)

    return appointment


@router.get(
    "/client",
    response_model=list[AppointmentResponse],
)
async def list_client_appointments(
    response: Response,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    client: User = Depends(appointment_client),
    db: AsyncSession = Depends(get_db),
):

    appointments = (
        await db.scalars(
            select(Appointment)
            .where(
                Appointment.client_id == client.id,
            )
            .order_by(
                Appointment.starts_at.desc(),
                Appointment.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
    ).all()

    private_response(response)

    return appointments


@router.get(
    "/doctor",
    response_model=list[AppointmentResponse],
)
async def list_doctor_appointments(
    response: Response,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    doctor: User = Depends(appointment_doctor),
    db: AsyncSession = Depends(get_db),
):

    appointments = (
        await db.scalars(
            select(Appointment)
            .where(
                Appointment.doctor_id == doctor.id,
            )
            .order_by(
                Appointment.starts_at.desc(),
                Appointment.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
    ).all()

    private_response(response)

    return appointments


async def change_appointment(
    db,
    appointment_id,
    actor_id,
    action,
    response,
):

    appointment = await AppointmentService.transition(
        db=db,
        appointment_id=appointment_id,
        actor_id=actor_id,
        action=action,
    )

    await db.commit()
    await db.refresh(appointment)

    private_response(response)

    return appointment


@router.post(
    "/{appointment_id}/doctor/{action}",
    response_model=AppointmentResponse,
)
async def doctor_appointment_action(
    appointment_id: UUID,
    action: Literal[
        "confirm",
        "reject",
        "cancel",
        "complete",
        "expire",
    ],
    response: Response,
    doctor: User = Depends(appointment_doctor),
    db: AsyncSession = Depends(get_db),
):

    return await change_appointment(
        db,
        appointment_id,
        doctor.id,
        action,
        response,
    )


@router.post(
    "/{appointment_id}/client/{action}",
    response_model=AppointmentResponse,
)
async def client_appointment_action(
    appointment_id: UUID,
    action: Literal["cancel", "expire"],
    response: Response,
    client: User = Depends(appointment_client),
    db: AsyncSession = Depends(get_db),
):

    return await change_appointment(
        db,
        appointment_id,
        client.id,
        action,
        response,
    )
