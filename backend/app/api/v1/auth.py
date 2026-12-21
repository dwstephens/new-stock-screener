"""Multi-user authentication, MFA enrollment, and account administration."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ...database import get_db
from ...models.auth_account import UserAccount
from ...schemas.auth import (
    AuthBootstrapRequest,
    AuthInvitationAcceptRequest,
    AuthInvitationCreateRequest,
    AuthInvitationResponse,
    AuthMfaEnrollmentCompleteRequest,
    AuthMfaEnrollmentResponse,
    AuthSessionResponse,
    AuthUserResponse,
    AuthLoginRequest,
    ServerAuthStatusResponse,
)
from ...services import server_auth
from ...services.multi_user_auth import (
    authenticate_user,
    begin_admin_bootstrap,
    begin_invitation_enrollment,
    complete_mfa_enrollment,
    create_invitation,
    get_auth_status,
    issue_user_session,
    otpauth_uri,
    require_admin_user,
    require_user_session,
)

router = APIRouter()


def _status_response(request: Request, db: Session) -> ServerAuthStatusResponse:
    status = get_auth_status(request, db)
    return ServerAuthStatusResponse(**status.__dict__)


@router.get("/status", response_model=ServerAuthStatusResponse)
def auth_status(request: Request, db: Session = Depends(get_db)) -> ServerAuthStatusResponse:
    return _status_response(request, db)


@router.post("/bootstrap", response_model=AuthMfaEnrollmentResponse)
def bootstrap_admin(
    payload: AuthBootstrapRequest,
    db: Session = Depends(get_db),
) -> AuthMfaEnrollmentResponse:
    account, secret, enrollment_token = begin_admin_bootstrap(
        db,
        server_password=payload.server_password,
        email=payload.email,
        password=payload.password,
    )
    return AuthMfaEnrollmentResponse(
        email=account.email,
        secret=secret,
        otpauth_uri=otpauth_uri(account.email, secret),
        enrollment_token=enrollment_token,
    )


@router.post("/invitations/accept", response_model=AuthMfaEnrollmentResponse)
def accept_invitation(
    payload: AuthInvitationAcceptRequest,
    db: Session = Depends(get_db),
) -> AuthMfaEnrollmentResponse:
    account, secret, enrollment_token = begin_invitation_enrollment(
        db,
        invitation_token=payload.token,
        password=payload.password,
    )
    return AuthMfaEnrollmentResponse(
        email=account.email,
        secret=secret,
        otpauth_uri=otpauth_uri(account.email, secret),
        enrollment_token=enrollment_token,
    )


@router.post("/mfa/enrollment/complete", response_model=AuthSessionResponse)
def complete_enrollment(
    payload: AuthMfaEnrollmentCompleteRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> JSONResponse:
    account, recovery_codes = complete_mfa_enrollment(
        db,
        enrollment_token=payload.enrollment_token,
        code=payload.code,
    )
    body = AuthSessionResponse(
        required=True,
        configured=True,
        authenticated=True,
        bootstrap_required=False,
        mode="multi_user_totp",
        message="MFA enabled. Save your recovery codes now.",
        user={"id": account.id, "email": account.email, "role": account.role},
        recovery_codes=recovery_codes,
    )
    response = JSONResponse(body.model_dump())
    server_auth.attach_auth_cookie(response, issue_user_session(account), request=request)
    return response


@router.post("/login", response_model=ServerAuthStatusResponse)
def login(
    payload: AuthLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> JSONResponse:
    status = get_auth_status(request, db)
    if not status.required:
        return JSONResponse(ServerAuthStatusResponse(**status.__dict__).model_dump())
    if not status.configured:
        raise HTTPException(
            status_code=503,
            detail="Server authentication is required but not configured.",
        )
    if status.bootstrap_required:
        raise HTTPException(status_code=409, detail="Initial administrator setup is required.")

    account = authenticate_user(
        db,
        email=payload.email,
        password=payload.password,
        mfa_code=payload.mfa_code,
    )
    body = ServerAuthStatusResponse(
        required=True,
        configured=True,
        authenticated=True,
        bootstrap_required=False,
        message="Authenticated.",
        user={"id": account.id, "email": account.email, "role": account.role},
    )
    response = JSONResponse(body.model_dump())
    server_auth.attach_auth_cookie(response, issue_user_session(account), request=request)
    return response


@router.post("/logout", response_model=ServerAuthStatusResponse)
def logout(request: Request, db: Session = Depends(get_db)) -> JSONResponse:
    status = get_auth_status(request, db)
    body = ServerAuthStatusResponse(
        required=status.required,
        configured=status.configured,
        authenticated=False if status.required else status.authenticated,
        bootstrap_required=status.bootstrap_required,
        message="Signed out." if status.required else status.message,
    )
    response = JSONResponse(body.model_dump())
    server_auth.clear_auth_cookie(response)
    return response


@router.get("/users", response_model=list[AuthUserResponse])
def list_users(
    db: Session = Depends(get_db),
    _admin: UserAccount = Depends(require_admin_user),
) -> list[AuthUserResponse]:
    accounts = db.query(UserAccount).order_by(UserAccount.created_at, UserAccount.id).all()
    return [
        AuthUserResponse(
            id=account.id,
            email=account.email,
            role=account.role,
            is_active=account.is_active,
        )
        for account in accounts
    ]


@router.post("/invitations", response_model=AuthInvitationResponse)
def invite_user(
    payload: AuthInvitationCreateRequest,
    db: Session = Depends(get_db),
    admin: UserAccount = Depends(require_admin_user),
) -> AuthInvitationResponse:
    token, expires_at = create_invitation(
        db,
        admin=admin,
        email=payload.email,
        role=payload.role,
    )
    return AuthInvitationResponse(
        email=payload.email.strip().casefold(),
        role=payload.role,
        token=token,
        expires_at=expires_at.isoformat(),
    )


@router.delete("/users/{user_id}")
def deactivate_user(
    user_id: int,
    db: Session = Depends(get_db),
    admin: UserAccount = Depends(require_admin_user),
) -> dict[str, str]:
    if user_id == admin.id:
        raise HTTPException(status_code=400, detail="You cannot deactivate your own account.")
    account = db.get(UserAccount, user_id)
    if account is None:
        raise HTTPException(status_code=404, detail="User not found.")
    account.is_active = False
    account.session_version += 1
    db.commit()
    return {"status": "deactivated"}


@router.get("/me", response_model=AuthUserResponse)
def get_me(user: UserAccount | None = Depends(require_user_session)) -> AuthUserResponse:
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    return AuthUserResponse(
        id=user.id,
        email=user.email,
        role=user.role,
        is_active=user.is_active,
    )
