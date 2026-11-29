import re
import unicodedata
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.admin import get_admin_uids
from app.models.user import User
from app.models.client_memory import (
    ClientMemory,
    ClientMemorySettings,
)


MAX_CONTEXT_MEMORIES = 4
MAX_CONTEXT_CHARACTERS = 2000

STOP_WORDS = frozenset({
    "a", "an", "the", "is", "am", "are",
    "was", "were", "be", "been", "being",
    "i", "me", "my", "mine", "you", "your",
    "it", "its", "this", "that", "these",
    "those", "and", "or", "but", "so",
    "to", "of", "for", "in", "on", "at",
    "with", "from", "as", "by", "about",
    "have", "has", "had", "do", "does",
    "did", "can", "could", "would", "should",
    "will", "just", "really", "very",
    "feel", "feeling", "today", "now",
    "what", "when", "where", "how", "why",
    "not", "some", "more", "much",
})


def tokenize(text: str) -> set[str]:

    normalized = unicodedata.normalize(
        "NFKC", text
    ).casefold()

    words = re.findall(
        r"[^\W_]+",
        normalized,
        flags=re.UNICODE,
    )

    return {
        word
        for word in words
        if len(word) >= 3
        and word not in STOP_WORDS
    }


def relevance_score(
    query: str,
    content: str,
) -> float:

    query_words = tokenize(query)
    memory_words = tokenize(content)

    if not query_words or not memory_words:
        return 0.0

    shared = query_words & memory_words

    if not shared:
        return 0.0

    return len(shared) / (
        len(query_words) * len(memory_words)
    ) ** 0.5


class MemoryRetrievalService:

    @staticmethod
    async def retrieve(
        db: AsyncSession,
        user_id: uuid.UUID,
        query: str,
    ) -> list[dict[str, str]]:

        if not tokenize(query):
            return []

        # One joined query enforces account ownership,
        # active consent and the current consent version.
        statement = (
            select(ClientMemory, User.firebase_uid)
            .join(
                ClientMemorySettings,
                ClientMemorySettings.user_id
                == ClientMemory.user_id,
            )
            .join(
                User,
                User.id == ClientMemory.user_id,
            )
            .where(
                ClientMemory.user_id == user_id,
                User.role == "client",
                User.account_status == "active",
                ClientMemorySettings.enabled.is_(True),
                ClientMemory.consent_version
                == ClientMemorySettings.consent_version,
            )
            .order_by(
                ClientMemory.created_at.desc(),
                ClientMemory.id.desc(),
            )
            .limit(100)
        )

        result = await db.execute(statement)

        admin_uids = get_admin_uids()

        ranked = []

        for memory, firebase_uid in result.all():

            if firebase_uid in admin_uids:
                continue

            score = relevance_score(
                query,
                memory.content,
            )

            if score > 0:
                ranked.append((score, memory))

        ranked.sort(
            key=lambda item: item[0],
            reverse=True,
        )

        selected = []
        remaining = MAX_CONTEXT_CHARACTERS

        for score, memory in ranked:

            if len(selected) >= MAX_CONTEXT_MEMORIES:
                break

            if len(memory.content) > remaining:
                continue

            selected.append({
                "category": memory.category,
                "content": memory.content,
            })

            remaining -= len(memory.content)

        return selected
