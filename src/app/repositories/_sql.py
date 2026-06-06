"""Named SQL statements — the single, greppable home for every query.

All statements are fully parametrized ($1, $2, ...); user data is never interpolated.
"""

_USER_COLUMNS = """email_bidx, email_ciphertext, password_hash, opaque_record, status,
       created_at, activated_at, last_reminded_at"""

# ── users (the email blind index is the primary key / user id) ────────────────
INSERT_USER = f"""
INSERT INTO users (email_ciphertext, email_bidx, password_hash)
VALUES ($1, $2, $3)
RETURNING {_USER_COLUMNS}
"""

SELECT_USER_BY_BIDX = f"SELECT {_USER_COLUMNS} FROM users WHERE email_bidx = $1"

MARK_USER_ACTIVATED = """
UPDATE users
SET status = 'ACTIVE', activated_at = now()
WHERE email_bidx = $1 AND status = 'PENDING'
RETURNING email_bidx
"""

# OPAQUE accounts share the users table. Like the password flow, a new account starts
# PENDING and is activated with the emailed 4-digit code; a re-register just refreshes
# the stored record (an existing account's status is untouched).
UPSERT_OPAQUE_USER = """
INSERT INTO users (email_ciphertext, email_bidx, opaque_record)
VALUES ($1, $2, $3)
ON CONFLICT (email_bidx)
DO UPDATE SET opaque_record = EXCLUDED.opaque_record
"""

# The verification code lives only in Redis (TTL'd), never in Postgres — no SQL here.

# ── refresh tokens (token_hash is the primary key) ────────────────────────────
_REFRESH_COLUMNS = "user_id, family_id, token_hash, expires_at, revoked_at, created_at"

INSERT_REFRESH_TOKEN = f"""
INSERT INTO refresh_tokens (user_id, family_id, token_hash, expires_at)
VALUES ($1, $2, $3, $4)
RETURNING {_REFRESH_COLUMNS}
"""

SELECT_REFRESH_BY_HASH_FOR_UPDATE = f"""
SELECT {_REFRESH_COLUMNS}
FROM refresh_tokens
WHERE token_hash = $1
FOR UPDATE
"""

REVOKE_REFRESH_BY_HASH = """
UPDATE refresh_tokens
SET revoked_at = now()
WHERE token_hash = $1 AND revoked_at IS NULL
RETURNING token_hash
"""

REVOKE_REFRESH_FAMILY = """
UPDATE refresh_tokens
SET revoked_at = now()
WHERE family_id = $1 AND revoked_at IS NULL
"""
