"""Argon2id password hashing.

Memory-hard PHC winner: a DB breach yields only slow-to-crack hashes. Parameters
are config-driven to tune to the deployment's CPU/RAM budget.
"""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError


class Passwords:
    """Thin, dependency-free wrapper around ``argon2.PasswordHasher``."""

    def __init__(self, *, time_cost: int, memory_cost: int, parallelism: int) -> None:
        self._hasher = PasswordHasher(
            time_cost=time_cost,
            memory_cost=memory_cost,
            parallelism=parallelism,
        )
        # Precomputed hash to equalize timing for non-existent users (anti-enumeration).
        self._dummy_hash = self._hasher.hash("timing-equalization-placeholder")

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, hashed: str, password: str) -> bool:
        try:
            self._hasher.verify(hashed, password)
            return True
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def needs_rehash(self, hashed: str) -> bool:
        """True if the stored hash uses outdated parameters and should be upgraded."""
        return self._hasher.check_needs_rehash(hashed)

    def fake_verify(self, password: str) -> None:
        """Spend ~the same time as a real verify, for non-existent accounts."""
        self.verify(self._dummy_hash, password)
