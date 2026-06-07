"""Captcha challenge endpoint."""

from fastapi import APIRouter, Depends

from app.api.dependencies import get_captcha_service
from app.schemas.captcha import CaptchaChallengeResponse
from app.services.captcha_service import CaptchaService

router = APIRouter(tags=["1 · Create account"])


@router.get(
    "/captcha",
    response_model=CaptchaChallengeResponse,
    summary="Issue a captcha challenge",
    response_description="A challenge id and a PNG data-URL image to solve before registering.",
)
async def get_captcha(
    captcha: CaptchaService = Depends(get_captcha_service),
) -> CaptchaChallengeResponse:
    """Issue a new captcha image whose id and answer are sent with POST /register."""
    challenge_id, image, expires_in = await captcha.issue()
    return CaptchaChallengeResponse(challenge_id=challenge_id, image=image, expires_in=expires_in)
