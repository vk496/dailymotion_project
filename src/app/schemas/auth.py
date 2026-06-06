"""Request/response models for registration, activation and the auth flow.

Password fields use ``repr=False`` so they never leak into logs via a model repr.
The validation-error handler additionally strips raw input values from 422s.
"""

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr = Field(
        description="Email the activation code is sent to; also the login identity.",
        examples=["alice@example.com"],
    )
    password: str = Field(
        min_length=8,
        max_length=128,
        repr=False,
        description="Account password, 8-128 chars. Never logged or echoed back.",
        examples=["hunter2hunter2"],
    )
    # Captcha is optional at the schema level so it can be disabled in tests;
    # the registration service enforces presence when CAPTCHA_ENABLED is true.
    captcha_id: str | None = Field(
        default=None,
        description="Challenge id from GET /captcha. Required when captcha is enabled.",
        examples=["01JABCDE0123456789ABCDEFGH"],
    )
    captcha_answer: str | None = Field(
        default=None,
        repr=False,
        description="Text the user read from the captcha image.",
        examples=["7KQF2"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "email": "alice@example.com",
                    "password": "hunter2hunter2",
                    "captcha_id": "01JABCDE0123456789ABCDEFGH",
                    "captcha_answer": "7KQF2",
                }
            ]
        }
    )


class RegisterResponse(BaseModel):
    # Deliberately generic (does not confirm/deny that the email is new) — see
    # docs/04-security.md on account-enumeration resistance.
    message: str = Field(
        default="Registration received. If the email is valid, an activation code was sent.",
        description="Generic acknowledgement that does not reveal whether the email is new.",
        examples=["Registration received. If the email is valid, an activation code was sent."],
    )


class ActivateRequest(BaseModel):
    code: str = Field(
        pattern=r"^\d{1,9}$",
        description="The numeric code emailed to the user (4 digits, valid for one minute).",
        examples=["4271"],
    )

    model_config = ConfigDict(json_schema_extra={"examples": [{"code": "4271"}]})


class LoginRequest(BaseModel):
    email: EmailStr = Field(
        description="Email used at registration.",
        examples=["alice@example.com"],
    )
    password: str = Field(
        min_length=1,
        max_length=128,
        repr=False,
        description="Account password. Never logged or echoed back.",
        examples=["hunter2hunter2"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"email": "alice@example.com", "password": "hunter2hunter2"}]
        }
    )


class RefreshRequest(BaseModel):
    refresh_token: str = Field(
        repr=False,
        description="The refresh token returned by login/activate/refresh; rotated on use.",
        examples=["eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyIn0.sig"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"refresh_token": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyIn0.sig"}]
        }
    )


class LogoutRequest(BaseModel):
    refresh_token: str = Field(
        repr=False,
        description="Refresh token to revoke; the paired access token is denylisted.",
        examples=["eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyIn0.sig"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"refresh_token": "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyIn0.sig"}]
        }
    )


class TokenResponse(BaseModel):
    access_token: str = Field(
        repr=False,
        description="Short-lived JWT to send as a Bearer token on authenticated requests.",
        examples=["eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyIn0.sig"],
    )
    refresh_token: str = Field(
        repr=False,
        description="Long-lived token used to obtain a new access token; rotated on each use.",
        examples=["eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ1c2VyIn0.sig"],
    )
    token_type: str = Field(
        default="bearer",  # noqa: S105 - OAuth token-type label, not a secret
        description="OAuth token type; always 'bearer'.",
        examples=["bearer"],
    )
    expires_in: int = Field(
        description="Access-token lifetime in seconds.",
        examples=[900],
    )


class AuthMode(BaseModel):
    default: str = Field(
        description="Configured default credential mode (password | opaque).",
        examples=["password"],
    )
    available: list[str] = Field(
        description="Credential modes this deployment exposes.",
        examples=[["password", "opaque"]],
    )
