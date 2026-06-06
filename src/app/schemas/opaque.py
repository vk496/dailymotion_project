"""Wire DTOs for the OPAQUE auth API. All opaque blobs are base64url strings."""

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class OpaqueRegisterStart(BaseModel):
    email: EmailStr = Field(
        description="Email to register; also where the activation code is sent.",
        examples=["alice@example.com"],
    )
    request: str = Field(
        description="OPAQUE registration request (base64url) produced by the client.",
        examples=["q9Fxh0pZ2K3m"],
    )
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
                    "request": "q9Fxh0pZ2K3m",
                    "captcha_id": "01JABCDE0123456789ABCDEFGH",
                    "captcha_answer": "7KQF2",
                }
            ]
        }
    )


class OpaqueRegisterFinish(BaseModel):
    email: EmailStr = Field(
        description="Email being registered (must match the start step).",
        examples=["alice@example.com"],
    )
    record: str = Field(
        description="Client's finalized registration upload (base64url).",
        examples=["rT4km1Zx8Qn2"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"email": "alice@example.com", "record": "rT4km1Zx8Qn2"}]
        }
    )


class OpaqueServerMessage(BaseModel):
    message: str = Field(
        description="OPAQUE message (base64url) for the client to process.",
        examples=["sV7nb2Yc9Wp1"],
    )


class OpaqueLoginStart(BaseModel):
    email: EmailStr = Field(
        description="Email to log in with.",
        examples=["alice@example.com"],
    )
    request: str = Field(
        description="OPAQUE credential request (base64url) produced by the client.",
        examples=["uX3lc4Vd0Eq5"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"email": "alice@example.com", "request": "uX3lc4Vd0Eq5"}]
        }
    )


class OpaqueLoginChallenge(BaseModel):
    login_id: str = Field(
        description="Server-issued id correlating the two login round-trips.",
        examples=["01JABCDE0123456789ABCDEFGH"],
    )
    message: str = Field(
        description="OPAQUE credential response (base64url) for the client to process.",
        examples=["wY6od5Te1Fr6"],
    )


class OpaqueLoginFinish(BaseModel):
    login_id: str = Field(
        description="The login_id returned by /opaque/login/start.",
        examples=["01JABCDE0123456789ABCDEFGH"],
    )
    finish: str = Field(
        description="Client's finalized login message (base64url).",
        examples=["xZ7pe6Uf2Gs7"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {"login_id": "01JABCDE0123456789ABCDEFGH", "finish": "xZ7pe6Uf2Gs7"}
            ]
        }
    )


class OpaqueActivate(BaseModel):
    email: EmailStr = Field(
        description="Email of the account being activated.",
        examples=["alice@example.com"],
    )
    code: str = Field(
        description="The 4-digit code emailed at registration (valid for one minute).",
        examples=["4271"],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [{"email": "alice@example.com", "code": "4271"}]
        }
    )
