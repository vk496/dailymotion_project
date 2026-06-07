"""Integration: the OPAQUE variant of the spec flow over the real app + backends.

Drives the *client* half with ``opaquepy.lib`` (what the browser's opaquewasm does):
register (password never sent) → read the emailed 4-digit code → activate (60s) → log
in. Also proves a wrong password is rejected client-side.
"""

import uuid

import pytest
from opaquepy import lib as opaque

from tests.integration.test_endpoint_flow import _consume_code

pytestmark = pytest.mark.integration


async def _register(client, email: str, password: str) -> None:
    request, state = opaque.register_client(password)
    r = await client.post("/opaque/register/start", json={"email": email, "request": request})
    assert r.status_code == 200, r.text
    upload = opaque.register_client_finish(state, password, r.json()["message"])
    r = await client.post("/opaque/register/finish", json={"email": email, "record": upload})
    assert r.status_code == 204, r.text


async def _login(client, email: str, password: str):
    request, state = opaque.login_client(password)
    r = await client.post("/opaque/login/start", json={"email": email, "request": request})
    if r.status_code != 200:
        return r
    challenge = r.json()
    finish, _key = opaque.login_client_finish(state, password, challenge["message"])
    return await client.post(
        "/opaque/login/finish", json={"login_id": challenge["login_id"], "finish": finish}
    )


async def test_opaque_register_activate_login(client):
    http_client, settings = client
    email = f"{uuid.uuid4().hex}@example.com"
    password = "correct horse battery staple"

    await _register(http_client, email, password)

    # Login before activation is refused (the account is PENDING), per the spec flow.
    pending = await _login(http_client, email, password)
    assert pending.status_code == 403, pending.text

    # Register emailed a 4-digit code; activate with it (code possession).
    code = await _consume_code(settings, email)
    r = await http_client.post("/opaque/activate", json={"email": email, "code": code})
    assert r.status_code == 200, r.text
    assert r.json()["access_token"]

    # Now OPAQUE login succeeds and returns a full token pair.
    r = await _login(http_client, email, password)
    assert r.status_code == 200, r.text
    assert r.json()["access_token"] and r.json()["refresh_token"]


async def test_opaque_wrong_password_rejected(client):
    http_client, settings = client
    email = f"{uuid.uuid4().hex}@example.com"
    await _register(http_client, email, "the right password")
    code = await _consume_code(settings, email)
    await http_client.post("/opaque/activate", json={"email": email, "code": code})

    # Wrong password fails client-side at login finish (the envelope won't open).
    with pytest.raises(Exception):  # noqa: B017 - opaquepy raises ValueError
        await _login(http_client, email, "the WRONG password")
