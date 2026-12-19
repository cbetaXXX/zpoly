"""Integer-zatoshi payout math and public display math tests (no DB required)."""

from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest

from app.db import connect, init_db
from app.models import AppError, CreateMarketRequest
from app.services.ingest import ingest_bet
from app.services.markets import create_market
from app.services.pool import (
    PayoutPlan,
    compute_payout_plan,
    parse_iso,
    public_market,
    utc_now_iso,
)
from app.services.resolve import (
    get_admin_payout_queue,
    get_public_payout_summary,
    resolve_market,
)
from app.zcash_client import (
    FIXTURE_MARKET_ADDRESSES,
    FIXTURE_PAYOUT_ADDRESSES,
    MockZcashClient,
    RealZcashClient,
)

FIXTURE_BETS = [
    {"id": 1, "side": "YES", "amount_zats": 50_000_000, "payout_addr": "A"},
    {"id": 2, "side": "YES", "amount_zats": 75_000_000, "payout_addr": "B"},
    {"id": 3, "side": "YES", "amount_zats": 25_000_000, "payout_addr": "A"},
    {"id": 4, "side": "NO", "amount_zats": 40_000_000, "payout_addr": "C"},
    {"id": 5, "side": "NO", "amount_zats": 20_000_000, "payout_addr": "D"},
]


def market(yes_pool_zats: int, no_pool_zats: int) -> dict[str, int]:
    return {"yes_pool_zats": yes_pool_zats, "no_pool_zats": no_pool_zats}


def bet(bet_id: int, side: str, amount_zats: int, payout_addr: str) -> dict[str, object]:
    return {
        "id": bet_id,
        "side": side,
        "amount_zats": amount_zats,
        "payout_addr": payout_addr,
    }


# ---------------------------------------------------------------------------
# compute_payout_plan: fixture examples
# ---------------------------------------------------------------------------


def test_fixture_resolves_yes() -> None:
    plan = compute_payout_plan(market(150_000_000, 60_000_000), FIXTURE_BETS, "YES", "simulated")
    assert isinstance(plan, PayoutPlan)
    assert plan.status == "RESOLVED"
    assert plan.outcome == "YES"
    assert plan.total_pool_zats == 210_000_000
    assert plan.winning_pool_zats == 150_000_000
    assert plan.entitlements == {
        1: 70_000_000,
        2: 105_000_000,
        3: 35_000_000,
        4: 0,
        5: 0,
    }
    assert plan.jobs == [("A", 105_000_000), ("B", 105_000_000)]
    assert plan.rounding_dust_zats == 0
    assert plan.distribution_mode == "simulated"


def test_fixture_resolves_no() -> None:
    plan = compute_payout_plan(market(150_000_000, 60_000_000), FIXTURE_BETS, "NO", "simulated")
    assert plan.status == "RESOLVED"
    assert plan.outcome == "NO"
    assert plan.winning_pool_zats == 60_000_000
    assert plan.entitlements == {
        1: 0,
        2: 0,
        3: 0,
        4: 140_000_000,
        5: 70_000_000,
    }
    assert plan.jobs == [("C", 140_000_000), ("D", 70_000_000)]
    assert plan.rounding_dust_zats == 0


def test_rounding_example_keeps_one_zat_dust() -> None:
    bets = [
        bet(1, "YES", 200_000_000, "A"),
        bet(2, "YES", 100_000_000, "B"),
        bet(3, "NO", 100_000_000, "C"),
    ]
    plan = compute_payout_plan(market(300_000_000, 100_000_000), bets, "YES", "simulated")
    assert plan.status == "RESOLVED"
    assert plan.entitlements == {1: 266_666_666, 2: 133_333_333, 3: 0}
    assert plan.jobs == [("A", 266_666_666), ("B", 133_333_333)]
    assert plan.rounding_dust_zats == 1
    assert sum(plan.entitlements.values()) + plan.rounding_dust_zats == plan.total_pool_zats
    assert sum(amount for _, amount in plan.jobs) + plan.rounding_dust_zats == 400_000_000


# ---------------------------------------------------------------------------
# Edge cases: empty market, zero-bet side, single winner, per-bet floors
# ---------------------------------------------------------------------------


