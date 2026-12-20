"""Atomic market resolution, payout summaries, and the token-gated admin payout queue."""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any

import aiosqlite

from app.db import write_tx
from app.models import AppError, PayoutSummary
from app.services.pool import compute_payout_plan, parse_iso, public_market, utc_now_iso


def _now_dt(now: str | datetime | None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    return parse_iso(now)


async def _fetch_market(conn: aiosqlite.Connection, market_id: str) -> aiosqlite.Row | None:
    cursor = await conn.execute("SELECT * FROM markets WHERE id = ?", (market_id,))
    row = await cursor.fetchone()
    await cursor.close()
    return row


async def payout_summary(
    conn: aiosqlite.Connection, market_row: aiosqlite.Row
) -> dict[str, Any] | None:
    """Return the eight-field anonymized payout summary, or None while the market is OPEN."""

    if market_row["status"] == "OPEN":
        return None
    cursor = await conn.execute(
        """
        SELECT
            COUNT(*) AS payout_job_count,
            COALESCE(SUM(CASE WHEN status IN ('SIMULATED_PAID', 'PAID') THEN 1 ELSE 0 END), 0) AS distributed_tx_count,
            COALESCE(SUM(CASE WHEN status = 'PENDING' THEN 1 ELSE 0 END), 0) AS pending_job_count,
            COALESCE(SUM(amount_zats), 0) AS total_entitled_zats,
            COALESCE(SUM(CASE WHEN status IN ('SIMULATED_PAID', 'PAID') THEN amount_zats ELSE 0 END), 0) AS total_distributed_zats
        FROM payouts
        WHERE market_id = ?
        """,
        (market_row["id"],),
    )
    row = await cursor.fetchone()
    await cursor.close()
    assert row is not None
    summary = PayoutSummary(
        distribution_mode=market_row["distribution_mode"],
        fee_bps=market_row["fee_bps"],
        payout_job_count=row["payout_job_count"],
        distributed_tx_count=row["distributed_tx_count"],
        pending_job_count=row["pending_job_count"],
        total_entitled_zatoshi=row["total_entitled_zats"],
        total_distributed_zatoshi=row["total_distributed_zats"],
        rounding_dust_zatoshi=market_row["rounding_dust_zats"],
    )
    return summary.model_dump()


async def resolve_market(
    conn: aiosqlite.Connection,
    market_id: str,
    outcome: str,
    mode: str,
    now: str | datetime | None = None,
) -> dict[str, Any]:
    """Resolve an OPEN market once, atomically recording entitlements and payout rows."""

    if outcome not in ("YES", "NO"):
        raise AppError(422, "INVALID_OUTCOME", "outcome must be YES or NO")
    if mode not in ("simulated", "real"):
        raise ValueError("mode must be 'simulated' or 'real'")
    now_dt = _now_dt(now)
    now_iso = utc_now_iso(now_dt)

    try:
        async with write_tx(conn):
            market = await _fetch_market(conn, market_id)
            if market is None:
                raise AppError(404, "MARKET_NOT_FOUND", "Market not found")
            if market["status"] != "OPEN":
                raise AppError(409, "MARKET_ALREADY_RESOLVED", "Market is already resolved")

            cursor = await conn.execute(
                "SELECT id, payout_addr, side, amount_zats FROM bets WHERE market_id = ? ORDER BY id",
                (market_id,),
            )
            bets = await cursor.fetchall()
            await cursor.close()
            try:
                plan = compute_payout_plan(market, bets, outcome, mode)
            except ValueError:
                raise AppError(500, "INTERNAL_ERROR", "Market accounting state is inconsistent") from None

            for bet_id, entitlement in plan.entitlements.items():
                cursor = await conn.execute(
                    "UPDATE bets SET entitlement_zats = ? WHERE id = ? AND market_id = ?",
                    (entitlement, bet_id, market_id),
                )
                if cursor.rowcount != 1:
                    await cursor.close()
                    raise AppError(500, "INTERNAL_ERROR", "Market accounting state is inconsistent")
                await cursor.close()

            for payout_addr, amount_zats in plan.jobs:
                if mode == "simulated":
                    status = "SIMULATED_PAID"
                    payout_txid: str | None = f"sim-payout-{market_id}-{uuid.uuid4().hex}"
                    settled_at: str | None = now_iso
                else:
                    status = "PENDING"
                    payout_txid = None
                    settled_at = None
                await conn.execute(
                    "INSERT INTO payouts (market_id, payout_addr, amount_zats, status, payout_txid, created_at, settled_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (market_id, payout_addr, amount_zats, status, payout_txid, now_iso, settled_at),
                )

            # Update the market last: DB triggers keep resolved markets and their bets immutable.
            cursor = await conn.execute(
                "UPDATE markets SET status = ?, outcome = ?, rounding_dust_zats = ?, "
                "distribution_mode = ?, resolved_at = ? WHERE id = ? AND status = 'OPEN'",
                (
                    plan.status,
                    plan.outcome,
                    plan.rounding_dust_zats,
                    plan.distribution_mode,
                    now_iso,
                    market_id,
                ),
            )
            if cursor.rowcount != 1:
                await cursor.close()
                raise AppError(409, "MARKET_ALREADY_RESOLVED", "Market is already resolved")
            await cursor.close()

            updated = await _fetch_market(conn, market_id)
            assert updated is not None
            summary = await payout_summary(conn, updated)
            assert summary is not None
            result = {
                "market": public_market(updated, now=now_dt),
                "payout_summary": summary,
            }
    except sqlite3.IntegrityError as exc:
        if "already_resolved" in str(exc):
            raise AppError(409, "MARKET_ALREADY_RESOLVED", "Market is already resolved") from None
        raise

    return result


async def list_pending_payouts(conn: aiosqlite.Connection) -> list[dict[str, Any]]:
    """Return real-mode PENDING payout jobs for the background payout worker."""

    cursor = await conn.execute(
        "SELECT p.id, p.market_id, p.payout_addr, p.amount_zats, p.created_at "
        "FROM payouts p JOIN markets m ON m.id = p.market_id "
        "WHERE p.status = 'PENDING' AND m.mode = 'real' ORDER BY p.id ASC"
    )
    rows = await cursor.fetchall()
    await cursor.close()
    return [
        {
            "id": row["id"],
            "market_id": row["market_id"],
            "payout_addr": row["payout_addr"],
            "amount_zatoshi": row["amount_zats"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]


async def mark_payout_paid(
    conn: aiosqlite.Connection,
    payout_id: int,
    payout_txid: str,
    now: str | datetime | None = None,
) -> dict[str, Any]:
    """Atomically mark one PENDING real payout as PAID with its broadcast txid."""

    if isinstance(payout_id, bool) or not isinstance(payout_id, int) or payout_id < 1:
        raise ValueError("payout_id must be a positive integer")
    if not isinstance(payout_txid, str) or not payout_txid.strip() or len(payout_txid) > 128:
        raise ValueError("payout_txid must be a non-empty string up to 128 characters")
    now_iso = utc_now_iso(_now_dt(now))
    async with write_tx(conn):
        cursor = await conn.execute(
            "UPDATE payouts SET status = 'PAID', payout_txid = ?, settled_at = ? "
            "WHERE id = ? AND status = 'PENDING'",
            (payout_txid, now_iso, payout_id),
        )
        if cursor.rowcount != 1:
            await cursor.close()
            raise AppError(409, "PAYOUT_NOT_PENDING", "Payout is not pending")
        await cursor.close()
    cursor = await conn.execute(
        "SELECT id, market_id, payout_addr, amount_zats, status, payout_txid, created_at, settled_at "
        "FROM payouts WHERE id = ?",
        (payout_id,),
    )
    row = await cursor.fetchone()
    await cursor.close()
    assert row is not None
    return {
        "id": row["id"],
        "market_id": row["market_id"],
        "payout_addr": row["payout_addr"],
        "amount_zatoshi": row["amount_zats"],
        "status": row["status"],
        "payout_txid": row["payout_txid"],
        "created_at": row["created_at"],
        "settled_at": row["settled_at"],
    }


async def get_public_payout_summary(conn: aiosqlite.Connection, market_id: str) -> dict[str, Any]:
    """Public payout summary: 200 with payout_summary=null while OPEN; 404 if unknown."""

    market = await _fetch_market(conn, market_id)
    if market is None:
        raise AppError(404, "MARKET_NOT_FOUND", "Market not found")
    return {
        "market_id": market["id"],
        "status": market["status"],
        "outcome": market["outcome"],
        "payout_summary": await payout_summary(conn, market),
    }


async def get_admin_payout_queue(
    conn: aiosqlite.Connection,
    market_id: str,
    backend_status: str = "ok",
) -> dict[str, Any]:
    """Token-gated admin view: full payout queue including payout addresses and synthetic txids."""

    market = await _fetch_market(conn, market_id)
    if market is None:
        raise AppError(404, "MARKET_NOT_FOUND", "Market not found")
    if market["status"] == "OPEN":
        raise AppError(409, "MARKET_NOT_RESOLVED", "Market is not resolved")

    cursor = await conn.execute(
        "SELECT id, payout_addr, amount_zats, status, payout_txid, created_at, settled_at "
        "FROM payouts WHERE market_id = ? ORDER BY payout_addr ASC, id ASC",
        (market_id,),
    )
    rows = await cursor.fetchall()
    await cursor.close()
    payouts = [
        {
            "id": row["id"],
            "payout_addr": row["payout_addr"],
            "amount_zatoshi": row["amount_zats"],
            "status": row["status"],
            "payout_txid": row["payout_txid"],
            "created_at": row["created_at"],
            "settled_at": row["settled_at"],
        }
        for row in rows
    ]
    summary = await payout_summary(conn, market)
    assert summary is not None
    return {
        "market_id": market["id"],
        "status": market["status"],
        "outcome": market["outcome"],
        "distribution_mode": market["distribution_mode"],
        "backend_status": backend_status,
        "payout_summary": summary,
        "payouts": payouts,
    }
