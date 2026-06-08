# ADR 0005 — Traefik as edge reverse proxy + load balancer

**Status:** Accepted

## Context

The API must scale horizontally, and the demo needs a single origin for the frontend,
the API, and the mock email inbox (to avoid CORS).

## Decision

Put **Traefik v3** at the edge, configured with the **file provider**
(`docker/traefik/dynamic.yml`). It routes by path under one origin (`:80`):

- `/api` → the API service (prefix stripped) — **load-balanced** across replicas;
- `/mock` → the mock email service (demo inbox);
- `/` → the static frontend (nginx).

The API advertises `root_path=/api` so Swagger/links resolve behind the strip-prefix.

We deliberately chose the file provider over the Docker provider:

- **No Docker socket mount** — Traefik never needs access to `/var/run/docker.sock`.
  That removes a real privilege/attack-surface concern (socket access ≈ host root).
- **Portable** — the Docker provider relies on the Docker SDK's legacy API
  negotiation, which Docker Engine 28+ rejects; the file provider works on any engine.

Load balancing across `docker compose up --scale api=3` is provided by Docker's
embedded DNS, which round-robins the `api` service name that Traefik proxies to.

## Consequences

- Stateless API + DNS round-robin → horizontal scale with no config changes and no
  sticky sessions.
- Single origin → no CORS surface in the demo.
- Trade-offs: the dashboard runs in `insecure` mode for the demo only (secure it +
  terminate TLS at Traefik in production). Per-replica health-aware discovery (a
  Docker-provider perk) is traded for the security/portability of the file provider.
