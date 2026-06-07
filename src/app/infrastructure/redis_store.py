"""Redis-backed adapters: captcha challenges (redis-om) + rate limiting (raw).

See ADR 0001: the evaluated data layer is the asyncpg SQL in ``repositories/``; Redis
is an ephemeral secondary store. ``CaptchaChallenge`` is a redis-om ``HashModel`` (a
modeled short-lived entity); ``RedisRateLimiter`` uses raw redis-py + a Lua script,
since atomic sliding-window counters fit commands better than an OM.

redis-om reads its connection from the ``REDIS_OM_URL`` env var.
"""

import math
import secrets
import time

from aredis_om import HashModel, NotFoundError
from redis.asyncio import Redis

from app.core.logging import get_logger
from app.domain.enums import CodeCheck
from app.domain.models import RateLimitResult

logger = get_logger("infra.redis")


class CaptchaChallenge(HashModel, index=True):
    """A captcha answer, stored ephemerally and addressed by its generated pk.

    ``index=True`` is required by redis-om 1.x to address models by key; we only use
    get/save/delete (never ``.find()``), so no Migrator/RediSearch index is needed.
    """

    answer: str

    class Meta:
        global_key_prefix = "captcha"
        model_key_prefix = "challenge"


class RedisCaptchaStore:
    """Implements ``domain.ports.CaptchaStore`` over redis-om."""

    async def create(self, *, answer: str, ttl_seconds: int) -> str:
        challenge = CaptchaChallenge(answer=answer)
        await challenge.save()
        # redis-om has no native TTL knob, so expire the key explicitly.
        await CaptchaChallenge.db().expire(challenge.key(), ttl_seconds)
        return challenge.pk

    async def consume(self, *, challenge_id: str) -> str | None:
        try:
            challenge = await CaptchaChallenge.get(challenge_id)
        except NotFoundError:
            return None
        await CaptchaChallenge.delete(challenge_id)
        return challenge.answer


# Atomic sliding-window log: prune old hits, count, admit-or-reject, all in one
# round-trip so concurrent requests from one IP can't race past the limit.
_SLIDING_WINDOW_LUA = """
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local max_hits = tonumber(ARGV[3])
local member = ARGV[4]
redis.call('ZREMRANGEBYSCORE', KEYS[1], 0, now - window)
local count = redis.call('ZCARD', KEYS[1])
if count < max_hits then
    redis.call('ZADD', KEYS[1], now, member)
    redis.call('PEXPIRE', KEYS[1], window)
    return {1, max_hits - count - 1, 0}
end
local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
local retry = window
if oldest[2] then
    retry = (tonumber(oldest[2]) + window) - now
end
return {0, 0, retry}
"""


class RedisRateLimiter:
    """Implements ``domain.ports.RateLimiter`` with a Redis sliding window."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis
        self._script = redis.register_script(_SLIDING_WINDOW_LUA)

    async def hit(self, *, key: str, max_hits: int, window_seconds: int) -> RateLimitResult:
        now_ms = int(time.time() * 1000)
        window_ms = window_seconds * 1000
        member = f"{now_ms}:{secrets.token_hex(6)}"  # unique per hit
        result = await self._script(keys=[key], args=[now_ms, window_ms, max_hits, member])
        allowed = bool(result[0])
        if allowed:
            return RateLimitResult(allowed=True, remaining=int(result[1]), retry_after_seconds=0)
        retry_ms = int(result[2]) if len(result) > 2 else window_ms
        return RateLimitResult(
            allowed=False, remaining=0, retry_after_seconds=max(1, math.ceil(retry_ms / 1000))
        )


# Atomic check-and-consume in one round-trip, so a code is strictly single-use.
#   1  → matched, deleted (consumed)
#   0  → present but wrong (left intact, so a typo doesn't burn the code)
#  -1  → absent (TTL elapsed or already consumed)
_CONSUME_CODE_LUA = """
local stored = redis.call('GET', KEYS[1])
if not stored then return -1 end
if stored == ARGV[1] then
    redis.call('DEL', KEYS[1])
    return 1
end
return 0
"""


class RedisVerificationCodeStore:
    """``domain.ports.VerificationCodeStore`` over a TTL'd Redis key (one per user).

    The Redis TTL is the one-minute expiry; the match-and-delete is a single atomic
    Lua step.
    """

    _PREFIX = "verification:code:"

    def __init__(self, redis: Redis) -> None:
        self._redis = redis
        self._consume = redis.register_script(_CONSUME_CODE_LUA)

    def _key(self, user_id: str) -> str:
        return f"{self._PREFIX}{user_id}"

    async def save(self, *, user_id: str, code: str, ttl_seconds: int) -> None:
        # SET ... EX overwrites any previous code (re-register = resend) and restarts the TTL.
        await self._redis.set(self._key(user_id), code, ex=max(1, ttl_seconds))

    async def consume(self, *, user_id: str, code: str) -> CodeCheck:
        result = int(await self._consume(keys=[self._key(user_id)], args=[code]))
        if result == 1:
            return CodeCheck.OK
        if result == 0:
            return CodeCheck.INVALID
        return CodeCheck.EXPIRED


class RedisOpaqueLoginStore:
    """``domain.ports.OpaqueLoginStore`` — the server's transient OPAQUE login state,
    held between the two login round-trips. One-shot: ``pop`` reads and deletes."""

    _PREFIX = "opaque:login:"

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def save(self, *, login_id: str, state: str, ttl_seconds: int) -> None:
        await self._redis.set(self._PREFIX + login_id, state, ex=max(1, ttl_seconds))

    async def pop(self, login_id: str) -> str | None:
        return await self._redis.getdel(self._PREFIX + login_id)


class RedisTokenDenylist:
    """Implements ``domain.ports.TokenDenylist`` with TTL'd Redis keys.

    A revoked ``jti`` is stored only until the token would have expired anyway, so the
    denylist self-prunes and never grows unbounded.
    """

    _PREFIX = "revoked:access:"

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def revoke(self, *, jti: str, ttl_seconds: int) -> None:
        await self._redis.set(self._PREFIX + jti, "1", ex=max(1, ttl_seconds))

    async def is_revoked(self, jti: str) -> bool:
        return bool(await self._redis.exists(self._PREFIX + jti))
