"""Optional HTTP-only helper for forwarding a confirmed Zcash Testnet transaction payload.

It sends a normalized deposit payload (canonical memo built from CLI args) to
POST /api/zcash/ingest with X-Ingest-Token. It never queries the chain or imports the database
layer; the caller supplies the txid, confirmations, market id, side, amount, and payout address
observed from a real Testnet transaction. Ingest tokens come from INGEST_TOKEN or --ingest-token.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from typing import Any

MEMO_MAX_BYTES = 512
TXID_MAX_LEN = 128


def build_memo(market_id: str, side: str, payout_addr: str) -> str:
    """Build the canonical compact memo JSON (keys in order, no whitespace)."""

    return json.dumps(
        {"market_id": market_id, "side": side, "payout_addr": payout_addr},
        separators=(",", ":"),
        ensure_ascii=False,
    )


def _validate_inputs(args: argparse.Namespace) -> tuple[dict[str, Any] | None, str | None]:
    txid = (args.txid or "").strip()
    market_id = (args.market_id or "").strip()
    side = args.side if isinstance(args.side, str) else ""
    payout_addr = (args.payout_addr or "").strip()
    amount_zatoshi = args.amount_zatoshi
    confirmations = args.confirmations

    if not txid:
        return None, "txid must not be empty"
    if len(txid) > TXID_MAX_LEN:
        return None, f"txid must be at most {TXID_MAX_LEN} characters"
    if not market_id:
        return None, "market_id must not be empty"
    if side not in ("YES", "NO"):
        return None, "side must be YES or NO"
    if isinstance(amount_zatoshi, bool) or not isinstance(amount_zatoshi, int) or amount_zatoshi <= 0:
        return None, "amount_zatoshi must be an integer greater than 0"
    if not payout_addr:
        return None, "payout_addr must not be empty"
    if isinstance(confirmations, bool) or not isinstance(confirmations, int) or confirmations < 0:
        return None, "confirmations must be an integer >= 0"

    memo = build_memo(market_id, side, payout_addr)
    if len(memo.encode("utf-8")) > MEMO_MAX_BYTES:
        return None, f"memo exceeds {MEMO_MAX_BYTES} UTF-8 bytes"

    return {
        "payload": {
            "txid": txid,
            "memo": memo,
            "amount_zatoshi": amount_zatoshi,
            "confirmations": confirmations,
        },
        "txid": txid,
        "market_id": market_id,
        "side": side,
        "amount_zatoshi": amount_zatoshi,
        "confirmations": confirmations,
    }, None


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


def _error_message(body: dict[str, Any]) -> str:
    error = body.get("error")
    if isinstance(error, dict):
        return str(error.get("message", ""))
    return ""


def _report(
    status: int,
    body: dict[str, Any],
    *,
    txid: str,
    market_id: str,
    side: str,
    amount_zatoshi: int,
    confirmations: int,
) -> int:
    code = _error_code(body)
    message = _error_message(body)
    if status in (200, 201):
        if body.get("duplicate") is True:
            print(f"DUPLICATE txid {txid} (HTTP {status}): already recorded; no changes")
        else:
            print(
                f"ACCEPTED (HTTP {status}): txid {txid} -> {market_id} {side} {amount_zatoshi} zats"
            )
        return 0
    if status == 202:
        print(
            f"PENDING confirmations (HTTP 202): txid {txid} has {confirmations} confirmation(s); "
            "not credited yet"
        )
        return 0
    if status == 409:
        lower = (code + " " + message).lower()
        if body.get("duplicate") is True or "duplicate" in lower or "already" in lower or "txid" in lower:
            print(f"DUPLICATE txid {txid} (HTTP 409): {code or 'conflict'}")
            return 0
        print(f"ERROR (HTTP 409 {code or 'CONFLICT'}): {message or 'request rejected'}", file=sys.stderr)
        return 1
    detail = message or "request failed"
    if code:
        detail = f"{code}: {detail}"
    print(f"ERROR (HTTP {status}): {detail}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Forward a normalized Zcash Testnet transaction payload to POST /api/zcash/ingest "
            "with X-Ingest-Token. Caller supplies values from a real observed transaction."
        )
    )
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Base URL of the running app")
    parser.add_argument("--txid", required=True, help=f"Transaction id (1-{TXID_MAX_LEN} characters)")
    parser.add_argument("--market-id", required=True, help="Existing OPEN market id")
    parser.add_argument("--side", required=True, metavar="YES|NO", help="Bet side: YES or NO")
    parser.add_argument(
        "--amount-zatoshi",
        required=True,
        type=int,
        help="Confirmed output amount in zatoshi (positive integer)",
    )
    parser.add_argument("--payout-addr", required=True, help="Bettor shielded unified payout address")
    parser.add_argument(
        "--confirmations",
        type=int,
        default=1,
        help="Observed confirmation count (default 1; below server MIN_CONFIRMATIONS returns 202 pending)",
    )
    parser.add_argument(
        "--ingest-token",
        default=None,
        help="Ingest token (defaults to the INGEST_TOKEN environment variable; prefer env)",
    )
    args = parser.parse_args(argv)

    validated, error = _validate_inputs(args)
    if error is not None or validated is None:
        print(f"ERROR: {error or 'invalid input'}", file=sys.stderr)
        return 2

    token_source = args.ingest_token if args.ingest_token is not None else os.environ.get("INGEST_TOKEN", "")
    token = (token_source or "").strip()
    if not token:
        print(
            "ERROR: INGEST_TOKEN is required (set the INGEST_TOKEN environment variable or pass --ingest-token).",
            file=sys.stderr,
        )
        return 2

    base_url = args.base_url.rstrip("/")
    url = f"{base_url}/api/zcash/ingest"
    try:
        status, body = _request_json(
            "POST",
            url,
            headers={"X-Ingest-Token": token},
            payload=validated["payload"],
        )
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        print(f"ERROR: could not reach {url}: {exc}", file=sys.stderr)
        return 1

    if not isinstance(body, dict):
        body = {}
    return _report(
        status,
        body,
        txid=validated["txid"],
        market_id=validated["market_id"],
        side=validated["side"],
        amount_zatoshi=validated["amount_zatoshi"],
        confirmations=validated["confirmations"],
    )


if __name__ == "__main__":
    raise SystemExit(main())