def test_empty_market_resolves_void_with_no_jobs() -> None:
    plan = compute_payout_plan(market(0, 0), [], "YES", "simulated")
    assert plan.status == "VOID"
    assert plan.outcome is None
    assert plan.entitlements == {}
    assert plan.jobs == []
    assert plan.rounding_dust_zats == 0
    assert plan.total_pool_zats == 0
    assert plan.winning_pool_zats == 0


def test_zero_winning_side_voids_and_refunds_all_bets() -> None:
    bets = [
        bet(1, "NO", 40_000_000, "C"),
        bet(2, "NO", 60_000_000, "D"),
    ]
    plan = compute_payout_plan(market(0, 100_000_000), bets, "YES", "simulated")
    assert plan.status == "VOID"
    assert plan.outcome is None
    assert plan.winning_pool_zats == 0
    assert plan.entitlements == {1: 40_000_000, 2: 60_000_000}
    assert plan.jobs == [("C", 40_000_000), ("D", 60_000_000)]
    assert plan.rounding_dust_zats == 0
    assert plan.total_pool_zats == 100_000_000


def test_no_bets_on_winning_side_is_void_even_with_large_losing_pool() -> None:
    bets = [bet(1, "NO", 5, "C"), bet(2, "NO", 7, "C")]
    plan = compute_payout_plan(market(0, 12), bets, "YES", "real")
    assert plan.status == "VOID"
    assert plan.outcome is None
    assert plan.jobs == [("C", 12)]
    assert plan.rounding_dust_zats == 0
    assert plan.distribution_mode == "pending_real"


def test_single_winning_bet_takes_full_pool() -> None:
    bets = [bet(1, "YES", 100_000_000, "A")]
    plan = compute_payout_plan(market(100_000_000, 0), bets, "YES", "simulated")
    assert plan.status == "RESOLVED"
    assert plan.outcome == "YES"
    assert plan.entitlements == {1: 100_000_000}
    assert plan.jobs == [("A", 100_000_000)]
    assert plan.rounding_dust_zats == 0


def test_per_bet_floors_are_summed_per_address_not_floored_after_aggregation() -> None:
    # Each A bet floors 1*3//2 = 1, so A gets 2 and 1 zat is unallocated dust.
    # Flooring the combined stake would incorrectly give A 3 and leave 0 dust.
    bets = [
        bet(1, "YES", 1, "A"),
        bet(2, "YES", 1, "A"),
        bet(3, "NO", 1, "C"),
    ]
    plan = compute_payout_plan(market(2, 1), bets, "YES", "simulated")
    assert plan.entitlements == {1: 1, 2: 1, 3: 0}
    assert plan.jobs == [("A", 2)]
    assert plan.rounding_dust_zats == 1


def test_address_with_winning_and_losing_bets_gets_only_winning_entitlement() -> None:
    bets = [
        bet(1, "YES", 1, "A"),
        bet(2, "YES", 1, "B"),
        bet(3, "NO", 1, "A"),
        bet(4, "NO", 1, "C"),
    ]
    plan = compute_payout_plan(market(2, 2), bets, "YES", "simulated")
    assert plan.entitlements == {1: 2, 2: 2, 3: 0, 4: 0}
    assert plan.jobs == [("A", 2), ("B", 2)]
    assert plan.rounding_dust_zats == 0


def test_dust_identity_for_all_fixture_outcomes() -> None:
    for outcome in ("YES", "NO"):
        plan = compute_payout_plan(market(150_000_000, 60_000_000), FIXTURE_BETS, outcome, "simulated")
        assert sum(plan.entitlements.values()) + plan.rounding_dust_zats == plan.total_pool_zats
        assert sum(amount for _, amount in plan.jobs) == sum(plan.entitlements.values())
        assert all(amount > 0 for _, amount in plan.jobs)


# ---------------------------------------------------------------------------
# compute_payout_plan: invalid input guards
# ---------------------------------------------------------------------------


def test_invalid_outcome_and_mode_raise() -> None:
    with pytest.raises(ValueError):
        compute_payout_plan(market(0, 0), [], "MAYBE", "simulated")
    with pytest.raises(ValueError):
        compute_payout_plan(market(0, 0), [], "YES", "mock")


