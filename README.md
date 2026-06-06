# Dailymotion — User Registration & Activation API

A production-grade user **registration + email-code activation** API built with
**FastAPI** (no ORM), designed to scale horizontally and to limit the blast radius
of a data breach. Everything runs with **only Docker / Docker Compose**.

> Spec: create a user (email + password) → email a **4-digit code** → activate with
> the code (HTTP **Basic Auth** identifies the user) → the code is valid **one minute**.
> Plus a full session layer (JWT login / refresh-with-rotation / logout) and a
> playable web UI.

---

## Architecture at a glance

```mermaid
flowchart LR
  client([Browser / Client])
  traefik["Traefik<br/>reverse proxy + load balancer"]
  fe["frontend<br/>(landing + demo)"]
  slides["slides<br/>(Slidev)"]
  api["API · FastAPI<br/>stateless · 3 replicas"]
  worker["Email worker<br/>2 replicas"]
  mock["mock-smtp<br/>(third-party email HTTP API)"]
  pg[("PostgreSQL<br/>encrypted PII")]
  redis[("Redis Stack<br/>codes (TTL) · captcha · rate-limit · denylist")]
  rmq[["RabbitMQ<br/>+ Dead-Letter Queue"]]

  client --> traefik
  traefik -->|/| fe
  traefik -->|/slides| slides
  traefik -->|/api| api
  traefik -->|/mock| mock
  api -->|asyncpg pool| pg
  api -->|redis-om / Lua| redis
  api -->|publish confirms| rmq
  rmq -->|consume| worker
  worker -->|aiohttp + retries| mock
  worker -->|asyncpg| pg
```

Layered / hexagonal: **api → services → repositories/infra**, with a pure `domain`
core that imports nothing outward. Two processes (API + worker) share one package.
Full breakdown in **[docs/](docs/)** (split by topic) and the decision records in
**[docs/decisions/](docs/decisions/)**.

---

## Quickstart

Requires only Docker + Docker Compose.

```bash
cp .env.example .env          # dev secrets are pre-filled so it runs out of the box
docker compose up --build     # builds and starts everything (3 API + 2 worker replicas)
docker compose ps             # confirm host ports / container status
```

`.env.example` **pins fixed host ports** (Traefik `8080`, dashboard `18080`, Adminer
`8089`, RedisInsight `15540`, RabbitMQ `25672`) so the landing page can deep-link to
each admin UI. Set any to `0` for a random free port if one collides on your machine.
Open the Traefik web port (`8080` by default) and you land on a **chooser**:

- **📊 Presentation** (`/slides`) — a Slidev tour of the project.
- **🚀 Live demo** (`/demo.html`) — drive the real API, with a **Password / OPAQUE**
  credential toggle (default from `AUTH_MODE`):
  1. **Create account** (captcha in password mode; password never sent in OPAQUE mode).
  2. **Check inbox** — reads the emailed code from the mock provider.
  3. **Activate** within 60 seconds.
  4. **Log in / Who am I / Refresh / Log out** — each response shows the API replica
     (`X-Served-By`) that handled it.

The API and worker publish no host ports (reached only through Traefik).

### Where things live

`docker compose ps` lists every container with its host port. What each is for:

| Path / Tool | Use |
|-------------|-----|
| `/` (landing) | Choose presentation or demo |
| `/slides` | The Slidev presentation |
| `/demo.html` | Play with the whole flow |
| `/api/docs` | Swagger — explore/try endpoints |
| Adminer | Inspect Postgres (email ciphertext + blind index; Argon2 password hashes) |
| RedisInsight | Opens **pre-connected** to the project's Redis (no manual "Add database"): verification codes (TTL'd) + captcha + rate-limit + revoked-token keys |
| RabbitMQ | Queues + the DLQ (`dm_user` / `dm_password`) |
| Traefik dashboard | Routers + load balancing |

---

## Running the tests

The entire suite (unit + integration) runs in throwaway containers — **only Docker needed**:

```bash
docker compose -f compose.test.yaml run --rm --build test
docker compose -f compose.test.yaml down -v          # remove the ephemeral backends
```

It spins ephemeral Postgres (schema applied by initdb) / Redis / RabbitMQ, then runs:

- **Unit** tests (services with in-memory fakes, crypto, the **+61s code expiry**,
  refresh rotation/reuse, the HTTP layer via an ASGI client) — no backends.
- **Integration** tests (raw-SQL repositories vs real Postgres, activation against the
  real **Redis** code store incl. a genuine TTL expiry, the full HTTP flow reading the
  code off RabbitMQ, **DLQ dead-lettering**, redis-om captcha + rate limiter,
  **logout token revocation**).

Unit tests only (no backends): `docker compose -f compose.test.yaml run --rm test pytest tests/unit`
(or `uv run pytest tests/unit` if you have `uv` on the host).

---

## Endpoints

