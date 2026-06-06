"""Refresh-token data-access layer (raw asyncpg, no ORM).

Supports rotation with reuse detection: ``get_by_hash_for_update`` row-locks the token,
``revoke_by_hash`` conditionally revokes one, ``revoke_family`` revokes a whole lineage.
"""

from datetime import datetime
from uuid import UUID

import asyncpg

from app.domain.models import RefreshToken
from app.domain.ports import Conn
from app.repositories import _sql
from app.repositories.mappers import record_to_refresh_token


class RefreshTokenRepository:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    def _exec(self, conn: Conn | None):
        return conn if conn is not None else self._pool

    async def create(
        self,
        *,
        user_id: bytes,
        family_id: UUID,
        token_hash: str,
        expires_at: datetime,
        conn: Conn | None = None,
    ) -> RefreshToken:
        record = await self._exec(conn).fetchrow(
            _sql.INSERT_REFRESH_TOKEN, user_id, family_id, token_hash, expires_at
        )
        return record_to_refresh_token(record)

    async def get_by_hash_for_update(self, token_hash: str, *, conn: Conn) -> RefreshToken | None:
        record = await conn.fetchrow(_sql.SELECT_REFRESH_BY_HASH_FOR_UPDATE, token_hash)
        return record_to_refresh_token(record) if record else None

    async def revoke_by_hash(self, token_hash: str, *, conn: Conn | None = None) -> bool:
        record = await self._exec(conn).fetchrow(_sql.REVOKE_REFRESH_BY_HASH, token_hash)
        return record is not None

    async def revoke_family(self, family_id: UUID, *, conn: Conn | None = None) -> int:
        status = await self._exec(conn).execute(_sql.REVOKE_REFRESH_FAMILY, family_id)
        # asyncpg returns a command tag like "UPDATE 3"; the last token is the row count.
        return int(status.split()[-1])