def test_pool_bet_mismatch_raises() -> None:
    with pytest.raises(ValueError, match="do not match"):
        compute_payout_plan(market(10, 0), [bet(1, "YES", 9, "A")], "YES", "simulated")
    with pytest.raises(ValueError, match="do not match"):
        compute_payout_plan(market(0, 0), [bet(1, "NO", 1, "C")], "YES", "simulated")


@pytest.mark.parametrize(
    ("bad_market", "bets", "match"),
    [
        ({"yes_pool_zats": -1, "no_pool_zats": 0}, [], "yes_pool_zats"),
        ({"yes_pool_zats": True, "no_pool_zats": 0}, [], "integer"),
        ({"yes_pool_zats": 1, "no_pool_zats": 0}, [bet(1, "YES", 1, "A"), bet(2, "YES", 0, "B")], "amount"),
        ({"yes_pool_zats": 1, "no_pool_zats": 0}, [bet(1, "YES", 1, "A"), bet(1, "YES", 1, "B")], "duplicate"),
        ({"yes_pool_zats": 1, "no_pool_zats": 0}, [bet(1, "MAYBE", 1, "A")], "side"),
        ({"yes_pool_zats": 1, "no_pool_zats": 0}, [bet(1, "YES", 1, "  ")], "payout_addr"),
        ({"yes_pool_zats": 1, "no_pool_zats": 0}, [{"id": 1, "side": "YES", "amount_zats": 1, "payout_addr": "A"}], None),
    ],
)
def test_malformed_bets_raise_value_error(bad_market: dict[str, object], bets: list[dict[str, object]], match: str | None) -> None:
    if match is None:
        # sanity: the otherwise valid bet shape works for a matching market
        assert compute_payout_plan({"yes_pool_zats": 1, "no_pool_zats": 0}, bets, "YES", "simulated").jobs == [("A", 1)]
        return
    with pytest.raises(ValueError, match=match):
        compute_payout_plan(bad_market, bets, "YES", "simulated")  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# public_market display math and allowlist
# ---------------------------------------------------------------------------


def market_row(**overrides: object) -> dict[str, object]:
    row: dict[str, object] = {
        "id": "zec-above-100-2026",
        "question": "Will ZEC trade above $100 on 31 December 2026?",
        "description": "Resolves YES if ZEC trades above $100 on a major spot venue.",
        "closes_at": "2026-12-31T23:59:59.000Z",
        "status": "OPEN",
        "outcome": None,
        "shielded_address": "utest1market",
        "yes_pool_zats": 30_000_000,
        "no_pool_zats": 10_000_000,
    }
    row.update(overrides)
    return row


def test_public_market_returns_exact_allowlist_and_display_values() -> None:
    now = "2026-12-20T00:00:00.000Z"
    out = public_market(market_row(), now=now)
    assert list(out.keys()) == [
        "id",
        "question",
        "description",
        "closes_at",
        "status",
        "outcome",
        "accepting_bets",
        "shielded_address",
        "yes_pool_zatoshi",
        "no_pool_zatoshi",
        "total_pool_zatoshi",
        "yes_probability_pct",
        "no_probability_pct",
        "yes_multiplier",
        "no_multiplier",
    ]
    assert out == {
        "id": "zec-above-100-2026",
        "question": "Will ZEC trade above $100 on 31 December 2026?",
        "description": "Resolves YES if ZEC trades above $100 on a major spot venue.",
        "closes_at": "2026-12-31T23:59:59.000Z",
        "status": "OPEN",
        "outcome": None,
        "accepting_bets": True,
        "shielded_address": "utest1market",
        "yes_pool_zatoshi": 30_000_000,
        "no_pool_zatoshi": 10_000_000,
        "total_pool_zatoshi": 40_000_000,
        "yes_probability_pct": 75.0,
        "no_probability_pct": 25.0,
        "yes_multiplier": 1.33,
        "no_multiplier": 4.0,
    }


