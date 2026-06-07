"""Mints an access+refresh pair and persists the refresh token's hash.

Shared by activation and the auth service. Accepts a ``conn`` so it can run inside
the caller's transaction (e.g. activation commits the status flip and token row atomically).
"""

import uuid
from uuid import UUID

from app.core.security.tokens import TokenService
from app.domain.models import TokenPair
from app.domain.ports import Conn, RefreshTokenRepository


class TokenIssuer:
    def __init__(
        self, *, token_service: TokenService, refresh_tokens: RefreshTokenRepository
    ) -> None:
        self._tokens = token_service
        self._refresh = refresh_tokens

    async def issue(
        self, user_bidx: bytes, *, conn: Conn | None = None, family_id: UUID | None = None
    ) -> TokenPair:
        family = family_id or uuid.uuid4()
        sub = user_bidx.hex()  # the user id carried in the JWT `sub`
        access = self._tokens.create_access_token(sub)
        refresh = self._tokens.create_refresh_token(sub, str(family))
        await self._refresh.create(
            user_id=user_bidx,
            family_id=family,
            token_hash=TokenService.hash_token(refresh.token),
            expires_at=refresh.expires_at,
            conn=conn,
        )
        return TokenPair(
            access_token=access.token,
            refresh_token=refresh.token,
            access_expires_at=access.expires_at,
            refresh_expires_at=refresh.expires_at,
        )
