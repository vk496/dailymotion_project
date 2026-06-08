# Demo trade-offs (deliberately NOT production practices)

To keep the project runnable with a single `docker compose up` and pleasant to poke at,
a few shortcuts were taken **on purpose**. They are listed here so they're not mistaken
for oversights — each notes what production would do instead.

| # | Demo convenience | Why it's not production-safe | Production approach |
|---|------------------|------------------------------|---------------------|
| 1 | **`.env` is committed** with working dev keys (JWT/AES/HMAC, OPAQUE setup) and DB/RabbitMQ passwords | Secrets in version control leak forever | Inject from a secrets manager / CI; commit only a template, never real values |
| 2 | **`GET /api/dev/services`** returns admin-UI URLs **and credentials** | Exposes infra creds over HTTP | It's gated to `APP_ENV=dev` (404 otherwise); remove the router entirely in prod |
| 3 | **Admin UIs published on fixed host ports**, RedisInsight auto-connected with the password baked in | Open management surfaces + creds in env | Keep admin UIs off the public network; access via a bastion/VPN |
| 4 | **No TLS** — Traefik serves plain HTTP | Credentials/tokens travel in clear | Terminate TLS at Traefik (ACME/own certs); HSTS |
| 5 | **Captcha can be disabled** (`CAPTCHA_ENABLED=false`) and rate limits are generous | Weakens abuse protection | Captcha always on for anonymous endpoints; tighter, tuned limits |
| 6 | **No volumes** — Postgres/Redis/RabbitMQ data is wiped every run | Total data loss on restart | Persistent volumes + backups; schema via migrations, not `initdb` |
| 7 | **Argon2 cost is low in tests**; dev keys are weak/known | Cheap to brute-force | Tune Argon2 to the host; strong, rotated keys |
| 8 | **User id = email blind index** (a deterministic keyed HMAC), surfaced in JWT `sub` / `/me` | A stable per-email identifier is exposed and lets systems correlate the same email | Fine if the HMAC key stays secret; use a random surrogate id if correlation must be impossible |
| 9 | **mock-smtp** stores "sent" emails in memory and exposes `/mock/inbox` | Not a real provider; anyone can read codes | Call the real third-party email API; never expose an inbox |
| 10 | **CORS/security headers are minimal** (single origin behind Traefik) | Missing hardening headers | Add CSP/HSTS/etc.; explicit CORS allow-list |

Everything else (no-ORM raw SQL, Argon2id, AES-GCM + blind index, refresh-token rotation
with reuse detection, server-side logout denylist, OPAQUE) is intended to be
production-shaped.
