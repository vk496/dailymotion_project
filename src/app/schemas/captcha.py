"""Captcha challenge response."""

from pydantic import BaseModel, Field


class CaptchaChallengeResponse(BaseModel):
    challenge_id: str = Field(
        description="Opaque id echoed back as captcha_id on /register.",
        examples=["01JABCDE0123456789ABCDEFGH"],
    )
    image: str = Field(
        description="PNG image as a data URL (data:image/png;base64,...).",
        examples=["data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAA..."],
    )
    expires_in: int = Field(
        description="Seconds until the challenge expires.",
        examples=[120],
    )
