"""Shared pytest fixtures.

``make_settings`` builds a fully-valid ``Settings`` without touching the
environment, with cheap Argon2 parameters and captcha disabled so unit tests are
fast and hermetic. Integration tests (marked ``integration``) read real backend
URLs from the environment instead.
"""

import base64
from pathlib import Path
from types import SimpleNamespace

import asyncpg
import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport

from app.api.app import create_app
from app.core.config import Settings, get_settings
from app.core.security.crypto import EmailCipher
from app.core.security.passwords import Passwords
from app.core.security.tokens import TokenService
from app.infrastructure.db import Database

# Same schema the running stack applies via Postgres initdb (idempotent DDL), so a
# bare `pytest` against any reachable Postgres still has the tables it needs.
_SCHEMA_DIR = Path(__file__).resolve().parents[1] / "docker" / "postgres" / "initdb"


def _b64_key(byte: int) -> str:
    return base64.b64encode(bytes([byte]) * 32).decode()


def make_settings(**overrides) -> Settings:
    defaults: dict = {
        "database_url": "postgresql://u:p@localhost:5432/test",
        "rabbitmq_url": "amqp://u:p@localhost:5672/",
        "redis_url": "redis://localhost:6379/0",
        "email_api_base_url": "http://mock-smtp:8000",
        "jwt_secret": "unit-test-secret-unit-test-secret-1234",
        "email_enc_key": _b64_key(0),
        "email_blind_index_key": _b64_key(1),
        # Cheap KDF for fast tests (still valid Argon2id parameters).
        "argon2_time_cost": 1,
        "argon2_memory_cost": 64,
        "argon2_parallelism": 1,
        "code_length": 4,
        "code_ttl_seconds": 60,
        "captcha_enabled": False,
    }
    defaults.update(overrides)
    return Settings(**defaults)


@pytest.fixture
def settings() -> Settings:
    return make_settings()


def make_security(settings: Settings) -> SimpleNamespace:
    """Build the (cheap) security objects from settings, for integration tests."""
    return SimpleNamespace(
        cipher=EmailCipher(
            enc_key=settings.email_enc_key_bytes,
            blind_index_key=settings.email_blind_index_key_bytes,
        ),
        passwords=Passwords(
            time_cost=settings.argon2_time_cost,
            memory_cost=settings.argon2_memory_cost,
            parallelism=settings.argon2_parallelism,
        ),
        tokens=TokenService(
            secret=settings.jwt_secret,
            algorithm=settings.jwt_algorithm,
            issuer=settings.jwt_issuer,
            access_ttl_seconds=settings.access_token_ttl_seconds,
            refresh_ttl_seconds=settings.refresh_token_ttl_seconds,
        ),
    )


# ── integration fixtures (real backends; auto-skip when unavailable) ────────────
@pytest_asyncio.fixture
async def real_db():
    """A connected Database against the env-configured Postgres.

    Skips (rather than fails) when Postgres is unreachable, so a bare ``pytest`` on
    the host stays green; the compose.test stack provides the real backend.
    """
    settings = get_settings()
    try:
        probe = await asyncpg.connect(settings.database_url, timeout=3)
        await probe.close()
    except (OSError, asyncpg.PostgresError) as exc:
        pytest.skip(f"Postgres not available: {exc}")

    db = await Database.connect(settings)
    async with db.pool.acquire() as conn:
        for sql_file in sorted(_SCHEMA_DIR.glob("*.sql")):
            await conn.execute(sql_file.read_text(encoding="utf-8"))  # idempotent
        await conn.execute("TRUNCATE users, refresh_tokens RESTART IDENTITY CASCADE")
    try:
        yield db, settings
    finally:
        await db.disconnect()


@pytest_asyncio.fixture
async def client(real_db):
    """The real ASGI app with its full lifespan (pool + redis + rabbit + opaque setup),
    as an httpx client. Skips if a backend is unavailable."""
    _, settings = real_db
    app = create_app(settings)
    lifespan = app.router.lifespan_context(app)
    try:
        await lifespan.__aenter__()
    except Exception as exc:  # noqa: BLE001 - any backend down → skip, don't fail
        pytest.skip(f"backends not available: {exc}")
    try:
        async with httpx.AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as http_client:
            yield http_client, settings
    finally:
        await lifespan.__aexit__(None, None, None)
