"""Integration: redis-om captcha store + the Lua sliding-window rate limiter."""

import uuid

import pytest
import pytest_asyncio
from redis.asyncio import Redis

from app.core.config import get_settings
from app.infrastructure.redis_store import RedisCaptchaStore, RedisRateLimiter

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def redis_client():
    settings = get_settings()
    client = Redis.from_url(settings.redis_url, decode_responses=True)
    try:
        await client.ping()
    except Exception as exc:  # noqa: BLE001 - redis down → skip
        pytest.skip(f"Redis not available: {exc}")
    try:
        yield client
    finally:
        await client.aclose()


async def test_captcha_store_one_shot_roundtrip(redis_client):
    store = RedisCaptchaStore()  # uses redis-om (REDIS_OM_URL)
    challenge_id = await store.create(answer="ABCDE", ttl_seconds=60)
    assert await store.consume(challenge_id=challenge_id) == "ABCDE"
    # One-shot: a second consume finds nothing.
    assert await store.consume(challenge_id=challenge_id) is None


async def test_rate_limiter_admits_then_blocks(redis_client):
    limiter = RedisRateLimiter(redis_client)
    key = f"rl:test:{uuid.uuid4().hex}"
    assert (await limiter.hit(key=key, max_hits=2, window_seconds=60)).allowed
    assert (await limiter.hit(key=key, max_hits=2, window_seconds=60)).allowed
    blocked = await limiter.hit(key=key, max_hits=2, window_seconds=60)
    assert not blocked.allowed
    assert blocked.retry_after_seconds >= 1
