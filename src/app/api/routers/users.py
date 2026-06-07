"""Authenticated user endpoints."""

from fastapi import APIRouter, Depends

from app.api.dependencies import get_cipher, get_current_user
from app.core.security.crypto import EmailCipher
from app.domain.models import User
from app.schemas.errors import ErrorResponse
from app.schemas.users import UserResponse

router = APIRouter(tags=["3 · Session & account"])


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get the current user's profile",
    response_description="The authenticated account's id, email, and lifecycle status.",
    responses={401: {"model": ErrorResponse, "description": "Missing/invalid bearer token"}},
)
async def me(
    user: User = Depends(get_current_user),
    cipher: EmailCipher = Depends(get_cipher),
) -> UserResponse:
    """Return the profile of the account identified by the bearer access token."""
    # Email is decrypted only here, at the boundary, for display.
    return UserResponse(
        id=user.id,
        email=cipher.decrypt(user.email_ciphertext),
        status=user.status,
        created_at=user.created_at,
        activated_at=user.activated_at,
    )
