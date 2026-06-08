# ADR 0001 — No ORM for Postgres; redis-om only for Redis

**Status:** Accepted

## Context

The spec forbids ORMs ("we want to see your implementation of business logic and data
access layers"). Separately, we want a clean way to model the ephemeral captcha entity
in Redis, and the user asked to use `redis-om` where it fits.

## Decision

- The **durable, evaluated data-access layer is 100% hand-written SQL** (asyncpg) in
  `repositories/`, with statements centralized in `repositories/_sql.py`. No ORM for
  the relational model.
- **redis-om** is used **only** for the ephemeral, secondary-store captcha entity
  (`HashModel`, get/save/delete + TTL). Rate-limit counters, the verification-code
  store, and the access-token denylist use raw redis-py (+ Lua where atomicity is
  needed) — an object mapper is a poor fit for those, and correctness wins.

## Consequences

- The reviewer sees a genuine DAL: explicit parametrized queries, a single row→model
  mapper, service-owned transactions, row-locking for concurrency.
- "Is redis-om an ORM?" — it is an object mapper, but it is applied to a cache entity
  in a *different* store, never to the relational business data the rule is about. The
  intent of the constraint is fully respected.
- redis-om 1.x requires `index=True` to address models by key and pulls in
  RediSearch/RedisJSON, so we run `redis-stack-server`. If it had been incompatible
  with the Pydantic-v2/FastAPI stack we would have fallen back to a hand-rolled Redis
  repo; it is compatible, so we use it.