def test_public_market_zero_pools_have_no_division_by_zero() -> None:
    out = public_market(market_row(yes_pool_zats=0, no_pool_zats=0), now="2026-12-20T00:00:00Z")
    assert out["total_pool_zatoshi"] == 0
    assert out["yes_probability_pct"] == 0.0
    assert out["no_probability_pct"] == 0.0
    assert out["yes_multiplier"] is None
    assert out["no_multiplier"] is None
    assert out["accepting_bets"] is True

    one_sided = public_market(market_row(yes_pool_zats=0, no_pool_zats=10_000_000), now="2026-12-20T00:00:00Z")
    assert one_sided["yes_probability_pct"] == 0.0
    assert one_sided["no_probability_pct"] == 100.0
    assert one_sided["yes_multiplier"] is None
    assert one_sided["no_multiplier"] == 1.0


def test_public_market_closed_resolved_and_void_states() -> None:
    closed = public_market(market_row(), now="2027-01-01T00:00:00Z")
    assert closed["accepting_bets"] is False
    assert closed["status"] == "OPEN"

    resolved = public_market(
        market_row(status="RESOLVED", outcome="YES"), now="2026-12-20T00:00:00Z"
    )
    assert resolved["accepting_bets"] is False
    assert resolved["status"] == "RESOLVED"
    assert resolved["outcome"] == "YES"

    void = public_market(market_row(status="VOID", outcome=None), now="2026-12-20T00:00:00Z")
    assert void["accepting_bets"] is False
    assert void["outcome"] is None


def test_public_market_rejects_invalid_status() -> None:
    with pytest.raises(ValueError):
        public_market(market_row(status="CLOSED"))


def test_time_helpers_use_canonical_utc() -> None:
    assert utc_now_iso(datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)) == "2026-12-20T10:00:00.000Z"
    assert parse_iso("2026-12-20T10:00:00Z") == datetime(2026, 12, 20, 10, 0, 0, tzinfo=timezone.utc)
    with pytest.raises(ValueError):
        parse_iso("not-a-timestamp")


# ---------------------------------------------------------------------------
# DB integration: resolution, replay, rounding, VOID, real mode, concurrency, timing
# ---------------------------------------------------------------------------

FIXED_NOW = "2026-12-20T10:00:00.000Z"
FUTURE_CLOSE = "2030-01-01T00:00:00Z"
PAYOUT_SUMMARY_KEYS = {
    "distribution_mode",
    "fee_bps",
    "payout_job_count",
    "distributed_tx_count",
    "pending_job_count",
    "total_entitled_zatoshi",
    "total_distributed_zatoshi",
    "rounding_dust_zatoshi",
}


async def _new_market_db(
    tmp_path: Path,
    *,
    market_id: str = "db-market",
    mode: str = "simulated",
    db_name: str | None = None,
):
    db_path = tmp_path / (db_name or f"{market_id}-{mode}.db")
    await init_db(db_path)
    conn = await connect(db_path)
    closes_at = "2030-01-01T00:00:00Z"
    if mode == "simulated":
        client = MockZcashClient("testnet")
        req = CreateMarketRequest.model_validate(
            {"id": market_id, "question": "DB test market?", "closes_at": closes_at}
        )
    else:
        address = FIXTURE_MARKET_ADDRESSES["zec-above-100-2026"]
        client = RealZcashClient("testnet", market_addresses={market_id: address})
        req = CreateMarketRequest.model_validate(
            {
                "id": market_id,
                "question": "DB real test market?",
                "closes_at": closes_at,
                "shielded_address": address,
            }
        )
    await create_market(conn, req, mode, client, now=FIXED_NOW)
    return db_path, conn, client


async def _deposit_fixture_via_service(conn, market_id: str, *, mode: str = "simulated") -> None:
    source = "live" if mode == "real" else "simulated"
    fixture = [
        ("tx-1", "YES", 50_000_000, FIXTURE_PAYOUT_ADDRESSES["A"]),
        ("tx-2", "YES", 75_000_000, FIXTURE_PAYOUT_ADDRESSES["B"]),
        ("tx-3", "YES", 25_000_000, FIXTURE_PAYOUT_ADDRESSES["A"]),
        ("tx-4", "NO", 40_000_000, FIXTURE_PAYOUT_ADDRESSES["C"]),
        ("tx-5", "NO", 20_000_000, FIXTURE_PAYOUT_ADDRESSES["D"]),
    ]
    for txid, side, amount, payout_addr in fixture:
        await ingest_bet(
            conn,
            txid=txid,
            market_id=market_id,
            side=side,
            amount_zats=amount,
            payout_addr=payout_addr,
            source=source,
            mode=mode,
            now=FIXED_NOW,
        )


