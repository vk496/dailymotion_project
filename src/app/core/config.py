"""Application configuration.

Single ``pydantic-settings`` model: the typed source of truth, loaded once
(``get_settings`` cached) and injected via ``Depends``. Secrets are validated
eagerly so a misconfigured deployment fails fast at startup.
"""

import base64
from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def _decode_key(value: str, *, expected_len: int, name: str) -> bytes:
    try:
        raw = base64.b64decode(value, validate=True)
    except (ValueError, TypeError) as exc:  # pragma: no cover - defensive
        raise ValueError(f"{name} must be valid base64") from exc
    if len(raw) != expected_len:
        raise ValueError(f"{name} must decode to {expected_len} bytes, got {len(raw)}")
    return raw


class Settings(BaseSettings):
    """Strongly-typed application settings, sourced from env vars / ``.env``."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # ── general ───────────────────────────────────────────────────────────────
    app_env: str = "dev"
    log_level: str = "INFO"
    # Default credential mechanism for the spec flow. Both APIs are mounted; this marks
    # the default in the docs and preselects it in the demo. "opaque" = password never sent.
    auth_mode: Literal["password", "opaque"] = "password"
    cors_allow_origins: str = ""  # comma-separated; empty = same-origin only
    # "/api" when behind Traefik's strip-prefix; empty for direct/local & tests.
    api_root_path: str = ""

    # ── PostgreSQL (asyncpg) ────────────────────────────────────────────────────
    database_url: str
    db_pool_min_size: int = 5
    db_pool_max_size: int = 20
    db_command_timeout: float = 10.0

    # ── Redis ───────────────────────────────────────────────────────────────────
    redis_url: str = "redis://redis:6379/0"

    # ── RabbitMQ ──────────────────────────────────────────────────────────────────
    rabbitmq_url: str
    email_exchange: str = "email.exchange"
    email_queue: str = "email.verification"
    email_routing_key: str = "email.verification"
    email_dlq: str = "email.dlq"
    email_consumer_prefetch: int = 20

    # ── Argon2id ──────────────────────────────────────────────────────────────────
    argon2_time_cost: int = 3
    argon2_memory_cost: int = 65536
    argon2_parallelism: int = 2

    # ── PII-at-rest encryption + blind index (base64-encoded 32-byte keys) ─────────
    email_enc_key: str
    email_blind_index_key: str

    # ── OPAQUE (second auth API) — server setup string from opaquepy.create_setup() ─
    opaque_server_setup: str = ""

    # ── JWT ───────────────────────────────────────────────────────────────────────
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "dailymotion-registration"
    access_token_ttl_seconds: int = 900
    refresh_token_ttl_seconds: int = 1_209_600

    # ── verification code (spec: 4 digits, valid one minute) ───────────────────────
    code_length: int = 4
    code_ttl_seconds: int = 60

    # ── rate limiting (per IP, sliding window) ─────────────────────────────────────
    rate_limit_register_max: int = 5
    rate_limit_register_window_seconds: int = 60
    rate_limit_activate_max: int = 10
    rate_limit_activate_window_seconds: int = 60
    rate_limit_login_max: int = 10
    rate_limit_login_window_seconds: int = 60

    # ── image captcha ───────────────────────────────────────────────────────────────
    captcha_enabled: bool = True
    captcha_length: int = Field(default=5, ge=3, le=8)
    captcha_ttl_seconds: int = 180

    # ── third-party email API ─────────────────────────────────────────────────────
    email_api_base_url: str
    email_api_timeout_seconds: float = 5.0
    email_api_max_retries: int = 3
    email_from: str = "no-reply@dailymotion.example"

    # ── dev admin UIs (host ports; 0 = random) — surfaced by GET /dev/services
    # for deep-links. Demo-only; the endpoint is disabled unless dev.
    traefik_dashboard_port: int = 0
    adminer_port: int = 0
    redisinsight_port: int = 0
    rabbitmq_ui_port: int = 0

    # ── derived / validated ─────────────────────────────────────────────────────────
    @property
    def is_dev(self) -> bool:
        return self.app_env.lower() in {"dev", "development", "local"}

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_allow_origins.split(",") if o.strip()]

    @property
    def email_enc_key_bytes(self) -> bytes:
        return _decode_key(self.email_enc_key, expected_len=32, name="EMAIL_ENC_KEY")

    @property
    def email_blind_index_key_bytes(self) -> bytes:
        # Require >=32 bytes for a 256-bit MAC.
        raw = base64.b64decode(self.email_blind_index_key, validate=True)
        if len(raw) < 32:
            raise ValueError("EMAIL_BLIND_INDEX_KEY must decode to >= 32 bytes")
        return raw

    @model_validator(mode="after")
    def _validate_secrets(self) -> Self:
        # Fail fast on malformed keys (length/base64) at startup.
        _ = self.email_enc_key_bytes
        _ = self.email_blind_index_key_bytes
        if len(self.jwt_secret) < 16:
            raise ValueError("JWT_SECRET is too short (>= 16 chars required)")
        if not 1 <= self.code_length <= 9:
            raise ValueError("CODE_LENGTH must be between 1 and 9")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide settings singleton (validated once)."""
    return Settings()  # type: ignore[call-arg]  # values come from the environment
