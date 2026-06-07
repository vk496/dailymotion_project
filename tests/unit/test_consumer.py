"""EmailConsumer message handling: ack on success, dead-letter on failure."""

import json

from app.infrastructure.messaging.consumer import EmailConsumer


class FakeMessage:
    def __init__(self, body: bytes) -> None:
        self.body = body
        self.acked = False
        self.nacked = False
        self.requeue: bool | None = None

    async def ack(self) -> None:
        self.acked = True

    async def nack(self, requeue: bool = True) -> None:
        self.nacked = True
        self.requeue = requeue


async def test_successful_handler_acks():
    seen: list[dict] = []

    async def handler(payload: dict) -> None:
        seen.append(payload)

    consumer = EmailConsumer(queue=None, handler=handler)
    msg = FakeMessage(json.dumps({"to_email": "a@b.com", "code": "1234"}).encode())
    await consumer._process(msg)

    assert msg.acked and not msg.nacked
    assert seen == [{"to_email": "a@b.com", "code": "1234"}]


async def test_handler_failure_dead_letters():
    async def handler(payload: dict) -> None:
        raise RuntimeError("third-party email API is down")

    consumer = EmailConsumer(queue=None, handler=handler)
    msg = FakeMessage(json.dumps({"to_email": "a@b.com", "code": "1"}).encode())
    await consumer._process(msg)

    assert msg.nacked and msg.requeue is False and not msg.acked


async def test_poison_message_dead_letters():
    async def handler(payload: dict) -> None:  # pragma: no cover - never called
        raise AssertionError("handler should not run for poison messages")

    consumer = EmailConsumer(queue=None, handler=handler)
    msg = FakeMessage(b"this is not json")
    await consumer._process(msg)

    assert msg.nacked and msg.requeue is False
