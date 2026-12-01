import httpx
import pytest

from fastapi import FastAPI, Request

from app.middleware.api_security import (
    ApiSecurityMiddleware,
    SlidingWindowLimiter,
)


def make_app(limit=100, body_limit=1024):

    app = FastAPI()

    @app.get("/api/test")
    async def read():
        return {"status": "ok"}

    @app.post("/api/test")
    async def write(request: Request):
        return {"size": len(await request.body())}

    app.add_middleware(
        ApiSecurityMiddleware,
        max_body_bytes=body_limit,
        limiter=SlidingWindowLimiter(limit=limit),
    )

    return app


def make_client(app):

    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
    )


@pytest.mark.asyncio
async def test_security_headers():

    async with make_client(make_app()) as client:

        response = await client.get("/api/test")

    assert response.status_code == 200

    assert response.headers["x-content-type-options"] == "nosniff"

    assert response.headers["x-frame-options"] == "DENY"

    assert response.headers["referrer-policy"] == "no-referrer"

    assert "default-src 'none'" in (
        response.headers["content-security-policy"]
    )


@pytest.mark.asyncio
async def test_sensitive_response_not_cached():

    async with make_client(make_app()) as client:

        response = await client.get("/api/test")

    assert "no-store" in response.headers["cache-control"]

    assert response.headers["cache-control"] == "no-store"


@pytest.mark.asyncio
async def test_valid_request_body():

    async with make_client(make_app()) as client:

        response = await client.post(
            "/api/test",
            content=b"hello",
        )

    assert response.status_code == 200

    assert response.json()["size"] == 5


@pytest.mark.asyncio
async def test_exact_body_limit():

    async with make_client(make_app(body_limit=16)) as client:

        response = await client.post(
            "/api/test",
            content=b"x" * 16,
        )

    assert response.status_code == 200


@pytest.mark.asyncio
async def test_oversized_request():

    async with make_client(make_app(body_limit=16)) as client:

        response = await client.post(
            "/api/test",
            content=b"x" * 17,
        )

    assert response.status_code == 413

    assert "no-store" in response.headers["cache-control"]


@pytest.mark.asyncio
async def test_chunked_oversized_request():

    async def chunks():

        yield b"x" * 10

        yield b"x" * 10

    async with make_client(make_app(body_limit=16)) as client:

        response = await client.post(
            "/api/test",
            content=chunks(),
        )

    assert response.status_code == 413


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "length",
    ["-1", "abc", "1.5", "+5", "999999999999999999999"],
)
async def test_invalid_content_length(length):

    async with make_client(make_app()) as client:

        response = await client.post(
            "/api/test",
            content=b"x",
            headers={"Content-Length": length},
        )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_duplicate_content_length():

    async with make_client(make_app()) as client:

        response = await client.post(
            "/api/test",
            content=b"x",
            headers=[
                ("Content-Length", "1"),
                ("Content-Length", "1"),
            ],
        )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_content_length_mismatch():

    async with make_client(make_app()) as client:

        response = await client.post(
            "/api/test",
            content=b"hello",
            headers={"Content-Length": "2"},
        )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_conflicting_request_framing():

    async with make_client(make_app()) as client:

        response = await client.post(
            "/api/test",
            content=b"x",
            headers={
                "Content-Length": "1",
                "Transfer-Encoding": "chunked",
            },
        )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_rate_limit():

    async with make_client(make_app(limit=2)) as client:

        assert (await client.get("/api/test")).status_code == 200

        assert (await client.get("/api/test")).status_code == 200

        response = await client.get("/api/test")

    assert response.status_code == 429

    assert response.headers["retry-after"] == "60"

    assert "no-store" in response.headers["cache-control"]


@pytest.mark.asyncio
async def test_forwarding_header_cannot_bypass_limit():

    async with make_client(make_app(limit=1)) as client:

        first = await client.get(
            "/api/test",
            headers={"X-Forwarded-For": "192.0.2.1"},
        )

        second = await client.get(
            "/api/test",
            headers={"X-Forwarded-For": "192.0.2.2"},
        )

    assert first.status_code == 200

    assert second.status_code == 429


def test_rate_limit_expiration():

    now = [0.0]

    limiter = SlidingWindowLimiter(
        limit=1,
        window=60,
        clock=lambda: now[0],
    )

    assert limiter.allow("client")

    assert not limiter.allow("client")

    now[0] = 61

    assert limiter.allow("client")


def test_independent_clients():

    limiter = SlidingWindowLimiter(limit=1)

    assert limiter.allow("first")

    assert limiter.allow("second")

    assert not limiter.allow("first")


def test_bounded_client_tracking():

    limiter = SlidingWindowLimiter(
        max_clients=3,
    )

    for index in range(100):

        limiter.allow(str(index))

    assert len(limiter.clients) <= 3


def test_client_capacity_does_not_reset_active_limit():

    limiter = SlidingWindowLimiter(
        limit=1,
        max_clients=2,
    )

    assert limiter.allow("first")

    assert limiter.allow("second")

    assert not limiter.allow("third")

    assert not limiter.allow("first")


def test_expired_clients_removed():

    now = [0.0]

    limiter = SlidingWindowLimiter(
        max_clients=2,
        clock=lambda: now[0],
    )

    assert limiter.allow("first")

    assert limiter.allow("second")

    now[0] = 61

    assert limiter.allow("third")

    assert len(limiter.clients) == 1


@pytest.mark.asyncio
async def test_request_body_timeout():

    from unittest.mock import patch

    async def timeout_receive(awaitable, timeout):

        awaitable.close()

        raise TimeoutError()

    async with make_client(make_app()) as client:

        with patch(
            "app.middleware.api_security.asyncio.wait_for",
            side_effect=timeout_receive,
        ):

            response = await client.post(
                "/api/test",
                content=b"hello",
            )

    assert response.status_code == 408

    assert response.headers["cache-control"] == "no-store"
