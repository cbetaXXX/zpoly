"""HTTP-only idempotent seeder for the three canonical demo markets."""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.config import DEV_ADMIN_TOKEN  # noqa: E402
from app.models import DEMO_MARKETS  # noqa: E402


def _request_json(
    method: str,
    url: str,
    *,
    headers: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
    timeout: float = 15.0,
) -> tuple[int, dict[str, Any]]:
    data = None
    request_headers = dict(headers or {})
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        request_headers.setdefault("Content-Type", "application/json")
    request = urllib.request.Request(url, data=data, headers=request_headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read().decode("utf-8")
            return response.status, json.loads(body) if body else {}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body) if body else {}
        except json.JSONDecodeError:
            parsed = {}
        return exc.code, parsed


def _error_code(body: dict[str, Any]) -> str:
    error = body.get("error")
    if isinstance(error, dict):
        return str(error.get("code", ""))
    return ""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed the three Z-Predict demo markets over HTTP.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Base URL of the running app")
    args = parser.parse_args(argv)

    base_url = args.base_url.rstrip("/")
    token = os.environ.get("ADMIN_TOKEN", DEV_ADMIN_TOKEN)
    headers = {"X-Admin-Token": token}
    created = 0
    existing = 0

    for market in DEMO_MARKETS:
        url = f"{base_url}/api/markets"
        try:
            status, body = _request_json("POST", url, headers=headers, payload=dict(market))
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            print(f"ERROR: could not reach {url}: {exc}", file=sys.stderr)
            return 1

        if status == 201:
            created += 1
            print(f"CREATED   {market['id']}")
        elif status == 409 and _error_code(body) == "MARKET_EXISTS":
            existing += 1
            print(f"EXISTS    {market['id']}")
        else:
            code = _error_code(body) or "UNKNOWN"
            print(f"ERROR     {market['id']} -> HTTP {status} ({code})", file=sys.stderr)
            return 1

    print(f"Seed summary: {created} created, {existing} already existed, total {len(DEMO_MARKETS)} markets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