def test_db_fixture_resolution_persists_entitlements_and_payouts(tmp_path: Path) -> None:
    async def scenario() -> None:
        db_path, conn, client = await _new_market_db(tmp_path, market_id="zec-above-100-2026")
        try:
            await _deposit_fixture_via_service(conn, "zec-above-100-2026")

            result = await resolve_market(
                conn, "zec-above-100-2026", "YES", "simulated", now=FIXED_NOW
            )
            assert result["market"]["status"] == "RESOLVED"
            assert result["market"]["outcome"] == "YES"
            assert result["market"]["accepting_bets"] is False
            assert result["payout_summary"] == {
                "distribution_mode": "simulated",
                "fee_bps": 0,
                "payout_job_count": 2,
                "distributed_tx_count": 2,
                "pending_job_count": 0,
                "total_entitled_zatoshi": 210_000_000,
                "total_distributed_zatoshi": 210_000_000,
                "rounding_dust_zatoshi": 0,
            }
            assert set(result["payout_summary"].keys()) == PAYOUT_SUMMARY_KEYS

            cursor = await conn.execute("SELECT txid, entitlement_zats FROM bets ORDER BY id")
            entitlements = {row["txid"]: row["entitlement_zats"] for row in await cursor.fetchall()}
            await cursor.close()
            assert entitlements == {
                "tx-1": 70_000_000,
                "tx-2": 105_000_000,
                "tx-3": 35_000_000,
                "tx-4": 0,
                "tx-5": 0,
            }

            cursor = await conn.execute(
                "SELECT payout_addr, amount_zats, status, payout_txid, settled_at "
                "FROM payouts ORDER BY payout_addr"
            )
            payouts = await cursor.fetchall()
            await cursor.close()
            assert len(payouts) == 2
            assert {row["payout_addr"] for row in payouts} == {
                FIXTURE_PAYOUT_ADDRESSES["A"],
                FIXTURE_PAYOUT_ADDRESSES["B"],
            }
            for row in payouts:
                assert row["amount_zats"] == 105_000_000
                assert row["status"] == "SIMULATED_PAID"
                assert row["payout_txid"].startswith("sim-payout-zec-above-100-2026-")
                assert row["settled_at"] == FIXED_NOW

            with pytest.raises(AppError) as exc_info:
                await resolve_market(conn, "zec-above-100-2026", "YES", "simulated", now=FIXED_NOW)
            assert exc_info.value.status_code == 409
            assert exc_info.value.code == "MARKET_ALREADY_RESOLVED"
            cursor = await conn.execute("SELECT COUNT(*) AS n FROM payouts")
            assert (await cursor.fetchone())["n"] == 2
            await cursor.close()

            public_summary = await get_public_payout_summary(conn, "zec-above-100-2026")
            assert public_summary["market_id"] == "zec-above-100-2026"
            assert public_summary["status"] == "RESOLVED"
            assert public_summary["outcome"] == "YES"
            assert public_summary["payout_summary"] == result["payout_summary"]
            assert set(public_summary.keys()) == {"market_id", "status", "outcome", "payout_summary"}
            assert len(public_summary["payout_summary"]) == 8

            queue = await get_admin_payout_queue(conn, "zec-above-100-2026")
            assert queue["status"] == "RESOLVED"
            assert queue["backend_status"] == "ok"
            assert len(queue["payouts"]) == 2
            assert {p["payout_addr"] for p in queue["payouts"]} == {
                FIXTURE_PAYOUT_ADDRESSES["A"],
                FIXTURE_PAYOUT_ADDRESSES["B"],
            }
            assert {p["amount_zatoshi"] for p in queue["payouts"]} == {105_000_000}
        finally:
            await conn.close()

    asyncio.run(scenario())


