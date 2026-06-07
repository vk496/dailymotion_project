"""Dev-only service directory for the landing page's "explore the stack" panel.

Returns admin UIs (Traefik, Adminer, RedisInsight, RabbitMQ) with host ports and demo
credentials for deep-linking. Disabled outside dev (404), since it exposes credentials.
"""

from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from app.api.dependencies import get_settings
from app.core.config import Settings

router = APIRouter(prefix="/dev", tags=["Operations"])


class DevService(BaseModel):
    key: str
    name: str
    note: str
    same_origin: bool = False  # True → reachable at `path` on the current origin
    port: int = 0  # host port (0 = random/unset → not directly linkable)
    path: str = ""  # appended after the host
    query: str = ""  # e.g. Adminer login prefill
    username: str | None = None
    password: str | None = None


def _creds(url: str) -> tuple[str | None, str | None]:
    parts = urlsplit(url)
    return parts.username, parts.password


@router.get(
    "/services",
    summary="List dev-only admin service links",
    response_description="Admin UIs with host ports and demo credentials (dev only; else 404).",
)
def dev_services(settings: Settings = Depends(get_settings)) -> list[DevService]:
    """List the local admin UIs (Traefik, Adminer, RedisInsight, RabbitMQ); 404 outside dev."""
    if not settings.is_dev:
        raise HTTPException(status_code=404)

    pg_user, pg_pw = _creds(settings.database_url)
    pg_db = urlsplit(settings.database_url).path.lstrip("/")
    pg_prefill = f"?pgsql=postgres&username={pg_user}&db={pg_db}"
    mq_user, mq_pw = _creds(settings.rabbitmq_url)

    return [
        DevService(
            key="swagger", name="API docs · Swagger", note="Every endpoint, try them live",
            same_origin=True, path="/api/docs",
        ),
        DevService(
            key="traefik", name="Traefik dashboard", note="Routers + live load balancing",
            port=settings.traefik_dashboard_port, path="/dashboard/",
        ),
        DevService(
            key="adminer", name="Adminer · Postgres", note="Encrypted email + Argon2 hashes",
            port=settings.adminer_port, query=pg_prefill,
            username=pg_user, password=pg_pw,
        ),
        DevService(
            key="redisinsight", name="RedisInsight",
            note="Codes (TTL), captcha, rate-limit, denylist",
            port=settings.redisinsight_port,
        ),
        DevService(
            key="rabbitmq", name="RabbitMQ", note="Queues + the dead-letter queue",
            port=settings.rabbitmq_ui_port, username=mq_user, password=mq_pw,
        ),
    ]
