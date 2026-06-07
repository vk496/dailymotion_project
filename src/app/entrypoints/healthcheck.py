"""Container healthcheck CLI: exit 0 if the given URL returns 2xx, else 1.

Usage: ``python -m app.entrypoints.healthcheck <url>``. Stdlib-only so the runtime
image needs no curl.
"""

import sys
import urllib.request


def main() -> int:
    url = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000/health/live"
    try:
        with urllib.request.urlopen(url, timeout=5) as response:  # noqa: S310 - fixed localhost URL
            return 0 if 200 <= response.status < 300 else 1
    except Exception:  # noqa: BLE001 - any failure means "not healthy"
        return 1


if __name__ == "__main__":
    sys.exit(main())