| Method & path | Auth | Purpose |
|---------------|------|---------|
| `GET /api/captcha` | — | Issue an image captcha challenge |
| `POST /api/register` | — | Create user, queue the code email → **202** |
| `POST /api/activate` | **Basic** (email:password) | Submit the 4-digit code → JWT pair |
| `POST /api/auth/login` | — | Credentials → JWT pair |
| `POST /api/auth/refresh` | — | Rotate refresh token (reuse-detecting) |
| `POST /api/auth/logout` | — | Revoke a refresh token → **204** |
| `GET /api/me` | **Bearer** | Current user |
| `GET /api/auth/mode` | — | Configured default credential mode (`password` / `opaque`) |
| `POST /api/opaque/register/start` | — | OPAQUE registration, round 1 (password never sent) |
| `POST /api/opaque/register/finish` | — | OPAQUE registration, round 2 → **PENDING** user + code email |
| `POST /api/opaque/activate` | — | `{email, code}` → ACTIVE + JWT pair (code proves email ownership) |
| `POST /api/opaque/login/start` | — | OPAQUE login, round 1 (account must be ACTIVE) |
| `POST /api/opaque/login/finish` | — | OPAQUE login, round 2 → JWT pair |
| `GET /api/health/{live,ready}` | — | Probes |

OPAQUE follows the **same spec flow** as the password path (register → emailed code →
activate within 60s → login); only the credential differs. `AUTH_MODE` (`password` default
| `opaque`) picks the **default** credential mode — **both APIs are always mounted** —
and the Swagger tags mirror the spec (Create account · Activate account · Session &
account · OPAQUE · Operations) so required ↔ provided endpoints line up.

---

## Scaling

The API is stateless (JWT + shared Postgres/Redis/RabbitMQ), so it runs **3 replicas
by default**, load-balanced by Traefik; the worker runs **2** competing consumers on
the email queue. Every API response carries an `X-Served-By` header (and the demo's
activity log shows it), so you can watch requests spread across replicas.

```bash
docker compose up -d --scale api=5 --scale worker=4   # scale further at will
```

Change the defaults with `API_REPLICAS` / `WORKER_REPLICAS` in `.env`. Email delivery
is decoupled via RabbitMQ, so a slow/down provider never affects registration — failed
sends land in the **DLQ**. See **[docs/08-scaling.md](docs/08-scaling.md)**.

---

## Security highlights (limiting breach impact)

- **Passwords**: Argon2id (memory-hard), never plaintext.
- **Email at rest**: AES-256-GCM ciphertext **+** an HMAC-SHA256 **blind index** for
  lookup/uniqueness — the DB never holds a plaintext email, yet the app can still
  decrypt it for legitimate re-engagement.
- **4-digit codes**: kept only in **Redis** as the **raw code**, single-use, with the
  **60-second Redis TTL as the authoritative expiry and the protection** — a short-lived,
  single-use, rate-limited 4-digit value needs no hashing, and throwaway data never
  touches the relational store.
- **OPAQUE credential**: an `/api/opaque/*` variant of the **same spec flow** (register →
  emailed code → activate → login) where the password is proven in the browser and **never
  sent to the server** (not even at registration); the DB holds only an unreversible OPAQUE
  record. Selected as the default via `AUTH_MODE` (both APIs always mounted).
- **Refresh tokens**: only their SHA-256 is stored; rotation with **reuse detection**.
- **Logout**: revokes the refresh token **and** denylists the access token's `jti` in
  Redis (TTL = its remaining life), so a logged-out access token is rejected
  immediately instead of staying valid until it expires.
- **Abuse**: per-IP sliding-window **rate limiting** + an **image captcha** on register.
- **Anti-enumeration**: uniform responses + constant-time password checks.

OPAQUE is an **alternative credential** for the same flow (the password path keeps its
pragmatic model, [ADR 0002](docs/decisions/0002-pragmatic-security-vs-opaque.md)); both
credential types share one `users` table and OPAQUE accounts are created PENDING like
password ones — see [ADR 0008](docs/decisions/0008-opaque-second-api.md).

> **Note — unactivated users are an asset.** People who register but never activate
> are valuable future re-engagement targets, so PENDING accounts are **retained**;
> the design (and a `last_reminded_at` hook) anticipates a reminder-campaign worker.

---

## Project layout

```
src/app/        # the package
  core/         # config, logging, security (argon2, AES-GCM+blind-index, codes, JWT)
  domain/       # entities, ports (Protocols), errors — pure, import nothing outward
  schemas/      # Pydantic request/response DTOs
  services/     # use cases (registration, activation, auth, captcha)
  repositories/ # raw-SQL data access (NO ORM)
  infrastructure/ # asyncpg pool, redis (redis-om + code/rate-limit/denylist), RabbitMQ (aio-pika), aiohttp email client
  api/          # FastAPI app factory, lifespan, DI, middleware, exception handlers, routers
  entrypoints/  # api + worker process mains
mock_smtp/      # the third-party email API (mock)
frontend/       # static landing (chooser) + interactive demo
slides/         # Slidev presentation (built to static HTML, served at /slides)
docker/         # app Dockerfile + slides.Dockerfile + Postgres initdb schema + Traefik & nginx configs
tests/          # unit/ + integration/
docs/           # architecture docs (by topic) + ADRs + diagrams
```

## Tech stack

uv · FastAPI · Pydantic v2 · asyncpg (no ORM) · PostgreSQL · RabbitMQ (aio-pika) ·
Redis Stack + redis-om · Argon2id · AES-256-GCM · opaquepy (OPAQUE) · PyJWT · aiohttp ·
Pillow · loguru · Traefik · nginx · Slidev · Adminer · RedisInsight · pytest.

Full docs: **[docs/README.md](docs/README.md)**.