def test_db_rounding_and_void_resolution(tmp_path: Path) -> None:
    async def scenario() -> None:
        # Rounding example
        db_path, conn, _ = await _new_market_db(tmp_path, market_id="rounding-db-market")
        try:
            for txid, side, amount, label in [
                ("r-1", "YES", 200_000_000, "A"),
                ("r-2", "YES", 100_000_000, "B"),
                ("r-3", "NO", 100_000_000, "C"),
            ]:
                await ingest_bet(
                    conn,
                    txid=txid,
                    market_id="rounding-db-market",
                    side=side,
                    amount_zats=amount,
                    payout_addr=FIXTURE_PAYOUT_ADDRESSES[label],
                    source="simulated",
                    mode="simulated",
                    now=FIXED_NOW,
                )
            result = await resolve_market(conn, "rounding-db-market", "YES", "simulated", now=FIXED_NOW)
            summary = result["payout_summary"]
            assert summary["rounding_dust_zatoshi"] == 1
            assert summary["total_entitled_zatoshi"] == 399_999_999
            assert summary["total_distributed_zatoshi"] == 399_999_999
            assert summary["payout_job_count"] == 2
            queue = await get_admin_payout_queue(conn, "rounding-db-market")
            assert {p["payout_addr"]: p["amount_zatoshi"] for p in queue["payouts"]} == {
                FIXTURE_PAYOUT_ADDRESSES["A"]: 266_666_666,
                FIXTURE_PAYOUT_ADDRESSES["B"]: 133_333_333,
            }
        finally:
            await conn.close()

        # Empty market -> VOID with zero payouts
        _, empty_conn, _ = await _new_market_db(tmp_path, market_id="empty-db-market")
        try:
            empty = await resolve_market(empty_conn, "empty-db-market", "NO", "simulated", now=FIXED_NOW)
            assert empty["market"]["status"] == "VOID"
            assert empty["market"]["outcome"] is None
            assert empty["payout_summary"] == {
                "distribution_mode": "simulated",
                "fee_bps": 0,
                "payout_job_count": 0,
                "distributed_tx_count": 0,
                "pending_job_count": 0,
                "total_entitled_zatoshi": 0,
                "total_distributed_zatoshi": 0,
                "rounding_dust_zatoshi": 0,
            }
            assert (await get_admin_payout_queue(empty_conn, "empty-db-market"))["payouts"] == []
        finally:
            await empty_conn.close()

        # One-sided market, declared winning side has zero bets -> VOID refunds
        _, void_conn, _ = await _new_market_db(tmp_path, market_id="one-sided-db-market")
        try:
            for txid, label, amount in [("v-1", "C", 40_000_000), ("v-2", "D", 60_000_000)]:
                await ingest_bet(
                    void_conn,
                    txid=txid,
                    market_id="one-sided-db-market",
                    side="NO",
                    amount_zats=amount,
                    payout_addr=FIXTURE_PAYOUT_ADDRESSES[label],
                    source="simulated",
                    mode="simulated",
                    now=FIXED_NOW,
                )
            void = await resolve_market(
                void_conn, "one-sided-db-market", "YES", "simulated", now=FIXED_NOW
            )
            assert void["market"]["status"] == "VOID"
            assert void["market"]["outcome"] is None
            assert void["payout_summary"]["payout_job_count"] == 2
            assert void["payout_summary"]["total_distributed_zatoshi"] == 100_000_000
            queue = await get_admin_payout_queue(void_conn, "one-sided-db-market")
            assert {p["payout_addr"]: p["amount_zatoshi"] for p in queue["payouts"]} == {
                FIXTURE_PAYOUT_ADDRESSES["C"]: 40_000_000,
                FIXTURE_PAYOUT_ADDRESSES["D"]: 60_000_000,
            }
        finally:
            await void_conn.close()

    asyncio.run(scenario())


