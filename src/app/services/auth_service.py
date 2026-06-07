"""Authentication use cases: login, refresh-with-rotation, logout.

Refresh rotation with reuse detection: the token is decoded, looked up by hash and
row-locked in a tx. An already-revoked row means replay → revoke the whole family and
raise ``TokenReuseDetected``; otherwise revoke it and mint a new pair in the same
family atomically, so a token is usable exactly once.
"""

from datetime import UTC, datetime

import jwt

from app.core.config import Settings
from app.core.logging import get_logger
from app.core.security.crypto import EmailCipher
from app.core.security.passwords import Passwords
from app.core.security.tokens import TokenService
from app.domain.errors import (
    AccountNotActivated,
    InvalidCredentials,
    InvalidToken,
    RateLimited,
    TokenReuseDetected,
)
from app.domain.models import TokenPair
from app.domain.ports import (
    RateLimiter,
    RefreshTokenRepository,
    TokenDenylist,
    TransactionManager,
    UserRepository,
)
from app.services.token_issuer import TokenIssuer

logger = get_logger("service.auth")


class AuthService:
    def __init__(
        self,
        *,
        users: UserRepository,
        refresh_tokens: RefreshTokenRepository,
        token_service: TokenService,
        token_issuer: TokenIssuer,
        passwords: Passwords,
        cipher: EmailCipher,
        rate_limiter: RateLimiter,
        denylist: TokenDenylist,
        tx: TransactionManager,
        settings: Settings,
    ) -> None:
        self._users = users
        self._refresh = refresh_tokens
        self._tokens = token_service
        self._token_issuer = token_issuer
        self._passwords = passwords
        self._cipher = cipher
        self._rate_limiter = rate_limiter
        self._denylist = denylist
        self._tx = tx
        self._settings = settings

    async def login(self, *, email: str, password: str, client_ip: str) -> TokenPair:
        s = self._settings
        result = await self._rate_limiter.hit(
            key=f"rl:login:{client_ip}",
            max_hits=s.rate_limit_login_max,
            window_seconds=s.rate_limit_login_window_seconds,
        )
        if not result.allowed:
            raise RateLimited(result.retry_after_seconds)

        user = await self._users.get_by_blind_index(self._cipher.blind_index(email))
        # No password_hash → OPAQUE-only account (use the OPAQUE API) or unknown email.
        if user is None or user.password_hash is None:
            self._passwords.fake_verify(password)  # equalize timing
            raise InvalidCredentials()
        if not self._passwords.verify(user.password_hash, password):
            raise InvalidCredentials()
        if not user.is_active:
            raise AccountNotActivated()

        return await self._token_issuer.issue(user.email_bidx)

    async def refresh(self, *, refresh_token: str) -> TokenPair:
        try:
            self._tokens.decode_refresh(refresh_token)
        except jwt.PyJWTError as exc:
            raise InvalidToken() from exc

        token_hash = TokenService.hash_token(refresh_token)
        async with self._tx.transaction() as conn:
            row = await self._refresh.get_by_hash_for_update(token_hash, conn=conn)
            if row is None:
                raise InvalidToken()
            if row.revoked_at is not None:
                # Replay of a rotated token → revoke the whole family.
                await self._refresh.revoke_family(row.family_id, conn=conn)
                logger.warning(
                    "refresh token reuse detected", extra={"family_id": str(row.family_id)}
                )
                raise TokenReuseDetected()

            await self._refresh.revoke_by_hash(token_hash, conn=conn)
            pair = await self._token_issuer.issue(row.user_id, conn=conn, family_id=row.family_id)
        return pair

    async def logout(self, *, refresh_token: str, access_token: str | None = None) -> None:
        # Revoke the refresh token (best-effort; an invalid one is already useless).
        try:
            self._tokens.decode_refresh(refresh_token)
            await self._refresh.revoke_by_hash(TokenService.hash_token(refresh_token))
        except jwt.PyJWTError:
            pass
        # Revoke the access token server-side so the stateless JWT stops working now.
        if access_token:
            await self._revoke_access(access_token)

    async def _revoke_access(self, access_token: str) -> None:
        try:
            claims = self._tokens.decode_access(access_token)
        except jwt.PyJWTError:
            return  # already invalid/expired — nothing to revoke
        jti, exp = claims.get("jti"), claims.get("exp")
        if not jti or not exp:
            return
        ttl = int(exp - datetime.now(UTC).timestamp())
        if ttl > 0:
            await self._denylist.revoke(jti=jti, ttl_seconds=ttl)
