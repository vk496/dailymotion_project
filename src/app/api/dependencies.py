"""FastAPI dependency-injection wiring.

Singletons built in the lifespan are read off ``request.app.state``; repositories and
services are assembled per request, keeping them overridable in tests.
"""

from datetime import UTC, datetime

import jwt
from fastapi import Depends, Request
from fastapi.security import (
    HTTPAuthorizationCredentials,
    HTTPBasic,
    HTTPBasicCredentials,
    HTTPBearer,
)
from redis.asyncio import Redis

from app.core.config import Settings
from app.core.security.crypto import EmailCipher
from app.core.security.passwords import Passwords
from app.core.security.tokens import TokenService
from app.domain.errors import InvalidCredentials, InvalidToken
from app.domain.models import TokenPair, User
from app.domain.ports import (
    CaptchaStore,
    EmailPublisher,
    OpaqueLoginStore,
    OpaqueServer,
    RateLimiter,
    TokenDenylist,
    VerificationCodeStore,
)
from app.infrastructure.db import Database
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import TokenResponse
from app.services.activation_service import ActivationService
from app.services.auth_service import AuthService
from app.services.captcha_service import CaptchaService
from app.services.opaque_service import OpaqueAuthService
from app.services.registration_service import RegistrationService
from app.services.token_issuer import TokenIssuer


# ── app.state singletons ──────────────────────────────────────────────────────
def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Database:
    return request.app.state.db


def get_redis(request: Request) -> Redis:
    return request.app.state.redis


def get_publisher(request: Request) -> EmailPublisher:
    return request.app.state.publisher


def get_cipher(request: Request) -> EmailCipher:
    return request.app.state.cipher


def get_passwords(request: Request) -> Passwords:
    return request.app.state.passwords


def get_token_service(request: Request) -> TokenService:
    return request.app.state.token_service


def get_rate_limiter(request: Request) -> RateLimiter:
    return request.app.state.rate_limiter


def get_captcha_store(request: Request) -> CaptchaStore:
    return request.app.state.captcha_store


def get_token_denylist(request: Request) -> TokenDenylist:
    return request.app.state.token_denylist


def get_verification_code_store(request: Request) -> VerificationCodeStore:
    return request.app.state.verification_code_store


def get_opaque_server(request: Request) -> OpaqueServer:
    return request.app.state.opaque_server


def get_opaque_login_store(request: Request) -> OpaqueLoginStore:
    return request.app.state.opaque_login_store


def get_opaque_setup(request: Request) -> str:
    return request.app.state.opaque_setup


# ── repositories (per request, stateless wrappers around the pool) ─────────────
def get_user_repository(db: Database = Depends(get_db)) -> UserRepository:
    return UserRepository(db.pool)


def get_refresh_repository(db: Database = Depends(get_db)) -> RefreshTokenRepository:
    return RefreshTokenRepository(db.pool)


# ── services ───────────────────────────────────────────────────────────────────
def get_captcha_service(
    store: CaptchaStore = Depends(get_captcha_store),
    settings: Settings = Depends(get_settings),
) -> CaptchaService:
    return CaptchaService(
        store,
        enabled=settings.captcha_enabled,
        length=settings.captcha_length,
        ttl_seconds=settings.captcha_ttl_seconds,
    )


def get_token_issuer(
    token_service: TokenService = Depends(get_token_service),
    refresh: RefreshTokenRepository = Depends(get_refresh_repository),
) -> TokenIssuer:
    return TokenIssuer(token_service=token_service, refresh_tokens=refresh)


