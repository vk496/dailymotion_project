"""Logging via loguru — structured JSON output with a per-request correlation id.

A ``request_id`` ContextVar (set by the API middleware) is injected into every line by
a loguru patcher, and stdlib logs (uvicorn, aio-pika) are routed into loguru too, so
there is a single, consistent log stream and no hand-rolled formatter.
"""

import inspect
import logging
import sys
from contextvars import ContextVar

from loguru import logger

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)


class _InterceptHandler(logging.Handler):
    """Route records from the stdlib logging module into loguru."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            level = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno
        depth = 2
        frame = inspect.currentframe()
        while frame and frame.f_code.co_filename == logging.__file__:
            frame = frame.f_back
            depth += 1
        logger.opt(depth=depth, exception=record.exc_info).log(level, record.getMessage())


def _patch(record: dict) -> None:
    record["extra"].setdefault("request_id", request_id_var.get())
    record["extra"].setdefault("logger", record["name"])


def configure_logging(level: str = "INFO") -> None:
    """Install loguru as the single JSON sink and intercept stdlib logging (idempotent)."""
    logger.remove()
    logger.configure(patcher=_patch)
    logger.add(sys.stdout, level=level.upper(), serialize=True, backtrace=False, diagnose=False)

    logging.basicConfig(handlers=[_InterceptHandler()], level=logging.NOTSET, force=True)
    for noisy in ("uvicorn.access", "aio_pika", "aiormq"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str):
    """A loguru logger tagged with ``logger=<name>`` for filtering."""
    return logger.bind(logger=name)
