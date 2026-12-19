"""HTTP-only simulator client for the five-deposit demo fixture."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.models import DEMO_FIXTURE_BETS  # noqa: E402
from app.zcash_client import FIXTURE_PAYOUT_ADDRESSES  # noqa: E402


def _request_json(
    method: str,
    url: str,
    *,
    payload: dict[str, Any] | None = None,
    timeout: float = 15.0,
) -> tuple[int, dict[str, Any]]:
    data = None
    headers: dict[str, str] = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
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


def _pick_market_id(base_url: str) -> str | None:
    try:
        status, body = _request_json("GET", f"{base_url}/api/markets")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"ERROR: could not reach {base_url}/api/markets: {exc}", file=sys.stderr)
        return None
    if status != 200:
        print(f"ERROR: GET /api/markets -> HTTP {status}", file=sys.stderr)
        return None
    for market in body.get("markets", []):
        if market.get("status") == "OPEN" and market.get("accepting_bets") is True:
            return str(market["id"])
    print("ERROR: no OPEN accepting market found; seed or create one first", file=sys.stderr)
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Inject the five-bet simulated demo fixture over HTTP.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Base URL of the running app")
    parser.add_argument("--market-id", default=None, help="Target market id (default: first open accepting market)")
    args = parser.parse_args(argv)

    base_url = args.base_url.rstrip("/")
    market_id = args.market_id or _pick_market_id(base_url)
    if not market_id:
        return 1

    last_market: dict[str, Any] | None = None
    for index, fixture in enumerate(DEMO_FIXTURE_BETS, start=1):
        side = str(fixture["side"])
        amount_zats = int(fixture["amount_zats"])
        payout_addr = FIXTURE_PAYOUT_ADDRESSES[str(fixture["payout_label"])]
        payload = {
            "market_id": market_id,
            "side": side,
            "amount_zatoshi": amount_zats,
            "payout_addr": payout_addr,
        }
        try:
            status, body = _request_json("POST", f"{base_url}/api/dev/simulate-bet", payload=payload)
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            print(f"ERROR: could not reach {base_url}: {exc}", file=sys.stderr)
            return 1
        if status != 200:
            code = _error_code(body) or "UNKNOWN"
            print(f"ERROR: deposit #{index} ({side} {amount_zats} zats) -> HTTP {status} ({code})", file=sys.stderr)
            return 1
        last_market = body.get("market")
        print(f"#{index} {side:<3} {amount_zats:>10} zats -> accepted")

    if last_market:
        print(
            "Market {id}: YES {yes} zats / NO {no} zats / total {total} zats; "
            "P(YES)={yp}% P(NO)={np}%; mult YES={ym}x NO={nm}x".format(
                id=last_market.get("id"),
                yes=last_market.get("yes_pool_zatoshi"),
                no=last_market.get("no_pool_zatoshi"),
                total=last_market.get("total_pool_zatoshi"),
                yp=last_market.get("yes_probability_pct"),
                np=last_market.get("no_probability_pct"),
                ym=last_market.get("yes_multiplier"),
                nm=last_market.get("no_multiplier"),
            )
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
