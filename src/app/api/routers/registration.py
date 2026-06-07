"""User registration endpoint.

Returns 202: row + code persisted synchronously, email delivered async via RabbitMQ.
Uniform response regardless of email state (account-enumeration resistance).
"""

from fastapi import APIRouter, Depends, Request, status

from app.api.dependencies import get_client_ip, get_registration_service
from app.schemas.auth import RegisterRequest, RegisterResponse
from app.schemas.errors import ErrorResponse
from app.services.registration_service import RegistrationService

router = APIRouter(tags=["1 · Create account"])


@router.post(
    "/register",
    response_model=RegisterResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Register a new account",
    response_description="Registration accepted; an activation code is emailed asynchronously.",
    responses={
        status.HTTP_400_BAD_REQUEST: {"model": ErrorResponse, "description": "Captcha failed"},
        status.HTTP_429_TOO_MANY_REQUESTS: {"model": ErrorResponse, "description": "Rate limited"},
    },
)
async def register(
    payload: RegisterRequest,
    request: Request,
    service: RegistrationService = Depends(get_registration_service),
) -> RegisterResponse:
    """Create an account and queue a 4-digit activation code email (uniform 202 response)."""
    await service.register(
        email=payload.email,
        password=payload.password,
        captcha_id=payload.captcha_id,
        captcha_answer=payload.captcha_answer,
        client_ip=get_client_ip(request),
    )
    return RegisterResponse()
