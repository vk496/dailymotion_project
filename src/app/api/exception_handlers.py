"""Maps domain errors → HTTP status + uniform JSON envelope, keeping services transport-agnostic.

The validation handler strips raw input from 422 responses so a malformed request can
never echo a submitted password.
"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.core.logging import get_logger, request_id_var
from app.domain import errors
from app.schemas.errors import ErrorResponse

logger = get_logger("api.errors")

# Domain error → HTTP status. Anything unmapped falls back to 400.
_STATUS_BY_ERROR: dict[type[errors.DomainError], int] = {
    errors.UserAlreadyExists: 409,
    errors.InvalidCredentials: 401,
    errors.AccountNotActivated: 403,
    errors.AccountAlreadyActivated: 409,
    errors.CodeInvalid: 400,
    errors.CodeExpired: 410,  # Gone — the spec's expired-code error
    errors.CaptchaInvalid: 400,
    errors.InvalidToken: 401,
    errors.TokenReuseDetected: 401,
    errors.RateLimited: 429,
}


def _envelope(code: str, message: str, details: list[dict] | None = None) -> dict:
    return ErrorResponse(
        code=code, message=message, request_id=request_id_var.get(), details=details
    ).model_dump(exclude_none=True)


async def _domain_error_handler(request: Request, exc: errors.DomainError) -> JSONResponse:
    status = _STATUS_BY_ERROR.get(type(exc), 400)
    headers: dict[str, str] = {}
    if isinstance(exc, errors.RateLimited):
        headers["Retry-After"] = str(exc.retry_after_seconds)
    return JSONResponse(
        status_code=status, content=_envelope(exc.code, exc.message), headers=headers
    )


async def _validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    details = [
        {"loc": list(err.get("loc", [])), "msg": err.get("msg"), "type": err.get("type")}
        for err in exc.errors()
    ]
    return JSONResponse(
        status_code=422,
        content=_envelope("validation_error", "Request validation failed", details),
    )


async def _unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("unhandled error", extra={"path": request.url.path})
    return JSONResponse(
        status_code=500, content=_envelope("internal_error", "Internal server error")
    )


def register_exception_handlers(app: FastAPI) -> None:
    app.add_exception_handler(errors.DomainError, _domain_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)
    app.add_exception_handler(Exception, _unhandled_error_handler)
