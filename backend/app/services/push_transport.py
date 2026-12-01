"""Generic Firebase push messages without sensitive content."""

import asyncio
from datetime import timedelta
import time

from firebase_admin import messaging

from app.auth.firebase import init_firebase


PUSH_TITLE = "VocaMind"

PUSH_BODY = "You have a new update. Open the app to view it."

PUSH_TTL_SECONDS = 60


def build_push_message(token: str):

    return messaging.Message(
        token=token,
        notification=messaging.Notification(
            title=PUSH_TITLE,
            body=PUSH_BODY,
        ),
        android=messaging.AndroidConfig(
            priority="normal",
            ttl=timedelta(seconds=PUSH_TTL_SECONDS),
            collapse_key="voca_update",
            notification=messaging.AndroidNotification(
                tag="voca_update",
                visibility="private",
            ),
        ),
        apns=messaging.APNSConfig(
            headers={
                "apns-priority": "5",
                "apns-collapse-id": "voca_update",
                "apns-expiration": str(int(time.time()) + PUSH_TTL_SECONDS),
            },
        ),
    )


def send_sync(token: str, *, dry_run=False):

    init_firebase()

    message = build_push_message(token)

    return messaging.send(
        message,
        dry_run=dry_run,
    )


async def send_push(token: str, *, dry_run=False):

    return await asyncio.to_thread(
        send_sync,
        token,
        dry_run=dry_run,
    )
