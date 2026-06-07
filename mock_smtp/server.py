"""Mock of the third-party email provider's HTTP API.

Standalone service (own container, no app imports) so the boundary is real. Accepts
POST /emails and exposes GET /inbox so the demo frontend can show the "arrived" code.
In-memory only — restarting clears the inbox.
"""

from collections import deque
from datetime import UTC, datetime

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field

app = FastAPI(title="Mock Third-Party Email API", version="0.1.0")

# Bounded ring buffer of recently "sent" emails.
_INBOX: deque[dict] = deque(maxlen=500)


class EmailIn(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    to: str
    from_: str = Field(alias="from")
    subject: str
    body: str
    code: str | None = None


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.post("/emails", status_code=202)
async def receive_email(email: EmailIn) -> dict:
    record = {
        "to": email.to,
        "from": email.from_,
        "subject": email.subject,
        "body": email.body,
        "code": email.code,
        "received_at": datetime.now(UTC).isoformat(),
    }
    _INBOX.appendleft(record)
    # Print so the code shows in `docker compose logs mock-smtp`.
    print(f"[mock-smtp] delivered to={email.to} code={email.code}", flush=True)  # noqa: T201
    return {"status": "accepted"}


@app.get("/inbox")
async def inbox(to: str | None = None, limit: int = 20) -> dict:
    items = list(_INBOX)
    if to is not None:
        items = [m for m in items if m["to"] == to]
    return {"emails": items[:limit]}


@app.delete("/inbox", status_code=204)
async def clear_inbox() -> None:
    _INBOX.clear()
