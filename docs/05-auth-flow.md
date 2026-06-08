# 05 · Auth & activation flow

All paths are under `/api` (Traefik strips the prefix before the API).

| Method & path | Auth | Success |
|---------------|------|---------|
| `GET /captcha` | — | `200` challenge id + PNG data URL |
| `POST /register` | — | `202` (queues the code email) |
| `POST /activate` | Basic (email:password) | `200` access + refresh tokens |
| `POST /auth/login` | — | `200` access + refresh tokens |
| `POST /auth/refresh` | — | `200` rotated tokens |
| `POST /auth/logout` | — | `204` |
| `GET /me` | Bearer | `200` current user |
| `GET /auth/mode` | — | `200` configured default credential mode |
| `POST /opaque/register/start` | — | `200` OPAQUE registration, round 1 (password never sent) |
| `POST /opaque/register/finish` | — | `202` creates a **PENDING** user + queues the code email |
| `POST /opaque/activate` | — | `200` `{email, code}` → ACTIVE + access + refresh tokens |
| `POST /opaque/login/start` | — | `200` OPAQUE login, round 1 |
| `POST /opaque/login/finish` | — | `200` (account must be ACTIVE) access + refresh tokens |

## Register → activate

```mermaid
sequenceDiagram
  participant C as Client
  participant A as API
  participant DB as Postgres
  participant R as Redis
  participant Q as RabbitMQ
  participant W as Worker
  participant M as Email API

  C->>A: POST /register {email, password, captcha}
  A->>A: rate-limit, verify captcha, Argon2 hash, encrypt email + blind index
  A->>DB: INSERT user(PENDING)  [one tx]
  A->>R: SET verification:code:<user> = code  EX 60
  A->>Q: publish {to_email, code}
  A-->>C: 202 Accepted
  Q->>W: deliver job
  W->>M: POST /emails (aiohttp, timeout + retries)
  Note over W,M: permanent failure → nack(requeue=false) → DLQ
  C->>A: POST /activate {code}  (Basic auth)
  A->>R: Lua: GET code → match? DEL : keep  (atomic, single-use)
  A->>DB: set status=ACTIVE + store refresh hash  [one tx]
  A-->>C: 200 {access_token, refresh_token}
```

The code lives only in Redis: the `SET … EX 60` TTL is the authoritative one-minute
expiry **and** the protection (a short-lived, single-use, rate-limited 4-digit value
needs no hashing), and the consume is a single atomic Lua step (match the code →
`DEL`), so a code is strictly single-use. Distinct `code_invalid` (400, a code is present but wrong)
vs `code_expired` (410, the key is gone — the window elapsed) errors are intentional:
the spec asks that an expired code raise a specific error, and the caller is already
authenticated via Basic auth.

## OPAQUE variant (same flow, password never sent)

`AUTH_MODE` (`password` default | `opaque`) marks the default credential; **both APIs are
always mounted** and `GET /auth/mode` reports the default (the demo has a toggle). OPAQUE
follows the **same** register → code → activate (60s) → login flow — only the credential
differs: the password is proven in the browser and never reaches the server.

```mermaid
sequenceDiagram
  participant C as Client
  participant A as API
  participant DB as Postgres
  participant R as Redis

  C->>A: POST /opaque/register/start  (round 1)
  A-->>C: server response
  C->>A: POST /opaque/register/finish {opaque_record, email, captcha}
  A->>DB: INSERT user(PENDING)  [opaque_record, no password]
  A->>R: SET verification:code:<user> = code  EX 60
  A-->>C: 202 (queues the code email)
  C->>A: POST /opaque/activate {email, code}
  Note over C,A: code possession proves email ownership (no password to Basic-Auth with)
  A->>DB: set status=ACTIVE + store refresh hash
  A-->>C: 200 {access_token, refresh_token}
  C->>A: POST /opaque/login/start  (round 1, requires ACTIVE)
  A->>R: hold transient login state (~60s)
  A-->>C: server response
  C->>A: POST /opaque/login/finish
  A-->>C: 200 {access_token, refresh_token}
```

Login requires the account to be **ACTIVE**; it returns a full JWT pair, so
refresh / logout / `/me` behave identically to the password path.

## Refresh rotation with reuse detection

```mermaid
sequenceDiagram
  participant C as Client
  participant A as API
  participant DB as Postgres

  C->>A: POST /auth/refresh {refresh_token}
  A->>A: decode + verify signature/expiry
  A->>DB: SELECT token by hash FOR UPDATE
  alt token already revoked (replay)
    A->>DB: revoke whole family_id
    A-->>C: 401 token_reuse_detected
  else valid
    A->>DB: revoke this token + INSERT new token (same family)  [one tx]
    A-->>C: 200 {new access, new refresh}
  end
```

The unique index on `token_hash` plus the conditional, single-transaction revoke makes
rotation atomic and double-spend-safe.

## Logout

`POST /auth/logout` takes the refresh token in the body **and** the access token as a
`Bearer` header. It:

1. revokes the refresh token in the database (so it can never be rotated again), and
2. adds the access token's `jti` to a Redis **denylist** with TTL = the token's
   remaining lifetime.

`get_current_user` checks the denylist on every authenticated request, so the access
token is rejected (`401 invalid_token`) the moment you log out — not merely cleared in
the browser. This closes the usual stateless-JWT logout gap; see
[docs/04-security.md](04-security.md).