def test_db_real_mode_resolution_leaves_jobs_pending(tmp_path: Path) -> None:
    async def scenario() -> None:
        _, conn, _ = await _new_market_db(tmp_path, market_id="real-db-market", mode="real")
        try:
            await ingest_bet(
                conn,
                txid="real-db-tx-1",
                market_id="real-db-market",
                side="YES",
                amount_zats=75_000_000,
                payout_addr=FIXTURE_PAYOUT_ADDRESSES["A"],
                source="live",
                mode="real",
                now=FIXED_NOW,
            )
            result = await resolve_market(conn, "real-db-market", "YES", "real", now=FIXED_NOW)
            assert result["payout_summary"] == {
                "distribution_mode": "pending_real",
                "fee_bps": 0,
                "payout_job_count": 1,
                "distributed_tx_count": 0,
                "pending_job_count": 1,
                "total_entitled_zatoshi": 75_000_000,
                "total_distributed_zatoshi": 0,
                "rounding_dust_zatoshi": 0,
            }
            queue = await get_admin_payout_queue(conn, "real-db-market", backend_status="not_implemented")
            assert queue["backend_status"] == "not_implemented"
            assert len(queue["payouts"]) == 1
            payout = queue["payouts"][0]
            assert payout["status"] == "PENDING"
            assert payout["payout_txid"] is None
            assert payout["settled_at"] is None
            assert payout["amount_zatoshi"] == 75_000_000
        finally:
            await conn.close()

    asyncio.run(scenario())


def test_concurrent_deposits_and_duplicate_txid_are_idempotent(tmp_path: Path) -> None:
    async def scenario() -> None:
        db_path, setup_conn, _ = await _new_market_db(tmp_path, market_id="concurrent-db-market")
        try:
            # Each deposit uses its own connection, like separate API requests.
            async def deposit(txid: str, amount: int, side: str = "YES"):
                conn = await connect(db_path)
                try:
                    return await ingest_bet(
                        conn,
                        txid=txid,
                        market_id="concurrent-db-market",
                        side=side,
                        amount_zats=amount,
                        payout_addr=FIXTURE_PAYOUT_ADDRESSES["A"]
                        if side == "YES"
                        else FIXTURE_PAYOUT_ADDRESSES["C"],
                        source="simulated",
                        mode="simulated",
                        now=FIXED_NOW,
                    )
                finally:
                    await conn.close()

            distinct = await asyncio.gather(
                *[deposit(f"concurrent-tx-{i}", 1_000_000, "YES" if i % 2 == 0 else "NO") for i in range(8)]
            )
            assert all(result.accepted and not result.duplicate for result in distinct)

            duplicate_attempts = await asyncio.gather(
                *[deposit("duplicate-tx", 5_000_000) for _ in range(5)]
            )
            assert all(result.accepted for result in duplicate_attempts)
            assert sum(1 for result in duplicate_attempts if not result.duplicate) == 1
            assert sum(1 for result in duplicate_attempts if result.duplicate) == 4

            cursor = await setup_conn.execute(
                "SELECT COUNT(*) AS n, COALESCE(SUM(amount_zats), 0) AS total FROM bets"
            )
            stats = await cursor.fetchone()
            await cursor.close()
            assert stats["n"] == 9
            assert stats["total"] == 13_000_000
            cursor = await setup_conn.execute(
                "SELECT yes_pool_zats, no_pool_zats FROM markets WHERE id = 'concurrent-db-market'"
            )
            pools = await cursor.fetchone()
            await cursor.close()
            assert pools["yes_pool_zats"] + pools["no_pool_zats"] == 13_000_000
        finally:
            await setup_conn.close()

    asyncio.run(scenario())


