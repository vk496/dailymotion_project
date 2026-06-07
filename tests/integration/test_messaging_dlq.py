"""Integration: the RabbitMQ topology dead-letters failed jobs.

This proves the resilience claim: a nack(requeue=False) routes the message to the
DLQ (our audit trail of undeliverable emails), while an ack does not.
"""

import json

import aio_pika
import pytest
import pytest_asyncio

from app.core.config import get_settings
from app.infrastructure.messaging.connection import RabbitMQ, declare_email_topology

pytestmark = pytest.mark.integration


@pytest_asyncio.fixture
async def topology():
    settings = get_settings()
    try:
        rabbit = await RabbitMQ.connect(settings, publisher_confirms=True)
    except Exception as exc:  # noqa: BLE001 - broker down → skip
        pytest.skip(f"RabbitMQ not available: {exc}")
    topo = await declare_email_topology(rabbit.channel, settings)
    await topo.queue.purge()
    await topo.dlq.purge()
    try:
        yield topo, settings
    finally:
        await rabbit.disconnect()


async def _publish(topo, settings, body: dict) -> None:
    message = aio_pika.Message(
        json.dumps(body).encode(), delivery_mode=aio_pika.DeliveryMode.PERSISTENT
    )
    await topo.exchange.publish(message, routing_key=settings.email_routing_key)


async def test_nack_routes_to_dlq(topology):
    topo, settings = topology
    await _publish(topo, settings, {"to_email": "a@b.com", "code": "1234"})

    message = await topo.queue.get(timeout=5)
    await message.nack(requeue=False)  # permanent failure → dead-letter

    dead = await topo.dlq.get(timeout=5)
    assert dead is not None
    assert json.loads(dead.body)["code"] == "1234"
    await dead.ack()


async def test_ack_does_not_dead_letter(topology):
    topo, settings = topology
    await _publish(topo, settings, {"to_email": "c@d.com", "code": "5678"})

    message = await topo.queue.get(timeout=5)
    await message.ack()

    dead = await topo.dlq.get(timeout=2, fail=False)
    assert dead is None
