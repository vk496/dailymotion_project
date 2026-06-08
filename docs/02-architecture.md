# 02 · Architecture

## Style: layered / ports-and-adapters (hexagonal)

Dependencies point **inward only**:

```
api (HTTP adapter)  →  services (use cases)  →  repositories + infra adapters
                              ↘ domain (entities, ports, errors) — imports nothing outward
core (config, logging, security) is a leaf used by everyone.
```

Logging is via **loguru** — structured JSON to stdout with a per-request `request_id`
(injected by a loguru patcher), and stdlib logs (uvicorn, aio-pika) are intercepted into
the same stream — replacing the earlier hand-rolled JSON formatter.

Enforced rule: **`domain` and `services` never import `fastapi` / `asyncpg` /
`aio_pika` / `redis`.** Services depend on `typing.Protocol` *ports*
(`domain/ports.py`); infrastructure provides the concrete implementations. That seam
is what makes the business logic unit-testable with in-memory fakes and keeps the
wire format (`schemas`) and storage engine swappable.

## Component diagram

```mermaid
flowchart LR
  client([Client])
  traefik["Traefik (edge: proxy + LB)"]
  fe["frontend (nginx)"]
  api["API · FastAPI (stateless, N replicas)"]
  worker["Email worker"]
  mock["mock-smtp (3rd-party email API)"]
  pg[("PostgreSQL")]
  redis[("Redis Stack")]
  rmq[["RabbitMQ + DLQ"]]
  client --> traefik
  traefik -->|/| fe
  traefik -->|/api| api
  traefik -->|/mock| mock
  api --> pg
  api --> redis
  api -->|publish| rmq
  rmq -->|consume| worker
  worker -->|aiohttp| mock
  worker --> pg
```

## Two processes, one package

The **API** (`uvicorn app.entrypoints.api_main:app`) and the **worker**
(`python -m app.entrypoints.worker_main`) import the same package but have separate
entrypoints and separate lifespans. They share `core`, `domain`, `services`,
`repositories`, and `infrastructure`; they differ only in the adapter that drives
them (HTTP server vs RabbitMQ consumer loop). The Docker image is one artifact with
two roles selected by the compose `command` (api · worker). The schema is applied by
Postgres' own `initdb` (no migration container) — see
[03 · Data model](03-data-model.md#schema-management-demo-vs-production).

## Request flow (example: `POST /register`)

`routers/registration.py` validates the `RegisterRequest` → calls
`RegistrationService` (assembled by `Depends`) → the service checks the rate limiter
and captcha (ports), hashes the password, encrypts the email + computes the blind
index, writes the user in **one transaction** (repositories), then caches the code
hash in Redis (60s TTL) and publishes the email job. Domain errors propagate to the
registered exception handler, which maps them to HTTP status + a uniform JSON envelope.

## Dependency injection & lifespan

Long-lived singletons (asyncpg pool, redis client, robust RabbitMQ connection +
publisher, and the security objects — `Passwords` precomputes a dummy Argon2 hash, so
it must be built once) are created in the **lifespan** and stored on `app.state`.
`Depends` providers (`api/dependencies.py`) read them from `app.state`; repositories
and services are cheap and assembled per request, making them trivially overridable
in tests via `app.dependency_overrides`.

## Directory map

See the [project layout in the README](../README.md#project-layout). Key boundaries:
`schemas` (wire DTOs) are separate from `domain` (business types); `repositories/_sql.py`
is the single home of every SQL statement; `domain/ports.py` is the inversion seam.
