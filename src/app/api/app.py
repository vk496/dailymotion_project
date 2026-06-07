"""FastAPI application factory — keeps construction explicit and testable.

Wires routers, middleware, exception handlers and the lifespan.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.exception_handlers import register_exception_handlers
from app.api.lifespan import lifespan
from app.api.middleware import RequestContextMiddleware
from app.api.routers import (
    activation,
    auth,
    captcha,
    dev,
    health,
    opaque,
    registration,
    users,
)
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title="Dailymotion User Registration API",
        version="0.1.0",
        summary="Register, email a 4-digit code, and activate accounts.",
        description=(
            "Implements the registration spec — create a user, email a 4-digit code, "
            "activate within one minute — plus a JWT session layer. Tags are grouped to "
            f"mirror the spec's steps. Default credential mode: **{settings.auth_mode}** "
            "(set `AUTH_MODE`); the OPAQUE variant runs the same flow without ever sending "
            "the password."
        ),
        root_path=settings.api_root_path,
        lifespan=lifespan,
        openapi_tags=[
            {
                "name": "1 · Create account",
                "description": (
                    "**Spec:** create a user with email + password, then email a 4-digit "
                    "code. Includes the image captcha that guards registration."
                ),
            },
            {
                "name": "2 · Activate account",
                "description": (
                    "**Spec:** activate the account with the 4-digit code — Basic Auth "
                    "identifies the user, and the code is valid for one minute."
                ),
            },
            {
                "name": "3 · Session & account",
                "description": (
                    "Beyond the spec: JWT login, refresh-token rotation (reuse-detecting), "
                    "logout, and the current user (`/me`)."
                ),
            },
            {
                "name": "OPAQUE · password never sent",
                "description": (
                    "The same create → code → activate → login flow, but the password is "
                    "proven in the browser and never reaches the server (aPAKE). Mounted "
                    "alongside the password API; `AUTH_MODE` picks the default."
                ),
            },
            {"name": "Operations", "description": "Health probes and the dev service directory."},
        ],
    )
    app.state.settings = settings

    if settings.cors_origins_list:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins_list,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    app.add_middleware(RequestContextMiddleware)

    register_exception_handlers(app)

    for router in (
        health.router,
        captcha.router,
        registration.router,
        activation.router,
        auth.router,
        users.router,
        opaque.router,
        dev.router,
    ):
        app.include_router(router)

    return app
