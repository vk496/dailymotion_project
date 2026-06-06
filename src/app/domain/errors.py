"""Domain errors — business-rule violations, free of any HTTP/transport concern.

``api/exception_handlers.py`` is the single place mapping these to HTTP status
codes, so the same errors are reusable by the worker, CLIs, or tests.
"""


class DomainError(Exception):
    """Base class for all domain errors. Carries a stable machine-readable ``code``."""

    code: str = "domain_error"
    default_message: str = "A domain error occurred"

    def __init__(self, message: str | None = None) -> None:
        self.message = message or self.default_message
        super().__init__(self.message)


class UserAlreadyExists(DomainError):
    code = "user_already_exists"
    default_message = "An account with this email already exists"


class InvalidCredentials(DomainError):
    code = "invalid_credentials"
    default_message = "Invalid email or password"


class AccountNotActivated(DomainError):
    code = "account_not_activated"
    default_message = "Account has not been activated"


class AccountAlreadyActivated(DomainError):
    code = "account_already_activated"
    default_message = "Account is already activated"


class CodeInvalid(DomainError):
    code = "code_invalid"
    default_message = "The activation code is invalid"


class CodeExpired(DomainError):
    code = "code_expired"
    default_message = "The activation code has expired"


class CaptchaInvalid(DomainError):
    code = "captcha_invalid"
    default_message = "Captcha verification failed"


class InvalidToken(DomainError):
    code = "invalid_token"
    default_message = "Invalid or expired token"


class TokenReuseDetected(DomainError):
    code = "token_reuse_detected"
    default_message = "Refresh token reuse detected; the session has been revoked"


class RateLimited(DomainError):
    code = "rate_limited"
    default_message = "Too many requests; please slow down"

    def __init__(self, retry_after_seconds: int, message: str | None = None) -> None:
        self.retry_after_seconds = retry_after_seconds
        super().__init__(message)
