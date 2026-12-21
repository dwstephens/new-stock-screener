from __future__ import annotations

import time

import httpx
import pytest
import pytest_asyncio
from fastapi import Depends, FastAPI

from app.api.v1.assistant import router as assistant_router
from app.api.v1.auth import router as auth_router
from app.api.v1.user_watchlists import router as watchlists_router
from app.services.multi_user_auth import (
    decrypt_totp_secret,
    encrypt_totp_secret,
    hash_password,
    password_hash_matches,
    require_user_session,
    totp_code,
)

app = FastAPI()
app.include_router(auth_router, prefix="/api/v1/auth")
app.include_router(
    watchlists_router,
    prefix="/api/v1/user-watchlists",
    dependencies=[Depends(require_user_session)],
)
app.include_router(
    assistant_router,
    prefix="/api/v1/assistant",
    dependencies=[Depends(require_user_session)],
)


@pytest_asyncio.fixture
async def client():
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client


def test_password_hashing_and_totp_encryption(monkeypatch):
    from app.services import server_auth

    monkeypatch.setattr(server_auth.settings, "server_auth_session_secret", "unit-test-signing-key")
    stored_hash = hash_password("a-long-test-password")
    encrypted_secret = encrypt_totp_secret("JBSWY3DPEHPK3PXP")

    assert password_hash_matches("a-long-test-password", stored_hash)
    assert not password_hash_matches("different-password", stored_hash)
    assert encrypted_secret != "JBSWY3DPEHPK3PXP"
    assert decrypt_totp_secret(encrypted_secret) == "JBSWY3DPEHPK3PXP"


@pytest.mark.asyncio
async def test_bootstrap_invitation_mfa_and_user_watchlist_isolation(client, monkeypatch):
    from app.services import server_auth

    monkeypatch.setattr(server_auth.settings, "server_auth_enabled", True)
    monkeypatch.setattr(server_auth.settings, "server_auth_password", "legacy-bootstrap-password")
    monkeypatch.setattr(server_auth.settings, "server_auth_session_secret", "unit-test-signing-key")
    monkeypatch.setattr(server_auth.settings, "server_auth_secure_cookie", False)

    status = await client.get("/api/v1/auth/status")
    assert status.json()["bootstrap_required"] is True

    bootstrap = await client.post(
        "/api/v1/auth/bootstrap",
        json={
            "server_password": "legacy-bootstrap-password",
            "email": "admin@example.com",
            "password": "admin-account-password",
        },
    )
    assert bootstrap.status_code == 200
    admin_setup = bootstrap.json()
    admin_code = totp_code(admin_setup["secret"], timestamp=int(time.time()))
    admin_enrolled = await client.post(
        "/api/v1/auth/mfa/enrollment/complete",
        json={"enrollment_token": admin_setup["enrollment_token"], "code": admin_code},
    )
    assert admin_enrolled.status_code == 200
    assert len(admin_enrolled.json()["recovery_codes"]) == 10

    monkeypatch.setattr(server_auth.settings, "server_auth_password", "")
    configured_status = await client.get("/api/v1/auth/status")
    assert configured_status.json()["configured"] is True

    admin_conversation = await client.post(
        "/api/v1/assistant/conversations",
        json={"title": "Private admin conversation"},
    )
    assert admin_conversation.status_code == 200
    admin_conversation_id = admin_conversation.json()["conversation_id"]

    admin_watchlist = await client.post(
        "/api/v1/user-watchlists/",
        json={"name": "Private Admin List"},
    )
    assert admin_watchlist.status_code == 200
    invitation = await client.post(
        "/api/v1/auth/invitations",
        json={"email": "member@example.com", "role": "user"},
    )
    assert invitation.status_code == 200

    accepted = await client.post(
        "/api/v1/auth/invitations/accept",
        json={
            "token": invitation.json()["token"],
            "password": "member-account-password",
        },
    )
    assert accepted.status_code == 200
    member_setup = accepted.json()
    member_code = totp_code(member_setup["secret"], timestamp=int(time.time()))
    member_enrolled = await client.post(
        "/api/v1/auth/mfa/enrollment/complete",
        json={
            "enrollment_token": member_setup["enrollment_token"],
            "code": member_code,
        },
    )
    assert member_enrolled.status_code == 200

    member_watchlists = await client.get("/api/v1/user-watchlists/")
    assert member_watchlists.status_code == 200
    assert member_watchlists.json()["watchlists"] == []
    member_conversations = await client.get("/api/v1/assistant/conversations")
    assert member_conversations.status_code == 200
    assert member_conversations.json()["conversations"] == []
    hidden_conversation = await client.get(
        f"/api/v1/assistant/conversations/{admin_conversation_id}"
    )
    assert hidden_conversation.status_code == 404
    hidden_stream = await client.post(
        f"/api/v1/assistant/conversations/{admin_conversation_id}/messages",
        json={"content": "This conversation belongs to another account."},
    )
    assert hidden_stream.status_code == 404
    hidden_watchlist = await client.get(
        f"/api/v1/user-watchlists/{admin_watchlist.json()['id']}/symbols"
    )
    assert hidden_watchlist.status_code == 404

    await client.post("/api/v1/auth/logout")
    login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "member@example.com",
            "password": "member-account-password",
            "mfa_code": member_code,
        },
    )
    assert login.status_code == 200
    assert login.json()["user"]["email"] == "member@example.com"

    await client.post("/api/v1/auth/logout")
    admin_login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "admin@example.com",
            "password": "admin-account-password",
            "mfa_code": admin_code,
        },
    )
    assert admin_login.status_code == 200
    own_conversation = await client.get(
        f"/api/v1/assistant/conversations/{admin_conversation_id}"
    )
    assert own_conversation.status_code == 200

    await client.post("/api/v1/auth/logout")
    recovery_code = member_enrolled.json()["recovery_codes"][0]
    recovery_login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "member@example.com",
            "password": "member-account-password",
            "mfa_code": recovery_code,
        },
    )
    assert recovery_login.status_code == 200

    await client.post("/api/v1/auth/logout")
    replayed_recovery_login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "member@example.com",
            "password": "member-account-password",
            "mfa_code": recovery_code,
        },
    )
    assert replayed_recovery_login.status_code == 401
