# Documentation

Architecture and design, split by topic for readability.

| # | Topic | What it covers |
|---|-------|----------------|
| 01 | [Overview](01-overview.md) | Problem, scope, business framing (PENDING users are an asset) |
| 02 | [Architecture](02-architecture.md) | Layers, dependency rule, two-process design, component diagram |
| 03 | [Data model](03-data-model.md) | SQL schema, encrypted email + blind index, retention, schema management (initdb vs migrations) |
| 04 | [Security](04-security.md) | Argon2id, PII encryption, codes (TTL), OPAQUE credential (AUTH_MODE), rate limiting, captcha, JWT, anti-enumeration |
| 05 | [Auth flow](05-auth-flow.md) | Endpoints + register/activate/login/refresh sequence diagrams |
| 06 | [Messaging](06-messaging.md) | RabbitMQ topology, DLQ, third-party email isolation, resilience |
| 07 | [Data stores](07-data-stores.md) | Postgres (no-ORM) vs Redis (redis-om) boundary & rationale |
| 08 | [Scaling](08-scaling.md) | Traefik LB, stateless API, connection budget, re-engagement worker |
| 09 | [Running](09-running.md) | Run, test, admin UIs, troubleshooting |
| — | [Demo trade-offs](demo-tradeoffs.md) | Deliberate shortcuts for the demo (and what production would do) |

## Decision records (ADRs)

- [0001 — No ORM for Postgres; redis-om only for Redis](decisions/0001-no-orm-postgres-vs-redis-om.md)
- [0002 — Pragmatic security vs OPAQUE](decisions/0002-pragmatic-security-vs-opaque.md)
- [0003 — RabbitMQ for asynchronous email](decisions/0003-rabbitmq-async-email.md)
- [0004 — Encrypted PII + blind index](decisions/0004-blind-index-encrypted-pii.md)
- [0005 — Traefik as edge + load balancer](decisions/0005-traefik-edge-load-balancing.md)
- [0006 — Retain PENDING users for re-engagement](decisions/0006-retain-pending-users.md)
- [0007 — Verification codes in Redis (TTL), not Postgres](decisions/0007-verification-codes-in-redis.md)
- [0008 — OPAQUE as a second auth API (one users table for both credential types)](decisions/0008-opaque-second-api.md)

## Diagrams

- [architecture.mmd](diagrams/architecture.mmd) — component diagram (Mermaid source; also rendered in the [README](../README.md) and [02-architecture](02-architecture.md)).
