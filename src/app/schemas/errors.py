"""Uniform error envelope returned by every failure path."""

from pydantic import BaseModel, ConfigDict, Field


class ErrorResponse(BaseModel):
    code: str = Field(
        description="Stable machine-readable error code.",
        examples=["invalid_code"],
    )
    message: str = Field(
        description="Human-readable description.",
        examples=["The activation code is invalid."],
    )
    request_id: str | None = Field(
        default=None,
        description="Correlation id for log lookup.",
        examples=["01JABCDE0123456789ABCDEFGH"],
    )
    details: list[dict] | None = Field(
        default=None,
        description="Optional field-level details.",
        examples=[[{"field": "code", "error": "must be 4 digits"}]],
    )

    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    "code": "invalid_code",
                    "message": "The activation code is invalid.",
                    "request_id": "01JABCDE0123456789ABCDEFGH",
                    "details": None,
                }
            ]
        }
    )
