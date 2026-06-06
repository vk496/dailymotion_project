"""Domain entities and value objects.

Framework-free frozen dataclasses for the persisted shape of data and use-case
results. No FastAPI/Pydantic/asyncpg imports — decoupled from wire format and storage.
"""

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from .enums import UserStatus


@dataclass(frozen=True, slots=True)
class User:
    # The HMAC blind index of the email IS the identity (primary key). `id` exposes it
    # as a hex string for tokens/URLs/JSON; `email_bidx` is the raw bytes for the DB.
    email_bidx: bytes
    email_ciphertext: bytes  # AES-256-GCM blob; decryptable by the app for reminders
    password_hash: str | None  # Argon2id hash (legacy email-code path); None for OPAQUE
    opaque_record: bytes | None  # OPAQUE record (the new path); None for legacy users
    status: UserStatus
    created_at: datetime
    activated_at: datetime | None
    last_reminded_at: datetime | None

    @property
    def id(self) -> str:
        return self.email_bidx.hex()

    @property
    def is_active(self) -> bool:
        return self.status is UserStatus.ACTIVE


@dataclass(frozen=True, slots=True)
class RefreshToken:
    user_id: bytes  # the owner's email_bidx (FK → users.email_bidx)
    family_id: UUID  # rotation lineage; reuse of a rotated token revokes the family
    token_hash: str  # SHA-256 of the signed token string (the primary key)
    expires_at: datetime
    revoked_at: datetime | None
    created_at: datetime


@dataclass(frozen=True, slots=True)
class TokenPair:
    """A freshly minted access+refresh pair returned to the client."""

    access_token: str
    refresh_token: str
    access_expires_at: datetime
    refresh_expires_at: datetime
    token_type: str = "bearer"  # noqa: S105 - not a secret, the OAuth token-type label


@dataclass(frozen=True, slots=True)
class RateLimitResult:
    allowed: bool
    remaining: int
    retry_after_seconds: int
