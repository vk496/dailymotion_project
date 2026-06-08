# ADR 0006 — Retain PENDING users for re-engagement

**Status:** Accepted

## Context

A user who registers but never activates is commonly treated as garbage to be expired.
But they expressed intent and gave a (validated) email — they are a **valuable future
re-engagement target**: a reminder email may convert them.

## Decision

- **Never purge** PENDING users on a failed/dropped activation; retain them.
- Keep email **decryptable by the application** (envelope AES-GCM, app holds the key)
  so a campaign can actually email them — encryption-at-rest does not preclude
  legitimate first-party use.
- Add a `users.last_reminded_at` hook and a partial index
  `(created_at) WHERE status='PENDING'` to make the re-engagement query efficient.

## Consequences

- A future **reminder-campaign worker** can select PENDING users not reminded recently,
  decrypt their email, and publish reminder jobs through the **same** RabbitMQ
  exchange/worker/DLQ path — no new delivery machinery.
- The data model anticipates the feature without building it now (kept out of scope).
- Retention has privacy/GDPR implications in production (retention limits, deletion on
  request); called out as a deliberate, documented choice rather than an oversight.
