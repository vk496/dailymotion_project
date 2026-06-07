"""Publishes 'send verification email' jobs to RabbitMQ.

Publisher-confirms mode: ``publish`` awaits the broker ack, so an outage raises rather
than silently dropping. Messages are persistent to survive a broker restart.
"""

import json
import uuid
from datetime import UTC, datetime

import aio_pika
from aio_pika.abc import AbstractExchange

from app.core.logging import get_logger

logger = get_logger("infra.publisher")


class AioPikaEmailPublisher:
    """Implements ``domain.ports.EmailPublisher``."""

    def __init__(self, exchange: AbstractExchange, routing_key: str) -> None:
        self._exchange = exchange
        self._routing_key = routing_key

    async def publish_verification_email(self, *, to_email: str, code: str, user_id: str) -> None:
        body = json.dumps(
            {"type": "verification", "to_email": to_email, "code": code, "user_id": user_id}
        ).encode("utf-8")
        message = aio_pika.Message(
            body,
            delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
            content_type="application/json",
            message_id=uuid.uuid4().hex,
            timestamp=datetime.now(UTC),
        )
        await self._exchange.publish(message, routing_key=self._routing_key)
        logger.info("verification email enqueued", extra={"user_id": user_id})
