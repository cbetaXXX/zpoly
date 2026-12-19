"""Market read/create/seed services with public allowlists."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from typing import Any

import aiosqlite
from pydantic import ValidationError

from app.db import write_tx
from app.models import (
    DEFAULT_RECENT_BETS_LIMIT,
    DEMO_MARKETS,
    AppError,
    CreateMarketRequest,
)
from app.services.pool import parse_iso, public_market, utc_now_iso
from app.zcash_client import ZcashBackendUnavailable, ZcashClient


def _now_dt(now: str | datetime | None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    return parse_iso(now)


async def _fetch_market(conn: aiosqlite.Connection, market_id: str) -> aiosqlite.Row | None:
    cursor = await conn.execute("SELECT * FROM markets WHERE id = ?", (market_id,))
    row = await cursor.fetchone()
    await cursor.close()
    return row


async def list_markets(
    conn: aiosqlite.Connection,
    mode: str | None = None,
    now: str | datetime | None = None,
) -> list[dict[str, Any]]:
    """List markets as public allowlisted objects (OPEN first, newest first)."""

    now_dt = _now_dt(now)
    order = "ORDER BY CASE status WHEN 'OPEN' THEN 0 ELSE 1 END, created_at DESC, id ASC"
    if mode is None:
        cursor = await conn.execute(f"SELECT * FROM markets {order}")
    else:
        cursor = await conn.execute(f"SELECT * FROM markets WHERE mode = ? {order}", (mode,))
    rows = await cursor.fetchall()
    await cursor.close()
    return [public_market(row, now=now_dt) for row in rows]


async def get_market_detail(
    conn: aiosqlite.Connection,
    market_id: str,
    now: str | datetime | None = None,
    recent_limit: int | None = None,
) -> dict[str, Any]:
    """Return one public market plus its capped, allowlisted recent-bets tape."""

    limit = DEFAULT_RECENT_BETS_LIMIT if recent_limit is None else recent_limit
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
        raise ValueError("recent_limit must be a positive integer")
    now_dt = _now_dt(now)
    row = await _fetch_market(conn, market_id)
    if row is None:
        raise AppError(404, "MARKET_NOT_FOUND", "Market not found")
    cursor = await conn.execute(
        "SELECT side, amount_zats, created_at FROM bets "
        "WHERE market_id = ? ORDER BY created_at DESC, id DESC LIMIT ?",
        (market_id, limit),
    )
    recent_rows = await cursor.fetchall()
    await cursor.close()
    recent_bets = [
        {
            "side": recent["side"],
            "amount_zatoshi": recent["amount_zats"],
            "created_at": recent["created_at"],
        }
        for recent in recent_rows
    ]
    return {"market": public_market(row, now=now_dt), "recent_bets": recent_bets}


async def create_market(
    conn: aiosqlite.Connection,
    req: CreateMarketRequest,
    mode: str,
    client: ZcashClient,
    now: str | datetime | None = None,
    ignore_existing: bool = False,
) -> dict[str, Any]:
    """Create one OPEN market; optionally return an existing market unchanged (seed path)."""

    if mode not in ("simulated", "real"):
        raise ValueError("mode must be 'simulated' or 'real'")
    now_dt = _now_dt(now)
    now_iso = utc_now_iso(now_dt)
    closes_at = req.closes_at.astimezone(timezone.utc)
    if closes_at <= now_dt:
        raise AppError(422, "INVALID_REQUEST", "closes_at must be in the future")

    shielded_address = req.shielded_address
    if shielded_address is None:
        try:
            shielded_address = client.get_market_address(req.id)
        except (ZcashBackendUnavailable, ValueError):
            raise AppError(
                422, "INVALID_REQUEST", "shielded_address is required for this adapter"
            ) from None
    if not isinstance(shielded_address, str) or not client.validate_shielded_address(shielded_address):
        raise AppError(
            422, "INVALID_REQUEST", "shielded_address must be a valid shielded address for the configured network"
        )

    existing = await _fetch_market(conn, req.id)
    if existing is not None:
        if ignore_existing:
            return public_market(existing, now=now_dt)
        raise AppError(409, "MARKET_EXISTS", "Market already exists")

    try:
        async with write_tx(conn):
            await conn.execute(
                "INSERT INTO markets (id, question, description, shielded_address, mode, closes_at, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    req.id,
                    req.question,
                    req.description,
                    shielded_address,
                    mode,
                    utc_now_iso(closes_at),
                    now_iso,
                ),
            )
    except sqlite3.IntegrityError:
        existing = await _fetch_market(conn, req.id)
        if existing is not None:
            if ignore_existing:
                return public_market(existing, now=now_dt)
            raise AppError(409, "MARKET_EXISTS", "Market already exists") from None
        raise

    row = await _fetch_market(conn, req.id)
    assert row is not None
    return public_market(row, now=now_dt)


async def seed_demo_markets(
    conn: aiosqlite.Connection,
    mode: str,
    client: ZcashClient,
    now: str | datetime | None = None,
    demo_markets: Sequence[Mapping[str, Any]] = DEMO_MARKETS,
) -> list[dict[str, Any]]:
    """Idempotently insert the three canonical demo markets (existing pools untouched)."""

    now_dt = _now_dt(now)
    created: list[dict[str, Any]] = []
    for raw in demo_markets:
        try:
            req = CreateMarketRequest.model_validate(dict(raw))
        except ValidationError:
            raise AppError(422, "INVALID_REQUEST", "Invalid demo market fixture") from None
        created.append(
            await create_market(conn, req, mode=mode, client=client, now=now_dt, ignore_existing=True)
        )
    return created
