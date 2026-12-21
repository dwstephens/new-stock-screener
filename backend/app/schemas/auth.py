"""Schemas for multi-user authentication endpoints."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class AuthLoginRequest(BaseModel):
    """Password and mandatory MFA-code login request."""

    email: str = Field(..., min_length=3, max_length=320)
    password: str = Field(..., min_length=1, max_length=512)
    mfa_code: str = Field(..., min_length=1, max_length=64)


class AuthBootstrapRequest(BaseModel):
    server_password: str = Field(..., min_length=1, max_length=512)
    email: str = Field(..., min_length=3, max_length=320)
    password: str = Field(..., min_length=1, max_length=512)


class AuthInvitationCreateRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)
    role: Literal["user", "admin"] = "user"


class AuthInvitationAcceptRequest(BaseModel):
    token: str = Field(..., min_length=20, max_length=128)
    password: str = Field(..., min_length=1, max_length=512)


class AuthMfaEnrollmentCompleteRequest(BaseModel):
    enrollment_token: str = Field(..., min_length=20, max_length=2048)
    code: str = Field(..., min_length=6, max_length=6)


class AuthMfaEnrollmentResponse(BaseModel):
    email: str
    secret: str
    otpauth_uri: str
    enrollment_token: str


class ServerAuthStatusResponse(BaseModel):
    """Current authentication status for the requesting client."""

    required: bool
    configured: bool
    authenticated: bool
    bootstrap_required: bool = False
    mode: str = "multi_user_totp"
    message: str | None = None
    user: dict[str, int | str] | None = None


class AuthSessionResponse(ServerAuthStatusResponse):
    recovery_codes: list[str] | None = None


class AuthInvitationResponse(BaseModel):
    email: str
    role: str
    token: str
    expires_at: str


class AuthUserResponse(BaseModel):
    id: int
    email: str
    role: str
    is_active: bool
