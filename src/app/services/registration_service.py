"""Registration: rate-limit → captcha → hash password (also equalizes timing) →
create-or-find user in one tx → cache code in Redis + publish email after commit.

Response is a uniform HTTP 202 (never reveals account existence). PENDING users are
retained as re-engagement targets (reminder campaign worker — see docs).
"""

from app.core.config import Settings
from app.core.logging import get_logger
from app.core.security.codes import generate_code
from app.core.security.crypto import EmailCipher
from app.core.security.passwords import Passwords
from app.domain.errors import RateLimited, UserAlreadyExists
from app.domain.ports import (
    EmailPublisher,
    RateLimiter,
    TransactionManager,
    UserRepository,
    VerificationCodeStore,
)
from app.services.captcha_service import CaptchaService

logger = get_logger("service.registration")


class RegistrationService:
    def __init__(
        self,
        *,
        users: UserRepository,
        codes: VerificationCodeStore,
        publisher: EmailPublisher,
        rate_limiter: RateLimiter,
        captcha: CaptchaService,
        cipher: EmailCipher,
        passwords: Passwords,
        tx: TransactionManager,
        settings: Settings,
    ) -> None:
        self._users = users
        self._codes = codes
        self._publisher = publisher
        self._rate_limiter = rate_limiter
        self._captcha = captcha
        self._cipher = cipher
        self._passwords = passwords
        self._tx = tx
        self._settings = settings

    async def register(
        self,
        *,
        email: str,
        password: str,
        captcha_id: str | None,
        captcha_answer: str | None,
        client_ip: str,
    ) -> None:
        s = self._settings

        result = await self._rate_limiter.hit(
            key=f"rl:register:{client_ip}",
            max_hits=s.rate_limit_register_max,
            window_seconds=s.rate_limit_register_window_seconds,
        )
        if not result.allowed:
            raise RateLimited(result.retry_after_seconds)

        await self._captcha.verify(challenge_id=captcha_id, answer=captcha_answer)

        # Compute credential + lookups up front (timing equalization).
        password_hash = self._passwords.hash(password)
        email_bidx = self._cipher.blind_index(email)
        email_ciphertext = self._cipher.encrypt(email)
        code = generate_code(s.code_length)

        target_user_id: str | None = None

        async with self._tx.transaction() as conn:
            user = await self._users.get_by_blind_index(email_bidx, conn=conn)
            if user is None:
                try:
                    user = await self._users.create(
                        email_ciphertext=email_ciphertext,
                        email_bidx=email_bidx,
                        password_hash=password_hash,
                        conn=conn,
                    )
                except UserAlreadyExists:
                    # Lost an insert race; fall back to the existing row.
                    user = await self._users.get_by_blind_index(email_bidx, conn=conn)

            if user is not None and not user.is_active:
                target_user_id = str(user.id)

        # User committed: cache code + enqueue email outside the tx (code never hits Postgres).
        if target_user_id is not None:
            await self._codes.save(user_id=user.id, code=code, ttl_seconds=s.code_ttl_seconds)
            try:
                await self._publisher.publish_verification_email(
                    to_email=email, code=code, user_id=target_user_id
                )
            except Exception:  # noqa: BLE001 - publishing must never break registration
                logger.exception(
                    "failed to enqueue verification email", extra={"user_id": target_user_id}
                )
