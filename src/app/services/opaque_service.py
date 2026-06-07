"""OPAQUE authentication — the password-never-sent variant of the spec flow.

Same shape as the password flow: register → email a 4-digit code → activate (60s) →
log in. OPAQUE only changes the credential: the password is proven in two round-trips
without ever reaching the server. Register leaves the account PENDING and emails the
code (activation is the shared `/activate` path); the server keeps transient login
state in Redis between the two login round-trips.
"""

import json
import secrets

from app.core.config import Settings
from app.core.logging import get_logger
from app.core.security.codes import generate_code
from app.core.security.crypto import EmailCipher
from app.domain.errors import AccountNotActivated, InvalidCredentials, InvalidToken
from app.domain.models import TokenPair
from app.domain.ports import (
    EmailPublisher,
    OpaqueLoginStore,
    OpaqueServer,
    UserRepository,
    VerificationCodeStore,
)
from app.services.captcha_service import CaptchaService
from app.services.token_issuer import TokenIssuer

logger = get_logger("service.opaque")

_LOGIN_STATE_TTL_SECONDS = 60


class OpaqueAuthService:
    def __init__(
        self,
        *,
        opaque: OpaqueServer,
        users: UserRepository,
        codes: VerificationCodeStore,
        publisher: EmailPublisher,
        captcha: CaptchaService,
        login_store: OpaqueLoginStore,
        token_issuer: TokenIssuer,
        cipher: EmailCipher,
        settings: Settings,
        setup: str,
    ) -> None:
        self._opaque = opaque
        self._users = users
        self._codes = codes
        self._publisher = publisher
        self._captcha = captcha
        self._login_store = login_store
        self._token_issuer = token_issuer
        self._cipher = cipher
        self._settings = settings
        self._setup = setup

    def _credential_id(self, email: str) -> str:
        return self._cipher.blind_index(email).hex()

    async def register_start(
        self, *, email: str, request: str, captcha_id: str | None, captcha_answer: str | None
    ) -> str:
        # Same captcha gate as the password flow (one-shot; consumed here, before finish).
        await self._captcha.verify(challenge_id=captcha_id, answer=captcha_answer)
        return self._opaque.registration_response(
            setup=self._setup, request=request, credential_id=self._credential_id(email)
        )

    async def register_finish(self, *, email: str, upload: str) -> None:
        """Persist the OPAQUE record (PENDING account) and email the activation code."""
        record = self._opaque.registration_record(upload=upload)
        email_bidx = self._cipher.blind_index(email)
        await self._users.upsert_opaque(
            email_ciphertext=self._cipher.encrypt(email),
            email_bidx=email_bidx,
            opaque_record=record,
        )
        user = await self._users.get_by_blind_index(email_bidx)
        if user is not None and not user.is_active:
            code = generate_code(self._settings.code_length)
            await self._codes.save(
                user_id=user.id, code=code, ttl_seconds=self._settings.code_ttl_seconds
            )
            try:
                await self._publisher.publish_verification_email(
                    to_email=email, code=code, user_id=str(user.id)
                )
            except Exception:  # noqa: BLE001 - publishing must never break registration
                logger.exception("failed to enqueue verification email")

    async def login_start(self, *, email: str, request: str) -> tuple[str, str]:
        credential_id = self._credential_id(email)
        user = await self._users.get_by_blind_index(self._cipher.blind_index(email))
        if user is None or user.opaque_record is None:
            raise InvalidCredentials()
        if not user.is_active:
            raise AccountNotActivated()
        response, state = self._opaque.login_response(
            setup=self._setup, record=user.opaque_record, request=request,
            credential_id=credential_id,
        )
        login_id = secrets.token_urlsafe(16)
        await self._login_store.save(
            login_id=login_id,
            state=json.dumps({"state": state, "cid": credential_id}),
            ttl_seconds=_LOGIN_STATE_TTL_SECONDS,
        )
        return login_id, response

    async def login_finish(self, *, login_id: str, finish: str) -> TokenPair:
        stored = await self._login_store.pop(login_id)
        if stored is None:
            raise InvalidToken("login session expired")
        saved = json.loads(stored)
        try:
            self._opaque.login_finish(finish=finish, login_state=saved["state"])
        except Exception as exc:  # noqa: BLE001 - any failure means wrong password
            raise InvalidCredentials() from exc
        user = await self._users.get_by_blind_index(bytes.fromhex(saved["cid"]))
        if user is None:
            raise InvalidCredentials()
        logger.info("opaque login succeeded")
        return await self._token_issuer.issue(user.email_bidx)
