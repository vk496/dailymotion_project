"""RabbitMQ connection + email topology declaration (aio-pika).

``connect_robust`` auto-reconnects. Each process declares the topology itself;
declarations are idempotent, so startup order does not matter.

Topology:
    email.exchange (direct) ──routing_key──▶ email.verification (queue)
                                                  │ on nack(requeue=False)
                                                  ▼  x-dead-letter-exchange
                                            email.exchange.dlx ──▶ email.dlq
"""

from dataclasses import dataclass
from typing import Self

import aio_pika
from aio_pika import ExchangeType
from aio_pika.abc import AbstractExchange, AbstractQueue, AbstractRobustChannel

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger("infra.rabbitmq")


@dataclass(frozen=True)
class EmailTopology:
    exchange: AbstractExchange
    queue: AbstractQueue
    dlq: AbstractQueue


async def declare_email_topology(
    channel: AbstractRobustChannel, settings: Settings
) -> EmailTopology:
    dlx_name = f"{settings.email_exchange}.dlx"

    dlx = await channel.declare_exchange(dlx_name, ExchangeType.DIRECT, durable=True)
    dlq = await channel.declare_queue(settings.email_dlq, durable=True)
    await dlq.bind(dlx, routing_key=settings.email_routing_key)

    exchange = await channel.declare_exchange(
        settings.email_exchange, ExchangeType.DIRECT, durable=True
    )
    queue = await channel.declare_queue(
        settings.email_queue,
        durable=True,
        arguments={
            "x-dead-letter-exchange": dlx_name,
            "x-dead-letter-routing-key": settings.email_routing_key,
        },
    )
    await queue.bind(exchange, routing_key=settings.email_routing_key)

    logger.info(
        "email topology declared",
        extra={
            "exchange": settings.email_exchange,
            "queue": settings.email_queue,
            "dlq": settings.email_dlq,
        },
    )
    return EmailTopology(exchange=exchange, queue=queue, dlq=dlq)


class RabbitMQ:
    """Owns a robust connection + a single channel for one process."""

    def __init__(
        self, connection: aio_pika.abc.AbstractRobustConnection, channel: AbstractRobustChannel
    ) -> None:
        self._connection = connection
        self._channel = channel

    @property
    def channel(self) -> AbstractRobustChannel:
        return self._channel

    @classmethod
    async def connect(
        cls,
        settings: Settings,
        *,
        publisher_confirms: bool = True,
        prefetch: int | None = None,
    ) -> Self:
        connection = await aio_pika.connect_robust(settings.rabbitmq_url)
        channel = await connection.channel(publisher_confirms=publisher_confirms)
        if prefetch is not None:
            await channel.set_qos(prefetch_count=prefetch)
        logger.info(
            "rabbitmq connected", extra={"prefetch": prefetch, "confirms": publisher_confirms}
        )
        return cls(connection, channel)

    async def disconnect(self) -> None:
        await self._connection.close()
        logger.info("rabbitmq disconnected")

    async def healthy(self) -> bool:
        return not self._connection.is_closed
