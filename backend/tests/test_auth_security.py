from unittest.mock import patch

import pytest

from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from starlette.requests import Request

from app.auth.firebase import verify_firebase_id_token
from app.auth.dependencies import get_firebase_identity


def make_request():
    return Request({
        "type": "http",
        "method": "GET",
        "path": "/api/v1/auth/me",
        "headers": [],
        "query_string": b"",
    })


def make_credentials(token="synthetic-test-token"):
    return HTTPAuthorizationCredentials(
        scheme="Bearer",
        credentials=token,
    )


def test_revocation_check_enabled():
    with (
        patch("app.auth.firebase.init_firebase"),
        patch(
            "app.auth.firebase.auth.verify_id_token",
            return_value={"uid": "synthetic-user"},
        ) as verifier,
    ):
        result = verify_firebase_id_token("synthetic-token")

        assert result["uid"] == "synthetic-user"

        verifier.assert_called_once_with(
            "synthetic-token",
            check_revoked=True,
        )


@pytest.mark.parametrize(
    "failure",
    [
        "revoked token",
        "disabled account",
        "expired token",
        "invalid signature",
        "verification unavailable",
    ],
)
def test_verification_failure_is_generic(failure):
    with (
        patch("app.auth.firebase.init_firebase"),
        patch(
            "app.auth.firebase.auth.verify_id_token",
            side_effect=RuntimeError(failure),
        ),
    ):
        with pytest.raises(ValueError) as exc:
            verify_firebase_id_token("synthetic-token")

        assert str(exc.value) == "Token verification failed"


@pytest.mark.asyncio
async def test_missing_credentials():
    with pytest.raises(HTTPException) as exc:
        await get_firebase_identity(
            make_request(),
            None,
        )

    assert exc.value.status_code == 401


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "token",
    ["", "x" * 16385, "invalid token", "invalid\ntoken"],
)
async def test_invalid_credentials_rejected(token):
    with patch(
        "app.auth.dependencies.verify_firebase_id_token"
    ) as verifier:

        with pytest.raises(HTTPException) as exc:
            await get_firebase_identity(
                make_request(),
                make_credentials(token),
            )

        assert exc.value.status_code == 401

        verifier.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "uid",
    [
        None,
        "",
        123,
        "x" * 129,
        " leading-space",
        "trailing-space ",
        "invalid\nuid",
        "invalid\x00uid",
    ],
)
async def test_invalid_identity_rejected(uid):
    with patch(
        "app.auth.dependencies.verify_firebase_id_token",
        return_value={"uid": uid},
    ):
        with pytest.raises(HTTPException) as exc:
            await get_firebase_identity(
                make_request(),
                make_credentials(),
            )

        assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_valid_identity():
    with patch(
        "app.auth.dependencies.verify_firebase_id_token",
        return_value={"uid": "synthetic-user"},
    ):
        uid = await get_firebase_identity(
            make_request(),
            make_credentials(),
        )

        assert uid == "synthetic-user"


@pytest.mark.asyncio
async def test_verification_runs_in_worker_thread():
    import threading

    event_loop_thread = threading.get_ident()

    def verify(token):
        assert threading.get_ident() != event_loop_thread
        return {"uid": "synthetic-user"}

    with patch(
        "app.auth.dependencies.verify_firebase_id_token",
        side_effect=verify,
    ):
        result = await get_firebase_identity(
            make_request(),
            make_credentials(),
        )

        assert result == "synthetic-user"


@pytest.mark.asyncio
async def test_verification_failure_response():
    with patch(
        "app.auth.dependencies.verify_firebase_id_token",
        side_effect=ValueError("private internal detail"),
    ):
        with pytest.raises(HTTPException) as exc:
            await get_firebase_identity(
                make_request(),
                make_credentials(),
            )

        assert exc.value.status_code == 401
        assert exc.value.detail == "Invalid authentication credentials"
        assert exc.value.headers["WWW-Authenticate"] == "Bearer"
