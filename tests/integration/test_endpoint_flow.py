"""Integration: the full HTTP flow against the real app + real backends.

Runs the actual ASGI lifespan (real asyncpg/redis/rabbit), then drives
register → activate → /me → login → refresh over HTTP. To activate we must learn
the 4-digit code, so the test consumes the verification message off RabbitMQ —
exactly what the email worker would do — which also proves the publish step.
"""

import asyncio
import json
import uuid

import pytest

from app.infrastructure.messaging.connection import RabbitMQ, declare_email_topology

pytestmark = pytest.mark.integration


async def _consume_code(settings, to_email: str) -> str:
    """Pull the verification message off the queue (acting as the worker)."""
    rabbit = await RabbitMQ.connect(settings, publisher_confirms=False)
    topology = await declare_email_topology(rabbit.channel, settings)
    try:
        for _ in range(25):
            message = await topology.queue.get(timeout=5, fail=False)
            if message is None:
                await asyncio.sleep(0.2)
                continue
            payload = json.loads(message.body)
            await message.ack()
            if payload.get("to_email") == to_email:
                return payload["code"]
        raise AssertionError("verification message never arrived")
    finally:
        await rabbit.disconnect()


async def test_register_activate_me_login_refresh(client):
    http_client, settings = client
    email = f"{uuid.uuid4().hex}@example.com"
    password = "hunter2hunter2"

    r = await http_client.post("/register", json={"email": email, "password": password})
    assert r.status_code == 202, r.text

    code = await _consume_code(settings, email)

    r = await http_client.post("/activate", json={"code": code}, auth=(email, password))
    assert r.status_code == 200, r.text
    access = r.json()["access_token"]

    r = await http_client.get("/me", headers={"Authorization": f"Bearer {access}"})
    assert r.status_code == 200
    assert r.json()["email"] == email
    assert r.json()["status"] == "ACTIVE"

    r = await http_client.post("/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200
    refresh_token = r.json()["refresh_token"]

    r = await http_client.post("/auth/refresh", json={"refresh_token": refresh_token})
    assert r.status_code == 200
    rotated = r.json()
    assert rotated["refresh_token"] != refresh_token  # rotated
    new_access = rotated["access_token"]

    # Logout revokes the access token server-side (real Redis denylist)...
    r = await http_client.post(
        "/auth/logout",
        json={"refresh_token": rotated["refresh_token"]},
        headers={"Authorization": f"Bearer {new_access}"},
    )
    assert r.status_code == 204

    # ...so reusing the same (still-unexpired) token is now rejected.
    r = await http_client.get("/me", headers={"Authorization": f"Bearer {new_access}"})
    assert r.status_code == 401


async def test_health_ready(client):
    http_client, _ = client
    r = await http_client.get("/health/ready")
    assert r.status_code == 200
    assert r.json()["checks"] == {"postgres": True, "redis": True, "rabbitmq": True}
