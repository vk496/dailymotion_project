# 08 · Scaling

The brief stresses scaling to very large volumes. The design targets that on several
axes.

## Stateless API behind a load balancer

The API holds no per-instance state — sessions are JWTs, and all shared state lives in
Postgres / Redis / RabbitMQ. So replicas are interchangeable and **Traefik**
load-balances them: it proxies to the `api` service name, and Docker's embedded DNS
round-robins across the running replicas. No sticky sessions needed:

```bash
docker compose up -d --scale api=3      # Traefik discovers and balances the 3 replicas
```

See [ADR 0005](decisions/0005-traefik-edge-load-balancing.md).

## Email throughput decoupled via a queue

Registration only persists + publishes; the actual third-party email call happens in
the **worker**. Spikes are absorbed by RabbitMQ, and email throughput scales
independently by running more worker replicas (`--scale worker=N`) and raising
`EMAIL_CONSUMER_PREFETCH`. A provider outage degrades into queued/dead-lettered jobs,
not registration failures.

## Connection budget (asyncpg)

Total Postgres connections ≈ `DB_POOL_MAX_SIZE × api_replicas + worker_pools`. Keep
this under Postgres `max_connections`. The pool exposes `min_size` / `max_size` /
`command_timeout` (so a slow query can't pin a connection indefinitely). For very high
fan-out, front Postgres with PgBouncer — note asyncpg uses server-side prepared
statements, so in **transaction** pooling mode set `statement_cache_size=0`. We connect
asyncpg directly today (our pool is the pooler).

## Hot-path efficiency

- Equality lookups use indexed columns (`email_bidx` unique index; partial indexes for
  active codes and live refresh tokens).
- Activation and refresh rotation are **single-statement / row-locked**, avoiding
  read-modify-write races without coarse locking.
- Rate limiting is one atomic Redis round-trip (Lua), not multiple commands.

## Re-engagement worker (designed, not yet built)

PENDING users are retained and their email is app-decryptable, with a
`users.last_reminded_at` hook and a partial index
`(created_at) WHERE status='PENDING'`. A scheduled reminder worker would query
PENDING users not reminded recently, decrypt their email, and publish reminder jobs
through the **same** exchange/worker path — reusing all the existing delivery,
retry, and DLQ machinery. See [ADR 0006](decisions/0006-retain-pending-users.md).

## Operational hardening (next steps)

A transactional **outbox** would make publish-after-commit fully exactly-once;
Prometheus metrics + tracing (the request-id is already propagated) would close the
observability loop; TLS would terminate at Traefik.
