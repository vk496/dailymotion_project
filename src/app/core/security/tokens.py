"""JWT access/refresh token minting & verification.

* Access token: short-lived stateless bearer (``type=access``).
* Refresh token: longer-lived (``type=refresh``); carries ``family_id`` (rotation
  lineage) and a unique ``jti``. Only the SHA-256 of the token is persisted, so a
  DB breach yields no usable refresh token. Rotation/reuse detection live in the
  auth service; this module only mints and decodes.

Decoding raises ``jwt.PyJWTError`` subclasses; callers map them to domain errors.
"""

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

ACCESS_TOKEN_TYPE = "access"  # noqa: S105 - a token-type label, not a secret
REFRESH_TOKEN_TYPE = "refresh"  # noqa: S105 - a token-type label, not a secret


def _utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class MintedToken:
    token: str
    expires_at: datetime


@dataclass(frozen=True)
class MintedRefreshToken:
    token: str
    jti: str
    family_id: str
    expires_at: datetime


class TokenService:
    """Encode/decode JWTs and hash refresh tokens for storage."""

    def __init__(
        self,
        *,
        secret: str,
        algorithm: str,
        issuer: str,
        access_ttl_seconds: int,
        refresh_ttl_seconds: int,
    ) -> None:
        self._secret = secret
        self._algorithm = algorithm
        self._issuer = issuer
        self._access_ttl = access_ttl_seconds
        self._refresh_ttl = refresh_ttl_seconds

    # ── minting ────────────────────────────────────────────────────────────────
    def create_access_token(self, user_id: str) -> MintedToken:
        now = _utcnow()
        expires_at = now + timedelta(seconds=self._access_ttl)
        payload = {
            "sub": user_id,
            "type": ACCESS_TOKEN_TYPE,
            "iss": self._issuer,
            "iat": now,
            "exp": expires_at,
            "jti": uuid.uuid4().hex,
        }
        return MintedToken(self._encode(payload), expires_at)

    def create_refresh_token(self, user_id: str, family_id: str) -> MintedRefreshToken:
        # Caller owns the family id (kept in sync with refresh_tokens); we just embed it.
        now = _utcnow()
        expires_at = now + timedelta(seconds=self._refresh_ttl)
        family = family_id
        jti = uuid.uuid4().hex
        payload = {
            "sub": user_id,
            "type": REFRESH_TOKEN_TYPE,
            "iss": self._issuer,
            "iat": now,
            "exp": expires_at,
            "jti": jti,
            "fam": family,
        }
        return MintedRefreshToken(self._encode(payload), jti, family, expires_at)

    # ── verification ─────────────────────────────────────────────────────────────
    def decode_access(self, token: str) -> dict:
        return self._decode(token, expected_type=ACCESS_TOKEN_TYPE)

    def decode_refresh(self, token: str) -> dict:
        return self._decode(token, expected_type=REFRESH_TOKEN_TYPE)

    # ── helpers ───────────────────────────────────────────────────────────────────
    @staticmethod
    def hash_token(token: str) -> str:
        """SHA-256 of a (high-entropy, signed) token string, for at-rest storage."""
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def _encode(self, payload: dict) -> str:
        return jwt.encode(payload, self._secret, algorithm=self._algorithm)

    def _decode(self, token: str, *, expected_type: str) -> dict:
        claims = jwt.decode(
            token,
            self._secret,
            algorithms=[self._algorithm],
            issuer=self._issuer,
            options={"require": ["exp", "iat", "sub", "iss"]},
        )
        if claims.get("type") != expected_type:
            raise jwt.InvalidTokenError(f"expected {expected_type} token")
        return claims
