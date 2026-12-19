"""Idempotent deposit ingestion for live-normalized and simulated memo deposits."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import aiosqlite

from app.db import write_tx
from app.models import AppError, IngestRequest, SimulateBetRequest
from app.services.pool import parse_iso, public_market, utc_now_iso
from app.zcash_client import MockZcashClient, ZcashClient


@dataclass(frozen=True)
class IngestResult:
    accepted: bool
    duplicate: bool
    pending: bool
    market: dict[str, Any] | None = None


def _now_dt(now: str | datetime | None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    return parse_iso(now)


async def _fetch_market(conn: aiosqlite.Connection, market_id: str) -> aiosqlite.Row | None:
    cursor = await conn.execute("SELECT * FROM markets WHERE id = ?", (market_id,))
    row = await cursor.fetchone()
    await cursor.close()
    return row


def _validate_deposit_args(
    *,
    txid: Any,
    market_id: Any,
    side: Any,
    amount_zats: Any,
    payout_addr: Any,
    source: Any,
    mode: Any,
) -> None:
    if not isinstance(txid, str) or not txid.strip() or len(txid) > 128:
        raise AppError(422, "INVALID_REQUEST", "txid must be a non-empty string up to 128 characters")
    if not isinstance(market_id, str) or not market_id.strip():
        raise AppError(422, "INVALID_REQUEST", "market_id must be a non-empty string")
    if side not in ("YES", "NO"):
        raise AppError(422, "INVALID_SIDE", "side must be YES or NO")
    if isinstance(amount_zats, bool) or not isinstance(amount_zats, int) or amount_zats <= 0:
        raise AppError(422, "INVALID_AMOUNT", "amount_zats must be a positive integer")
    if not isinstance(payout_addr, str) or not payout_addr.strip():
        raise AppError(422, "INVALID_PAYOUT_ADDRESS", "payout_addr must be a non-empty string")
    if source not in ("simulated", "live"):
        raise AppError(422, "INVALID_REQUEST", "source must be 'simulated' or 'live'")
    if mode not in ("simulated", "real"):
        raise ValueError("mode must be 'simulated' or 'real'")


async def ingest_bet(
    conn: aiosqlite.Connection,
    *,
    txid: str,
    market_id: str,
    side: str,
    amount_zats: int,
    payout_addr: str,
    source: str,
    mode: str,
    now: str | datetime | None = None,
) -> IngestResult:
    """Atomically insert one deposit and update exactly one pool; duplicate txid is a no-op."""

    _validate_deposit_args(
        txid=txid,
        market_id=market_id,
        side=side,
        amount_zats=amount_zats,
        payout_addr=payout_addr,
        source=source,
        mode=mode,
    )
    expected_source = "simulated" if mode == "simulated" else "live"
    if source != expected_source:
        raise AppError(409, "MARKET_MODE_MISMATCH", "Deposit source does not match the active mode")

    now_dt = _now_dt(now)
    now_iso = utc_now_iso(now_dt)

    try:
        async with write_tx(conn):
            market = await _fetch_market(conn, market_id)
            if market is None:
                raise AppError(404, "MARKET_NOT_FOUND", "Market not found")
            if market["mode"] != mode:
                raise AppError(409, "MARKET_MODE_MISMATCH", "Market mode does not match the active mode")
            if market["status"] != "OPEN" or parse_iso(market["closes_at"]) <= now_dt:
                raise AppError(409, "MARKET_NOT_ACCEPTING_BETS", "Market is not accepting bets")

            cursor = await conn.execute("SELECT 1 FROM bets WHERE txid = ?", (txid,))
            exists = await cursor.fetchone()
            await cursor.close()
            if exists is not None:
                return IngestResult(
                    accepted=True,
                    duplicate=True,
                    pending=False,
                    market=public_market(market, now=now_dt),
                )

            await conn.execute(
                "INSERT INTO bets (txid, market_id, side, amount_zats, payout_addr, source, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (txid, market_id, side, amount_zats, payout_addr, source, now_iso),
            )
            pool_column = "yes_pool_zats" if side == "YES" else "no_pool_zats"
            cursor = await conn.execute(
                f"UPDATE markets SET {pool_column} = {pool_column} + ? WHERE id = ? AND status = 'OPEN'",
                (amount_zats, market_id),
            )
            if cursor.rowcount != 1:
                await cursor.close()
                raise AppError(409, "MARKET_NOT_ACCEPTING_BETS", "Market is not accepting bets")
            await cursor.close()

            updated = await _fetch_market(conn, market_id)
            assert updated is not None
            result = IngestResult(
                accepted=True,
                duplicate=False,
                pending=False,
                market=public_market(updated, now=now_dt),
            )
    except sqlite3.IntegrityError as exc:
        message = str(exc)
        if "UNIQUE constraint failed: bets.txid" in message:
            market = await _fetch_market(conn, market_id)
            if market is not None:
                return IngestResult(
                    accepted=True,
                    duplicate=True,
                    pending=False,
                    market=public_market(market, now=now_dt),
                )
            raise AppError(404, "MARKET_NOT_FOUND", "Market not found") from None
        if "source_mode_mismatch" in message:
            raise AppError(409, "MARKET_MODE_MISMATCH", "Deposit source does not match market mode") from None
        if "market_not_open" in message or "market_already_resolved" in message:
            raise AppError(409, "MARKET_NOT_ACCEPTING_BETS", "Market is not accepting bets") from None
        raise AppError(422, "INVALID_REQUEST", "Deposit could not be recorded") from None

    return result


async def ingest_request(
    conn: aiosqlite.Connection,
    body: IngestRequest,
    client: ZcashClient,
    *,
    mode: str,
    min_confirmations: int,
    now: str | datetime | None = None,
) -> IngestResult:
    """Handle a normalized live-webhook/poller request (token/auth handled by the route)."""

    if mode not in ("simulated", "real"):
        raise ValueError("mode must be 'simulated' or 'real'")
    if isinstance(min_confirmations, bool) or not isinstance(min_confirmations, int) or min_confirmations < 1:
        raise ValueError("min_confirmations must be a positive integer")

    payload = client.parse_memo(body.memo)  # MemoError -> 422 handled by the API layer
    if body.confirmations < min_confirmations:
        return IngestResult(accepted=False, duplicate=False, pending=True, market=None)

    source = "live" if mode == "real" else "simulated"
    return await ingest_bet(
        conn,
        txid=body.txid,
        market_id=payload.market_id,
        side=payload.side,
        amount_zats=body.amount_zatoshi,
        payout_addr=payload.payout_addr,
        source=source,
        mode=mode,
        now=now,
    )


async def ingest_simulated_bet(
    conn: aiosqlite.Connection,
    req: SimulateBetRequest,
    client: MockZcashClient,
    *,
    min_confirmations: int = 1,
    now: str | datetime | None = None,
) -> IngestResult:
    """Create one synthetic confirmed deposit through MockZcashClient and shared ingestion."""

    deposit = client.create_simulated_deposit(
        market_id=req.market_id,
        side=req.side,
        amount_zats=req.amount_zatoshi,
        payout_addr=req.payout_addr,
        min_confirmations=min_confirmations,
    )
    return await ingest_bet(
        conn,
        txid=deposit.txid,
        market_id=req.market_id,
        side=req.side,
        amount_zats=req.amount_zatoshi,
        payout_addr=req.payout_addr,
        source="simulated",
        mode="simulated",
        now=now,
    )
