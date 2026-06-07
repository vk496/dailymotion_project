"""Captcha use case: issue a distorted image challenge and verify the answer.

Answer is generated with ``secrets`` and stored server-side; verification is one-shot
(store deletes on read) and case-insensitive. When ``enabled`` is False (test/CI),
``verify`` is a no-op so the unautomatable image never blocks the suite.
"""

import base64
import io
import secrets
import string

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app.core.logging import get_logger
from app.domain.errors import CaptchaInvalid
from app.domain.ports import CaptchaStore

logger = get_logger("service.captcha")

# Exclude visually ambiguous characters (O/0, I/1).
_ALPHABET = (string.ascii_uppercase + string.digits).translate(str.maketrans("", "", "O0I1"))


def _r(n: int) -> int:
    return secrets.randbelow(n)


class CaptchaService:
    def __init__(
        self, store: CaptchaStore, *, enabled: bool, length: int, ttl_seconds: int
    ) -> None:
        self._store = store
        self._enabled = enabled
        self._length = length
        self._ttl = ttl_seconds

    @property
    def enabled(self) -> bool:
        return self._enabled

    async def issue(self) -> tuple[str, str, int]:
        """Return (challenge_id, png_data_url, expires_in_seconds)."""
        text = "".join(secrets.choice(_ALPHABET) for _ in range(self._length))
        challenge_id = await self._store.create(answer=text, ttl_seconds=self._ttl)
        return challenge_id, self._render(text), self._ttl

    async def verify(self, *, challenge_id: str | None, answer: str | None) -> None:
        if not self._enabled:
            return
        if not challenge_id or not answer:
            raise CaptchaInvalid("Captcha challenge is required")
        stored = await self._store.consume(challenge_id=challenge_id)
        if stored is None or stored.upper() != answer.strip().upper():
            raise CaptchaInvalid()

    def _render(self, text: str) -> str:
        width, height = 30 + 30 * len(text), 80
        image = Image.new("RGB", (width, height), (245, 245, 247))
        draw = ImageDraw.Draw(image)
        font = ImageFont.load_default(size=40)

        # Confusing background strokes.
        for _ in range(6):
            draw.line(
                (_r(width), _r(height), _r(width), _r(height)),
                fill=(_r(180) + 40, _r(180) + 40, _r(180) + 40),
                width=2,
            )
        # Jittered glyphs.
        x = 15
        for char in text:
            draw.text((x, 12 + _r(18)), char, font=font, fill=(_r(110), _r(110), _r(110)))
            x += 26 + _r(8)
        # Speckle noise.
        for _ in range((width * height) // 25):
            draw.point((_r(width), _r(height)), fill=(_r(160), _r(160), _r(160)))

        image = image.filter(ImageFilter.SMOOTH)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
        return f"data:image/png;base64,{encoded}"
