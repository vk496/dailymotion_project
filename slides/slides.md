---
theme: mokkapps
title: Dailymotion · User Registration API
info: |
  Production-grade user registration & activation API —
  FastAPI · no-ORM · RabbitMQ · Redis · PostgreSQL · Traefik.
transition: slide-left
mdc: true
# Hash routing + a root base (build has no --base) so navigation targets stay at the
# root (#/2, not #/slides/2). The deck is served under /slides via Traefik strip-prefix,
# and its /assets are routed to this container — so BASE_URL is "/" and nav never leaks.
routerMode: hash
---

# Dailymotion · User Registration API

Register → email a 4-digit code → activate → log in

<div class="opacity-80 mt-2">Production-grade · layered · secure · horizontally scalable</div>

<div class="flex gap-5 justify-center text-5xl mt-8">
  <logos-python />
  <logos-fastapi-icon />
  <logos-postgresql />
  <logos-redis />
  <logos-rabbitmq-icon />
  <logos-docker-icon />
</div>

<div class="mt-8">
  <a href="/demo.html">Open the live demo →</a>
</div>

---
layout: section
---

# The brief

A focused spec, judged on production-quality engineering

---

## The problem

> Create an account, email a **4-digit code**, **activate** with it.
> The code is valid for **one minute**.

A small spec — but the brief sets the bar:

> *"a level of code quality which could go to production."*

So the real subject is **architecture, security and testing**, not just the happy path.
The rest of this deck walks each requirement and how we answer it.

---
layout: two-cols-header
---

## What the brief asked — and how we answer it

::left::

<div class="pr-4">

| Requirement | ✓ |
|---|---|
| **Python**, production-grade quality | ✅ |
| **FastAPI**: async · DI · Pydantic · handlers · lifespan | ✅ |
| **No ORM** — your own data-access layer | ✅ |
| **DBMS ≠ SQLite** | ✅ PostgreSQL |
| **SMTP = third-party HTTP API** (mockable) | ✅ |
| **Tested** | ✅ unit + integration |
| **Runs in Docker** only | ✅ one `up` |
| **Iterative commits** | ✅ |
| **Architecture schema** | ✅ |

</div>

::right::

<div class="pl-2 opacity-90">

Every box is ticked **and defended** — the next slides take the load-bearing ones in turn:

- ✅ FastAPI, used to the hilt
- ✅ a real, hand-written data layer (no ORM)
- ✅ email as a *third-party* service, isolated
- ✅ security that limits breach blast-radius
- ✅ horizontal scale, on by default

</div>

---

## “FastAPI mastery” — the five things they grade

<div class="grid grid-cols-2 gap-3 mt-4">

<div>

**Async/await** — fully async stack: `asyncpg`, `aio-pika`, `redis.asyncio`, `aiohttp`. No blocking call on the request path.

**Dependency Injection** — `Depends` assembles repositories & services per request from `app.state` singletons; tests swap them via `dependency_overrides`.

**Pydantic v2** — request/response DTOs in `schemas/`, separate from domain types, with validators that never echo a submitted password back.

</div>

<div>

**Exception handlers** — domain errors carry no HTTP status; one handler maps them to status + a uniform JSON envelope. The domain stays transport-free.

**Lifespan** — pool, Redis, the robust RabbitMQ connection and the (expensive) security objects are built **once** at startup on `app.state`, torn down on shutdown.

<div class="mt-3 opacity-70 text-sm">Two processes — the API and the email worker — share one package, each with its own thin entrypoint + lifespan.</div>

</div>

</div>

---
layout: section
---

# Architecture

one package · two processes

---

## One request, many moving parts

```mermaid {scale: 0.58}
flowchart LR
  C([Client]) --> T[Traefik · proxy + LB]
  T -->|/| F[frontend]
  T -->|/slides| S[slides]
  T -->|/api| A[API · 3 replicas]
  T -->|/mock| M[mock-smtp]
  A -->|asyncpg| PG[(PostgreSQL · durable)]
  A -->|"codes TTL · captcha · rate-limit"| R[(Redis Stack)]
  A -->|publish| Q[[RabbitMQ + DLQ]]
  Q -->|consume| W[Worker · 2 replicas]
  W -->|aiohttp| M
```

<div class="flex gap-4 justify-center text-3xl mt-3 opacity-90">
  <logos-fastapi-icon /><logos-postgresql /><logos-redis /><logos-rabbitmq-icon /><logos-nginx />
</div>

---

## Layered / ports & adapters

Dependencies point **inward** only:

```
api  →  services  →  repositories / infrastructure
                ↘  domain  (entities · Protocol ports · errors)
```

- `domain` and `services` never import FastAPI / asyncpg / aio-pika / redis
- Infrastructure implements `Protocol` **ports** → services are unit-testable with fakes
- The seam is enforced, not aspirational — it's what keeps the core swappable & fast to test

---
layout: section
---

# The flow

---

## 1 · Register → 202

```mermaid {scale: 0.7}
sequenceDiagram
  participant C as Client
  participant A as API
  participant DB as Postgres
  participant R as Redis
  participant Q as RabbitMQ
  C->>A: POST /register (+ captcha)
  A->>A: rate-limit · Argon2id · encrypt email + blind index
  A->>DB: insert user(PENDING)
  A->>R: SET raw code · EX 60
  A->>Q: publish "send email"
  A-->>C: 202 Accepted
```

Returns immediately — email delivery is asynchronous, the code lives in Redis.

---

