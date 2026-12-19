"""Pure integer-zatoshi parimutuel math and public market display helpers."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any, Literal

Outcome = Literal["YES", "NO"]
MarketMode = Literal["simulated", "real"]
DistributionMode = Literal["simulated", "pending_real"]


@dataclass(frozen=True)
class PayoutPlan:
    """Deterministic resolution plan computed from stored pools and accepted bets."""

    status: Literal["RESOLVED", "VOID"]
    outcome: Outcome | None
    entitlements: dict[int, int]  # bet id -> entitlement_zats (0 for losers)
    jobs: list[tuple[str, int]]  # (payout_addr, amount_zats), sorted by address; amount > 0
    rounding_dust_zats: int
    total_pool_zats: int
    winning_pool_zats: int
    distribution_mode: DistributionMode


def _require_int(value: Any, name: str, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer")
    if value < minimum:
        op = ">" if minimum == 1 else ">="
        raise ValueError(f"{name} must be {op} {minimum - 1 if minimum == 1 else minimum}")
    return value


def _require_aware_utc(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def parse_iso(value: str | datetime) -> datetime:
    """Parse a canonical UTC ISO-8601 timestamp (or normalize an aware datetime)."""

    if isinstance(value, datetime):
        return _require_aware_utc(value)
    if not isinstance(value, str) or not value.strip():
        raise ValueError("timestamp must be a non-empty ISO-8601 string")
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ValueError("invalid ISO-8601 timestamp") from exc
    return _require_aware_utc(parsed)


def utc_now_iso(now: datetime | None = None) -> str:
    """Return canonical UTC ISO-8601 with millisecond precision and a trailing Z."""

    dt = datetime.now(timezone.utc) if now is None else _require_aware_utc(now)
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def compute_payout_plan(
    market_row: Mapping[str, Any],
    bet_rows: Sequence[Mapping[str, Any]],
    outcome: str,
    mode: str,
) -> PayoutPlan:
    """Compute parimutuel entitlements, payout jobs, and unallocated rounding dust.

    All amounts are integer zatoshi. Each winning bet is floored individually:
    ``entitlement = (amount_zats * total_pool_zats) // winning_pool_zats``.
    If the declared winning side has no accepted bets (including an empty market),
    the market resolves as ``VOID`` and every accepted bet is refunded its stake.
    Rounding dust is never assigned to any bettor, job, or operator.
    """

    if outcome not in ("YES", "NO"):
        raise ValueError("outcome must be 'YES' or 'NO'")
    if mode not in ("simulated", "real"):
        raise ValueError("mode must be 'simulated' or 'real'")

    yes_pool = _require_int(market_row["yes_pool_zats"], "yes_pool_zats", minimum=0)
    no_pool = _require_int(market_row["no_pool_zats"], "no_pool_zats", minimum=0)
    total_pool = yes_pool + no_pool
    winning_pool = yes_pool if outcome == "YES" else no_pool

    parsed_bets: list[tuple[int, str, int, str]] = []
    seen_ids: set[int] = set()
    bet_yes_total = 0
    bet_no_total = 0
    for bet in bet_rows:
        bet_id = _require_int(bet["id"], "bet id", minimum=0)
        if bet_id in seen_ids:
            raise ValueError(f"duplicate bet id {bet_id}")
        seen_ids.add(bet_id)
        side = bet["side"]
        if side not in ("YES", "NO"):
            raise ValueError("bet side must be 'YES' or 'NO'")
        amount = _require_int(bet["amount_zats"], "amount_zats", minimum=1)
        payout_addr = bet["payout_addr"]
        if not isinstance(payout_addr, str) or not payout_addr.strip():
            raise ValueError("payout_addr must be a non-empty string")
        if side == "YES":
            bet_yes_total += amount
        else:
            bet_no_total += amount
        parsed_bets.append((bet_id, side, amount, payout_addr))

    # The cached pools and accepted bets are one accounting invariant.
    if bet_yes_total != yes_pool or bet_no_total != no_pool:
        raise ValueError("market pool totals do not match accepted bets")

    is_void = winning_pool == 0
    entitlements: dict[int, int] = {}
    job_totals: dict[str, int] = {}

    for bet_id, side, amount, payout_addr in parsed_bets:
        if is_void:
            entitlement = amount
        elif side == outcome:
            entitlement = (amount * total_pool) // winning_pool
        else:
            entitlement = 0
        entitlements[bet_id] = entitlement
        if entitlement > 0:
            job_totals[payout_addr] = job_totals.get(payout_addr, 0) + entitlement

    entitled_total = sum(entitlements.values())
    dust = total_pool - entitled_total
    if dust < 0:
        raise ValueError("entitlements exceed total pool")

    jobs = sorted(job_totals.items(), key=lambda item: item[0])
    return PayoutPlan(
        status="VOID" if is_void else "RESOLVED",
        outcome=None if is_void else outcome,  # type: ignore[arg-type]
        entitlements=entitlements,
        jobs=jobs,
        rounding_dust_zats=dust,
        total_pool_zats=total_pool,
        winning_pool_zats=winning_pool,
        distribution_mode="simulated" if mode == "simulated" else "pending_real",
    )


def _display_probability_pct(pool: int, total: int) -> float:
    if total == 0:
        return 0.0
    return float(round((Decimal(pool) * Decimal(100)) / Decimal(total), 2))


def _display_multiplier(pool: int, total: int) -> float | None:
    if pool == 0 or total == 0:
        return None
    return float(round(Decimal(total) / Decimal(pool), 2))


def _row_get(row: Mapping[str, Any] | Any, key: str, default: Any = None) -> Any:
    """Read an optional field from a mapping or sqlite3.Row without assuming `.get`."""

    if isinstance(row, Mapping):
        return row.get(key, default)
    try:
        return row[key]
    except (KeyError, IndexError):
        return default


def public_market(row: Mapping[str, Any], now: str | datetime | None = None) -> dict[str, Any]:
    """Map a DB market row to the exact public allowlist (display odds only)."""

    status = row["status"]
    if status not in ("OPEN", "RESOLVED", "VOID"):
        raise ValueError("invalid market status")
    yes_pool = _require_int(row["yes_pool_zats"], "yes_pool_zats", minimum=0)
    no_pool = _require_int(row["no_pool_zats"], "no_pool_zats", minimum=0)
    total_pool = yes_pool + no_pool
    closes_at = parse_iso(row["closes_at"])
    now_dt = (
        parse_iso(now)
        if isinstance(now, (str, datetime))
        else datetime.now(timezone.utc)
    )
    accepting_bets = status == "OPEN" and closes_at > now_dt
    closes_at_value = row["closes_at"] if isinstance(row["closes_at"], str) else utc_now_iso(closes_at)

    return {
        "id": row["id"],
        "question": row["question"],
        "description": _row_get(row, "description", "") or "",
        "closes_at": closes_at_value,
        "status": status,
        "outcome": _row_get(row, "outcome", None),
        "accepting_bets": accepting_bets,
        "shielded_address": row["shielded_address"],
        "yes_pool_zatoshi": yes_pool,
        "no_pool_zatoshi": no_pool,
        "total_pool_zatoshi": total_pool,
        "yes_probability_pct": _display_probability_pct(yes_pool, total_pool),
        "no_probability_pct": _display_probability_pct(no_pool, total_pool),
        "yes_multiplier": _display_multiplier(yes_pool, total_pool),
        "no_multiplier": _display_multiplier(no_pool, total_pool),
    }
