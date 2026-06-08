# 04 · Security

The guiding principle: **limit the blast radius of a breach**. An attacker who
exfiltrates the database should not walk away with usable credentials or a plaintext
list of user emails.

## At rest

| Data | Protection | Why |
|------|------------|-----|
| Password | **Argon2id** (`argon2-cffi`), tunable cost | Memory-hard; a dump yields only slow-to-crack hashes |
| Email | **AES-256-GCM** ciphertext + **HMAC-SHA256 blind index** | No plaintext in the DB; still supports lookup, uniqueness, and app-side decryption for reminders |
| 4-digit code | **Raw code** in **Redis** + single-use + 60s TTL | The short TTL is the protection: a single-use, rate-limited 4-digit value lives ≤60s, so hashing adds little. Throwaway data → Redis TTL, not the DB ([ADR 0007](decisions/0007-verification-codes-in-redis.md)) |
| Refresh token | **SHA-256** of the signed token only | A dump never yields a usable refresh token |

Keys (`EMAIL_ENC_KEY`, `EMAIL_BLIND_INDEX_KEY`, `JWT_SECRET`) come from the
environment, validated **eagerly at startup** (`core/config.py`) so a misconfigured
deploy fails fast — see `core/security/`.

## Abuse resistance

- **Rate limiting** — per-IP **sliding window** (Redis sorted-set + a Lua script for
  atomic admit/reject) on register / login / activate. Returns `429` + `Retry-After`.
- **Image captcha** — server-generated (Pillow), answer stored in Redis with TTL,
  one-shot verification, case-insensitive. Disabled in tests via config so the suite
  isn't flaky; the issue/verify logic is still covered.

## Sessions (JWT)

- Short-lived **access** tokens (Bearer) for `/me`.
- **Refresh tokens** are rotated on every use; only their hash is stored. A replayed
  (already-rotated) token is treated as **reuse** → the entire token *family* is
  revoked. The rotation is a single transaction, so a token is usable exactly once.
- **Logout** revokes the refresh token *and* adds the access token's `jti` to a Redis
  **denylist** (TTL = the token's remaining life). Every authenticated request checks
  the denylist, so a logged-out access token is rejected immediately — closing the
  usual stateless-JWT gap where it would otherwise stay valid until expiry. The
  denylist self-prunes via TTL, so it never grows unbounded.
- Activation uses HTTP **Basic Auth** (email:password) per the spec; it works for
  PENDING users (they have not activated yet).

## Anti-enumeration

`/register` returns a uniform `202` regardless of whether the email is new, already
pending, or already active — it never reveals account existence. `/login` and Basic
auth always run a (real or dummy) Argon2 verification so response timing doesn't leak
whether an account exists. Validation `422` responses strip submitted input values, so
a malformed request can never echo a password back.

## Transport & secrets hygiene

Same-origin behind Traefik (no CORS surface in the demo). Secrets are injected via env
(for this demo `.env` is committed with dev-only values — see
[demo trade-offs](demo-tradeoffs.md); in production secrets come from a manager and are
never committed or baked into an image). TLS termination would be added at the edge (Traefik) in a real deployment.

## OPAQUE — an alternative credential (AUTH_MODE)

OPAQUE is an **alternative credential for the same spec flow** under `/api/opaque/*`, not a
separate independent API. It follows the **full spec flow**: register creates a **PENDING**
user and **emails the 4-digit code**, the account is activated by **code possession** via
`POST /opaque/activate {email, code}` (no server-side password to Basic-Auth with), and
login requires the account to be **ACTIVE**. With OPAQUE the password is turned into a proof
**in the browser** and is **never sent to the server** — not even during registration; the
server stores only an `opaque_record` it cannot reverse.

`AUTH_MODE` (`password` default | `opaque`) selects the **default** credential; both APIs
are always mounted, and `GET /api/auth/mode` reports the default. OPAQUE uses **opaquepy**
(Python bindings to the Rust `opaque-ke`) server-side and **@tiptenbrink/opaquewasm**
(vendored static asset) as the browser client; transient login state lives in Redis (~60s)
between the two round-trips, and on success the server mints a full JWT pair.

Both credential types coexist in the one `users` table; OPAQUE accounts are now created
PENDING like password ones. The pragmatic model for the password path is in
[ADR 0002](decisions/0002-pragmatic-security-vs-opaque.md); the OPAQUE design and storage
shape are in [ADR 0008](decisions/0008-opaque-second-api.md).