def test_deposit_racing_resolution_keeps_invariants(tmp_path: Path) -> None:
    async def scenario() -> None:
        for iteration in range(3):
            market_id = f"race-db-market-{iteration}"
            db_path, setup_conn, _ = await _new_market_db(
                tmp_path, market_id=market_id, db_name=f"race-{iteration}.db"
            )
            await setup_conn.close()

            async def deposit():
                conn = await connect(db_path)
                try:
                    return (
                        "deposit",
                        await ingest_bet(
                            conn,
                            txid=f"race-tx-{iteration}",
                            market_id=market_id,
                            side="YES",
                            amount_zats=10_000_000,
                            payout_addr=FIXTURE_PAYOUT_ADDRESSES["A"],
                            source="simulated",
                            mode="simulated",
                            now=FIXED_NOW,
                        ),
                    )
                except AppError as exc:
                    return ("deposit_error", exc.code)
                finally:
                    await conn.close()

            async def resolve():
                await asyncio.sleep(0)
                conn = await connect(db_path)
                try:
                    return (
                        "resolve",
                        await resolve_market(conn, market_id, "YES", "simulated", now=FIXED_NOW),
                    )
                finally:
                    await conn.close()

            results = await asyncio.gather(deposit(), resolve())
            deposit_kind, deposit_result = results[0]
            resolve_kind, resolve_result = results[1]
            assert resolve_kind == "resolve"
            assert resolve_result["market"]["status"] in {"RESOLVED", "VOID"}

            if deposit_kind == "deposit_error":
                assert deposit_result == "MARKET_NOT_ACCEPTING_BETS"
            else:
                assert deposit_result.accepted is True

            conn = await connect(db_path)
            try:
                cursor = await conn.execute(
                    "SELECT id, entitlement_zats FROM bets WHERE market_id = ?", (market_id,)
                )
                bets = await cursor.fetchall()
                await cursor.close()
                cursor = await conn.execute(
                    "SELECT status, outcome, yes_pool_zats, no_pool_zats, rounding_dust_zats "
                    "FROM markets WHERE id = ?",
                    (market_id,),
                )
                market_row = await cursor.fetchone()
                await cursor.close()
                cursor = await conn.execute(
                    "SELECT COUNT(*) AS n, COALESCE(SUM(amount_zats), 0) AS total "
                    "FROM payouts WHERE market_id = ?",
                    (market_id,),
                )
                payout_stats = await cursor.fetchone()
                await cursor.close()

                accepted_count = len(bets)
                if deposit_kind == "deposit":
                    assert accepted_count == 1
                else:
                    assert accepted_count == 0
                for row in bets:
                    assert row["entitlement_zats"] is not None, "accepted bet missing entitlement"
                total_pool = market_row["yes_pool_zats"] + market_row["no_pool_zats"]
                assert total_pool == accepted_count * 10_000_000
                assert payout_stats["total"] + market_row["rounding_dust_zats"] == total_pool
                if accepted_count == 0:
                    assert market_row["status"] == "VOID"
                    assert market_row["outcome"] is None
                    assert payout_stats["n"] == 0
                else:
                    assert market_row["status"] == "RESOLVED"
                    assert market_row["outcome"] == "YES"
                    assert payout_stats["n"] == 1
                    assert payout_stats["total"] == 10_000_000
                    assert market_row["rounding_dust_zats"] == 0
            finally:
                await conn.close()

    asyncio.run(scenario())


def test_timed_100_bet_resolution_under_one_second(tmp_path: Path) -> None:
    async def scenario() -> None:
        market_id = "hundred-bet-market"
        _, conn, _ = await _new_market_db(tmp_path, market_id=market_id)
        try:
            labels = ["A", "B", "C", "D"]
            for i in range(100):
                side = "YES" if i % 2 == 0 else "NO"
                await ingest_bet(
                    conn,
                    txid=f"bulk-tx-{i:03d}",
                    market_id=market_id,
                    side=side,
                    amount_zats=1_000_000 + i,
                    payout_addr=FIXTURE_PAYOUT_ADDRESSES[labels[i % 4]],
                    source="simulated",
                    mode="simulated",
                    now=FIXED_NOW,
                )
            cursor = await conn.execute(
                "SELECT COUNT(*) AS n, SUM(amount_zats) AS total FROM bets WHERE market_id = ?",
                (market_id,),
            )
            stats = await cursor.fetchone()
            await cursor.close()
            assert stats["n"] == 100

            started = time.perf_counter()
            result = await resolve_market(conn, market_id, "YES", "simulated", now=FIXED_NOW)
            elapsed = time.perf_counter() - started
            assert elapsed < 1.0, f"100-bet resolution took {elapsed:.3f}s (must be < 1.0s)"
            assert result["market"]["status"] == "RESOLVED"
            assert result["market"]["outcome"] == "YES"
            summary = result["payout_summary"]
            assert summary["total_entitled_zatoshi"] + summary["rounding_dust_zatoshi"] == stats["total"]
            assert summary["payout_job_count"] <= 4
            assert summary["distributed_tx_count"] == summary["payout_job_count"]
            print(f"\nG1 timed 100-bet resolution: {elapsed:.3f}s (limit < 1.0s)")
        finally:
            await conn.close()

    asyncio.run(scenario())
