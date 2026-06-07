"""Integration: the raw-SQL user repository against real Postgres."""

import uuid

import pytest

from app.domain.enums import UserStatus
from app.domain.errors import UserAlreadyExists
from app.repositories.user_repository import UserRepository
from tests.conftest import make_security

pytestmark = pytest.mark.integration


async def test_create_lookup_uniqueness_and_activate(real_db):
    db, settings = real_db
    sec = make_security(settings)
    repo = UserRepository(db.pool)

    email = f"{uuid.uuid4().hex}@example.com"
    bidx = sec.cipher.blind_index(email)

    user = await repo.create(
        email_ciphertext=sec.cipher.encrypt(email), email_bidx=bidx, password_hash="argon-hash"
    )
    assert user.status is UserStatus.PENDING

    # The blind index IS the id: lookup returns the same row, and id == hex(bidx).
    by_bidx = await repo.get_by_blind_index(bidx)
    assert by_bidx is not None and by_bidx.id == user.id == bidx.hex()

    # Stored email is ciphertext but still decryptable by the app.
    assert sec.cipher.decrypt(by_bidx.email_ciphertext) == email

    # Uniqueness rides the blind-index primary key → duplicate raises the domain error.
    with pytest.raises(UserAlreadyExists):
        await repo.create(
            email_ciphertext=sec.cipher.encrypt(email), email_bidx=bidx, password_hash="x"
        )

    # Activation flips PENDING→ACTIVE exactly once.
    assert await repo.mark_activated(bidx) is True
    assert (await repo.get_by_blind_index(bidx)).status is UserStatus.ACTIVE
    assert await repo.mark_activated(bidx) is False
