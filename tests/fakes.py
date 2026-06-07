"""In-memory implementations of every domain port, for fast unit tests.

These let us exercise the service layer with zero I/O — the whole point of the
``domain.ports`` seam. They are deliberately simple but honor the contracts that
matter (uniqueness, single-use codes, refresh revocation/reuse).
"""

import contextlib
from dataclasses import replace
from datetime import datetime, timedelta
from uuid import uuid4

from app.core.security.codes import utcnow
from app.domain.enums import CodeCheck, UserStatus
from app.domain.errors import UserAlreadyExists
from app.domain.models import RateLimitResult, RefreshToken, User


class FakeTransactionManager:
    @contextlib.asynccontextmanager
    async def transaction(self):
        yield None  # fakes ignore the connection handle


class FakeUserRepository:
    """Keyed by email_bidx — which is the user's id (primary key)."""

    def __init__(self) -> None:
        self.by_bidx: dict[bytes, User] = {}

    async def create(self, *, email_ciphertext, email_bidx, password_hash, conn=None) -> User:
        if email_bidx in self.by_bidx:
            raise UserAlreadyExists()
        user = User(
            email_bidx=email_bidx,
            email_ciphertext=email_ciphertext,
            password_hash=password_hash,
            opaque_record=None,
            status=UserStatus.PENDING,
            created_at=utcnow(),
            activated_at=None,
            last_reminded_at=None,
        )
        self.by_bidx[email_bidx] = user
        return user

    async def upsert_opaque(self, *, email_ciphertext, email_bidx, opaque_record) -> None:
        existing = self.by_bidx.get(email_bidx)
        if existing is not None:
            self.by_bidx[email_bidx] = replace(existing, opaque_record=opaque_record)
        else:
            self.by_bidx[email_bidx] = User(
                email_bidx=email_bidx,
                email_ciphertext=email_ciphertext,
                password_hash=None,
                opaque_record=opaque_record,
                status=UserStatus.PENDING,
                created_at=utcnow(),
                activated_at=None,
                last_reminded_at=None,
            )

    async def get_by_blind_index(self, email_bidx, *, conn=None) -> User | None:
        return self.by_bidx.get(email_bidx)

    async def mark_activated(self, email_bidx, *, conn=None) -> bool:
        user = self.by_bidx.get(email_bidx)
        if user is None or user.is_active:
            return False
        self.by_bidx[email_bidx] = replace(user, status=UserStatus.ACTIVE, activated_at=utcnow())
        return True


class FakeVerificationCodeStore:
    """In-memory mirror of the Redis store: one code per user, with expiry.

    Expiry uses an explicit ``expires_at`` vs ``utcnow()`` so ``freezegun`` can drive
    the one-minute window (the real store relies on Redis' own TTL).
    """

    def __init__(self) -> None:
        self.items: dict[str, tuple[str, datetime]] = {}  # user_id (hex bidx) -> (code, expires_at)

    async def save(self, *, user_id, code, ttl_seconds) -> None:
        self.items[user_id] = (code, utcnow() + timedelta(seconds=ttl_seconds))

    async def consume(self, *, user_id, code) -> CodeCheck:
        entry = self.items.get(user_id)
        if entry is None:
            return CodeCheck.EXPIRED
        stored, expires_at = entry
        if utcnow() > expires_at:
            del self.items[user_id]
            return CodeCheck.EXPIRED
        if stored == code:
            del self.items[user_id]
            return CodeCheck.OK
        return CodeCheck.INVALID


class FakeRefreshTokenRepository:
    def __init__(self) -> None:
        self.rows: dict[str, RefreshToken] = {}

    async def create(
        self, *, user_id, family_id, token_hash, expires_at, conn=None
    ) -> RefreshToken:
        token = RefreshToken(
            user_id=user_id,
            family_id=family_id,
            token_hash=token_hash,
            expires_at=expires_at,
            revoked_at=None,
            created_at=utcnow(),
        )
        self.rows[token_hash] = token
        return token

    async def get_by_hash_for_update(self, token_hash, *, conn) -> RefreshToken | None:
        return self.rows.get(token_hash)

    async def revoke_by_hash(self, token_hash, *, conn=None) -> bool:
        token = self.rows.get(token_hash)
        if token is None or token.revoked_at is not None:
            return False
        self.rows[token_hash] = replace(token, revoked_at=utcnow())
        return True

    async def revoke_family(self, family_id, *, conn=None) -> int:
        count = 0
        for h, token in list(self.rows.items()):
            if token.family_id == family_id and token.revoked_at is None:
                self.rows[h] = replace(token, revoked_at=utcnow())
                count += 1
        return count


class FakeEmailPublisher:
    def __init__(self) -> None:
        self.published: list[dict] = []

    async def publish_verification_email(self, *, to_email, code, user_id) -> None:
        self.published.append({"to_email": to_email, "code": code, "user_id": user_id})


class FakeEmailClient:
    def __init__(self, *, fail: bool = False) -> None:
        self.sent: list[tuple[str, str]] = []
        self.fail = fail

    async def send_verification_email(self, *, to_email, code) -> None:
        if self.fail:
            raise RuntimeError("third-party email API is down")
        self.sent.append((to_email, code))


class FakeRateLimiter:
    def __init__(self, *, allow: bool = True) -> None:
        self.allow = allow

    async def hit(self, *, key, max_hits, window_seconds) -> RateLimitResult:
        if self.allow:
            return RateLimitResult(allowed=True, remaining=max_hits - 1, retry_after_seconds=0)
        return RateLimitResult(allowed=False, remaining=0, retry_after_seconds=30)


class FakeCaptchaStore:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def create(self, *, answer, ttl_seconds) -> str:
        challenge_id = uuid4().hex
        self.store[challenge_id] = answer
        return challenge_id

    async def consume(self, *, challenge_id) -> str | None:
        return self.store.pop(challenge_id, None)


class FakeTokenDenylist:
    def __init__(self) -> None:
        self.revoked: set[str] = set()

    async def revoke(self, *, jti, ttl_seconds) -> None:
        self.revoked.add(jti)

    async def is_revoked(self, jti) -> bool:
        return jti in self.revoked
