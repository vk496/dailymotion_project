# Dailymotion — User Registration & Activation API

A production-shaped **registration + email-code activation** API in **FastAPI** (no ORM),
behind a load-balancing Traefik edge. Create a user → email a **4-digit code** → activate
with it (valid **one minute**) → log in. Ships a JWT session layer, an OPAQUE
"password-never-sent" variant, a playable web demo and a slide deck.

## Run it

Only Docker + Docker Compose are needed. `.env` is committed (dev-only values) so it just runs:

```bash
docker compose up --build      # builds and starts the whole stack
docker compose ps              # show the host ports Traefik/admin UIs got
```

Open the Traefik web port (`8080` by default) → a chooser for the **slides** (`/slides`)
and the **live demo** (`/demo.html`). Run the tests in throwaway containers:

```bash
docker compose -f compose.test.yaml run --rm --build test
```

## Docs

Everything is written up under **[`docs/`](docs/README.md)**, split by topic:

- [Overview](docs/01-overview.md) · [Architecture](docs/02-architecture.md) (+ [diagram](docs/diagrams/architecture.mmd)) · [Data model](docs/03-data-model.md)
- [Security](docs/04-security.md) · [Auth flow & endpoints](docs/05-auth-flow.md) · [Messaging](docs/06-messaging.md)
- [Data stores](docs/07-data-stores.md) · [Scaling](docs/08-scaling.md) · [Running & admin UIs](docs/09-running.md)
- [Decision records (ADRs)](docs/decisions/) · **[Demo trade-offs](docs/demo-tradeoffs.md)** (the deliberate, non-production shortcuts)

The live API also serves Swagger at `/api/docs`.

## Stack

uv · FastAPI · Pydantic v2 · asyncpg (no ORM) · PostgreSQL · RabbitMQ (aio-pika) ·
Redis Stack + redis-om · Argon2id · AES-256-GCM · PyJWT · OPAQUE (opaquepy) · aiohttp ·
loguru · Traefik · nginx · Slidev · pytest.
