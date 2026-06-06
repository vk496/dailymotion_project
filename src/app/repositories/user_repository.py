"""User data-access layer (raw asyncpg, no ORM).

Each method takes an optional ``conn``: passed mid-transaction to join the caller's
unit of work, otherwise the pool runs the statement standalone.
"""

import asyncpg

from app.domain.errors import UserAlreadyExists
from app.domain.models import User
from app.domain.ports import Conn
from app.repositories import _sql
from app.repositories.mappers import record_to_user


class UserRepository:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    def _exec(self, conn: Conn | None):
        return conn if conn is not None else self._pool

    async def create(
        self,
        *,
        email_ciphertext: bytes,
        email_bidx: bytes,
        password_hash: str,
        conn: Conn | None = None,
    ) -> User:
        try:
            record = await self._exec(conn).fetchrow(
                _sql.INSERT_USER, email_ciphertext, email_bidx, password_hash
            )
        except asyncpg.UniqueViolationError as exc:
            # Translate the storage-level constraint into a domain error.
            raise UserAlreadyExists() from exc
        return record_to_user(record)

    async def get_by_blind_index(
        self, email_bidx: bytes, *, conn: Conn | None = None
    ) -> User | None:
        """Look up by the email blind index — which is the user's id (primary key)."""
        record = await self._exec(conn).fetchrow(_sql.SELECT_USER_BY_BIDX, email_bidx)
        return record_to_user(record) if record else None

    async def mark_activated(self, email_bidx: bytes, *, conn: Conn | None = None) -> bool:
        """Flip PENDING→ACTIVE. Returns False if the user was not pending."""
        record = await self._exec(conn).fetchrow(_sql.MARK_USER_ACTIVATED, email_bidx)
        return record is not None

    async def upsert_opaque(
        self, *, email_ciphertext: bytes, email_bidx: bytes, opaque_record: bytes
    ) -> None:
        """Store an OPAQUE credential for this email (creating the user if new)."""
        await self._pool.execute(
            _sql.UPSERT_OPAQUE_USER, email_ciphertext, email_bidx, opaque_record
        )
