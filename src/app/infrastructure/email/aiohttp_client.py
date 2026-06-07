"""HTTP client for the third-party email API (mocked by the mock-smtp service).

Shared ``aiohttp.ClientSession`` with a total timeout; bounded jittered exponential
retries (tenacity) on transient failures only (timeouts, connection errors, 5xx), 4xx
is permanent. On exhaustion the error propagates to the consumer, which dead-letters
the job. Runs entirely in the worker, so a provider outage never affects registration.
"""

import asyncio

import aiohttp
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential_jitter,
)

from app.core.logging import get_logger

logger = get_logger("infra.email")


class TransientEmailError(Exception):
    """Retryable failure (5xx / network)."""


class PermanentEmailError(Exception):
    """Non-retryable failure (4xx)."""


_RETRYABLE = (TransientEmailError, aiohttp.ClientError, asyncio.TimeoutError)


class HttpEmailClient:
    """Implements ``domain.ports.EmailClient`` against the third-party HTTP API."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        *,
        base_url: str,
        sender: str,
        max_retries: int,
        timeout_seconds: float,
    ) -> None:
        self._session = session
        self._base_url = base_url.rstrip("/")
        self._sender = sender
        self._max_retries = max(1, max_retries)
        self._timeout = aiohttp.ClientTimeout(total=timeout_seconds)

    async def send_verification_email(self, *, to_email: str, code: str) -> None:
        payload = {
            "to": to_email,
            "from": self._sender,
            "subject": "Your Dailymotion activation code",
            "body": (
                f"Welcome to Dailymotion! Your activation code is {code}. It expires in 60 seconds."
            ),
            "code": code,
        }
        async for attempt in AsyncRetrying(
            stop=stop_after_attempt(self._max_retries),
            wait=wait_exponential_jitter(initial=0.2, max=5.0),
            retry=retry_if_exception_type(_RETRYABLE),
            reraise=True,
        ):
            with attempt:
                await self._post(payload)

    async def _post(self, payload: dict) -> None:
        url = f"{self._base_url}/emails"
        async with self._session.post(url, json=payload, timeout=self._timeout) as resp:
            if resp.status >= 500:
                raise TransientEmailError(f"email API returned {resp.status}")
            if resp.status >= 400:
                detail = await resp.text()
                raise PermanentEmailError(f"email API returned {resp.status}: {detail[:200]}")
