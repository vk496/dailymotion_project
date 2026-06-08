# ADR 0004 — Encrypted email at rest + HMAC blind index

**Status:** Accepted

## Context

We must reduce the impact of a DB breach. Storing plaintext emails means a dump is an
instant mailing list (and a correlation key across breaches). But we still need to look
up users by email and enforce one-account-per-email.

## Decision

Store two columns:

- `email_ciphertext` — **AES-256-GCM** (random 96-bit nonce; authenticated). The app
  holds the key, so it can decrypt for legitimate uses (e.g. reminder emails).
- `email_bidx` — **HMAC-SHA256(normalized email)**, deterministic. A `UNIQUE` index on
  it enforces uniqueness and powers `WHERE email_bidx = $1` lookups.

Keys come from config (`EMAIL_ENC_KEY`, `EMAIL_BLIND_INDEX_KEY`), separate from the JWT
secret.

## Consequences

- A DB-only breach yields **no plaintext emails** and cannot cheaply confirm-guess
  addresses (the HMAC is keyed; unlike a bare `sha256(email)`).
- The ciphertext is non-deterministic, so uniqueness/lookup *must* ride the blind
  index — handled consistently by normalizing in one place (`core/security/crypto.py`).
- Accepted trade-offs: a deterministic index necessarily reveals *equality* (same email
  → same index); key compromise weakens the index — so keys are treated as secrets and
  kept separate. Substring/domain search on email is not possible (not needed here).
