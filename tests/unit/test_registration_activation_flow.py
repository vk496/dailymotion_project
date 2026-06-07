"""End-to-end service-layer flow with in-memory fakes (no I/O).

Validates the orchestration the API merely wires up: register → activate (with the
spec's 1-minute expiry) → login → refresh rotation + reuse detection.
"""

from datetime import timedelta

import pytest
from freezegun import freeze_time

from app.core.security.crypto import EmailCipher
from app.core.security.passwords import Passwords
from app.core.security.tokens import TokenService
from app.domain.errors import (
    CodeExpired,
    CodeInvalid,
    InvalidCredentials,
    TokenReuseDetected,
)
from app.services.activation_service import ActivationService
from app.services.auth_service import AuthService
from app.services.captcha_service import CaptchaService
from app.services.registration_service import RegistrationService
from app.services.token_issuer import TokenIssuer
from tests import fakes

EMAIL = "user@example.com"
PASSWORD = "hunter2hunter2"


def build(settings):
    users = fakes.FakeUserRepository()
    codes = fakes.FakeVerificationCodeStore()
    refresh = fakes.FakeRefreshTokenRepository()
    publisher = fakes.FakeEmailPublisher()
    cipher = EmailCipher(
        enc_key=settings.email_enc_key_bytes, blind_index_key=settings.email_blind_index_key_bytes
    )
    passwords = Passwords(
        time_cost=settings.argon2_time_cost,
        memory_cost=settings.argon2_memory_cost,
        parallelism=settings.argon2_parallelism,
    )
    tokens = TokenService(
        secret=settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
        issuer=settings.jwt_issuer,
        access_ttl_seconds=settings.access_token_ttl_seconds,
        refresh_ttl_seconds=settings.refresh_token_ttl_seconds,
    )
    issuer = TokenIssuer(token_service=tokens, refresh_tokens=refresh)
    captcha = CaptchaService(fakes.FakeCaptchaStore(), enabled=False, length=5, ttl_seconds=120)
    tx = fakes.FakeTransactionManager()
    return {
        "users": users,
        "codes": codes,
        "refresh": refresh,
        "publisher": publisher,
        "cipher": cipher,
        "tokens": tokens,
        "reg": RegistrationService(
            users=users,
            codes=codes,
            publisher=publisher,
            rate_limiter=fakes.FakeRateLimiter(),
            captcha=captcha,
            cipher=cipher,
            passwords=passwords,
            tx=tx,
            settings=settings,
        ),
        "act": ActivationService(
            users=users, codes=codes, token_issuer=issuer, tx=tx
        ),
        "auth": AuthService(
            users=users,
            refresh_tokens=refresh,
            token_service=tokens,
            token_issuer=issuer,
            passwords=passwords,
            cipher=cipher,
            rate_limiter=fakes.FakeRateLimiter(),
            denylist=fakes.FakeTokenDenylist(),
            tx=tx,
            settings=settings,
        ),
    }


async def _register_and_get_code(ctx) -> tuple:
    await ctx["reg"].register(
        email=EMAIL, password=PASSWORD, captcha_id=None, captcha_answer=None, client_ip="1.2.3.4"
    )
    assert len(ctx["publisher"].published) == 1
    code = ctx["publisher"].published[0]["code"]
    user = await ctx["users"].get_by_blind_index(ctx["cipher"].blind_index(EMAIL))
    return user, code


async def test_happy_path_register_activate_login(settings):
    ctx = build(settings)
    user, code = await _register_and_get_code(ctx)
    assert not user.is_active

    pair = await ctx["act"].activate(user=user, code=code)
    assert pair.access_token and pair.refresh_token

    user = await ctx["users"].get_by_blind_index(user.email_bidx)
    assert user.is_active

    login_pair = await ctx["auth"].login(email=EMAIL, password=PASSWORD, client_ip="1.2.3.4")
    claims = ctx["tokens"].decode_access(login_pair.access_token)
    assert claims["sub"] == str(user.id)


async def test_duplicate_registration_is_idempotent(settings):
    ctx = build(settings)
    args = {"captcha_id": None, "captcha_answer": None, "client_ip": "1.2.3.4"}
    await ctx["reg"].register(email=EMAIL, password=PASSWORD, **args)
    # Registering the same email again must NOT create a second row or error...
    await ctx["reg"].register(email=EMAIL, password=PASSWORD, **args)
    assert len(ctx["users"].by_bidx) == 1
    # ...and (still PENDING) the activation code is re-sent each time (resend).
    assert len(ctx["publisher"].published) == 2


async def test_reregistering_active_user_sends_no_code(settings):
    ctx = build(settings)
    user, code = await _register_and_get_code(ctx)
    await ctx["act"].activate(user=user, code=code)  # now ACTIVE
    sent_before = len(ctx["publisher"].published)
    # Re-registering an already-active account is a uniform no-op (anti-enumeration).
    await ctx["reg"].register(
        email=EMAIL, password=PASSWORD, captcha_id=None, captcha_answer=None, client_ip="1.2.3.4"
    )
    assert len(ctx["users"].by_bidx) == 1
    assert len(ctx["publisher"].published) == sent_before  # no new code for an active user


async def test_code_expires_after_one_minute(settings):
    ctx = build(settings)
    with freeze_time("2026-06-06 12:00:00") as frozen:
        user, code = await _register_and_get_code(ctx)
        frozen.tick(timedelta(seconds=61))  # past the 60s window
        with pytest.raises(CodeExpired):
            await ctx["act"].activate(user=user, code=code)


async def test_code_valid_just_before_expiry(settings):
    ctx = build(settings)
    with freeze_time("2026-06-06 12:00:00") as frozen:
        user, code = await _register_and_get_code(ctx)
        frozen.tick(timedelta(seconds=59))
        pair = await ctx["act"].activate(user=user, code=code)
        assert pair.access_token


async def test_wrong_code_rejected_and_single_use(settings):
    ctx = build(settings)
    user, code = await _register_and_get_code(ctx)
    with pytest.raises(CodeInvalid):
        await ctx["act"].activate(user=user, code="0000" if code != "0000" else "1111")
    # Correct code still works (wrong attempt didn't consume it)...
    await ctx["act"].activate(user=user, code=code)
    # ...but a second use of the now-consumed code fails.
    user = await ctx["users"].get_by_blind_index(user.email_bidx)
    with pytest.raises(Exception):  # noqa: B017 - AlreadyActivated or CodeInvalid both acceptable
        await ctx["act"].activate(user=user, code=code)


async def test_login_wrong_password(settings):
    ctx = build(settings)
    user, code = await _register_and_get_code(ctx)
    await ctx["act"].activate(user=user, code=code)
    with pytest.raises(InvalidCredentials):
        await ctx["auth"].login(email=EMAIL, password="wrong-password", client_ip="1.2.3.4")


async def test_refresh_rotation_and_reuse_detection(settings):
    ctx = build(settings)
    user, code = await _register_and_get_code(ctx)
    pair = await ctx["act"].activate(user=user, code=code)

    rotated = await ctx["auth"].refresh(refresh_token=pair.refresh_token)
    assert rotated.refresh_token != pair.refresh_token

    # Replaying the old (now-rotated) token is reuse → whole family revoked.
    with pytest.raises(TokenReuseDetected):
        await ctx["auth"].refresh(refresh_token=pair.refresh_token)

    # The rotated token was caught in the family revocation: it still exists but is
    # revoked, so any further use also reports reuse (the session is dead).
    with pytest.raises(TokenReuseDetected):
        await ctx["auth"].refresh(refresh_token=rotated.refresh_token)
