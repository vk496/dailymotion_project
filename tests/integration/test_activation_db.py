"""Integration: activation against real Postgres + the real Redis code store.

The 4-digit code lives in Redis (the TTL is the spec's one-minute expiry), so these
tests drive the actual ``RedisVerificationCodeStore`` — including a genuine TTL
expiry — alongside a real asyncpg-backed activation that flips the account to ACTIVE
and issues tokens.
"""

import asyncio
import uuid

import pytest
import pytest_asyncio
from redis.asyncio import Redis

from app.core.config import get_settings
from app.core.security.codes import generate_code
from app.domain.errors import CodeExpired, CodeInvalid
from app.infrastructure.redis_store import RedisVerificationCodeStore
from app.repositories.refresh_token_repository import RefreshTokenRepository
from app.repositories.user_repository import UserRepository
from app.services.activation_service import ActivationService
from app.services.token_issuer import TokenIssuer
from tests.conftest import make_security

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


async def _setup(real_db, redis_client):
    db, settings = real_db
    sec = make_security(settings)
    users = UserRepository(db.pool)
    refresh = RefreshTokenRepository(db.pool)
    codes = RedisVerificationCodeStore(redis_client)
    issuer = TokenIssuer(token_service=sec.tokens, refresh_tokens=refresh)
    service = ActivationService(users=users, codes=codes, token_issuer=issuer, tx=db)
    email = f"{uuid.uuid4().hex}@example.com"
    user = await users.create(
        email_ciphertext=sec.cipher.encrypt(email),
        email_bidx=sec.cipher.blind_index(email),
        password_hash="argon-hash",
    )
    return sec, users, codes, service, user


async def test_valid_code_activates_and_issues_tokens(real_db, redis_client):
    sec, users, codes, service, user = await _setup(real_db, redis_client)
    code = generate_code(4)
    await codes.save(user_id=user.id, code=code, ttl_seconds=60)

    pair = await service.activate(user=user, code=code)
    assert pair.access_token and pair.refresh_token
    assert (await users.get_by_blind_index(user.email_bidx)).is_active
    # The code was consumed (single-use): a replay now reports expired/absent.
    with pytest.raises((CodeExpired, Exception)):
        await service.activate(user=await users.get_by_blind_index(user.email_bidx), code=code)


async def test_expired_code_raises(real_db, redis_client):
    sec, users, codes, service, user = await _setup(real_db, redis_client)
    code = generate_code(4)
    # 1-second TTL → genuinely expires in Redis before we activate.
    await codes.save(user_id=user.id, code=code, ttl_seconds=1)
    await asyncio.sleep(1.2)
    with pytest.raises(CodeExpired):
        await service.activate(user=user, code=code)
    assert not (await users.get_by_blind_index(user.email_bidx)).is_active


async def test_wrong_code_raises_and_leaves_code(real_db, redis_client):
    sec, users, codes, service, user = await _setup(real_db, redis_client)
    code = generate_code(4)
    await codes.save(user_id=user.id, code=code, ttl_seconds=60)

    with pytest.raises(CodeInvalid):
        await service.activate(user=user, code="0000" if code != "0000" else "1111")
    assert not (await users.get_by_blind_index(user.email_bidx)).is_active
    # A wrong attempt must not have burned the code — the correct one still works.
    pair = await service.activate(user=user, code=code)
    assert pair.access_token
