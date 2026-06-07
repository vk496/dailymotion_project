"""Email worker entrypoint: consumes email jobs from RabbitMQ, calls the email HTTP API.

Run with: ``python -m app.entrypoints.worker_main``.
"""

import asyncio
import contextlib
import signal

import aiohttp

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.infrastructure.email.aiohttp_client import HttpEmailClient
from app.infrastructure.messaging.connection import RabbitMQ, declare_email_topology
from app.infrastructure.messaging.consumer import EmailConsumer

logger = get_logger("worker")


async def run_worker() -> None:
    settings = get_settings()

    rabbit = await RabbitMQ.connect(
        settings, publisher_confirms=False, prefetch=settings.email_consumer_prefetch
    )
    topology = await declare_email_topology(rabbit.channel, settings)
    session = aiohttp.ClientSession()
    email_client = HttpEmailClient(
        session,
        base_url=settings.email_api_base_url,
        sender=settings.email_from,
        max_retries=settings.email_api_max_retries,
        timeout_seconds=settings.email_api_timeout_seconds,
    )

    async def handle(payload: dict) -> None:
        await email_client.send_verification_email(
            to_email=payload["to_email"], code=payload["code"]
        )

    consumer = EmailConsumer(topology.queue, handle)

    # Graceful shutdown on SIGTERM/SIGINT (docker stop).
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGTERM, signal.SIGINT):
        with contextlib.suppress(NotImplementedError):
            loop.add_signal_handler(sig, stop.set)

    consume_task = asyncio.create_task(consumer.run())
    stop_task = asyncio.create_task(stop.wait())
    try:
        await asyncio.wait({consume_task, stop_task}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        consume_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await consume_task
        await session.close()
        await rabbit.disconnect()
        logger.info("email worker stopped")


def main() -> None:
    settings = get_settings()
    configure_logging(settings.log_level)
    logger.info("email worker starting")
    asyncio.run(run_worker())


if __name__ == "__main__":
    main()
