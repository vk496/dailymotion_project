# 03 · Data model

PostgreSQL, accessed with hand-written SQL via asyncpg (no ORM). The schema lives in
[`docker/postgres/initdb/01_schema.sql`](../docker/postgres/initdb/01_schema.sql).

Postgres holds only the **durable** business data — users and refresh tokens. The
4-digit activation code is **throwaway** data (its single invariant is the spec's
one-minute lifetime), so it lives in **Redis under a TTL**, not in a table — see
[07 · Data stores](07-data-stores.md) and [ADR 0007](decisions/0007-verification-codes-in-redis.md).

## Tables

```sql
users (
  email_bidx       BYTEA PRIMARY KEY,  -- HMAC-SHA256(normalized email) — deterministic; the user id
  email_ciphertext BYTEA,   -- AES-256-GCM(nonce || ct || tag)  (non-deterministic)
  password_hash    TEXT,    -- Argon2id encoded string (nullable — legacy email-code path)
  opaque_record    BYTEA,   -- OPAQUE credential record (nullable — OPAQUE path)
  status           TEXT CHECK (PENDING|ACTIVE),
  created_at, activated_at, last_reminded_at TIMESTAMPTZ
)
CHECK (password_hash IS NOT NULL OR opaque_record IS NOT NULL)  -- at least one credential
INDEX (created_at) WHERE status='PENDING'        -- serves the re-engagement query

refresh_tokens (
  token_hash TEXT PRIMARY KEY,           -- SHA-256 of the signed token (never the token)
  user_id    BYTEA FK→users(email_bidx), -- owner (the email blind index)
  family_id  UUID,                        -- app-generated rotation lineage
  expires_at, revoked_at, created_at TIMESTAMPTZ
)
INDEX (family_id); INDEX (user_id) WHERE revoked_at IS NULL
```

The **email blind index is the primary key / user id.** It's a deterministic keyed
HMAC of the email, so it doubles as the uniqueness constraint and makes "does this
user exist?" a plain PK lookup. No surrogate UUID and **no `pgcrypto`** (`gen_random_uuid`)
— the app supplies every key. The id surfaced in JWTs/`/me` is this value in hex.

The **activation code** is not shown above because it is not in Postgres: it is a
single Redis string `verification:code:<user_id>` → *the raw 4-digit code*, written
with `SET … EX 60`. The Redis TTL is the authoritative expiry **and** the protection
(a short-lived, single-use, rate-limited 4-digit value), so the code is not hashed.

A **single `users` table** serves both authentication paths: the legacy email-code +
Argon2 flow (`password_hash`) and the OPAQUE flow (`opaque_record`), with the CHECK
constraint guaranteeing at least one credential is present — see
[ADR 0008](decisions/0008-opaque-second-api.md).

## Why a blind index?

AES-GCM uses a random 96-bit nonce, so `email_ciphertext` is **non-deterministic** and
cannot be indexed or constrained for uniqueness. The deterministic
`HMAC-SHA256(lower(trim(email)))` **blind index** gives us:

- equality lookups (`WHERE email_bidx = $1`), and
- a `UNIQUE` constraint enforcing one account per email,

…without the database ever storing a plaintext address. Because the HMAC key lives
only in application config, a DB-only breach cannot cheaply confirm-guess which
emails are present (unlike a plain `sha256(email)`). Trade-off and key handling:
[ADR 0004](decisions/0004-blind-index-encrypted-pii.md).

## Transactions (unit of work)

The **service** owns the transaction boundary. `infrastructure/db.py` exposes
`Database.transaction()` (acquire + `BEGIN`/`COMMIT`); repositories accept an optional
`conn` so multiple writes (e.g. *activate user* + *issue refresh token*) commit
atomically.

Concurrency-critical paths use single-statement guards:

- **Activation** consumes the code in **one atomic Redis Lua step** (match the code →
  `DEL` → single-use), then flips the account to ACTIVE and issues the first refresh
  token in one Postgres transaction.
- **Refresh rotation** revokes the presented token and issues the new one in the same
  transaction; a replayed (already-revoked) token revokes the whole `family_id`.

## Schema management: demo vs production

**This demo** bakes [`01_schema.sql`](../docker/postgres/initdb/01_schema.sql) into the
Postgres image and lets Postgres apply it via its built-in
[`/docker-entrypoint-initdb.d`](https://hub.docker.com/_/postgres) hook on first start.
Because the stack runs with **no volumes**, every `docker compose up` is a fresh
database, so the schema is always applied — one moving part fewer, and exactly what a
"runs with only docker" brief wants. The DDL is idempotent (`IF NOT EXISTS`).

**In production**, `initdb` only runs against an *empty* data directory, so it cannot
evolve a live schema. The approach we would ship there (and which an earlier iteration
of this project implemented) is **plain numbered `.sql` migrations driven by a small
idempotent runner**:

- a `schema_migrations` ledger records which files have been applied (each at most once);
- the runner takes a Postgres **advisory lock** so scaled/replicated starts can't
  double-apply DDL, and applies each unseen file in its own transaction;
- it runs as a one-shot job gated before `api`/`worker`
  (`depends_on: condition: service_completed_successfully`), removing boot-time DDL races.

This keeps schema changes transparent, reviewable, and engine-native — no ORM
auto-generation — while supporting forward evolution that `initdb` cannot.
