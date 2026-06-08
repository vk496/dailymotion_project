# ADR 0003 — RabbitMQ for asynchronous email

**Status:** Accepted

## Context

The email/SMTP provider is a **third party**. Sending the activation email inline in
`POST /register` would couple registration latency and availability to that external
system, and a provider outage would fail registrations.

## Decision

`POST /register` persists the user + code and **publishes** a job to RabbitMQ
(`aio-pika`), returning `202` immediately. A dedicated **worker** consumes the job and
calls the third-party HTTP API. Failed sends are dead-lettered to a **DLQ**.

## Consequences

- Registration latency/availability is decoupled from the email provider — the core
  scalability win.
- Email throughput scales independently (more worker replicas, prefetch tuning); spikes
  are absorbed by the queue.
- Reliability features: publisher confirms + persistent messages on the producer;
  prefetch + manual ack + dead-lettering on the consumer; `connect_robust` auto-reconnect.
- A future re-engagement worker reuses the same exchange/queue path.
- Trade-off: "publish after commit" is at-least-once-ish; a transactional outbox is the
  documented next step for exactly-once. A failed publish never loses the user
  (they stay PENDING and remain a re-engagement target).
