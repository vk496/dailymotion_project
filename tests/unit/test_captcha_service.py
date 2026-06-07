"""Captcha service: issue/verify logic (image rendering covered by the data URL)."""

import pytest

from app.domain.errors import CaptchaInvalid
from app.services.captcha_service import CaptchaService
from tests.fakes import FakeCaptchaStore


async def test_issue_and_verify_roundtrip_case_insensitive():
    store = FakeCaptchaStore()
    svc = CaptchaService(store, enabled=True, length=5, ttl_seconds=60)

    challenge_id, image, ttl = await svc.issue()
    assert image.startswith("data:image/png;base64,")
    assert ttl == 60

    answer = store.store[challenge_id]  # peek what was generated
    await svc.verify(challenge_id=challenge_id, answer=answer.lower())  # no raise

    # One-shot: the challenge is consumed, so a second verify fails.
    with pytest.raises(CaptchaInvalid):
        await svc.verify(challenge_id=challenge_id, answer=answer)


async def test_wrong_answer_rejected():
    store = FakeCaptchaStore()
    svc = CaptchaService(store, enabled=True, length=5, ttl_seconds=60)
    challenge_id, _, _ = await svc.issue()
    with pytest.raises(CaptchaInvalid):
        await svc.verify(challenge_id=challenge_id, answer="definitely-wrong")


async def test_missing_challenge_rejected():
    svc = CaptchaService(FakeCaptchaStore(), enabled=True, length=5, ttl_seconds=60)
    with pytest.raises(CaptchaInvalid):
        await svc.verify(challenge_id=None, answer=None)


async def test_disabled_is_noop():
    svc = CaptchaService(FakeCaptchaStore(), enabled=False, length=5, ttl_seconds=60)
    await svc.verify(challenge_id=None, answer=None)  # no raise when disabled
