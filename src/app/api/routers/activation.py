"""Account activation endpoint.

Basic Auth (email:password) identifies the user; the body carries the 4-digit code.
On success the account becomes ACTIVE and a first session is issued.
"""

from fastapi import APIRouter, Depends

from app.api.dependencies import basic_auth_user, get_activation_service, to_token_response
from app.domain.models import User
from app.schemas.auth import ActivateRequest, TokenResponse
from app.schemas.errors import ErrorResponse
from app.services.activation_service import ActivationService

router = APIRouter(tags=["2 · Activate account"])


@router.post(
    "/activate",
    response_model=TokenResponse,
    summary="Activate an account with the emailed code",
    response_description="Account activated; a first access/refresh token pair is issued.",
    responses={
        400: {"model": ErrorResponse, "description": "Invalid code"},
        401: {"model": ErrorResponse, "description": "Bad Basic-auth credentials"},
        410: {"model": ErrorResponse, "description": "Code expired (older than one minute)"},
    },
)
async def activate(
    payload: ActivateRequest,
    user: User = Depends(basic_auth_user),
    service: ActivationService = Depends(get_activation_service),
) -> TokenResponse:
    """Confirm the 4-digit code (Basic Auth identifies the user) to activate the account."""
    pair = await service.activate(user=user, code=payload.code)
    return to_token_response(pair)
