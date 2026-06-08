# 06 · Messaging & the third-party email integration

## Why a queue

The spec says to treat the email/SMTP service as a **third party**. Calling it inline
in the request would couple registration latency and availability to an external
system. Instead, `POST /register` persists the code and **publishes** a job to
RabbitMQ, returning `202` immediately. A separate **worker** consumes the job and
calls the third-party HTTP API. This decoupling is the core scalability story: a slow
or down provider never affects registration.

## Topology

```mermaid
flowchart LR
  api[API] -->|publish confirms, persistent| ex[(email.exchange)]
  ex -->|email.verification| q[[email.verification queue]]
  q -->|consume, prefetch=N| worker[Worker]
  q -. nack requeue=false .-> dlx[(email.exchange.dlx)]
  dlx --> dlq[[email.dlq]]
```

Declared by both processes on connect (idempotent), via `aio_pika.connect_robust`
(auto-reconnect). The main queue carries `x-dead-letter-exchange` → on a permanent
failure the message is dead-lettered to **`email.dlq`**, an audit trail of
undeliverable emails.

## Producer (API)

The channel runs in **publisher-confirms** mode, so `exchange.publish` awaits the
broker ack — a broker outage surfaces as a handleable error rather than silent loss.
Messages are persistent (survive a broker restart). Publishing happens *after* the
DB commit; if it fails, the user is still created (PENDING) and remains a
re-engagement target — registration is never lost.

## Consumer (worker)

`channel.set_qos(prefetch_count=N)` bounds in-flight work. For each delivery:

- success → `ack`;
- handler raises (permanent email failure, after the client's own retries) →
  `nack(requeue=false)` → dead-lettered to the DLQ;
- malformed/poison message → also dead-lettered.

## Third-party email client (`aiohttp`)

`infrastructure/email/aiohttp_client.py` wraps a shared `aiohttp.ClientSession` with
an explicit timeout and **bounded, jittered exponential retries** (`tenacity`) on
**transient** failures only:

- `5xx` / timeouts / connection errors → `TransientEmailError` → retried up to
  `EMAIL_API_MAX_RETRIES`;
- `4xx` → `PermanentEmailError` → **not** retried (don't hammer on a bad request).

On exhaustion the error propagates to the consumer, which dead-letters the job. All of
this lives in the worker, isolated from the request path. Tested in
`tests/unit/test_email_client.py` (retry policy) and
`tests/integration/test_messaging_dlq.py` (real dead-lettering).
