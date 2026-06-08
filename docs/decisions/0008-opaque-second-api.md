# ADR 0008 — OPAQUE as an alternative credential (AUTH_MODE)

**Status:** Accepted

## Context

[ADR 0002](0002-pragmatic-security-vs-opaque.md) deferred OPAQUE so the email-code flow
could ship pragmatically. We now want to offer a **password-never-sent** credential: an
aPAKE where the server never learns the password, even at registration. Python OPAQUE
tooling has matured enough to do this without disturbing the password path.

## Decision

OPAQUE is **not a separate, independent API** — it is an **alternative credential for the
same spec flow** (register → emailed code → activate within 60s → login). Only the
credential differs: the password is proven **in the browser** and never sent.

- **Both APIs are always mounted.** A config setting `AUTH_MODE` = `password` (default) |
  `opaque` only marks the **default** in the docs and preselects it in the demo (which has
  a password/OPAQUE toggle). `GET /api/auth/mode` returns the configured default.
- **Protocol** — **OPAQUE** via **opaquepy** server-side (Python bindings to the Rust
  `opaque-ke`, an IRTF CFRG OPAQUE draft impl) and **@tiptenbrink/opaquewasm** as the
  browser client (vendored as a static asset).
- **Endpoints** under `/opaque` (all `/api/opaque/*` behind Traefik), each multi-step flow
  two round-trips: `POST /opaque/register/{start,finish}`, `POST /opaque/activate`,
  `POST /opaque/login/{start,finish}`.
- **Register** marks the account **PENDING** and **emails the 4-digit code**, exactly like
  the password flow.
- **Activation** — `POST /opaque/activate {email, code}`. Possessing the emailed code
  proves email ownership; that is the activation identity check for OPAQUE accounts (there
  is no server-side password to Basic-Auth with). On success the account becomes **ACTIVE**
  and a full JWT pair (access + refresh) is issued.
- **Login** — `POST /opaque/login/{start,finish}` requires the account to be **ACTIVE** and
  returns a full JWT pair, so refresh / logout / `/me` work identically for OPAQUE users.
- **Storage** — **one `users` table** for both credential types: `password_hash TEXT`
  (nullable) and `opaque_record BYTEA` (nullable), plus a CHECK that at least one is
  present. The OPAQUE record is stored as raw `bytea` (base64url handled app-side), keyed
  by the email blind index (no plaintext email).
- **Login state** — transient OPAQUE state is held in Redis (~60s) between the two login
  round-trips.

## Consequences

- The server **never sees the password**, even during registration — only an
  unreversible OPAQUE record at rest.
- Both credential types live in the one table; `AUTH_MODE` only chooses which is the
  presented default.
- OPAQUE **cannot distinguish a wrong password** until the client's `login/finish`.
- A non-existent user at `login/start` currently returns invalid-credentials — a minor
  account-enumeration nuance acceptable for the demo.
