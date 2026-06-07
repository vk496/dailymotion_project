"""OPAQUE auth — the password-never-sent variant of the spec's register/activate/login.

Mounted alongside the password API; `AUTH_MODE` marks the default. Each register/login
flow is two round-trips (the browser runs the OPAQUE client); activation reuses the
shared code-based activation.
"""

from fastapi import APIRouter, Depends, Response, status

from app.api.dependencies import (
    get_activation_service,
    get_cipher,
    get_opaque_service,
    get_user_repository,
    to_token_response,
)
from app.core.security.crypto import EmailCipher
from app.domain.errors import InvalidCredentials
from app.repositories.user_repository import UserRepository
from app.schemas.auth import TokenResponse
from app.schemas.errors import ErrorResponse
from app.schemas.opaque import (
    OpaqueActivate,
    OpaqueLoginChallenge,
    OpaqueLoginFinish,
    OpaqueLoginStart,
    OpaqueRegisterFinish,
    OpaqueRegisterStart,
    OpaqueServerMessage,
)
from app.services.activation_service import ActivationService
from app.services.opaque_service import OpaqueAuthService

router = APIRouter(prefix="/opaque", tags=["OPAQUE · password never sent"])

_INVALID = {401: {"model": ErrorResponse, "description": "Invalid credentials / session"}}


@router.post(
    "/register/start",
    response_model=OpaqueServerMessage,
    summary="OPAQUE register (1/2)",
    response_description="OPAQUE server response for the client to continue registration.",
)
async def register_start(
    payload: OpaqueRegisterStart,
    service: OpaqueAuthService = Depends(get_opaque_service),
) -> OpaqueServerMessage:
    """Begin OPAQUE registration; returns the server message for the client's finish step."""
    message = await service.register_start(
        email=payload.email,
        request=payload.request,
        captcha_id=payload.captcha_id,
        captcha_answer=payload.captcha_answer,
    )
    return OpaqueServerMessage(message=message)


@router.post(
    "/register/finish",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="OPAQUE register (2/2) — emails the 4-digit code",
    response_description="Registration stored; the 4-digit activation code is emailed.",
)
async def register_finish(
    payload: OpaqueRegisterFinish,
    service: OpaqueAuthService = Depends(get_opaque_service),
) -> Response:
    """Complete OPAQUE registration and trigger the activation-code email."""
    await service.register_finish(email=payload.email, upload=payload.record)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/activate",
    response_model=TokenResponse,
    responses=_INVALID,
    summary="Activate with the 4-digit code (60s)",
    response_description="Account activated; a first access/refresh token pair is issued.",
)
async def activate(
    payload: OpaqueActivate,
    users: UserRepository = Depends(get_user_repository),
    cipher: EmailCipher = Depends(get_cipher),
    activation: ActivationService = Depends(get_activation_service),
) -> TokenResponse:
    """Activate an OPAQUE account using its email and the emailed 4-digit code."""
    # Code possession proves email ownership — the activation identity check for OPAQUE
    # accounts (there is no server-side password to Basic-Auth with).
    user = await users.get_by_blind_index(cipher.blind_index(payload.email))
    if user is None or user.opaque_record is None:
        raise InvalidCredentials()
    pair = await activation.activate(user=user, code=payload.code)
    return to_token_response(pair)


@router.post(
    "/login/start", response_model=OpaqueLoginChallenge, responses=_INVALID,
    summary="OPAQUE login (1/2)",
    response_description="A login_id and the OPAQUE challenge for the client's finish step.",
)
async def login_start(
    payload: OpaqueLoginStart,
    service: OpaqueAuthService = Depends(get_opaque_service),
) -> OpaqueLoginChallenge:
    """Begin OPAQUE login; returns a login_id and challenge to complete authentication."""
    login_id, message = await service.login_start(email=payload.email, request=payload.request)
    return OpaqueLoginChallenge(login_id=login_id, message=message)


@router.post(
    "/login/finish", response_model=TokenResponse, responses=_INVALID,
    summary="OPAQUE login (2/2) → JWT",
    response_description="A fresh access/refresh token pair on successful authentication.",
)
async def login_finish(
    payload: OpaqueLoginFinish,
    service: OpaqueAuthService = Depends(get_opaque_service),
) -> TokenResponse:
    """Complete OPAQUE login and receive an access/refresh token pair."""
    pair = await service.login_finish(login_id=payload.login_id, finish=payload.finish)
    return to_token_response(pair)
