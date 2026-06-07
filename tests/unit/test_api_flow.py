"""HTTP-level component test of the full flow, backend-free.

httpx's ASGITransport does not run the lifespan, so we set the cheap security
singletons on ``app.state`` and override the I/O-bound providers with fakes. This
exercises routing, Pydantic validation, Basic/Bearer auth, the exception→status
mapping and the error envelope — everything the API layer owns — in milliseconds.
"""

import httpx
import pytest
from httpx import ASGITransport

from app.api import dependencies as deps
from app.api.app import create_app
from app.core.security.crypto import EmailCipher
from app.core.security.passwords import Passwords
from app.core.security.tokens import TokenService
from tests import fakes
from tests.conftest import make_settings

EMAIL = "person@example.com"
PASSWORD = "hunter2hunter2"


@pytest.fixture
def api():
    settings = make_settings()
    app = create_app(settings)
    # Cheap singletons that providers read off app.state (no lifespan in tests).
    app.state.cipher = EmailCipher(
        enc_key=settings.email_enc_key_bytes, blind_index_key=settings.email_blind_index_key_bytes
    )
    app.state.passwords = Passwords(time_cost=1, memory_cost=64, parallelism=1)
    app.state.token_service = TokenService(
        secret=settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
        issuer=settings.jwt_issuer,
        access_ttl_seconds=settings.access_token_ttl_seconds,
        refresh_ttl_seconds=settings.refresh_token_ttl_seconds,
    )
    ctx = {
        "users": fakes.FakeUserRepository(),
        "codes": fakes.FakeVerificationCodeStore(),
        "refresh": fakes.FakeRefreshTokenRepository(),
        "publisher": fakes.FakeEmailPublisher(),
        "denylist": fakes.FakeTokenDenylist(),
    }
    app.dependency_overrides[deps.get_db] = lambda: fakes.FakeTransactionManager()
    app.dependency_overrides[deps.get_user_repository] = lambda: ctx["users"]
    app.dependency_overrides[deps.get_verification_code_store] = lambda: ctx["codes"]
    app.dependency_overrides[deps.get_refresh_repository] = lambda: ctx["refresh"]
    app.dependency_overrides[deps.get_publisher] = lambda: ctx["publisher"]
    app.dependency_overrides[deps.get_rate_limiter] = lambda: fakes.FakeRateLimiter()
    app.dependency_overrides[deps.get_captcha_store] = lambda: fakes.FakeCaptchaStore()
    app.dependency_overrides[deps.get_token_denylist] = lambda: ctx["denylist"]
    return app, ctx


def _client(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


async def test_full_http_flow(api):
    app, ctx = api
    async with _client(app) as client:
        r = await client.post("/register", json={"email": EMAIL, "password": PASSWORD})
        assert r.status_code == 202, r.text
        code = ctx["publisher"].published[0]["code"]

        r = await client.post("/activate", json={"code": code}, auth=(EMAIL, PASSWORD))
        assert r.status_code == 200, r.text
        access = r.json()["access_token"]

        r = await client.get("/me", headers={"Authorization": f"Bearer {access}"})
        assert r.status_code == 200
        assert r.json()["email"] == EMAIL
        assert r.json()["status"] == "ACTIVE"

        r = await client.post("/auth/login", json={"email": EMAIL, "password": PASSWORD})
        assert r.status_code == 200
        refresh = r.json()["refresh_token"]

        r = await client.post("/auth/refresh", json={"refresh_token": refresh})
        assert r.status_code == 200
        rotated = r.json()
        assert rotated["refresh_token"] != refresh
        new_access = rotated["access_token"]

        # The rotated access token works before logout...
        r = await client.get("/me", headers={"Authorization": f"Bearer {new_access}"})
        assert r.status_code == 200

        # Logout sends the access token so the server revokes it.
        r = await client.post(
            "/auth/logout",
            json={"refresh_token": rotated["refresh_token"]},
            headers={"Authorization": f"Bearer {new_access}"},
        )
        assert r.status_code == 204

        # ...and now the SAME (unexpired) access token is rejected server-side.
        r = await client.get("/me", headers={"Authorization": f"Bearer {new_access}"})
        assert r.status_code == 401
        assert r.json()["code"] == "invalid_token"


async def test_me_requires_bearer(api):
    app, _ = api
    async with _client(app) as client:
        r = await client.get("/me")
        assert r.status_code == 401
        assert r.json()["code"] == "invalid_token"


async def test_activate_wrong_code_returns_400(api):
    app, ctx = api
    async with _client(app) as client:
        await client.post("/register", json={"email": EMAIL, "password": PASSWORD})
        code = ctx["publisher"].published[0]["code"]
        wrong = "0000" if code != "0000" else "1111"
        r = await client.post("/activate", json={"code": wrong}, auth=(EMAIL, PASSWORD))
        assert r.status_code == 400
        assert r.json()["code"] == "code_invalid"


async def test_activate_bad_basic_auth_returns_401(api):
    app, ctx = api
    async with _client(app) as client:
        await client.post("/register", json={"email": EMAIL, "password": PASSWORD})
        code = ctx["publisher"].published[0]["code"]
        r = await client.post("/activate", json={"code": code}, auth=(EMAIL, "wrong-password"))
        assert r.status_code == 401
        assert r.json()["code"] == "invalid_credentials"


async def test_register_validation_strips_password(api):
    app, _ = api
    # Distinctive sentinel that won't collide with any pydantic error type/message.
    sentinel = "zzq"  # too short (< 8) to pass validation
    async with _client(app) as client:
        r = await client.post(
            "/register", json={"email": "valid@example.com", "password": sentinel}
        )
        assert r.status_code == 422
        body = r.json()
        assert body["code"] == "validation_error"
        # The submitted password value must never be echoed back in the error.
        assert sentinel not in r.text
