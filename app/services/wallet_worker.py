"""Background Testnet wallet polling and automatic payout worker.

All wallet interactions are delegated to the configured local wallet CLI adapter. Logs contain
only counts, safe codes, and job ids -- never memos, payout addresses, txids, or keys.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from typing import Any

from app.config import Settings
from app.db import connect
from app.models import AppError
from app.services.ingest import ingest_bet
from app.services.pool import utc_now_iso
from app.services.resolve import list_pending_payouts, mark_payout_paid
from app.zcash_client import MemoError, ZcashClient
from app.zcash_wallet import WalletError

logger = logging.getLogger("zpoly")


def build_payout_memo(market_id: str, payout_id: int, payout_addr: str) -> str:
    """Deterministic text memo attached to a payout output for recovery/idempotency."""

    return json.dumps(
        {
            "type": "zpoly_payout",
            "market_id": market_id,
            "payout_id": payout_id,
            "payout_addr": payout_addr,
        },
        separators=(",", ":"),
        ensure_ascii=False,
    )


async def ingest_wallet_deposits(
    conn: Any,
    settings: Settings,
    client: ZcashClient,
    wallet: Any,
    *,
    now: str | datetime | None = None,
) -> int:
    """Sync the wallet, ingest confirmed zpoly-memo deposits, and return new deposit count."""

    await wallet.sync()
    observed = await client.observe_deposits()
    ingested = 0
    for deposit in observed:
        if deposit.confirmations < settings.min_confirmations:
            continue
        try:
            payload = client.parse_memo(deposit.memo)
        except MemoError:
            # Non-zpoly memos (for example faucet receipts) are ignored.
            continue
        try:
            result = await ingest_bet(
                conn,
                txid=deposit.txid,
                market_id=payload.market_id,
                side=payload.side,
                amount_zats=deposit.amount_zats,
                payout_addr=payload.payout_addr,
                source="live",
                mode="real",
                now=now,
            )
        except AppError as exc:
            logger.info("wallet deposit ignored: %s", exc.code)
            continue
        if result.accepted and not result.duplicate:
            ingested += 1
    return ingested


async def process_pending_payouts(
    conn: Any,
    settings: Settings,
    wallet: Any,
    *,
    now: str | datetime | None = None,
) -> dict[str, int]:
    """Send PENDING real-mode payouts through the wallet and mark them PAID."""

    pending = await list_pending_payouts(conn)
    if not pending:
        return {"paid": 0, "pending": 0}

    try:
        spendable = await wallet.get_spendable_zats(settings.min_confirmations)
    except WalletError as exc:
        logger.warning("wallet balance check failed: %s", exc.code)
        return {"paid": 0, "pending": len(pending)}

    required = sum(int(job["amount_zatoshi"]) for job in pending) + settings.zcash_payout_fee_reserve_zats
    if spendable < required:
        logger.warning(
            "wallet balance below pending payouts plus fee reserve; waiting (pending=%d)",
            len(pending),
        )
        return {"paid": 0, "pending": len(pending)}

    paid = 0
    for job in pending:
        memo = build_payout_memo(job["market_id"], job["id"], job["payout_addr"])
        try:
            txid = await wallet.find_payout_tx(memo)
            if txid is None:
                txid = await wallet.send_payout(
                    job["payout_addr"],
                    job["amount_zatoshi"],
                    memo=memo,
                    min_confirmations=settings.min_confirmations,
                )
            await mark_payout_paid(conn, job["id"], txid, now=now or utc_now_iso())
            paid += 1
        except WalletError as exc:
            logger.warning("wallet payout failed for job %s: %s", job["id"], exc.code)
            break
        except AppError as exc:
            logger.warning("payout state update failed for job %s: %s", job["id"], exc.code)
        except Exception as exc:  # noqa: BLE001 - never log raw sensitive error text
            logger.warning("payout processing failed for job %s: %s", job["id"], type(exc).__name__)
            break
    return {"paid": paid, "pending": len(pending) - paid}


async def run_wallet_cycle(
    db_path: str,
    settings: Settings,
    client: ZcashClient,
    wallet: Any,
    *,
    auto_payouts: bool | None = None,
) -> dict[str, int]:
    """Run one wallet poll/ingest/payout cycle against a fresh DB connection."""

    payouts_enabled = settings.zcash_auto_payouts if auto_payouts is None else auto_payouts
    conn = await connect(db_path)
    try:
        ingested = await ingest_wallet_deposits(conn, settings, client, wallet)
        payouts = {"paid": 0, "pending": 0}
        if payouts_enabled:
            payouts = await process_pending_payouts(conn, settings, wallet)
        return {"ingested": ingested, **payouts}
    finally:
        await conn.close()


async def wallet_worker_loop(
    db_path: str,
    settings: Settings,
    client: ZcashClient,
    wallet: Any,
    wakeup: asyncio.Event | None = None,
) -> None:
    """Continuously sync deposits and pay pending real-mode payouts until cancelled."""

    while True:
        try:
            await run_wallet_cycle(db_path, settings, client, wallet)
        except asyncio.CancelledError:
            raise
        except WalletError as exc:
            logger.warning("wallet worker cycle failed: %s", exc.code)
        except Exception as exc:  # noqa: BLE001 - safe error class only
            logger.warning("wallet worker cycle failed: %s", type(exc).__name__)
        if wakeup is None:
            await asyncio.sleep(settings.zcash_wallet_poll_seconds)
        else:
            try:
                await asyncio.wait_for(wakeup.wait(), timeout=settings.zcash_wallet_poll_seconds)
                wakeup.clear()
            except asyncio.TimeoutError:
                pass
