"""SQLite connection helpers, migrations, DDL, and transaction utilities."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import aiosqlite

DDL_V1 = """
CREATE TABLE IF NOT EXISTS markets (
    id                  TEXT PRIMARY KEY,
    question            TEXT NOT NULL CHECK (length(trim(question)) > 0),
    description         TEXT NOT NULL DEFAULT '',
    shielded_address    TEXT NOT NULL CHECK (length(trim(shielded_address)) > 0),
    mode                TEXT NOT NULL CHECK (mode IN ('simulated', 'real')),
    closes_at           TEXT NOT NULL CHECK (length(closes_at) >= 20),
    status              TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'RESOLVED', 'VOID')),
    outcome             TEXT CHECK (outcome IS NULL OR outcome IN ('YES', 'NO')),
    yes_pool_zats       INTEGER NOT NULL DEFAULT 0 CHECK (yes_pool_zats >= 0),
    no_pool_zats        INTEGER NOT NULL DEFAULT 0 CHECK (no_pool_zats >= 0),
    fee_bps             INTEGER NOT NULL DEFAULT 0 CHECK (fee_bps = 0),
    rounding_dust_zats  INTEGER NOT NULL DEFAULT 0 CHECK (rounding_dust_zats >= 0),
    distribution_mode   TEXT CHECK (distribution_mode IS NULL OR distribution_mode IN ('simulated', 'pending_real')),
    created_at          TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    resolved_at         TEXT,
    CHECK (
        (status = 'OPEN' AND outcome IS NULL AND resolved_at IS NULL
            AND distribution_mode IS NULL AND rounding_dust_zats = 0)
        OR
        (status = 'RESOLVED' AND outcome IN ('YES', 'NO') AND resolved_at IS NOT NULL
            AND distribution_mode IS NOT NULL)
        OR
        (status = 'VOID' AND outcome IS NULL AND resolved_at IS NOT NULL
            AND distribution_mode IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_markets_status_closes
    ON markets (status, closes_at);

CREATE TABLE IF NOT EXISTS bets (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    txid             TEXT NOT NULL UNIQUE CHECK (length(trim(txid)) BETWEEN 1 AND 128),
    market_id        TEXT NOT NULL REFERENCES markets(id) ON DELETE RESTRICT,
    side             TEXT NOT NULL CHECK (side IN ('YES', 'NO')),
    amount_zats      INTEGER NOT NULL CHECK (amount_zats > 0),
    payout_addr      TEXT NOT NULL CHECK (length(trim(payout_addr)) > 0),
    source           TEXT NOT NULL CHECK (source IN ('live', 'simulated')),
    created_at       TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    entitlement_zats INTEGER CHECK (entitlement_zats IS NULL OR entitlement_zats >= 0)
);

CREATE INDEX IF NOT EXISTS idx_bets_market_recent
    ON bets (market_id, created_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_bets_market_payout
    ON bets (market_id, payout_addr);

CREATE TRIGGER IF NOT EXISTS trg_bets_market_must_be_open
BEFORE INSERT ON bets
WHEN (SELECT status FROM markets WHERE id = NEW.market_id) <> 'OPEN'
BEGIN
    SELECT RAISE(ABORT, 'market_not_open');
END;

CREATE TRIGGER IF NOT EXISTS trg_bets_source_matches_market
BEFORE INSERT ON bets
BEGIN
    SELECT CASE
        WHEN (SELECT mode FROM markets WHERE id = NEW.market_id) = 'simulated'
             AND NEW.source <> 'simulated' THEN RAISE(ABORT, 'source_mode_mismatch')
        WHEN (SELECT mode FROM markets WHERE id = NEW.market_id) = 'real'
             AND NEW.source <> 'live' THEN RAISE(ABORT, 'source_mode_mismatch')
    END;
END;

CREATE TRIGGER IF NOT EXISTS trg_bets_immutable_after_resolution
BEFORE UPDATE ON bets
WHEN (SELECT status FROM markets WHERE id = OLD.market_id) <> 'OPEN'
BEGIN
    SELECT RAISE(ABORT, 'market_already_resolved');
END;

CREATE TABLE IF NOT EXISTS payouts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    market_id    TEXT NOT NULL REFERENCES markets(id) ON DELETE RESTRICT,
    payout_addr  TEXT NOT NULL CHECK (length(trim(payout_addr)) > 0),
    amount_zats  INTEGER NOT NULL CHECK (amount_zats > 0),
    status       TEXT NOT NULL CHECK (status IN ('PENDING', 'SIMULATED_PAID')),
    payout_txid  TEXT UNIQUE CHECK (payout_txid IS NULL OR length(trim(payout_txid)) BETWEEN 1 AND 128),
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    settled_at   TEXT,
    UNIQUE (market_id, payout_addr),
    CHECK (
        (status = 'PENDING' AND payout_txid IS NULL AND settled_at IS NULL)
        OR
        (status = 'SIMULATED_PAID' AND payout_txid IS NOT NULL AND settled_at IS NOT NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_payouts_market_status
    ON payouts (market_id, status);

CREATE TRIGGER IF NOT EXISTS trg_payouts_mode_matches_market
BEFORE INSERT ON payouts
BEGIN
    SELECT CASE
        WHEN (SELECT mode FROM markets WHERE id = NEW.market_id) = 'simulated'
             AND NEW.status <> 'SIMULATED_PAID' THEN RAISE(ABORT, 'payout_mode_mismatch')
        WHEN (SELECT mode FROM markets WHERE id = NEW.market_id) = 'real'
             AND NEW.status <> 'PENDING' THEN RAISE(ABORT, 'payout_mode_mismatch')
    END;
END;

CREATE TRIGGER IF NOT EXISTS trg_markets_immutable_after_resolution
BEFORE UPDATE ON markets
WHEN OLD.status IN ('RESOLVED', 'VOID')
BEGIN
    SELECT RAISE(ABORT, 'market_already_resolved');
END;
"""

DDL_V2 = """
DROP TRIGGER IF EXISTS trg_payouts_mode_matches_market;
DROP INDEX IF EXISTS idx_payouts_market_status;
ALTER TABLE payouts RENAME TO payouts_v1;
CREATE TABLE payouts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    market_id    TEXT NOT NULL REFERENCES markets(id) ON DELETE RESTRICT,
    payout_addr  TEXT NOT NULL CHECK (length(trim(payout_addr)) > 0),
    amount_zats  INTEGER NOT NULL CHECK (amount_zats > 0),
    status       TEXT NOT NULL CHECK (status IN ('PENDING', 'SIMULATED_PAID', 'PAID')),
    payout_txid  TEXT UNIQUE CHECK (payout_txid IS NULL OR length(trim(payout_txid)) BETWEEN 1 AND 128),
    created_at   TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    settled_at   TEXT,
    UNIQUE (market_id, payout_addr),
    CHECK (
        (status = 'PENDING' AND payout_txid IS NULL AND settled_at IS NULL)
        OR (status IN ('SIMULATED_PAID', 'PAID') AND payout_txid IS NOT NULL AND settled_at IS NOT NULL)
    )
);
INSERT INTO payouts (id, market_id, payout_addr, amount_zats, status, payout_txid, created_at, settled_at)
SELECT id, market_id, payout_addr, amount_zats, status, payout_txid, created_at, settled_at
FROM payouts_v1;
DROP TABLE payouts_v1;
CREATE INDEX idx_payouts_market_status ON payouts (market_id, status);
CREATE TRIGGER trg_payouts_mode_matches_market
BEFORE INSERT ON payouts
BEGIN
    SELECT CASE
        WHEN (SELECT mode FROM markets WHERE id = NEW.market_id) = 'simulated'
             AND NEW.status <> 'SIMULATED_PAID' THEN RAISE(ABORT, 'payout_mode_mismatch')
        WHEN (SELECT mode FROM markets WHERE id = NEW.market_id) = 'real'
             AND NEW.status NOT IN ('PENDING', 'PAID') THEN RAISE(ABORT, 'payout_mode_mismatch')
    END;
END;
CREATE TRIGGER trg_payouts_mode_matches_market_update
BEFORE UPDATE ON payouts
BEGIN
    SELECT CASE
        WHEN (SELECT mode FROM markets WHERE id = NEW.market_id) = 'simulated'
             AND NEW.status <> 'SIMULATED_PAID' THEN RAISE(ABORT, 'payout_mode_mismatch')
        WHEN (SELECT mode FROM markets WHERE id = NEW.market_id) = 'real'
             AND NEW.status <> 'PAID' THEN RAISE(ABORT, 'payout_mode_mismatch')
    END;
END;
CREATE TRIGGER trg_payouts_immutable_after_settlement
BEFORE UPDATE ON payouts
WHEN OLD.status <> 'PENDING'
BEGIN
    SELECT RAISE(ABORT, 'payout_already_settled');
END;
CREATE TRIGGER trg_payouts_immutable_fields
BEFORE UPDATE ON payouts
WHEN NEW.payout_addr <> OLD.payout_addr
    OR NEW.amount_zats <> OLD.amount_zats
    OR NEW.market_id <> OLD.market_id
    OR NEW.created_at <> OLD.created_at
BEGIN
    SELECT RAISE(ABORT, 'payout_immutable');
END;
"""

# Ordered schema migrations: (target user_version, SQL script).
MIGRATIONS: list[tuple[int, str]] = [
    (1, DDL_V1),
    (2, DDL_V2),
]


async def connect(db_path: str | Path) -> aiosqlite.Connection:
    """Open an autocommit-mode connection with required SQLite pragmas."""

    path = Path(db_path)
    conn = await aiosqlite.connect(str(path), isolation_level=None)
    conn.row_factory = aiosqlite.Row
    await conn.execute("PRAGMA foreign_keys = ON")
    await conn.execute("PRAGMA busy_timeout = 5000")
    return conn


async def init_db(db_path: str | Path) -> None:
    """Create the database if needed and apply pending migrations atomically."""

    path = Path(db_path)
    if path.parent and str(path.parent) not in ("", "."):
        path.parent.mkdir(parents=True, exist_ok=True)

    conn = await connect(path)
    try:
        await conn.execute("PRAGMA journal_mode = WAL")
        cursor = await conn.execute("PRAGMA user_version")
        row = await cursor.fetchone()
        await cursor.close()
        current_version = int(row[0]) if row is not None else 0

        for version, script in MIGRATIONS:
            if version <= current_version:
                continue
            # executescript may implicitly commit, so wrap the whole migration in one script.
            wrapped = (
                "BEGIN IMMEDIATE;\n"
                f"{script}\n"
                f"PRAGMA user_version = {int(version)};\n"
                "COMMIT;"
            )
            try:
                await conn.executescript(wrapped)
            except Exception:
                try:
                    await conn.execute("ROLLBACK")
                except Exception:
                    pass
                raise
            current_version = version
    finally:
        await conn.close()


@asynccontextmanager
async def write_tx(conn: aiosqlite.Connection) -> AsyncIterator[aiosqlite.Connection]:
    """Serialize a write transaction with BEGIN IMMEDIATE and rollback on failure."""

    await conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        try:
            await conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    else:
        try:
            await conn.execute("COMMIT")
        except BaseException:
            try:
                await conn.execute("ROLLBACK")
            except Exception:
                pass
            raise


async def check_mode_consistency(conn: aiosqlite.Connection, mode: str) -> None:
    """Fail closed when an existing database contains markets from another mode."""

    cursor = await conn.execute("SELECT DISTINCT mode FROM markets")
    rows = await cursor.fetchall()
    await cursor.close()
    modes = {row["mode"] for row in rows}
    if modes and modes != {mode}:
        found = ", ".join(sorted(modes))
        raise RuntimeError(
            f"Database mode mismatch: found existing markets with mode(s) {found}, "
            f"but ZEC_MODE={mode}. Use a separate DATABASE_PATH or remove the old demo DB."
        )
