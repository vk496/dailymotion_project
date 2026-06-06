"""Protocol ports: the dependency-inversion seam services depend on. Infrastructure
provides concrete impls; tests substitute fakes (structural typing, no import).

``Conn`` is an opaque DB connection/transaction handle (asyncpg in practice).
Repositories take an optional ``conn`` so the service owns the transaction
boundary (unit of work) and composes multiple writes atomically.
"""

from contextlib import AbstractAsyncContextManager
from datetime import datetime
from typing import Any, Protocol
from uuid import UUID

from .enums import CodeCheck
from .models import RateLimitResult, RefreshToken, User

Conn = Any


class TransactionManager(Protocol):
    """Yields a connection bound to a transaction (commit on exit, rollback on error)."""

    def transaction(self) -> AbstractAsyncContextManager[Conn]: ...


class UserRepository(Protocol):
    async def create(
        self,
        *,
        email_ciphertext: bytes,
        email_bidx: bytes,
        password_hash: str,
        conn: Conn | None = None,
    ) -> User: ...

    async def get_by_blind_index(
        self, email_bidx: bytes, *, conn: Conn | None = None
    ) -> User | None: ...

    async def mark_activated(self, email_bidx: bytes, *, conn: Conn | None = None) -> bool: ...

    async def upsert_opaque(
        self, *, email_ciphertext: bytes, email_bidx: bytes, opaque_record: bytes
    ) -> None: ...


class VerificationCodeStore(Protocol):
    """Ephemeral store for the 4-digit activation code (Redis, not the DB).

    Code lives under a TTL (the spec's one-minute expiry); ``consume`` is atomic,
    so a code is strictly single-use.
    """

    async def save(self, *, user_id: str, code: str, ttl_seconds: int) -> None:
        """Store the user's current code (replacing any previous one) with a TTL.

        ``user_id`` is the user's id (the hex email blind index).
        """
        ...

    async def consume(self, *, user_id: str, code: str) -> CodeCheck:
        """Atomically check the code and, on a match, delete it.

        ``INVALID`` leaves the code intact so a typo doesn't burn it.
        """
        ...


class RefreshTokenRepository(Protocol):
    async def create(
        self,
        *,
        user_id: bytes,
        family_id: UUID,
        token_hash: str,
        expires_at: datetime,
        conn: Conn | None = None,
    ) -> RefreshToken: ...

    async def get_by_hash_for_update(
        self, token_hash: str, *, conn: Conn
    ) -> RefreshToken | None: ...

    async def revoke_by_hash(self, token_hash: str, *, conn: Conn | None = None) -> bool: ...

    async def revoke_family(self, family_id: UUID, *, conn: Conn | None = None) -> int: ...


class EmailPublisher(Protocol):
    """Enqueues the 'send verification email' job (does not send it)."""

    async def publish_verification_email(
        self, *, to_email: str, code: str, user_id: str
    ) -> None: ...


class EmailClient(Protocol):
    """Calls the third-party email HTTP API. Raises on permanent failure."""

    async def send_verification_email(self, *, to_email: str, code: str) -> None: ...


class RateLimiter(Protocol):
    async def hit(self, *, key: str, max_hits: int, window_seconds: int) -> RateLimitResult: ...


class CaptchaStore(Protocol):
    async def create(self, *, answer: str, ttl_seconds: int) -> str:
        """Persist a challenge answer with TTL and return its generated id."""
        ...

    async def consume(self, *, challenge_id: str) -> str | None:
        """Return the stored answer and delete it (one-shot). None if missing/expired."""
        ...


class OpaqueServer(Protocol):
    """Server-side OPAQUE message handling. Wire messages are base64url strings;
    the persisted record is raw ``bytes``. The server never sees the password."""

    def registration_response(self, *, setup: str, request: str, credential_id: str) -> str: ...

    def registration_record(self, *, upload: str) -> bytes:
        """The user's OPAQUE record to persist (decoded to bytes)."""
        ...

    def login_response(
        self, *, setup: str, record: bytes, request: str, credential_id: str
    ) -> tuple[str, str]:
        """Return ``(response_for_client, server_login_state)``."""
        ...

    def login_finish(self, *, finish: str, login_state: str) -> str:
        """Return the shared session key. Raises if authentication failed."""
        ...


class OpaqueLoginStore(Protocol):
    """Short-lived server login state held between the two login round-trips."""

    async def save(self, *, login_id: str, state: str, ttl_seconds: int) -> None: ...

    async def pop(self, login_id: str) -> str | None: ...


class TokenDenylist(Protocol):
    """Server-side revocation of otherwise-stateless access tokens, keyed by ``jti``.

    On logout the ``jti`` is stored until expiry; every authenticated request
    checks membership, so a logged-out token is rejected immediately.
    """

    async def revoke(self, *, jti: str, ttl_seconds: int) -> None: ...

    async def is_revoked(self, jti: str) -> bool: ...
