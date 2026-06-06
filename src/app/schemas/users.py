"""User-facing response models."""

from datetime import datetime

from pydantic import BaseModel, EmailStr, Field

from app.domain.enums import UserStatus


class UserResponse(BaseModel):
    id: str = Field(
        description="Stable account id — the hex email blind index (no plaintext email).",
        examples=["9f1c2a7b4e6d8a0c2e4f6a8b0c1d3e5f7a9b1c3d5e7f9a1b3c5d7e9f0a2b4c6d"],
    )
    email: EmailStr = Field(
        description="Account email, decrypted at the service boundary for display.",
        examples=["alice@example.com"],
    )
    status: UserStatus = Field(
        description="Account lifecycle state (PENDING until activated, then ACTIVE).",
        examples=[UserStatus.ACTIVE],
    )
    created_at: datetime = Field(
        description="When the account was registered.",
        examples=["2026-06-08T10:00:00Z"],
    )
    activated_at: datetime | None = Field(
        default=None,
        description="When the account was activated; null while still PENDING.",
        examples=["2026-06-08T10:00:30Z"],
    )
