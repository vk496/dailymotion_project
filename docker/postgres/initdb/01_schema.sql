-- Initial schema, applied by Postgres on first start via /docker-entrypoint-initdb.d.
-- Baked into the postgres image (see compose) so the demo needs no migration step.
-- This file is the single source of truth for the demo schema; the production
-- migration strategy (numbered files + an advisory-locked runner) is described in
-- docs/03-data-model.md.
--
-- All statements are idempotent (IF NOT EXISTS) so re-running them is harmless.
-- No extensions needed: the app supplies all keys (the email blind index is the user
-- identity), so there is no gen_random_uuid()/pgcrypto dependency.

-- ── users: credentials + encrypted PII ─────────────────────────────────────────
-- Email is NEVER stored in plaintext. We keep an AES-256-GCM ciphertext (decryptable
-- by the app for legitimate re-engagement) and a deterministic HMAC blind index.
--
-- The blind index IS the primary key / user id: it's deterministic per email, so it
-- doubles as the uniqueness constraint and makes "does this user exist?" a plain PK
-- lookup — no surrogate UUID, no pgcrypto.
--
-- One table holds both credential types. The original email-code + Argon2 flow is
-- the legacy path (password_hash); the OPAQUE flow (opaque_record) is its successor —
-- the server stores only the OPAQUE record, never anything derived from the password.
-- A user has at least one credential; a migrating account could carry both.
CREATE TABLE IF NOT EXISTS users (
    email_bidx       BYTEA       PRIMARY KEY,          -- HMAC-SHA256(normalized email) = user id
    email_ciphertext BYTEA       NOT NULL,            -- AES-256-GCM(nonce || ciphertext || tag)
    password_hash    TEXT,                            -- Argon2id (legacy email-code path)
    opaque_record    BYTEA,                           -- OPAQUE record (the new path)
    status           TEXT        NOT NULL DEFAULT 'PENDING'
                                 CHECK (status IN ('PENDING', 'ACTIVE')),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    activated_at     TIMESTAMPTZ,
    last_reminded_at TIMESTAMPTZ,                      -- hook for future re-engagement campaigns
    CONSTRAINT users_has_credential CHECK (password_hash IS NOT NULL OR opaque_record IS NOT NULL)
);

-- Partial index serving the re-engagement query: PENDING users, oldest first.
CREATE INDEX IF NOT EXISTS ix_users_pending_reengage
    ON users (created_at)
    WHERE status = 'PENDING';

-- NOTE: there is no verification_codes table. The spec's 4-digit, one-minute code is
-- throwaway data and lives only in Redis under a TTL (the TTL is the expiry). See
-- app/infrastructure/redis_store.py and docs/07-data-stores.md.

-- ── refresh tokens: rotating, with reuse detection ─────────────────────────────
-- Only the SHA-256 of the (signed, high-entropy) token is stored — and it's unique,
-- so it serves as the primary key (no surrogate id). `family_id` (app-generated)
-- links a rotation lineage; replaying an already-rotated token revokes the family.
CREATE TABLE IF NOT EXISTS refresh_tokens (
    token_hash TEXT        PRIMARY KEY,
    user_id    BYTEA       NOT NULL REFERENCES users(email_bidx) ON DELETE CASCADE,
    family_id  UUID        NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL,
    revoked_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS ix_refresh_family ON refresh_tokens (family_id);
-- Sweep helper for revoking all live tokens in a user's session set.
CREATE INDEX IF NOT EXISTS ix_refresh_user_active
    ON refresh_tokens (user_id)
    WHERE revoked_at IS NULL;