## 2 · Activate → JWT

```mermaid {scale: 0.72}
sequenceDiagram
  participant C as Client
  participant A as API
  participant R as Redis
  participant DB as Postgres
  C->>A: POST /activate (Basic Auth + code)
  A->>R: Lua: match raw code → DEL (atomic, single-use)
  A->>DB: set ACTIVE + issue refresh token (one tx)
  A-->>C: 200 + access & refresh JWT
```

Distinct `code_invalid` (400) vs `code_expired` (410, the key's TTL elapsed), per the spec.

---
layout: section
---

# Security

*Limit the blast radius of a breach.*

---

## At rest — a DB dump yields nothing usable

- **Passwords** → Argon2id (memory-hard)
- **Email** → AES-256-GCM ciphertext **+** HMAC **blind index** (lookup & uniqueness)
- **4-digit codes** → raw code in **Redis**, single-use, **TTL = the protection** (60-second expiry)
- **Abuse** → per-IP sliding-window rate limiting **+ image captcha**
- **Anti-enumeration** → uniform responses + constant-time verification

<div class="mt-4 opacity-70">The code is throwaway data — it never touches Postgres, so there's nothing to leak or sweep there.</div>

---

## Sessions & logout

- Short-lived **access** JWT; **refresh** rotated on every use
- **Reuse detection** — replaying a rotated token revokes the whole family
- **Logout really logs out** — the refresh token is revoked **and** the access token's
  `jti` is **denylisted in Redis** (TTL = its remaining life)

<div class="mt-4 opacity-70">OPAQUE (`/api/opaque/*`) follows the same spec flow, selected by `AUTH_MODE` — the password never leaves the browser (ADR&nbsp;0008).</div>

---
layout: section
---

# Scale & resilience

---

## Email is decoupled — and never lost

```mermaid {scale: 0.6}
flowchart LR
  A[API] -->|publish confirms| X[(email.exchange)] --> Qu[[email.verification]]
  Qu -->|prefetch| W[Worker ×2]
  Qu -. nack requeue=false .-> Dlx[(dlx)] --> DLQ[[email.dlq]]
```

- A slow/down **third-party** email provider never affects registration latency
- `aiohttp` + bounded jittered retries; permanent failures are **dead-lettered**
- This is the spec's "treat SMTP as a third-party service" taken seriously

---

## Horizontal scale, by default

- The API is **stateless** → **3 replicas** out of the box, load-balanced by Traefik
- Every response carries `X-Served-By`; the demo's **"Check load balancing"** button
  fans concurrent requests across the replicas
- Workers are **competing consumers** on the queue → **2 replicas**

```bash
docker compose up -d --scale api=5 --scale worker=4
```

---
layout: two-cols
---

## Two stores, on purpose

**PostgreSQL** — system of record

- Hand-written **raw SQL** (no ORM)
- Service-owned transactions
- Schema via Postgres **initdb** (demo); numbered-migrations + runner in prod

**Redis Stack** — ephemeral

- Verification codes (TTL = expiry)
- redis-om captcha model
- Lua sliding-window rate limit
- access-token denylist

::right::

## Key decisions (ADRs)

1. No-ORM Postgres; redis-om for Redis only
2. Pragmatic security for the **legacy** email-code flow
3. RabbitMQ for async email
4. Encrypted PII + blind index
5. Traefik **file provider** (no docker socket)
6. Retain PENDING users for re-engagement
7. **Codes in Redis (TTL), not a table**
8. **OPAQUE credential** (`AUTH_MODE`) — same flow, password never leaves the browser

<div class="mt-3 opacity-70 text-sm">Every non-obvious call is written down under docs/decisions/.</div>

---

## Tech stack

<div class="grid grid-cols-4 gap-y-6 gap-x-3 text-center mt-6 text-5xl">
  <div><logos-python /><div class="text-sm mt-1 opacity-80">Python 3.13</div></div>
  <div><logos-fastapi-icon /><div class="text-sm mt-1 opacity-80">FastAPI</div></div>
  <div><logos-postgresql /><div class="text-sm mt-1 opacity-80">PostgreSQL</div></div>
  <div><logos-redis /><div class="text-sm mt-1 opacity-80">Redis Stack</div></div>
  <div><logos-rabbitmq-icon /><div class="text-sm mt-1 opacity-80">RabbitMQ</div></div>
  <div><logos-docker-icon /><div class="text-sm mt-1 opacity-80">Docker</div></div>
  <div>🔀<div class="text-sm mt-1 opacity-80">Traefik</div></div>
  <div><logos-nginx /><div class="text-sm mt-1 opacity-80">nginx</div></div>
</div>

<div class="text-center mt-8 opacity-90">
  uv · Pydantic v2 · asyncpg (no ORM) · aio-pika · redis-om · aiohttp ·
  Argon2id · AES-256-GCM · opaquepy (OPAQUE) · PyJWT · Pillow · loguru · pytest
</div>

---
layout: center
class: text-center
---

## Run it

```bash
cp .env.example .env
docker compose up --build      # only docker needed — no migration step
docker compose ps              # find the (random) host ports
```

<div class="flex gap-5 justify-center text-4xl mt-8 opacity-90">
  <logos-docker-icon /><logos-fastapi-icon /><logos-postgresql /><logos-redis />
</div>

<div class="mt-6">
  <a href="/demo.html">Live demo</a> · <a href="/api/docs">API docs</a>
</div>

<div class="mt-10 opacity-60">Thanks — questions welcome.</div>
