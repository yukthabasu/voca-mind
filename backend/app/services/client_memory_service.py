import uuid

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select, delete, func, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User
from app.models.client_memory import (
    ClientMemory,
    ClientMemorySettings,
)
from app.schemas.client_memory import (
    MemoryCreate,
    MemorySettingsUpdate,
)


MAX_MEMORIES = 100


class ClientMemoryService:

    @staticmethod
    async def lock_settings(
        db: AsyncSession,
        user_id: uuid.UUID,
    ) -> ClientMemorySettings:

        user = await db.scalar(
            select(User)
            .where(
                User.id == user_id,
                User.role == "client",
                User.account_status == "active",
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if user is None:
            raise HTTPException(
                403,
                "Active client account required",
            )

        settings = await db.scalar(
            select(ClientMemorySettings)
            .where(
                ClientMemorySettings.user_id == user_id
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )

        if settings is None:
            settings = ClientMemorySettings(
                user_id=user_id,
                enabled=False,
                consent_version=uuid.uuid4(),
            )

            db.add(settings)
            await db.flush()

        return settings

    @staticmethod
    def check_version(settings, version):

        if settings.consent_version != version:
            raise HTTPException(
                409,
                "Memory consent has changed. Refresh and retry.",
            )

    @classmethod
    async def get_settings(cls, db, user_id):

        settings = await cls.lock_settings(db, user_id)

        await db.commit()
        await db.refresh(settings)

        return settings

    @classmethod
    async def update_settings(
        cls,
        db,
        user_id,
        payload: MemorySettingsUpdate,
    ):

        settings = await cls.lock_settings(db, user_id)

        cls.check_version(
            settings,
            payload.consent_version,
        )

        if not payload.enabled:
            await db.execute(
                delete(ClientMemory).where(
                    ClientMemory.user_id == user_id
                )
            )

        if (
            settings.enabled != payload.enabled
            or not payload.enabled
        ):
            settings.consent_version = uuid.uuid4()

        settings.enabled = payload.enabled
        settings.updated_at = datetime.now(timezone.utc)

        await db.commit()
        await db.refresh(settings)

        return settings

    @classmethod
    async def list_memories(cls, db, user_id):

        settings = await cls.lock_settings(db, user_id)

        if not settings.enabled:
            await db.commit()
            return []

        result = await db.scalars(
            select(ClientMemory)
            .where(
                ClientMemory.user_id == user_id,
                ClientMemory.consent_version
                == settings.consent_version,
            )
            .order_by(
                ClientMemory.created_at.desc(),
                ClientMemory.id.desc(),
            )
            .limit(MAX_MEMORIES)
        )

        rows = list(result.all())

        await db.commit()

        return rows

    @classmethod
    async def create_memory(
        cls,
        db,
        user_id,
        payload: MemoryCreate,
    ):

        settings = await cls.lock_settings(db, user_id)

        cls.check_version(
            settings,
            payload.consent_version,
        )

        if not settings.enabled:
            raise HTTPException(
                403,
                "Memory is disabled",
            )

        if payload.consent is not True:
            raise HTTPException(
                422,
                "Explicit consent is required",
            )

        count = await db.scalar(
            select(func.count())
            .select_from(ClientMemory)
            .where(ClientMemory.user_id == user_id)
        )

        if count >= MAX_MEMORIES:
            raise HTTPException(
                409,
                "Memory limit reached. Delete an existing memory.",
            )

        memory = ClientMemory(
            user_id=user_id,
            category=payload.category,
            content=payload.content,
            consent_version=settings.consent_version,
        )

        db.add(memory)

        await db.commit()
        await db.refresh(memory)

        return memory

    @classmethod
    async def delete_memory(
        cls,
        db,
        user_id,
        memory_id,
        consent_version,
    ):

        settings = await cls.lock_settings(db, user_id)

        cls.check_version(settings, consent_version)

        memory = await db.scalar(
            select(ClientMemory).where(
                ClientMemory.id == memory_id,
                ClientMemory.user_id == user_id,
            )
        )

        if memory is None:
            raise HTTPException(404, "Memory not found")

        await db.delete(memory)
        await db.flush()

        # Invalidate stale save requests after deletion.
        new_version = uuid.uuid4()

        await db.execute(
            update(ClientMemory)
            .where(ClientMemory.user_id == user_id)
            .values(consent_version=new_version)
        )

        settings.consent_version = new_version
        settings.updated_at = datetime.now(timezone.utc)

        await db.commit()

    @classmethod
    async def clear_memories(
        cls,
        db,
        user_id,
        consent_version,
    ):

        settings = await cls.lock_settings(db, user_id)

        cls.check_version(settings, consent_version)

        await db.execute(
            delete(ClientMemory).where(
                ClientMemory.user_id == user_id
            )
        )

        settings.consent_version = uuid.uuid4()
        settings.updated_at = datetime.now(timezone.utc)

        await db.commit()
        await db.refresh(settings)

        return settings
