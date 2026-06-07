"""Activation use case. Caller is already Basic-Auth'd, so we receive the ``User``.

Atomically consume the code in Redis (single-use; absent key = expired), then in one
Postgres tx flip the account to ACTIVE and mint the first session. Consume happens
*before* the DB write so a correct code can never be replayed. ``CodeInvalid`` vs
``CodeExpired`` are kept distinct per the spec.
"""

from app.core.logging import get_logger
from app.domain.enums import CodeCheck
from app.domain.errors import AccountAlreadyActivated, CodeExpired, CodeInvalid
from app.domain.models import TokenPair, User
from app.domain.ports import TransactionManager, UserRepository, VerificationCodeStore
from app.services.token_issuer import TokenIssuer

logger = get_logger("service.activation")


class ActivationService:
    def __init__(
        self,
        *,
        users: UserRepository,
        codes: VerificationCodeStore,
        token_issuer: TokenIssuer,
        tx: TransactionManager,
    ) -> None:
        self._users = users
        self._codes = codes
        self._token_issuer = token_issuer
        self._tx = tx

    async def activate(self, *, user: User, code: str) -> TokenPair:
        if user.is_active:
            raise AccountAlreadyActivated()

        outcome = await self._codes.consume(user_id=user.id, code=code)  # user.id = hex bidx
        if outcome is CodeCheck.EXPIRED:
            raise CodeExpired()
        if outcome is CodeCheck.INVALID:
            raise CodeInvalid()

        async with self._tx.transaction() as conn:
            if not await self._users.mark_activated(user.email_bidx, conn=conn):
                raise CodeInvalid()  # activated concurrently
            pair = await self._token_issuer.issue(user.email_bidx, conn=conn)

        logger.info("account activated", extra={"user_id": user.id})
        return pair
