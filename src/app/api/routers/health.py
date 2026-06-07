"""Liveness and readiness probes (used by Docker healthchecks + Traefik)."""

from fastapi import APIRouter, Depends, Request, Response
from redis.asyncio import Redis

from app.api.dependencies import get_db, get_redis
from app.api.middleware import INSTANCE
from app.infrastructure.db import Database

router = APIRouter(prefix="/health", tags=["Operations"])


@router.get(
    "/live",
    summary="Liveness probe",
    response_description="The process is running.",
)
async def live() -> dict:
    """Process is up (no dependency checks)."""
    return {"status": "ok", "instance": INSTANCE}


@router.get(
    "/ready",
    summary="Readiness probe",
    response_description="All dependencies reachable (200) or at least one is down (503).",
)
async def ready(
    request: Request,
    response: Response,
    db: Database = Depends(get_db),
    redis: Redis = Depends(get_redis),
) -> dict:
    """All critical dependencies reachable; returns 503 if any is down."""
    db_ok = await db.healthy()
    try:
        redis_ok = bool(await redis.ping())
    except Exception:  # noqa: BLE001 - any redis error means not ready
        redis_ok = False
    rabbit_ok = await request.app.state.rabbit.healthy()

    checks = {"postgres": db_ok, "redis": redis_ok, "rabbitmq": rabbit_ok}
    ready = all(checks.values())
    if not ready:
        response.status_code = 503
    return {"status": "ok" if ready else "degraded", "instance": INSTANCE, "checks": checks}
