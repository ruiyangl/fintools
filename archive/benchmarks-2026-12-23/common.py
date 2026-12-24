"""What the benchmark tools share: fetching a URL, and the JSON envelope every tool prints.

Standard library only. Every tool prints one JSON object on stdout:

    {"tool": ..., "schema_version": 1, "generated_at": "<UTC time>", "data": ..., "sources": [...], "errors": [...]}

`errors` lists every source or item that failed, with the reason; a failed item is left out of `data`, never
filled in. A program reading the output should check `errors` before trusting that `data` is complete.
"""

import json
import os
import sys
import time
import urllib.request
from datetime import UTC, datetime

SCHEMA_VERSION = 1

# Sites that refuse the default Python user agent accept a browser's.
BROWSER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"

# The SEC asks automated clients to identify themselves, and www.sec.gov refuses a user agent with no e-mail
# address in it. This repository is public, so no real contact is written here: the default is a placeholder.
# Set SEC_USER_AGENT (e.g. "Your Name you@your-domain") to send your own, as the SEC's fair-access policy asks.
SEC_AGENT = os.environ.get("SEC_USER_AGENT", "fintools-benchmarks research@example.com")


def fetch(url, agent=BROWSER_AGENT, timeout=45, pause=0.0):
    """The body of `url` as text. `pause` waits first, to stay under a site's rate limit."""
    if pause:
        time.sleep(pause)
    request = urllib.request.Request(url, headers={"User-Agent": agent, "Accept-Encoding": "identity"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", "replace")


def fetch_json(url, **options):
    return json.loads(fetch(url, **options))


def now_utc():
    return datetime.now(UTC).replace(microsecond=0)


def envelope(tool, data, sources, errors, generated_at=None):
    return {
        "tool": tool,
        "schema_version": SCHEMA_VERSION,
        "generated_at": (generated_at or now_utc()).isoformat(),
        "data": data,
        "sources": sources,
        "errors": errors,
    }


def emit(result, out=None):
    """Print the result as JSON, and also write it to `out` when given."""
    text = json.dumps(result, indent=2)
    if out:
        with open(out, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    sys.stdout.write(text + "\n")


def ratio(numerator, denominator):
    """numerator / denominator, or None when either is missing or the denominator is zero."""
    if numerator is None or not denominator:
        return None
    return numerator / denominator


def percent_change(new, old):
    """The change from old to new in percent, or None when either is missing or old is not positive."""
    if new is None or old is None or old <= 0:
        return None
    return (new / old - 1) * 100
