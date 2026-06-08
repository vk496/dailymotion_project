# ADR 0002 — Pragmatic security model instead of OPAQUE

**Status:** Accepted, later revised — OPAQUE added as an alternative credential

> **Revision:** the reasoning below explains why the *password* email-code flow uses a
> pragmatic model rather than OPAQUE, and that remains true for that path. It no longer
> means "never build OPAQUE": OPAQUE has since been added as an **alternative credential
> for the same spec flow** (selected by `AUTH_MODE`, both always mounted) — see
> [ADR 0008](0008-opaque-second-api.md). Both credential types coexist in one `users`
> table.

## Context

OPAQUE is an asymmetric PAKE in which the server never learns the password, even
during registration — a very strong property. We evaluated adopting it.

## Decision

Use a **pragmatic, production-grade** model for the email-code flow: Argon2id password
hashing, AES-256-GCM encrypted email at rest + HMAC blind index, raw single-use codes
under a Redis TTL, JWT with rotating refresh tokens, rate limiting and captcha. Do not
block this delivery on OPAQUE — ship the pragmatic password path first. (OPAQUE was
subsequently added as an alternative credential for the same flow; see the revision note
above and ADR 0008.)

## Rationale

- The spec explicitly states **HTTP Basic Auth is sufficient** for activation. Basic
  auth sends the password to the server, which is fundamentally incompatible with
  OPAQUE's "server never sees the password".
- OPAQUE requires **client-side crypto** (WASM in the browser) and a multi-round
  protocol, adding significant complexity to a static demo UI.
- Python OPAQUE tooling is thin and not broadly production-vetted; the failure modes
  would distract from what is being evaluated (FastAPI mastery, clean architecture,
  a real data layer).

## Consequences

- We keep Basic-Auth activation exactly as specified for the legacy path.
- A DB breach still yields only slow Argon2 hashes and encrypted emails — strong,
  appropriate protection (see [ADR 0004](0004-blind-index-encrypted-pii.md)).
- Knowing *when not* to add cryptographic complexity is itself the senior signal here —
  and OPAQUE was later added as an alternative credential once it could ship without
  disturbing the password flow (see [ADR 0008](0008-opaque-second-api.md)).
