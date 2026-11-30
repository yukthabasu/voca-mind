"""Authenticated push notification management."""

from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    Response,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.notifications import notification_user
from app.database import get_db
from app.models.user import User
from app.schemas.push_notification import (
    PushPreferenceUpdate,
    PushPreferenceResponse,
    PushDeviceRegister,
    PushDeviceResponse,
)
from app.services.push_service import PushService


router = APIRouter(
    prefix="/push",
    tags=["Push notifications"],
)


def private(response: Response):

    response.headers["Cache-Control"] = "no-store"


@router.get(
    "/preferences",
    response_model=PushPreferenceResponse,
)
async def get_preferences(
    response: Response,
    user: User = Depends(notification_user),
    db: AsyncSession = Depends(get_db),
):

    private(response)

    preference = await PushService.lock_preferences(
        db,
        user.id,
    )

    await db.commit()

    return preference


@router.put(
    "/preferences",
    response_model=PushPreferenceResponse,
)
async def update_preferences(
    payload: PushPreferenceUpdate,
    response: Response,
    user: User = Depends(notification_user),
    db: AsyncSession = Depends(get_db),
):

    private(response)

    preference = await PushService.set_preferences(
        db,
        user.id,
        payload.enabled,
        payload.consent_version,
    )

    await db.commit()

    return preference


@router.get(
    "/devices",
    response_model=list[PushDeviceResponse],
)
async def get_devices(
    response: Response,
    user: User = Depends(notification_user),
    db: AsyncSession = Depends(get_db),
):

    private(response)

    return await PushService.list_devices(
        db,
        user.id,
    )


@router.post(
    "/devices",
    response_model=PushDeviceResponse,
)
async def register_device(
    payload: PushDeviceRegister,
    response: Response,
    user: User = Depends(notification_user),
    db: AsyncSession = Depends(get_db),
):

    private(response)

    device = await PushService.register_device(
        db,
        user.id,
        payload,
    )

    await db.commit()

    return device


@router.delete(
    "/devices/{installation_id}",
    status_code=204,
)
async def remove_device(
    installation_id: UUID,
    consent_version: UUID,
    user: User = Depends(notification_user),
    db: AsyncSession = Depends(get_db),
):

    await PushService.remove_device(
        db,
        user.id,
        installation_id,
        consent_version,
    )

    await db.commit()

    return Response(
        status_code=204,
        headers={"Cache-Control": "no-store"},
    )
