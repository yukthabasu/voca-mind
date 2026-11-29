"""Automatic expiration of unconfirmed appointments."""

import asyncio
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal
from app.logger import logger
from app.models.appointment import Appointment
from app.services.notification_service import create_notification


EXPIRATION_INTERVAL_SECONDS = 60
EXPIRATION_BATCH_SIZE = 100


async def expire_due_appointments(
    db: AsyncSession,
    *,
    batch_size: int = EXPIRATION_BATCH_SIZE,
) -> int:

    if not 1 <= batch_size <= 500:
        raise ValueError("Invalid expiration batch size")

    now = datetime.now(timezone.utc)

    appointments = (
        await db.scalars(
            select(Appointment)
            .where(
                Appointment.status == "requested",
                Appointment.starts_at <= now,
            )
            .order_by(
                Appointment.starts_at,
                Appointment.id,
            )
            .limit(batch_size)
            .with_for_update(
                skip_locked=True,
                key_share=True,
            )
            .execution_options(
                populate_existing=True
            )
        )
    ).all()

    for appointment in appointments:

        appointment.status = "expired"
        appointment.ended_at = now

        for recipient_id in (
            appointment.client_id,
            appointment.doctor_id,
        ):

            await create_notification(
                db,
                recipient_id=recipient_id,
                event_type="appointment_expired",
                reference_id=appointment.id,
            )

    await db.flush()

    return len(appointments)


async def run_expiration_cycle() -> int:

    async with AsyncSessionLocal() as db:

        async with db.begin():

            count = await expire_due_appointments(db)

    return count


async def appointment_expiration_worker():

    logger.info("Appointment expiration worker started.")

    try:

        while True:

            try:

                count = await run_expiration_cycle()

                if count:
                    logger.info(
                        f"Expired appointments: {count}"
                    )

            except asyncio.CancelledError:
                raise

            except Exception as exc:

                logger.warning(
                    "Appointment expiration cycle failed: "
                    f"{type(exc).__name__}"
                )

            await asyncio.sleep(
                EXPIRATION_INTERVAL_SECONDS
            )

    finally:

        logger.info(
            "Appointment expiration worker stopped."
        )
