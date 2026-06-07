"""OPAQUE server adapter — a thin wrapper over ``opaquepy`` (Rust ``opaque-ke``).

Only the server half runs here; the client half runs in the browser or tests. The
password is never sent to the server — we store only the opaque "password file".
"""

import base64

import opaquepy


def create_setup() -> str:
    """Generate the one-time server setup (a keypair). Reused for every account."""
    return opaquepy.create_setup()


def _b64url_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _b64url_encode(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).decode().rstrip("=")  # opaquepy uses unpadded


class OpaquePyServer:
    """Implements ``domain.ports.OpaqueServer``. opaquepy speaks base64url; we store
    the record as raw bytes, so this is the one place that (de)serializes it."""

    def registration_response(self, *, setup: str, request: str, credential_id: str) -> str:
        return opaquepy.register(setup, request, credential_id)

    def registration_record(self, *, upload: str) -> bytes:
        return _b64url_decode(opaquepy.register_finish(upload))

    def login_response(
        self, *, setup: str, record: bytes, request: str, credential_id: str
    ) -> tuple[str, str]:
        # Returns (response_for_client, server_login_state).
        return opaquepy.login(setup, _b64url_encode(record), request, credential_id)

    def login_finish(self, *, finish: str, login_state: str) -> str:
        # Raises (ValueError) if the client proved the wrong password.
        return opaquepy.login_finish(finish, login_state)
