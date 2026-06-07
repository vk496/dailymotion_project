"""Third-party email client: retry transient failures, never retry 4xx.

We inject a fake session (the client only uses ``session.post(...)`` as an async
context manager) so the test exercises the real retry orchestration without any
network or aiohttp-version coupling.
"""

import asyncio
from typing import Self

import pytest

from app.infrastructure.email.aiohttp_client import (
    HttpEmailClient,
    PermanentEmailError,
    TransientEmailError,
)


class _Resp:
    def __init__(self, status: int, body: str = "") -> None:
        self.status = status
        self._body = body

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *exc) -> bool:
        return False

    async def text(self) -> str:
        return self._body


class _Session:
    """Returns the configured status per call (last value repeats)."""

    def __init__(self, statuses: list[int]) -> None:
        self._statuses = statuses
        self.calls = 0

    def post(self, url, json=None, timeout=None):
        idx = min(self.calls, len(self._statuses) - 1)
        self.calls += 1
        return _Resp(self._statuses[idx])


class _RaisingSession:
    def __init__(self, exc: Exception) -> None:
        self._exc = exc
        self.calls = 0

    def post(self, url, json=None, timeout=None):
        self.calls += 1
        raise self._exc


def _client(session) -> HttpEmailClient:
    return HttpEmailClient(
        session,
        base_url="http://email.test",
        sender="noreply@x.com",
        max_retries=3,
        timeout_seconds=1,
    )


async def test_success_posts_once():
    session = _Session([202])
    await _client(session).send_verification_email(to_email="a@b.com", code="1234")
    assert session.calls == 1


async def test_4xx_is_permanent_and_not_retried():
    session = _Session([400])
    with pytest.raises(PermanentEmailError):
        await _client(session).send_verification_email(to_email="a@b.com", code="1234")
    assert session.calls == 1  # no retry on a 4xx


async def test_5xx_is_transient_and_retried_then_raises():
    session = _Session([503, 503, 503])
    with pytest.raises(TransientEmailError):
        await _client(session).send_verification_email(to_email="a@b.com", code="1234")
    assert session.calls == 3  # exhausted max_retries


async def test_network_timeout_is_retried_then_raises():
    session = _RaisingSession(TimeoutError())
    with pytest.raises(asyncio.TimeoutError):
        await _client(session).send_verification_email(to_email="a@b.com", code="1234")
    assert session.calls == 3
