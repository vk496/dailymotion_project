# ADR 0007 — Verification codes live in Redis (TTL), not Postgres

**Status:** Accepted (supersedes the original `verification_codes` table)

## Context

The spec's activation code is a 4-digit number that is valid for **exactly one
minute** and used **once**. An earlier iteration stored it in a `verification_codes`
table with `code_hash`, `expires_at`, and `consumed_at`, and consumed it with a
`SELECT … FOR UPDATE` + conditional `UPDATE` inside a transaction.

That works, but it puts **throwaway data in the system of record**:

- the only invariant the code has is a lifetime — which is precisely a TTL;
- expired/consumed rows accumulate and need a sweep job (or a partial index plus
  tolerance for dead rows);
- it spends a row lock and a transaction on data we will discard within 60 seconds.

## Decision

Store the code **only in Redis**, one key per user:

```
SET verification:code:<user_id>  =  code  EX 60
```

- The **Redis TTL is the authoritative expiry and the protection** — no `expires_at`
  column, no sweep.
- The code is stored **raw** (no hashing). It is a 4-digit, single-use, rate-limited
  value that lives at most 60 seconds, so the short TTL is the real protection; hashing
  a 10⁴ space adds little, and the value is gone before it could be cracked.
- **Consume is one atomic Lua step** — `GET`, compare to the expected code, `DEL` on a
  match — so a code is strictly single-use even under concurrent attempts, with no row
  lock or transaction:
  - match → `DEL`, return *OK*;
  - present but different → leave it (a typo doesn't burn the code), return *INVALID* → `400`;
  - absent → the TTL elapsed (or it was already consumed), return *EXPIRED* → `410`.

Postgres keeps only durable data (users, refresh tokens). See
[07 · Data stores](../07-data-stores.md).

## Consequences

- **Simpler & self-cleaning**: the spec's one-minute rule becomes a one-line `EX 60`;
  expired codes vanish on their own. No table, no migration, no GC.
- **Cheaper hot path**: registration writes one Redis key; activation is a single
  round-trip Lua eval instead of a locking SQL transaction.
- **Distinct `code_invalid` vs `code_expired`** is preserved (the spec wants a specific
  expiry error). The one nuance: an *absent* key cannot distinguish "expired" from
  "never issued", but to reach activation the caller already passed Basic Auth as a
  real PENDING user (an ACTIVE user is rejected earlier), and such a user always had a
  code issued at registration — so "absent ⇒ expired" is the correct reading.
- **Durability trade-off**: a Redis flush loses outstanding codes. That is acceptable —
  the code is recoverable by re-registering (which re-sends), and Redis is already a
  hard dependency of registration (rate limiting + captcha). Codes are explicitly *not*
  system-of-record data.
- **No-ORM intent intact**: this removes a table from the relational layer; it does not
  add an ORM. The Redis access is raw redis-py + Lua (see [ADR 0001](0001-no-orm-postgres-vs-redis-om.md)).
