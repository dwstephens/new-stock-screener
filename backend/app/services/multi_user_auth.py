"""Password, TOTP, recovery-code, and user-session operations."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from cryptography.fernet import Fernet, InvalidToken
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..database import get_db
from ..models.auth_account import AuthInvitation, AuthSystemState, UserAccount
from ..models.chatbot import Conversation
from ..models.user_watchlist import UserWatchlist
from . import server_auth
from .errors import AuthTokenError

logger = logging.getLogger(__name__)
_SCRYPT_N = 1 << 14
_SCRYPT_R = 8
_SCRYPT_P = 1
_LOGIN_FAILURE_LIMIT = 5
_LOGIN_LOCK_MINUTES = 15
_INVITATION_TTL_HOURS = 24
_RECOVERY_CODE_COUNT = 10
_EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,255}$")


@dataclass(frozen=True)
class AuthStatus:
    required: bool
    configured: bool
    authenticated: bool
    bootstrap_required: bool
    mode: str = "multi_user_totp"
    message: str | None = None
    user: dict[str, int | str] | None = None


def normalize_email(value: str) -> str:
    email = value.strip().casefold()
    if len(email) > 320 or not _EMAIL_RE.fullmatch(email):
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    return email


def validate_password(value: str) -> None:
    if len(value) < 12:
        raise HTTPException(
            status_code=422,
            detail="Password must be at least 12 characters long.",
        )
    if len(value) > 256:
        raise HTTPException(status_code=422, detail="Password must be 256 characters or fewer.")


def hash_password(password: str) -> str:
    validate_password(password)
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        dklen=32,
    )
    return "scrypt${}${}${}".format(
        _SCRYPT_N,
        base64.urlsafe_b64encode(salt).decode("ascii"),
        base64.urlsafe_b64encode(digest).decode("ascii"),
    )


def password_hash_matches(password: str, stored_hash: str) -> bool:
    try:
        scheme, n_text, salt_text, digest_text = stored_hash.split("$", 3)
        if scheme != "scrypt":
            return False
        n = int(n_text)
        if n != _SCRYPT_N:
            return False
        salt = base64.urlsafe_b64decode(salt_text.encode("ascii"))
        expected = base64.urlsafe_b64decode(digest_text.encode("ascii"))
        supplied = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=_SCRYPT_R,
            p=_SCRYPT_P,
            dklen=len(expected),
        )
    except (ValueError, TypeError, UnicodeEncodeError):
        return False
    return hmac.compare_digest(supplied, expected)


def generate_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def totp_code(secret: str, *, timestamp: int | None = None) -> str:
    counter = int((time.time() if timestamp is None else timestamp) // 30)
    key = _decode_base32_secret(secret)
    digest = hmac.new(key, counter.to_bytes(8, "big"), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    binary = int.from_bytes(digest[offset : offset + 4], "big") & 0x7FFFFFFF
    return f"{binary % 1_000_000:06d}"


def verify_totp(secret: str, candidate: str, *, timestamp: int | None = None) -> bool:
    if not re.fullmatch(r"\d{6}", candidate or ""):
        return False
    now = time.time() if timestamp is None else timestamp
    return any(
        hmac.compare_digest(totp_code(secret, timestamp=now + offset * 30), candidate)
        for offset in (-1, 0, 1)
    )


def otpauth_uri(email: str, secret: str) -> str:
    label = quote(f"Stock Scanner:{email}", safe="")
    issuer = quote("Stock Scanner", safe="")
    return f"otpauth://totp/{label}?secret={secret}&issuer={issuer}&algorithm=SHA1&digits=6&period=30"


def encrypt_totp_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode("ascii")).decode("ascii")


def decrypt_totp_secret(encrypted: str) -> str:
    try:
        return _fernet().decrypt(encrypted.encode("ascii")).decode("ascii")
    except (InvalidToken, UnicodeDecodeError, ValueError) as exc:
        logger.error("Stored MFA secret could not be decrypted")
        raise HTTPException(status_code=503, detail="MFA configuration is unavailable.") from exc


def _fernet() -> Fernet:
    material = hashlib.sha256(server_auth._session_secret().encode("utf-8")).digest()
    return Fernet(base64.urlsafe_b64encode(material))


def _decode_base32_secret(secret: str) -> bytes:
    padding = "=" * (-len(secret) % 8)
    return base64.b32decode(secret + padding, casefold=True)


def _recovery_code_hash(code: str) -> str:
    normalized = re.sub(r"[-\s]", "", code).upper()
    return hashlib.sha256(normalized.encode("ascii")).hexdigest()


def _new_recovery_codes() -> tuple[list[str], list[str]]:
    codes = [secrets.token_hex(5).upper() for _ in range(_RECOVERY_CODE_COUNT)]
    return codes, [_recovery_code_hash(code) for code in codes]


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def get_bootstrap_state(db: Session) -> AuthSystemState | None:
    return db.query(AuthSystemState).filter(AuthSystemState.id == 1).first()


def get_auth_status(request: Request, db: Session) -> AuthStatus:
    if not server_auth.server_auth_required():
        return AuthStatus(
            required=False,
            configured=True,
            authenticated=True,
            bootstrap_required=False,
            message="Server authentication is disabled.",
        )

    state = get_bootstrap_state(db)
    bootstrap_required = not bool(state and state.initialized)
    account = current_user(request, db)
    configured = server_auth.multi_user_auth_configured(
        bootstrap_required=bootstrap_required,
    )
    return AuthStatus(
        required=True,
        configured=configured,
        authenticated=account is not None,
        bootstrap_required=bootstrap_required,
        message=(
            "Server authentication is required but not configured."
            if not configured
            else "Authenticated." if account else "Authentication required."
        ),
        user=(
            {"id": account.id, "email": account.email, "role": account.role}
            if account
            else None
        ),
    )


def current_user(request: Request, db: Session) -> UserAccount | None:
    token = request.cookies.get(server_auth.settings.server_auth_cookie_name)
    if not token:
        return None
    try:
        claims = server_auth.decode_user_auth_token(token, purpose="user_session")
        subject = str(claims["sub"])
        user_id = int(subject.removeprefix("user:"))
        version = int(claims["version"])
    except (AuthTokenError, KeyError, TypeError, ValueError):
        return None
    user = db.get(UserAccount, user_id)
    if (
        user is None
        or not user.is_active
        or not user.mfa_secret_encrypted
        or user.session_version != version
    ):
        return None
    return user


def require_user_session(
    request: Request,
    db: Session = Depends(get_db),
) -> UserAccount | None:
    db.info["auth_user_id"] = None
    if not server_auth.server_auth_required():
        return None
    state = get_bootstrap_state(db)
    if not server_auth.multi_user_auth_configured(
        bootstrap_required=not bool(state and state.initialized),
    ):
        raise HTTPException(
            status_code=503,
            detail=(
                "Multi-user authentication requires a session secret and, before "
                "initial setup, SERVER_AUTH_PASSWORD."
            ),
        )
    user = current_user(request, db)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required")
    db.info["auth_user_id"] = user.id
    return user


def require_admin_user(
    user: UserAccount | None = Depends(require_user_session),
) -> UserAccount:
    if user is None or user.role != "admin":
        raise HTTPException(status_code=403, detail="Administrator access required.")
    return user


def begin_admin_bootstrap(
    db: Session,
    *,
    server_password: str,
    email: str,
    password: str,
) -> tuple[UserAccount, str, str]:
    if not server_auth.password_matches(server_password):
        raise HTTPException(status_code=401, detail="Invalid bootstrap credentials.")
    normalized_email = normalize_email(email)
    password_hash = hash_password(password)

    state = get_bootstrap_state(db)
    if state is None:
        state = AuthSystemState(id=1, initialized=False)
        db.add(state)
        db.flush()
    state = (
        db.query(AuthSystemState)
        .filter(AuthSystemState.id == 1)
        .with_for_update()
        .one()
    )
    if state.initialized or db.query(UserAccount.id).filter(UserAccount.is_active.is_(True)).first():
        raise HTTPException(status_code=409, detail="Initial administrator is already configured.")

    db.query(UserAccount).filter(UserAccount.is_active.is_(False)).delete(
        synchronize_session=False,
    )
    secret = generate_totp_secret()
    account = UserAccount(
        email=normalized_email,
        password_hash=password_hash,
        role="admin",
        is_active=False,
        mfa_secret_encrypted=encrypt_totp_secret(secret),
        recovery_code_hashes=[],
        session_version=0,
    )
    db.add(account)
    db.flush()
    db.query(UserWatchlist).filter(UserWatchlist.owner_id.is_(None)).update(
        {UserWatchlist.owner_id: account.id},
        synchronize_session=False,
    )
    db.query(Conversation).filter(Conversation.owner_id.is_(None)).update(
        {Conversation.owner_id: account.id},
        synchronize_session=False,
    )
    db.commit()
    db.refresh(account)
    token = server_auth.issue_user_auth_token(
        account.id,
        account.session_version,
        purpose="mfa_enrollment",
        ttl_seconds=600,
    )
    return account, secret, token


def create_invitation(
    db: Session,
    *,
    admin: UserAccount,
    email: str,
    role: str = "user",
) -> tuple[str, datetime]:
    normalized_email = normalize_email(email)
    if role not in {"user", "admin"}:
        raise HTTPException(status_code=422, detail="Invalid account role.")
    existing = (
        db.query(UserAccount)
        .filter(UserAccount.email == normalized_email)
        .first()
    )
    if existing is not None:
        if existing.is_active:
            raise HTTPException(status_code=409, detail="An account already exists for this email.")
        db.delete(existing)
    db.query(AuthInvitation).filter(
        AuthInvitation.email == normalized_email,
        AuthInvitation.used_at.is_(None),
    ).delete(synchronize_session=False)
    raw_token = secrets.token_urlsafe(32)
    expires_at = _now_utc() + timedelta(hours=_INVITATION_TTL_HOURS)
    db.add(
        AuthInvitation(
            token_hash=hashlib.sha256(raw_token.encode("ascii")).hexdigest(),
            email=normalized_email,
            role=role,
            created_by_id=admin.id,
            expires_at=expires_at,
        )
    )
    db.commit()
    return raw_token, expires_at


def begin_invitation_enrollment(
    db: Session,
    *,
    invitation_token: str,
    password: str,
) -> tuple[UserAccount, str, str]:
    token_hash = hashlib.sha256(invitation_token.encode("utf-8")).hexdigest()
    invitation = (
        db.query(AuthInvitation)
        .filter(AuthInvitation.token_hash == token_hash)
        .with_for_update()
        .first()
    )
    now = _now_utc()
    if (
        invitation is None
        or invitation.used_at is not None
        or _as_utc(invitation.expires_at) <= now
    ):
        raise HTTPException(status_code=400, detail="Invitation is invalid or expired.")
    if db.query(UserAccount.id).filter(UserAccount.email == invitation.email).first():
        raise HTTPException(status_code=409, detail="An account already exists for this email.")

    secret = generate_totp_secret()
    account = UserAccount(
        email=invitation.email,
        password_hash=hash_password(password),
        role=invitation.role,
        is_active=False,
        mfa_secret_encrypted=encrypt_totp_secret(secret),
        recovery_code_hashes=[],
        session_version=0,
    )
    db.add(account)
    invitation.used_at = now
    db.commit()
    db.refresh(account)
    token = server_auth.issue_user_auth_token(
        account.id,
        account.session_version,
        purpose="mfa_enrollment",
        ttl_seconds=600,
    )
    return account, secret, token


def complete_mfa_enrollment(
    db: Session,
    *,
    enrollment_token: str,
    code: str,
) -> tuple[UserAccount, list[str]]:
    try:
        claims = server_auth.decode_user_auth_token(
            enrollment_token,
            purpose="mfa_enrollment",
        )
        user_id = int(str(claims["sub"]).removeprefix("user:"))
        version = int(claims["version"])
    except (AuthTokenError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Enrollment session expired.") from exc

    account = db.query(UserAccount).filter(UserAccount.id == user_id).with_for_update().first()
    if account is None or account.is_active or account.session_version != version:
        raise HTTPException(status_code=401, detail="Enrollment session expired.")
    if not account.mfa_secret_encrypted:
        raise HTTPException(status_code=503, detail="MFA enrollment is unavailable.")
    secret = decrypt_totp_secret(account.mfa_secret_encrypted)
    if not verify_totp(secret, code):
        raise HTTPException(status_code=401, detail="Invalid authenticator code.")

    codes, hashes = _new_recovery_codes()
    account.recovery_code_hashes = hashes
    account.is_active = True
    state = get_bootstrap_state(db)
    if state is None:
        state = AuthSystemState(id=1, initialized=True)
        db.add(state)
    else:
        state.initialized = True
    db.commit()
    db.refresh(account)
    return account, codes


def authenticate_user(
    db: Session,
    *,
    email: str,
    password: str,
    mfa_code: str,
) -> UserAccount:
    normalized_email = normalize_email(email)
    account = (
        db.query(UserAccount)
        .filter(UserAccount.email == normalized_email)
        .with_for_update()
        .first()
    )
    if account is None:
        hashlib.scrypt(
            password.encode("utf-8"),
            salt=b"stockscanner-auth-salt",
            n=_SCRYPT_N,
            r=_SCRYPT_R,
            p=_SCRYPT_P,
            dklen=32,
        )
        raise HTTPException(status_code=401, detail="Invalid email, password, or MFA code.")
    if account.locked_until and _as_utc(account.locked_until) > _now_utc():
        raise HTTPException(status_code=429, detail="Too many failed sign-in attempts. Try again later.")
    if not account.is_active or not password_hash_matches(password, account.password_hash):
        _record_login_failure(db, account)
        raise HTTPException(status_code=401, detail="Invalid email, password, or MFA code.")
    if not account.mfa_secret_encrypted:
        raise HTTPException(status_code=503, detail="MFA configuration is unavailable.")

    secret = decrypt_totp_secret(account.mfa_secret_encrypted)
    if not verify_totp(secret, mfa_code) and not _consume_recovery_code(account, mfa_code):
        _record_login_failure(db, account)
        raise HTTPException(status_code=401, detail="Invalid email, password, or MFA code.")

    account.failed_login_attempts = 0
    account.locked_until = None
    db.commit()
    return account


def _record_login_failure(db: Session, account: UserAccount) -> None:
    account.failed_login_attempts += 1
    if account.failed_login_attempts >= _LOGIN_FAILURE_LIMIT:
        account.failed_login_attempts = 0
        account.locked_until = _now_utc() + timedelta(minutes=_LOGIN_LOCK_MINUTES)
    db.commit()


def _consume_recovery_code(account: UserAccount, candidate: str) -> bool:
    try:
        supplied_hash = _recovery_code_hash(candidate)
    except (UnicodeEncodeError, AttributeError):
        return False
    hashes = list(account.recovery_code_hashes or [])
    for index, stored_hash in enumerate(hashes):
        if hmac.compare_digest(str(stored_hash), supplied_hash):
            hashes.pop(index)
            account.recovery_code_hashes = hashes
            return True
    return False


def issue_user_session(account: UserAccount) -> str:
    return server_auth.issue_user_auth_token(
        account.id,
        account.session_version,
        purpose="user_session",
    )


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)
