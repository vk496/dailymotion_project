"""Email PII protection: encryption at rest + deterministic blind index.

Threat model: a DB exfiltration must NOT yield plaintext emails. We store:

* ``email_ciphertext`` — AES-256-GCM(nonce || ciphertext || tag); non-deterministic
  (random 96-bit nonce) and authenticated. App holds the key and can decrypt for
  legitimate uses (e.g. re-engagement emails).
* ``email_bidx`` — keyed HMAC-SHA256 blind index over the normalized email;
  deterministic, so it powers equality lookups + UNIQUE without storing plaintext.
  Key lives only in app config, so a DB-only breach can't confirm-guess emails.
"""

import hashlib
import hmac
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_NONCE_BYTES = 12  # 96-bit nonce, the AES-GCM standard
_BIDX_CONTEXT = b"email-blind-index:v1:"  # domain separation for the shared HMAC key


def normalize_email(email: str) -> str:
    """Canonical form used for lookup/uniqueness (case- and whitespace-insensitive)."""
    return email.strip().lower()


class EmailCipher:
    """Encrypt/decrypt emails and compute their blind index."""

    def __init__(self, *, enc_key: bytes, blind_index_key: bytes) -> None:
        self._aesgcm = AESGCM(enc_key)
        self._bidx_key = blind_index_key

    def encrypt(self, email: str) -> bytes:
        nonce = os.urandom(_NONCE_BYTES)
        ciphertext = self._aesgcm.encrypt(nonce, normalize_email(email).encode("utf-8"), None)
        return nonce + ciphertext

    def decrypt(self, blob: bytes) -> str:
        nonce, ciphertext = blob[:_NONCE_BYTES], blob[_NONCE_BYTES:]
        return self._aesgcm.decrypt(nonce, ciphertext, None).decode("utf-8")

    def blind_index(self, email: str) -> bytes:
        message = _BIDX_CONTEXT + normalize_email(email).encode("utf-8")
        return hmac.new(self._bidx_key, message, hashlib.sha256).digest()
