# 09 · Running, testing, inspecting

Only Docker + Docker Compose are required.

## Run the stack

```bash
cp .env.example .env
docker compose up --build      # builds and starts everything
docker compose ps              # show the (random) host ports
```

Host ports are **assigned randomly** by default, so startup never collides with other
services on your machine. Pin fixed ports by setting `HTTP_PORT` / `ADMINER_PORT` / …
in `.env`; tune replica counts with `API_REPLICAS` / `WORKER_REPLICAS`.

Startup order is enforced by health checks and `depends_on`: Postgres/Redis/RabbitMQ
become healthy → `api` + `worker` replicas start → Traefik + frontend + slides come up.
The schema is applied by Postgres' own `initdb` as it starts (no migration step — see
[03 · Data model](03-data-model.md#schema-management-demo-vs-production)). Open the
Traefik web port from `docker compose ps` — you land on a chooser (presentation vs demo).

Logs are **structured JSON to stdout** via **loguru** (each line carries a per-request
`request_id`; uvicorn / aio-pika stdlib logs are intercepted into the same stream), so
`docker compose logs` is one consistent, machine-parseable feed.

## Use the demo

1. **Register** (solve the captcha).
2. **Check inbox** → reads the code from the mock email provider.
3. **Activate** within 60s.
4. **Login / Who am I / Refresh / Logout**.

## Admin UIs

`docker compose ps` lists every container and the host port it was given.

| Tool | Notes |
|------|-------|
| Landing (`/`) | Chooser: presentation vs demo |
| Slides (`/slides`) | The Slidev presentation |
| Demo (`/demo.html`) | Play with the whole flow |
| Swagger (`/api/docs`) | Try endpoints (same origin as the frontend) |
| Adminer | Server `postgres`, user/pass/db from `.env` (`dm_user`/`dm_password`/`dm_registration`). See `email_ciphertext`/`email_bidx` and Argon2 password hashes. |
| RedisInsight | Opens **pre-connected** to the project's Redis (no "Add database" step). See `verification:code:*` (TTL'd raw codes), captcha, `rl:*` rate-limit, and `revoked:access:*` keys. |
| RabbitMQ | `dm_user`/`dm_password`. Watch `email.verification` and `email.dlq`. |
| Traefik | Routers, services, load balancing |

## Tests

```bash
docker compose -f compose.test.yaml run --rm --build test   # unit + integration
docker compose -f compose.test.yaml down -v                 # clean up ephemeral backends

# unit only (no backends):
docker compose -f compose.test.yaml run --rm test pytest tests/unit
```

## Try the resilience paths

- **Code expiry**: register, wait > 60s, then activate → `410 code_expired`.
- **Third-party email down**: `docker compose stop mock-smtp`, then register → still
  `202`. The job retries in the worker and lands in **`email.dlq`** (visible in the
  RabbitMQ UI). Restart with `docker compose start mock-smtp`.
- **Horizontal scale**: `docker compose up -d --scale api=3` and watch Traefik balance.

## Troubleshooting

- **Ports busy**: host ports default to random, so conflicts shouldn't happen. If you
  pinned one in `.env` and it clashes, change it (or unset it to go back to random).
- **First boot slow**: pulling `redis-stack-server` / `rabbitmq-management` images.
  Health checks gate startup, so the API waits until dependencies are truly ready.
- **Reset everything**: the stack uses no volumes, so it is already stateless — every
  `docker compose up` is a fresh start. `docker compose down` removes the containers.
