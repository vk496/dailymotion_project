"""PostgreSQL access via an asyncpg connection pool (no ORM).

``Database`` owns the pool lifecycle and the transaction/unit-of-work mechanics; a
service opens a transaction here and threads the connection into repository calls so
writes commit atomically.

Connection budget: total connections ≈ ``max_size`` × api replicas + worker; keep under
Postgres ``max_connections``. A pgbouncer in transaction mode would need
``statement_cache_size=0`` because asyncpg uses prepared statements.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Self

import asyncpg

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger("infra.db")


class Database:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    @property
    def pool(self) -> asyncpg.Pool:
        return self._pool

    @classmethod
    async def connect(cls, settings: Settings) -> Self:
        pool = await asyncpg.create_pool(
            dsn=settings.database_url,
            min_size=settings.db_pool_min_size,
            max_size=settings.db_pool_max_size,
            command_timeout=settings.db_command_timeout,
        )
        logger.info(
            "postgres pool created",
            extra={"min_size": settings.db_pool_min_size, "max_size": settings.db_pool_max_size},
        )
        return cls(pool)

    async def disconnect(self) -> None:
        await self._pool.close()
        logger.info("postgres pool closed")

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[asyncpg.Connection]:
        """Acquire a connection and wrap it in a transaction (commit/rollback)."""
        async with self._pool.acquire() as conn, conn.transaction():
            yield conn

    async def healthy(self) -> bool:
        try:
            async with self._pool.acquire() as conn:
                return await conn.fetchval("SELECT 1") == 1
        except (asyncpg.PostgresError, OSError):
            return False
