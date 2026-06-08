# 07 · Data stores: Postgres (no-ORM) vs Redis (redis-om)

Two stores, each used for what it's best at, with a clear and deliberate boundary.

## PostgreSQL — the system of record (hand-written SQL)

All **durable** business data (users, refresh tokens) lives in Postgres and is
accessed through a **hand-written, raw-SQL data-access layer** (`repositories/`,
`repositories/_sql.py`) over **asyncpg** — **no ORM**, as required. This is the layer
the brief asks to see: explicit, parametrized queries; a single `Record → domain
model` mapper; service-owned transactions.

## Redis Stack — ephemeral, secondary state (`redis-om` + raw)

Redis holds only short-lived, non-authoritative state — and deciding what belongs
here vs in Postgres is a deliberate design call:

- **Verification codes** — the spec's 4-digit code is throwaway data whose only
  invariant is a one-minute lifetime, which is *exactly* a TTL. We store one key per
  user, `verification:code:<user_id>` → the raw code, with `SET … EX 60`. The TTL **is**
  the expiry **and** the protection — a 4-digit, single-use, rate-limited value that
  lives 60s needs no hashing; there is no `expires_at` column, no sweep job, no row to
  clean up. Consuming it is a single atomic **Lua** step (match the code → `DEL`), so a code is strictly
  single-use; a wrong guess is left intact (a typo doesn't burn it), and an absent key
  means the window elapsed. See [ADR 0007](decisions/0007-verification-codes-in-redis.md).
- **Captcha challenges** — modeled with **redis-om** (`HashModel`): a typed entity
  with a generated id and clean get/save/delete + TTL. A perfect fit for an OM.
- **Rate-limit windows** — **raw redis-py + a Lua script** (sorted-set sliding
  window). Atomic counters are a poor fit for an object mapper, so we drop to
  commands for correctness.
- **Access-token denylist** — a TTL'd key per revoked `jti` (logout), self-pruning.

We run `redis/redis-stack-server` (RedisJSON + RediSearch) because redis-om addresses
models by key via its indexing machinery; **RedisInsight** is shipped for inspection.

## Is redis-om an "ORM" (forbidden by the spec)?

No — and the boundary is intentional. The spec's no-ORM rule targets the **business
data-access layer** ("we want to see your implementation"), which here is 100%
hand-written SQL against Postgres. redis-om is used only for an **ephemeral cache
entity** (captcha) in a secondary store, never for the relational model. The right
tool for each store, without violating the constraint's intent. Full reasoning:
[ADR 0001](decisions/0001-no-orm-postgres-vs-redis-om.md).

> "When possible" escape hatch: if redis-om could not coexist with the Pydantic-v2 /
> FastAPI stack, the captcha store would fall back to a thin hand-rolled Redis repo.
> It does coexist (redis-om 1.x on Pydantic v2), so we use it.
