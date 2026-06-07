"""ASGI lifespan: build shared resources on startup, tear them down on shutdown.

Expensive/connection-bound objects live as process-wide singletons on ``app.state``
(pool, redis, RabbitMQ + publisher, security objects). ``Passwords`` precomputes a
dummy Argon2 hash, so it must NOT be rebuilt per request.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from redis.asyncio import Redis

from app.core.logging import get_logger
from app.core.security.crypto import EmailCipher
from app.core.security.passwords import Passwords
from app.core.security.tokens import TokenService
from app.infrastructure.db import Database
from app.infrastructure.messaging.connection import RabbitMQ, declare_email_topology
from app.infrastructure.messaging.publisher import AioPikaEmailPublisher
from app.infrastructure.opaque import OpaquePyServer, create_setup
from app.infrastructure.redis_store import (
    RedisCaptchaStore,
    RedisOpaqueLoginStore,
    RedisRateLimiter,
    RedisTokenDenylist,
    RedisVerificationCodeStore,
)

logger = get_logger("api.lifespan")


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings = app.state.settings

    db = await Database.connect(settings)
    redis: Redis = Redis.from_url(settings.redis_url, decode_responses=True)
    rabbit = await RabbitMQ.connect(settings)
    topology = await declare_email_topology(rabbit.channel, settings)

    app.state.db = db
    app.state.redis = redis
    app.state.rabbit = rabbit
    app.state.publisher = AioPikaEmailPublisher(topology.exchange, settings.email_routing_key)
    app.state.cipher = EmailCipher(
        enc_key=settings.email_enc_key_bytes,
        blind_index_key=settings.email_blind_index_key_bytes,
    )
    app.state.passwords = Passwords(
        time_cost=settings.argon2_time_cost,
        memory_cost=settings.argon2_memory_cost,
        parallelism=settings.argon2_parallelism,
    )
    app.state.token_service = TokenService(
        secret=settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
        issuer=settings.jwt_issuer,
        access_ttl_seconds=settings.access_token_ttl_seconds,
        refresh_ttl_seconds=settings.refresh_token_ttl_seconds,
    )
    app.state.captcha_store = RedisCaptchaStore()
    app.state.rate_limiter = RedisRateLimiter(redis)
    app.state.token_denylist = RedisTokenDenylist(redis)
    app.state.verification_code_store = RedisVerificationCodeStore(redis)
    app.state.opaque_server = OpaquePyServer()
    app.state.opaque_login_store = RedisOpaqueLoginStore(redis)
    # OPAQUE needs one server setup shared by all replicas; fall back to an ephemeral
    # one so the demo still boots if it's unset.
    app.state.opaque_setup = settings.opaque_server_setup or create_setup()

    logger.info("api startup complete")
    try:
        yield
    finally:
        await rabbit.disconnect()
        await redis.aclose()
        await db.disconnect()
        logger.info("api shutdown complete")
