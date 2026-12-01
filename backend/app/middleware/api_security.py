"""Development API security middleware."""

import time
import asyncio

from collections import OrderedDict, deque

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse


MAX_BODY_BYTES = 1024 * 1024

RATE_LIMIT = 120

RATE_WINDOW_SECONDS = 60

MAX_TRACKED_CLIENTS = 10000


class SlidingWindowLimiter:

    def __init__(
        self,
        limit=RATE_LIMIT,
        window=RATE_WINDOW_SECONDS,
        max_clients=MAX_TRACKED_CLIENTS,
        clock=time.monotonic,
    ):
        self.limit = limit
        self.window = window
        self.max_clients = max_clients
        self.clock = clock
        self.clients = OrderedDict()

    def allow(self, key):

        now = self.clock()

        while self.clients:

            oldest_key = next(iter(self.clients))

            oldest = self.clients[oldest_key]

            if oldest and oldest[-1] > now - self.window:
                break

            self.clients.popitem(last=False)

        events = self.clients.get(key)

        if events is None:

            if len(self.clients) >= self.max_clients:
                return False

            events = deque()

            self.clients[key] = events

        while events and events[0] <= now - self.window:
            events.popleft()

        if len(events) >= self.limit:
            return False

        events.append(now)

        self.clients.move_to_end(key)

        return True


class ApiSecurityMiddleware:

    def __init__(
        self,
        app,
        max_body_bytes=MAX_BODY_BYTES,
        limiter=None,
    ):
        self.app = app

        self.max_body_bytes = max_body_bytes

        self.limiter = (
            limiter
            if limiter is not None
            else SlidingWindowLimiter()
        )

    async def __call__(self, scope, receive, send):

        if scope["type"] != "http":

            await self.app(scope, receive, send)

            return

        path = scope.get("path", "")

        is_api = path.startswith("/api/")

        async def secure_send(message):

            if message["type"] == "http.response.start":

                headers = MutableHeaders(scope=message)

                headers["X-Content-Type-Options"] = "nosniff"

                headers["X-Frame-Options"] = "DENY"

                headers["Referrer-Policy"] = "no-referrer"

                headers["Permissions-Policy"] = (
                    "camera=(), microphone=(), geolocation=()"
                )

                if is_api:

                    headers["Cache-Control"] = "no-store"

                    headers["Pragma"] = "no-cache"

                    headers["Expires"] = "0"

                    headers["Content-Security-Policy"] = (
                        "default-src 'none'; "
                        "frame-ancestors 'none'; "
                        "base-uri 'none'"
                    )

            await send(message)

        async def reject(status, detail, headers=None):

            response = JSONResponse(
                {"detail": detail},
                status_code=status,
                headers=headers,
            )

            await response(scope, receive, secure_send)

        if not is_api:

            await self.app(scope, receive, secure_send)

            return

        # Use the ASGI client address, not arbitrary
        # client-supplied forwarding headers.
        client = scope.get("client")

        client_key = client[0] if client else "unknown"

        if not self.limiter.allow(client_key):

            await reject(
                429,
                "Too many requests. Please try again later.",
                {"Retry-After": str(self.limiter.window)},
            )

            return

        headers = Headers(scope=scope)

        lengths = headers.getlist("content-length")

        if len(lengths) > 1:

            await reject(400, "Invalid Content-Length.")

            return

        if lengths and headers.get("transfer-encoding"):

            await reject(400, "Invalid request framing.")

            return

        declared_length = None

        if lengths:

            raw = lengths[0]

            if (
                not raw.isascii()
                or not raw.isdigit()
                or len(raw) > 20
            ):

                await reject(400, "Invalid Content-Length.")

                return

            declared_length = int(raw)

            if declared_length > self.max_body_bytes:

                await reject(413, "Request body too large.")

                return

        # Buffer only up to the configured request limit.
        # This also checks requests without Content-Length.
        body = bytearray()

        deadline = time.monotonic() + 15

        while True:

            remaining = deadline - time.monotonic()

            if remaining <= 0:
                await reject(408, "Request body timeout.")
                return

            try:
                message = await asyncio.wait_for(
                    receive(),
                    timeout=remaining,
                )
            except TimeoutError:
                await reject(408, "Request body timeout.")
                return

            if message["type"] == "http.disconnect":
                return

            if message["type"] != "http.request":

                await reject(400, "Invalid request.")

                return

            chunk = message.get("body", b"")

            if len(body) + len(chunk) > self.max_body_bytes:

                await reject(413, "Request body too large.")

                return

            body.extend(chunk)

            if not message.get("more_body", False):
                break

        if (
            declared_length is not None
            and declared_length != len(body)
        ):

            await reject(400, "Invalid request body length.")

            return

        delivered = False

        async def replay_receive():

            nonlocal delivered

            if not delivered:

                delivered = True

                return {
                    "type": "http.request",
                    "body": bytes(body),
                    "more_body": False,
                }

            return await receive()

        await self.app(
            scope,
            replay_receive,
            secure_send,
        )
