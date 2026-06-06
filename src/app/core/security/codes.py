"""The spec's 4-digit activation code.

Lives only in Redis under the one-minute TTL, never in Postgres. Not hashed: the
60-second TTL on a single-use, rate-limited code is the protection.
"""

import secrets
from datetime import UTC, datetime


def utcnow() -> datetime:
    return datetime.now(UTC)


def generate_code(length: int = 4) -> str:
    """Cryptographically-random, zero-padded numeric code, e.g. '0427'."""
    return f"{secrets.randbelow(10**length):0{length}d}"