def get_registration_service(
    users: UserRepository = Depends(get_user_repository),
    codes: VerificationCodeStore = Depends(get_verification_code_store),
    publisher: EmailPublisher = Depends(get_publisher),
    rate_limiter: RateLimiter = Depends(get_rate_limiter),
    captcha: CaptchaService = Depends(get_captcha_service),
    cipher: EmailCipher = Depends(get_cipher),
    passwords: Passwords = Depends(get_passwords),
    db: Database = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RegistrationService:
    return RegistrationService(
        users=users,
        codes=codes,
        publisher=publisher,
        rate_limiter=rate_limiter,
        captcha=captcha,
        cipher=cipher,
        passwords=passwords,
        tx=db,
        settings=settings,
    )


def get_activation_service(
    users: UserRepository = Depends(get_user_repository),
    codes: VerificationCodeStore = Depends(get_verification_code_store),
    token_issuer: TokenIssuer = Depends(get_token_issuer),
    db: Database = Depends(get_db),
) -> ActivationService:
    return ActivationService(users=users, codes=codes, token_issuer=token_issuer, tx=db)


def get_auth_service(
    users: UserRepository = Depends(get_user_repository),
    refresh: RefreshTokenRepository = Depends(get_refresh_repository),
    token_service: TokenService = Depends(get_token_service),
    token_issuer: TokenIssuer = Depends(get_token_issuer),
    passwords: Passwords = Depends(get_passwords),
    cipher: EmailCipher = Depends(get_cipher),
    rate_limiter: RateLimiter = Depends(get_rate_limiter),
    denylist: TokenDenylist = Depends(get_token_denylist),
    db: Database = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthService:
    return AuthService(
        users=users,
        refresh_tokens=refresh,
        token_service=token_service,
        token_issuer=token_issuer,
        passwords=passwords,
        cipher=cipher,
        rate_limiter=rate_limiter,
        denylist=denylist,
        tx=db,
        settings=settings,
    )


def get_opaque_service(
    opaque: OpaqueServer = Depends(get_opaque_server),
    users: UserRepository = Depends(get_user_repository),
    codes: VerificationCodeStore = Depends(get_verification_code_store),
    publisher: EmailPublisher = Depends(get_publisher),
    captcha: CaptchaService = Depends(get_captcha_service),
    login_store: OpaqueLoginStore = Depends(get_opaque_login_store),
    token_issuer: TokenIssuer = Depends(get_token_issuer),
    cipher: EmailCipher = Depends(get_cipher),
    settings: Settings = Depends(get_settings),
    setup: str = Depends(get_opaque_setup),
) -> OpaqueAuthService:
    return OpaqueAuthService(
        opaque=opaque,
        users=users,
        codes=codes,
        publisher=publisher,
        captcha=captcha,
        login_store=login_store,
        token_issuer=token_issuer,
        cipher=cipher,
        settings=settings,
        setup=setup,
    )


# ── authentication dependencies ────────────────────────────────────────────────
_bearer = HTTPBearer(auto_error=False)
_basic = HTTPBasic(auto_error=False)


async def get_current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    token_service: TokenService = Depends(get_token_service),
    users: UserRepository = Depends(get_user_repository),
    denylist: TokenDenylist = Depends(get_token_denylist),
) -> User:
    """Resolve the bearer (access-token) authenticated user, for /me."""
    if creds is None:
        raise InvalidToken("Missing bearer token")
    try:
        claims = token_service.decode_access(creds.credentials)
        email_bidx = bytes.fromhex(claims["sub"])  # sub is the hex email blind index
    except (jwt.PyJWTError, ValueError, KeyError) as exc:
        raise InvalidToken() from exc
    # Reject tokens revoked at logout (server-side), even if still unexpired.
    if await denylist.is_revoked(claims.get("jti", "")):
        raise InvalidToken("Token has been revoked")
    user = await users.get_by_blind_index(email_bidx)
    if user is None:
        raise InvalidToken()
    return user


async def get_optional_access_token(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> str | None:
    """The raw Bearer access token if present (used by /logout to revoke it)."""
    return creds.credentials if creds else None


async def basic_auth_user(
    creds: HTTPBasicCredentials | None = Depends(_basic),
    users: UserRepository = Depends(get_user_repository),
    passwords: Passwords = Depends(get_passwords),
    cipher: EmailCipher = Depends(get_cipher),
) -> User:
    """Resolve the Basic-auth (email:password) user for /activate; works for PENDING users.

    Runs a dummy verify for unknown emails so timing does not reveal account existence.
    """
    if creds is None:
        raise InvalidCredentials("Missing Basic auth credentials")
    user = await users.get_by_blind_index(cipher.blind_index(creds.username))
    if user is None or user.password_hash is None:
        passwords.fake_verify(creds.password)
        raise InvalidCredentials()
    if not passwords.verify(user.password_hash, creds.password):
        raise InvalidCredentials()
    return user


# ── small helpers ────────────────────────────────────────────────────────────
def get_client_ip(request: Request) -> str:
    """Best-effort client IP, trusting Traefik's X-Forwarded-For first hop."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def to_token_response(pair: TokenPair) -> TokenResponse:
    expires_in = int((pair.access_expires_at - datetime.now(UTC)).total_seconds())
    return TokenResponse(
        access_token=pair.access_token,
        refresh_token=pair.refresh_token,
        token_type=pair.token_type,
        expires_in=max(0, expires_in),
    )
