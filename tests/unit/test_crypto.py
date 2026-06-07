"""Email encryption + blind index — the at-rest PII protection."""

from app.core.security.crypto import EmailCipher

_ENC = b"k" * 32


def _cipher(bidx_key: bytes = b"i" * 32) -> EmailCipher:
    return EmailCipher(enc_key=_ENC, blind_index_key=bidx_key)


def test_blind_index_is_deterministic_and_normalized():
    c = _cipher()
    assert c.blind_index("Foo@Bar.com") == c.blind_index("  foo@bar.com ")
    assert c.blind_index("a@b.com") != c.blind_index("c@d.com")


def test_encrypt_roundtrips_and_is_non_deterministic():
    c = _cipher()
    blob = c.encrypt("Foo@Bar.com")
    assert c.decrypt(blob) == "foo@bar.com"  # normalized on the way in
    # Random nonce => identical plaintext yields different ciphertext.
    assert c.encrypt("a@b.com") != c.encrypt("a@b.com")


def test_blind_index_is_key_dependent():
    c1 = _cipher(b"1" * 32)
    c2 = _cipher(b"2" * 32)
    # Without the HMAC key, the same email maps to different indexes — a DB-only
    # breach cannot confirm-guess addresses.
    assert c1.blind_index("a@b.com") != c2.blind_index("a@b.com")
