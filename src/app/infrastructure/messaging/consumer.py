"""The worker's consume loop.

A raising handler is a permanent failure: the message is ``nack``-ed without requeue
so the broker dead-letters it to the DLQ. Transient retries live inside the email
client, so by the time an exception reaches here the delivery is done. Prefetch (set
on the channel) bounds in-flight work.
"""

import json
from collections.abc import Awaitable, Callable

from aio_pika.abc import AbstractIncomingMessage, AbstractQueue

from app.core.logging import get_logger

logger = get_logger("infra.consumer")

EmailHandler = Callable[[dict], Awaitable[None]]


class EmailConsumer:
    def __init__(self, queue: AbstractQueue, handler: EmailHandler) -> None:
        self._queue = queue
        self._handler = handler

    async def run(self) -> None:
        logger.info("email consumer started", extra={"queue": self._queue.name})
        async with self._queue.iterator() as iterator:
            async for message in iterator:
                await self._process(message)

    async def _process(self, message: AbstractIncomingMessage) -> None:
        try:
            payload = json.loads(message.body)
        except json.JSONDecodeError:
            logger.error("poison message (bad JSON); dead-lettering")
            await message.nack(requeue=False)
            return

        user_id = payload.get("user_id")
        try:
            await self._handler(payload)
        except Exception:  # noqa: BLE001 - any handler failure routes to the DLQ
            logger.exception("email delivery failed; dead-lettering", extra={"user_id": user_id})
            await message.nack(requeue=False)
            return

        await message.ack()
        logger.info("email delivered", extra={"user_id": user_id})
