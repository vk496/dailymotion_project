"""Session/token endpoints: login, refresh (with rotation), logout."""

from fastapi import APIRouter, Depends, Request, Response, status

from app.api.dependencies import (
    get_auth_service,
    get_client_ip,
    get_optional_access_token,
    get_settings,
    to_token_response,
)
from app.core.config import Settings
from app.schemas.auth import AuthMode, LoginRequest, LogoutRequest, RefreshRequest, TokenResponse
from app.schemas.errors import ErrorResponse
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["3 · Session & account"])


@router.get(
    "/mode",
    response_model=AuthMode,
    summary="Configured default credential mode",
    response_description="The default and available credential modes for this deployment.",
)
async def auth_mode(settings: Settings = Depends(get_settings)) -> AuthMode:
    """Which credential flow the demo/docs default to (`password` or `opaque`)."""
    return AuthMode(default=settings.auth_mode, available=["password", "opaque"])


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Log in with email and password",
    response_description="A fresh access/refresh token pair.",
    responses={
        401: {"model": ErrorResponse, "description": "Invalid credentials"},
        403: {"model": ErrorResponse, "description": "Account not activated"},
        429: {"model": ErrorResponse, "description": "Rate limited"},
    },
)
async def login(
    payload: LoginRequest,
    request: Request,
    service: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    """Exchange email and password for an access/refresh token pair."""
    pair = await service.login(
        email=payload.email, password=payload.password, client_ip=get_client_ip(request)
    )
    return to_token_response(pair)


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Rotate a refresh token for a new token pair",
    response_description="A new access/refresh token pair; the old refresh token is invalidated.",
    responses={401: {"model": ErrorResponse, "description": "Invalid token / reuse detected"}},
)
async def refresh(
    payload: RefreshRequest,
    service: AuthService = Depends(get_auth_service),
) -> TokenResponse:
    """Trade a valid refresh token for a fresh pair (the old refresh token is rotated out)."""
    pair = await service.refresh(refresh_token=payload.refresh_token)
    return to_token_response(pair)


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Revoke the current session",
    response_description="Session revoked; no content returned.",
)
async def logout(
    payload: LogoutRequest,
    access_token: str | None = Depends(get_optional_access_token),
    service: AuthService = Depends(get_auth_service),
) -> Response:
    """Revoke the refresh token and denylist the paired access token."""
    # Refresh token revoked in the DB; access token added to the denylist.
    await service.logout(refresh_token=payload.refresh_token, access_token=access_token)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
