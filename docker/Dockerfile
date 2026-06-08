# syntax=docker/dockerfile:1
#
# One multi-stage image, two runtime roles (api | worker) selected by the compose
# `command`, plus a `test` stage with dev deps. The DB schema is applied by Postgres'
# own initdb (see compose), so the image carries no migration tooling. uv gives fast,
# fully-locked, layer-cached builds.

# ─────────────────────────── builder ───────────────────────────
# The uv image is based on the same python:3.13-slim-trixie as the runtime stage,
# so the venv it builds is binary-compatible with the runtime base below.
FROM ghcr.io/astral-sh/uv:0.11.19-python3.13-trixie-slim AS builder

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv

WORKDIR /app

# 1) Dependency layer only (no project) — cached until the lockfile changes.
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    uv sync --frozen --no-install-project --no-dev

# 2) Project layer — install our package (editable → points at /app/src).
COPY pyproject.toml uv.lock README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev

# ─────────────────────────── runtime ───────────────────────────
FROM python:3.13.13-slim-trixie AS runtime

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app
RUN groupadd --system app && useradd --system --gid app --no-create-home app

COPY --from=builder /app/.venv /app/.venv
COPY src ./src
COPY mock_smtp ./mock_smtp

USER app
EXPOSE 8000
# Default role = the API (proxy-aware, behind Traefik). compose overrides `command`
# for the worker / migrate / mock-smtp roles.
CMD ["uvicorn", "app.entrypoints.api_main:app", \
     "--host", "0.0.0.0", "--port", "8000", \
     "--proxy-headers", "--forwarded-allow-ips", "*"]

# ──────────────────────────── test ─────────────────────────────
# Adds dev dependencies + the test suite. Used by compose.test.yaml.
FROM builder AS test

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1

WORKDIR /app
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen
COPY tests ./tests
CMD ["pytest", "-q"]
