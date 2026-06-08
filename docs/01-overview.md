# 01 · Overview

## Problem

Dailymotion needs a user-registration feature exposed as an API: a user creates an
account, receives a **4-digit code by email**, and activates the account with that
code. The code is valid for **one minute**. Activation identifies the user with HTTP
**Basic Auth**.

## Goals

- Production-quality FastAPI service: async, dependency injection, Pydantic models,
  exception handlers, lifespan.
- **No ORM** — a hand-written data-access layer over raw SQL (asyncpg / PostgreSQL).
- Treat the SMTP/email provider as a **third-party HTTP service** (mocked).
- Run entirely in Docker; ship tests and an architecture schema.
- **Scale to very large volumes** and be cleanly organized — the brief explicitly
  values architecture and file organization over "just code that works".

## Scope delivered

- Registration with per-IP rate limiting and an image captcha.
- Asynchronous email delivery via RabbitMQ + a dedicated worker, with a dead-letter
  queue for permanently failed sends.
- Activation with a single-use 60-second code (held in Redis under a TTL).
- A full session layer: JWT access tokens + rotating refresh tokens (reuse-detecting),
  `/login`, `/refresh`, `/logout`, `/me`.
- At-rest protection of credentials and PII to limit breach impact.
- A static demo UI, Adminer + RedisInsight for inspection, and Traefik for
  load-balanced, horizontally-scalable API replicas.

## Business framing: unactivated users are valuable

A user who registers but never activates is **not** junk to be discarded — they are a
future re-engagement target (a reminder email may convert them). Two consequences for
the design:

1. **PENDING accounts are retained** indefinitely (never purged on a failed/dropped
   activation).
2. Email is encrypted but **decryptable by the application**, and the `users` table
   carries a `last_reminded_at` hook, so a future scheduled **reminder-campaign worker**
   can re-email PENDING users through the same queue/worker path.

See [ADR 0006](decisions/0006-retain-pending-users.md).
