"""asyncpg.Record → domain model mapping. asyncpg already decodes Postgres types to
Python natives, so this is a straight projection.
"""

from typing import Any

from app.domain.enums import UserStatus
from app.domain.models import RefreshToken, User


def record_to_user(record: Any) -> User:
    opaque = record["opaque_record"]
    return User(
        email_bidx=bytes(record["email_bidx"]),
        email_ciphertext=bytes(record["email_ciphertext"]),
        password_hash=record["password_hash"],
        opaque_record=bytes(opaque) if opaque is not None else None,
        status=UserStatus(record["status"]),
        created_at=record["created_at"],
        activated_at=record["activated_at"],
        last_reminded_at=record["last_reminded_at"],
    )


def record_to_refresh_token(record: Any) -> RefreshToken:
    return RefreshToken(
        user_id=bytes(record["user_id"]),
        family_id=record["family_id"],
        token_hash=record["token_hash"],
        expires_at=record["expires_at"],
        revoked_at=record["revoked_at"],
        created_at=record["created_at"],
    )
