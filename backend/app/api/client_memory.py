from uuid import UUID

from fastapi import (
    APIRouter,
    Depends,
    Response,
    Query,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_role
from app.auth.admin import get_admin_uids
from app.database import get_db
from app.models.user import User
from app.schemas.client_memory import (
    MemoryCreate,
    MemoryResponse,
    MemorySettingsResponse,
    MemorySettingsUpdate,
)
from app.services.client_memory_service import (
    ClientMemoryService,
)
from fastapi import HTTPException


router = APIRouter()

get_client = require_role(["client"])


async def get_memory_client(
    user: User = Depends(get_client),
) -> User:

    if user.firebase_uid in get_admin_uids():
        raise HTTPException(
            403,
            "Administrator accounts cannot access client memory",
        )

    return user


@router.get(
    "/settings",
    response_model=MemorySettingsResponse,
)
async def get_settings(
    response: Response,
    user: User = Depends(get_memory_client),
    db: AsyncSession = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"

    return await ClientMemoryService.get_settings(
        db, user.id
    )


@router.put(
    "/settings",
    response_model=MemorySettingsResponse,
)
async def update_settings(
    payload: MemorySettingsUpdate,
    response: Response,
    user: User = Depends(get_memory_client),
    db: AsyncSession = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"

    return await ClientMemoryService.update_settings(
        db, user.id, payload
    )


@router.get(
    "/items",
    response_model=list[MemoryResponse],
)
async def list_memories(
    response: Response,
    user: User = Depends(get_memory_client),
    db: AsyncSession = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"

    return await ClientMemoryService.list_memories(
        db, user.id
    )


@router.post(
    "/items",
    response_model=MemoryResponse,
    status_code=201,
)
async def create_memory(
    payload: MemoryCreate,
    response: Response,
    user: User = Depends(get_memory_client),
    db: AsyncSession = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"

    return await ClientMemoryService.create_memory(
        db, user.id, payload
    )


@router.delete(
    "/items/{memory_id}",
    status_code=204,
)
async def delete_memory(
    memory_id: UUID,
    consent_version: UUID = Query(...),
    user: User = Depends(get_memory_client),
    db: AsyncSession = Depends(get_db),
):
    await ClientMemoryService.delete_memory(
        db,
        user.id,
        memory_id,
        consent_version,
    )

    return Response(
        status_code=204,
        headers={"Cache-Control": "no-store"},
    )


@router.delete(
    "/items",
    response_model=MemorySettingsResponse,
)
async def clear_memories(
    response: Response,
    consent_version: UUID = Query(...),
    user: User = Depends(get_memory_client),
    db: AsyncSession = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"

    return await ClientMemoryService.clear_memories(
        db, user.id, consent_version
    )
