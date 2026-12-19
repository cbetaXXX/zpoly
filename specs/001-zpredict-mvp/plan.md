# Implementation Plan: Z-Predict — Zcash Private Parimutuel Prediction Market MVP

**Branch**: `001-zpredict-mvp` | **Date**: 2026-12-20 | **Spec**: [spec.md](./spec.md) | **Constitution**: [constitution.md](./constitution.md) v1.0.0

**Status**: Ready for implementation

## Summary

Build Z-Predict as one FastAPI process serving a JSON API and a static dark-mode single page
(public market view at `/`, operator view at `/admin`). SQLite through `aiosqlite` stores three
tables — `markets`, `bets`, and `payouts`. Every monetary value is a Python/SQLite integer in
zatoshi (`1 ZEC = 100_000_000 zats`). A single `ZcashClient` boundary provides memo parsing,
address validation, and two adapters: `MockZcashClient` for deterministic demo deposits and a
fail-closed `RealZcashClient` stub. Deposits arrive through `POST /api/dev/simulate-bet`
(flag-gated) or `POST /api/zcash/ingest` (token-gated webhook/poller entry). One admin resolve
transaction computes floors per winning bet, records payout rows aggregated by payout address,
keeps rounding dust unallocated in the market row, and marks simulated jobs `SIMULATED_PAID`
while real-mode jobs stay `PENDING`.

## Technical Context

- **Language**: Python 3.11+ (use `from __future__ import annotations`, modern typing).
- **Runtime dependencies**: `fastapi`, `uvicorn[standard]`, `aiosqlite`, `pydantic`,
  `python-dotenv` (loads `.env` automatically so the run command stays one line).
- **Test dependencies**: `pytest`, `httpx` (FastAPI `TestClient`); no network access.
- **Storage**: one SQLite file (`DATABASE_PATH`, default `data/zpredict.db`), WAL mode,
  `foreign_keys=ON`, `busy_timeout=5000`, `BEGIN IMMEDIATE` for all write transactions.
- **Frontend**: `static/index.html` + `static/app.js` + `static/qr.js` (vendored local MIT QR
  encoder), Tailwind via CDN, vanilla JS, no Node/npm/build step. `/` and `/admin` both serve
  `index.html`; `app.js` selects the view from `location.pathname`.
- **Testing**: `pytest -q` with temporary SQLite databases and an injected `Settings`; all
  tests offline and deterministic.
- **Target platform**: local single-process app on Windows, macOS, or Linux; browser on
  `http://127.0.0.1:8000`.
- **Performance goals**: market reads, simulate, and ingest ≤500 ms p95 on localhost with
  1,000 total bets; resolving 100 accepted bets ≤1 s; UI polls `/api/markets` every 5 s and
  refreshes immediately after a simulator action.
- **Scale / scope**: one operator, up to ~50 concurrent demo visitors, one SQLite database,
  Zcash testnet or simulated mode only; no real payouts.
- **Money rule**: all storage and payout math is integer zatoshi. Floats/`Decimal` are allowed
  only to derive display-only probability percentages and multipliers; the browser formats ZEC
  and parses user-entered ZEC with integer/string arithmetic (BigInt), never for accounting.

## Constitution Check & Spec Reconciliation

**Status (2026-12-20): RESOLVED.** `constitution.md` is amended to **v2.0.0** (T001, mirror
byte-identical) and `spec.md` now carries the 2026-12-20 Clarifications session (T002, mirror
byte-identical). This plan, the v2.0.0 constitution, and the clarified spec describe the same
8-route surface and privacy boundary. The table below is retained as **pre-clarification
history** (v1.0 positions → current resolution); it is not an open gap.

### Pre-clarification history (v1.0 → v2.0.0)

| Gate | v1.0 position (before 2026-12-20 clarifications) | Current resolution (v2.0.0 / clarified spec) |
| --- | --- | --- |
| I. Parimutuel-only, integer math, no real payout broadcast | PASS | YES/NO pools only; integer zats; floors per bet; 0% fee; dust kept in `markets.rounding_dust_zats`; simulated jobs `SIMULATED_PAID`, real jobs `PENDING` |
| II. Fixed stack, one command, no build | PASS | FastAPI + aiosqlite + static HTML/Tailwind CDN/vanilla JS + local `qr.js`; `uvicorn app.main:app --reload` |
| III. Public recent bet tape | Forbade per-bet rows publicly | Allowed on `GET /api/markets/{id}` only: at most 10 newest, fields exactly `{side, amount_zatoshi, created_at}`; no bet id, `txid`, `payout_addr`, memo, or `source`; correlation risk disclosed in README (spec FR-030) |
| III. Public payout summary | Made payout summaries admin-only | Public endpoint returns aggregate counts/totals only, `null` while `OPEN`; no addresses, job ids, or tx refs (spec FR-028) |
| III. Admin full payout queue | v1.0 spec forbade addresses in admin responses; constitution always allowed token-gated admin data | `GET /api/admin/markets/{id}/payouts` returns the full queue including `payout_addr`/synthetic `payout_txid` only with the admin token; never public (spec FR-019) |
| IV. `ZcashClient` seam, explicit simulation, no fallback | PASS | `MockZcashClient` and fail-closed `RealZcashClient`; simulator gated by `ZEC_MODE=simulated` and `ENABLE_SIMULATOR=true`; mode mismatch fails startup |
| IV. Token-gated ingest entry | Not in the v1.0 route list | `POST /api/zcash/ingest` requires dedicated `INGEST_TOKEN` in both modes, calls `parse_memo()`, returns `202` pending below `MIN_CONFIRMATIONS` without writing (spec FR-029) |
| V. Admin create market | v1.0 permitted seeded markets only, no creation CMS | Admin-only `POST /api/markets` creates one market; no edit, pause, or delete endpoints/CMS (spec FR-027) |
| V. Resolution action | PASS | `POST /api/markets/{id}/resolve`; atomic, one-time, computes entitlements and payout rows, replay returns `409` (spec FR-020/FR-021) |
| V. Demo data | Two example markets in the plan | Three canonical markets: `astana-minus20-jan-2027`, `kz-rate-cut-q1-2027`, `zec-above-100-2026` (spec FR-001) |
| VI. Offline tests, honest README | PASS | Offline tests below; README documents limitations, modes, privacy tradeoffs, and simulated payouts |
| API surface | Spec listed 7 routes, including `GET /api/admin/markets` and `/api/admin/markets/{id}/resolve` | 8 JSON routes in Section 4 plus static `/` and `/admin`; `GET /api/admin/markets` removed; admin page uses public `GET /api/markets` |
| Script name | Spec said "for example `scripts/simulate_bets.py`" | `scripts/simulate_bet.py` (spec FR-017); README and this plan are authoritative |

## 1. Project Structure

```text
zpoly/
├── app/
│   ├── __init__.py
│   ├── main.py              # Settings, app factory, lifespan, error handlers, auth deps, routes, static mounts
│   ├── db.py                # aiosqlite connection, PRAGMAs, schema DDL, init_db, mode-consistency check, transaction helper
│   ├── models.py            # strict Pydantic models, AppError, constants, DEMO_MARKETS (3) and DEMO_FIXTURE_BETS
│   ├── zcash_client.py      # ZcashClient ABC, strict MemoPayload parse/build, Bech32m UA validation, Mock/Real adapters, fixture addresses
│   └── services/
│       ├── __init__.py
│       └── pool.py          # market queries, deposit ingestion, pure payout math, resolution, summaries
├── static/
│   ├── index.html           # single-page public view + collapsible Admin / Demo panel (auto-open on /admin), Tailwind CDN, dark theme
│   ├── app.js               # public market UI, Place Bet builder, polling, Admin / Demo panel (vanilla JS)
│   └── qr.js                # local QR encoder exposing window.ZPredictQR.toSvg(text, options?) -> SVG string
├── scripts/
│   ├── seed.py              # HTTP client (--base-url, ADMIN_TOKEN) calling POST /api/markets idempotently
│   └── simulate_bet.py      # HTTP client (--base-url, --market-id) sending the five-deposit fixture
├── tests/
│   ├── conftest.py          # temp DB + Settings + TestClient fixtures
│   ├── test_zcash_client.py # strict Pydantic memo parsing, address validation, Mock/Real adapters
│   ├── test_pool_math.py    # pure payout math + DB resolution/idempotency/concurrency
│   ├── test_api.py          # endpoint contracts, auth, modes, simulate/ingest, payout summaries
│   └── test_privacy.py      # public allowlists, canary leaks, error echoes, admin-only queue
├── data/                    # runtime SQLite files (git-ignored, created on startup)
├── .env.example
├── .gitignore               # .env, data/, __pycache__/, .pytest_cache/, .venv/
├── requirements.txt
├── README.md
├── constitution.md
├── spec.md
└── plan.md
```

**Structure decision**: single flat `app/` package plus one service module (`pool.py`) keeps the
MVP minimal while isolating the pure payout algorithm. `static/app.js` and `static/qr.js` keep
the single-page UI readable without a build step; the Admin / Demo panel lives in the same page
(collapsed on `/`, auto-expanded on `/admin`). `scripts/` are HTTP-only clients and never import
the database layer. Demo fixtures (`DEMO_MARKETS`, `DEMO_FIXTURE_BETS`) live in `app/models.py`
so startup seeding, `scripts/seed.py`, `scripts/simulate_bet.py`, and tests share one source.

## 2. Data Model & SQLite Schema

`app/db.py` owns this DDL and runs it at startup. Every connection sets
`PRAGMA foreign_keys = ON; PRAGMA busy_timeout = 5000;`. `init_db()` sets `PRAGMA journal_mode = WAL;`
once, then executes the schema below. Timestamps are canonical UTC ISO-8601 text
(`YYYY-MM-DDTHH:MM:SS.sssZ`) produced by `utc_now_iso()` / SQLite
`strftime('%Y-%m-%dT%H:%M:%fZ','now')`; comparisons are valid lexicographically.

```sql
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
```

### Schema notes

- `bets` contains every column requested by the brief (`txid` UNIQUE, `market_id`, `side`,
  `amount_zats`, `payout_addr`, `source`, `created_at`) plus `id` for stable ordering and
  `entitlement_zats` for persisted per-bet entitlements required by the spec. It is `NULL` until
  resolution, then set for every bet in the market (including `0` for losers).
- `txid` is globally UNIQUE, so one transaction can contribute at most one bet. Ingest rejects
  a transaction that carries more than one qualifying memo output; the poller/webhook sends one
  normalized deposit per `txid`. This is stricter than the spec's "txid + output index" wording
  and is documented as an MVP limitation.
- `markets.mode` is the DB-mode value (`simulated` or `real`); `bets.source` uses the brief's
  values (`simulated` or `live`). Mapping: simulated mode ↔ `source = 'simulated'`; real mode ↔
  `source = 'live'`. Triggers enforce this, so deposits can never mix across modes.
- `payouts` is the persisted payout job queue. `UNIQUE (market_id, payout_addr)` enforces one
  job per unique payout address per market; `payout_txid` is synthetic in simulated mode and
  `NULL` for real-mode `PENDING` jobs. No payout row is ever created for losing-only addresses
  or for rounding dust.
- Triggers make the invariants defense-in-depth at the DB level: no bets into non-`OPEN`
  markets, no source/mode mismatch, resolved markets and their bets immutable, and payout status
  matches market mode. Service-layer checks still run first for clean API errors.
- The deployed SQLite is single-writer; `BEGIN IMMEDIATE` plus `busy_timeout` serializes deposit
  and resolution transactions. Python integers are unbounded; SQLite signed 64-bit INTEGER
  covers the entire 21M ZEC supply in zatoshi (~2.1×10^15).

**DB column → API field mapping** (API keeps the spec's `*_zatoshi` names):

| DB column | API field |
| --- | --- |
| `markets.yes_pool_zats` / `no_pool_zats` | `yes_pool_zatoshi` / `no_pool_zatoshi`; `total_pool_zatoshi` = sum |
| `bets.amount_zats` | `amount_zatoshi` |
| `markets.rounding_dust_zats` | `rounding_dust_zatoshi` |
| `payouts.amount_zats` | `amount_zatoshi` (in admin queue; totals in summary) |
| `markets.mode` (`simulated`/`real`) | top-level `mode` (`simulated`/`real`) |
| `markets.distribution_mode` (`simulated`/`pending_real`) | `distribution_mode` |

## 3. Backend Design

### 3.1 `app/main.py` — settings, app factory, routing

`Settings` is a frozen dataclass read from environment after `load_dotenv()`:

| Env var | Default | Notes |
| --- | --- | --- |
| `ZEC_MODE` | `simulated` | Allowed: `simulated`, `real`; anything else fails startup |
| `ZEC_NETWORK` | `testnet` | Only `testnet` accepted for this hackathon; `mainnet` fails startup |
| `DATABASE_PATH` | `data/zpredict.db` | Parent directory created by `init_db` |
| `ADMIN_TOKEN` | `dev-admin-token-change-me` | Dev-only default; real mode rejects missing/default token |
| `INGEST_TOKEN` | `dev-ingest-token-change-me` | Dev-only default; real mode rejects missing/default token |
| `ENABLE_SIMULATOR` | `true` | Effective only when `ZEC_MODE=simulated`; forced false in real mode with a warning |
| `SEED_DEMO_MARKETS` | `true` | Startup idempotent demo seed; tests can set `false` |
| `MIN_CONFIRMATIONS` | `1` | Integer ≥1; ingest returns `202` below threshold |
| `LIGHTWALLETD_URL` | empty | Reserved for `RealZcashClient`; empty means stub `not_implemented` |
| `RECENT_BETS_LIMIT` | `10` | Maximum public recent-bet tape entries per market |

- `create_app(settings: Settings | None = None) -> FastAPI` builds the app; module-level
  `app = create_app()` is what `uvicorn app.main:app --reload` imports. Tests pass a custom
  `Settings`.
- Lifespan startup: validate settings (real mode requires non-default admin/ingest tokens and
  testnet; effective simulator flag); `await init_db(settings.database_path)`; open a connection
  and run `check_mode_consistency(mode)` — if any existing market's `mode` differs from
  `settings.zec_mode`, raise `RuntimeError` instructing the operator to use a separate
  `DATABASE_PATH` or delete the demo DB; build `ZcashClient`; if `seed_demo_markets`, call
  `seed_demo_markets(...)` idempotently; store settings/client on `app.state`.
- Per-request DB connection via a dependency: `conn = await db.connect(settings.database_path)`,
  close in `finally`. No global shared connection across event loops.
- Static serving: `app.mount("/static", StaticFiles(directory="static"), name="static")`;
  `GET /` and `GET /admin` return `FileResponse("static/index.html")` with
  `Cache-Control: no-cache`. Resolve `static/` relative to the repository root (two parents up
  from `app/main.py`) so scripts/tests work from any cwd.
- Exception handlers: `AppError` → `{"error":{"code":...,"message":...}}` with its HTTP status;
  `RequestValidationError` → `422 {"error":{"code":"INVALID_REQUEST","message":"Invalid request payload"}}`
  (never echo `input`, which could contain `payout_addr` or memo); unexpected `Exception` → generic
  `500 INTERNAL_ERROR` without traceback. Do not enable FastAPI's default validation detail
  output. Logging: method, path template, status, duration, error code, and market id only —
  never request bodies, query strings with sensitive values, headers, memos, payout addresses,
  or txids.
- No CORS middleware (same-origin only); no cookies or sessions.

### 3.2 `app/db.py`

- `async def connect(db_path: str) -> aiosqlite.Connection`: opens with `isolation_level=None`
  (manual transactions), `row_factory = aiosqlite.Row`, executes foreign keys and busy timeout.
- `async def init_db(db_path: str)`: creates parent dir, connects, sets WAL, executes DDL.
- `check_mode_consistency(conn, mode)`: `SELECT DISTINCT mode FROM markets`; any mismatch raises.
- `@asynccontextmanager async def write_tx(conn)`: `BEGIN IMMEDIATE`, yields, commits on success,
  rolls back on any exception. Used by market creation, deposit ingestion, resolution, seeding.
- Read helpers use plain `execute`/`fetchall`; no transaction needed.

### 3.3 `app/zcash_client.py`

```python
class ZcashClient(ABC):
    network: str
    def parse_memo(self, memo: str | bytes) -> MemoPayload: ...
    def build_memo(self, market_id: str, side: str, payout_addr: str) -> str: ...
    def validate_shielded_address(self, address: str) -> bool: ...
    def get_market_address(self, market_id: str) -> str: ...
    async def observe_deposits(self) -> list[ObservedDeposit]: ...
```

- `MemoPayload` MUST be a **strict Pydantic v2 model** (`ConfigDict(extra="forbid", strict=True)`): `market_id: StrictStr`, `side: Literal["YES", "NO"]`, `payout_addr: StrictStr`. The dataclass alternative is removed. `parse_memo` decodes JSON and validates the parsed object through `MemoPayload.model_validate`.
- `parse_memo(memo)` is shared by both adapters. Rules: accept `str` or UTF-8 `bytes`; reject
  non-UTF-8, invalid JSON, trailing data, non-object JSON, more than 512 UTF-8 bytes, keys not
  exactly `{"market_id","side","payout_addr"}`, non-string values, empty `market_id`/`payout_addr`,
  `side` not exactly uppercase `YES`/`NO`, and a `payout_addr` that fails
  `validate_shielded_address`. Raise `MemoError(code, message)` with only safe codes
  (`INVALID_MEMO_SCHEMA`, `INVALID_SIDE`, `INVALID_PAYOUT_ADDRESS`); never include the memo,
  address, or parser payload in the message. Market existence/open check happens in `pool.py`.
- `build_memo` returns compact canonical JSON with keys in order `market_id`, `side`,
  `payout_addr` and separators `(",", ":")`; verify UTF-8 byte length ≤512.
- `validate_shielded_address(address)`: reject surrounding whitespace (`address != address.strip()`) or
  empty/too long (>512); decode Bech32m (BIP-350 charset/checksum) and accept only HRP `utest`
  for testnet (or `u` if mainnet validation is ever enabled), rejecting transparent `t...` and
  Sapling-only `zs...`/`ztestsapling...` forms. Implement a small pure-Python Bech32m decoder in
  this module (no external Zcash dependency). This validates encoding and network, not every
  receiver type inside a unified address; document that boundary.
- `MockZcashClient`: `get_market_address` returns deterministic fixture testnet UAs from
  `FIXTURE_TESTNET_ADDRESSES` (valid Bech32m UAs; `A`, `B`, `C`, `D` plus seed addresses);
  `create_simulated_deposit(market_id, side, amount_zats, payout_addr) -> ObservedDeposit`
  builds the canonical memo, calls `parse_memo` (shared validation), generates `txid = f"sim-{uuid4().hex}"`, `confirmations = settings.min_confirmations`, `source = "simulated"`;
  `observe_deposits()` returns `[]`.
- `RealZcashClient`: fail-closed stub. `observe_deposits()` raises `ZcashBackendUnavailable`
  ("RealZcashClient is not implemented in this MVP"); `get_market_address(market_id)` returns
  from an optional configured mapping if present, otherwise raises; `backend_status` is
  `not_implemented` when `LIGHTWALLETD_URL` is empty, else `unavailable`. It inherits the same
  `parse_memo`, `build_memo`, and address validator and never fabricates deposits.
- `build_zcash_client(settings) -> ZcashClient` returns `MockZcashClient` in simulated mode and
  `RealZcashClient` in real mode.

### 3.4 `app/services/pool.py`

All functions are async and take an open `aiosqlite.Connection`; pure math is a separate sync
function so it can be tested without a DB.

```python
ZAT_PER_ZEC = 100_000_000
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{2,63}$")

@dataclass(frozen=True)
class PayoutPlan:
    status: Literal["RESOLVED", "VOID"]
    outcome: Literal["YES", "NO"] | None
    entitlements: dict[int, int]      # bet id -> entitlement_zats (0 for losers)
    jobs: list[tuple[str, int]]       # (payout_addr, amount_zats), sorted by address; amount > 0
    rounding_dust_zats: int
    total_pool_zats: int
    winning_pool_zats: int
    distribution_mode: Literal["simulated", "pending_real"]

def compute_payout_plan(market_row, bet_rows, outcome: Literal["YES", "NO"],
                        mode: Literal["simulated", "real"]) -> PayoutPlan: ...
```

- `compute_payout_plan` is the single source of payout truth (algorithm in Section 5). It is
  side-effect free; `resolve_market` applies its result.
- `public_market(row, now) -> dict`: exactly the allowlisted fields:
  `id, question, description, closes_at, status, outcome, accepting_bets, shielded_address, yes_pool_zatoshi, no_pool_zatoshi, total_pool_zatoshi, yes_probability_pct, no_probability_pct, yes_multiplier, no_multiplier`.
  `accepting_bets = row.status == "OPEN" and parse_iso(row.closes_at) > now`.
  Probabilities/multipliers: if `total == 0`, both probabilities `0.0` and multipliers `None`;
  else `prob_side = round(Decimal(pool_side) * 100 / Decimal(total), 2)` and
  `multiplier_side = round(Decimal(total) / Decimal(pool_side), 2)` if `pool_side > 0` else
  `None`. These values are display-only; never reuse them for payouts.
- `list_markets(conn, mode, now) -> list[dict]`: `SELECT * FROM markets ORDER BY CASE status WHEN 'OPEN' THEN 0 ELSE 1 END, created_at DESC`; wrap each with `public_market`; never selects
  from `bets` or `payouts`.
- `get_market_detail(conn, market_id, now, recent_limit) -> dict`: fetch market; if missing raise
  `AppError(404, "MARKET_NOT_FOUND", "Market not found")`; fetch
  `SELECT side, amount_zats, created_at FROM bets WHERE market_id=? ORDER BY created_at DESC, id DESC LIMIT ?`;
  `recent_bets = [{"side", "amount_zatoshi", "created_at"}]`; return `market` + `recent_bets`.
  This is the only public query that returns per-bet data, and it selects only those three
  columns.
- `create_market(conn, req, mode, client, now, ignore_existing=False) -> dict`: validate slug,
  question/description lengths, `closes_at` is timezone-aware and strictly in the future,
  canonicalize to UTC `...Z`; `shielded_address` if omitted calls
  `client.get_market_address(req.id)` (Mock returns fixture; Real stub raises → map to 422
  `INVALID_REQUEST` with message "shielded_address is required"); validate with
  `client.validate_shielded_address` (fail 422). In `write_tx`, `INSERT INTO markets (...)`
  with `mode`, status `OPEN`, pools `0`, `fee_bps=0`; duplicate `id` → 409 `MARKET_EXISTS`
  unless `ignore_existing=True` (seed path, which returns the existing market unchanged without
  touching pools). Return `public_market`.
- `ingest_bet(conn, *, txid, market_id, side, amount_zats, payout_addr, source, mode, now) -> IngestResult`:
  validate `txid` non-empty ≤128, `side in {"YES","NO"}`, `amount_zats` positive int, and
  `source == ("simulated" if mode == "simulated" else "live")`. In `write_tx`:
  1. `SELECT * FROM markets WHERE id=?`; missing → 404 `MARKET_NOT_FOUND`; `status != 'OPEN'`
     or `closes_at <= now` → 409 `MARKET_NOT_ACCEPTING_BETS`; `market.mode != mode` → 409
     `MARKET_MODE_MISMATCH`.
  2. `SELECT 1 FROM bets WHERE txid=?`; if found return `IngestResult(accepted=True, duplicate=True, pending=False, market=public_market(...))` without any write.
  3. `INSERT INTO bets (txid, market_id, side, amount_zats, payout_addr, source, created_at) VALUES (?,?,?,?,?,?,?)`; then `UPDATE markets SET yes_pool_zats = yes_pool_zats + ?` (or
     `no_pool_zats`) `WHERE id=? AND status='OPEN'`; assert `rowcount == 1`; commit.
  Any `aiosqlite.IntegrityError` (e.g., race on unique txid, trigger abort) rolls back; a
  duplicate key re-reads the market and returns duplicate=true; other integrity errors map to
  safe 409/422 codes. Return `IngestResult(accepted=True, duplicate=False, pending=False, market=...)`. The response/public object never includes `payout_addr` or `txid`.
- `resolve_market(conn, market_id, outcome, mode, now) -> ResolveResult`: see Section 5.
  In one `write_tx`: fetch market (`404` if missing); require `status == 'OPEN'` else 409
  `MARKET_ALREADY_RESOLVED`; fetch all bets ordered by `id`; `plan = compute_payout_plan(...)`;
  update every bet's `entitlement_zats` (`UPDATE bets SET entitlement_zats=? WHERE id=?`);
  insert payout rows sorted by `payout_addr` (simulated: status `SIMULATED_PAID`, `payout_txid = f"sim-payout-{market_id}-{uuid4().hex}"`, `settled_at=now`; real: `PENDING`, both `NULL`);
  update the market **last** (`status = plan.status`, `outcome = plan.outcome`,
  `rounding_dust_zats = plan.rounding_dust_zats`, `distribution_mode = plan.distribution_mode`,
  `resolved_at = now` WHERE `id=? AND status='OPEN'`; assert rowcount 1); commit. Return
  `{"market": public_market(...), "payout_summary": ...}`. Any exception rolls back all rows.
- `payout_summary(conn, market_row) -> dict | None`: `None` if `status == 'OPEN'`; otherwise
  query `SELECT COUNT(*) AS payout_job_count, COALESCE(SUM(CASE WHEN status='SIMULATED_PAID' THEN 1 ELSE 0 END),0) AS distributed_tx_count, COALESCE(SUM(CASE WHEN status='PENDING' THEN 1 ELSE 0 END),0) AS pending_job_count, COALESCE(SUM(amount_zats),0) AS total_entitled_zats, COALESCE(SUM(CASE WHEN status='SIMULATED_PAID' THEN amount_zats ELSE 0 END),0) AS total_distributed_zats FROM payouts WHERE market_id=?`. Return exactly:
  `distribution_mode`, `fee_bps` (= market.fee_bps, always 0), `payout_job_count`,
  `distributed_tx_count`, `pending_job_count`, `total_entitled_zatoshi`,
  `total_distributed_zatoshi`, `rounding_dust_zatoshi`. `COALESCE` handles zero-bet VOID.
- `get_public_payout_summary(conn, market_id)`: fetch market or 404; return `market_id`,
  `status`, `outcome`, `payout_summary` (null while `OPEN`).
- `get_admin_payout_queue(conn, market_id) -> dict`: fetch market or 404; if `OPEN` raise 409
  `MARKET_NOT_RESOLVED`; fetch payouts `ORDER BY payout_addr ASC, id ASC`; return `market_id`,
  `status`, `outcome`, `distribution_mode`, `payout_summary`, and `payouts` list with exactly
  `id, payout_addr, amount_zatoshi, status, payout_txid, created_at, settled_at`.
- `seed_demo_markets(conn, mode, client, now)`: idempotently insert the three canonical
  `DEMO_MARKETS` from `app/models.py` using fixture testnet addresses in simulated mode:
  `astana-minus20-jan-2027` ("Will Astana record -20°C or colder before 31 January 2027?",
  closes `2027-01-31T18:59:59Z`), `kz-rate-cut-q1-2027` ("Will the National Bank of Kazakhstan
  cut its base rate by 31 March 2027?", closes `2027-03-31T18:59:59Z`), and
  `zec-above-100-2026` ("Will ZEC trade above $100 on 31 December 2026?", closes
  `2026-12-31T23:59:59Z`). Each has a short resolution description and no hard-coded shielded
  address (the Mock client provisions a deterministic fixture testnet address). Use
  `create_market(..., ignore_existing=True)` in a single transaction or per market; never
  duplicate existing IDs and never touch pools of existing markets.

`AppError(status_code, code, message)` lives in `pool.py` or `models.py`; messages are static
and safe for clients. Services never log request bodies.

## 4. API Contract

All JSON errors use `{"error":{"code":"SAFE_CODE","message":"Human-readable static message"}}`.
`PublicMarket` fields are exactly those in Section 3.4. Top-level metadata on public GETs:
`mode` (`simulated` | `real`), `simulator_enabled` (effective boolean), `server_time` (UTC ISO).
Admin routes authenticate with header `X-Admin-Token: <ADMIN_TOKEN>` (the alias header
`ADMIN_TOKEN: <ADMIN_TOKEN>` is also accepted). Ingest authenticates with `X-Ingest-Token`
(alias `INGEST_TOKEN`). Comparisons use `hmac.compare_digest`; missing/wrong token → `401 UNAUTHORIZED`. `/` and `/admin` serve the static shell with no embedded data or secrets.

| # | Method & path | Auth | Request | Success | Errors |
| --- | --- | --- | --- | --- | --- |
| 1 | `GET /api/markets` | Public | — | `200 {"mode","simulator_enabled","server_time","markets":[PublicMarket]}` | — |
| 2 | `GET /api/markets/{id}` | Public | — | `200 {"mode","simulator_enabled","server_time","market":PublicMarket,"recent_bets":[RecentBet]}` | `404 MARKET_NOT_FOUND` |
| 3 | `POST /api/markets` | Admin | `CreateMarketRequest` | `201 {"market":PublicMarket}` | `401`, `409 MARKET_EXISTS`, `422 INVALID_REQUEST` |
| 4 | `POST /api/markets/{id}/resolve` | Admin | `{"outcome":"YES"\|"NO"}` | `200 {"market":PublicMarket,"payout_summary":PayoutSummary}` | `401`, `404`, `409 MARKET_ALREADY_RESOLVED`, `422` |
| 5 | `GET /api/markets/{id}/payouts/summary` | Public | — | `200 {"market_id","status","outcome","payout_summary":PayoutSummary\|null}` | `404` |
| 6 | `GET /api/admin/markets/{id}/payouts` | Admin | — | `200 {"market_id","status","outcome","distribution_mode","backend_status","payout_summary","payouts":[AdminPayout]}` | `401`, `404`, `409 MARKET_NOT_RESOLVED` |
| 7 | `POST /api/dev/simulate-bet` | None; gate only | `SimulateBetRequest` | `200 {"accepted":true,"market":PublicMarket}` | `404 SIMULATOR_UNAVAILABLE`, `404 MARKET_NOT_FOUND`, `409 MARKET_NOT_ACCEPTING_BETS`/`MARKET_MODE_MISMATCH`, `422` |
| 8 | `POST /api/zcash/ingest` | Ingest token | `IngestRequest` | `200 {"accepted","duplicate","pending":false,"market":PublicMarket}`; `202 {"accepted":false,"duplicate":false,"pending":true,"market":null}` | `401`, `404`, `409`, `422` |

### 4.1 Models (`app/models.py`)

- `CreateMarketRequest`: `id: str` (slug regex), `question: str` (1–280 chars), `description: str = ""` (≤2000), `closes_at: datetime` (timezone-aware, must be in the future; normalized to
  UTC), `shielded_address: str | None = None`. Validators reject unknown fields.
- `RecentBet`: `side: Literal["YES","NO"]`, `amount_zatoshi: StrictInt` (`>0`),
  `created_at: str`. No other fields.
- `ResolveRequest`: `outcome: Literal["YES","NO"]`.
- `SimulateBetRequest`: `market_id: str`, `side: Literal["YES","NO"]`, `amount_zatoshi: StrictInt` (`>0`), `payout_addr: str`. Reject bools/floats/strings for money.
- `IngestRequest`: `txid: str` (1–128 chars, non-blank), `memo: str` (≤512 UTF-8 bytes;
  parsed by `ZcashClient.parse_memo`), `amount_zatoshi: StrictInt` (`>0`), `confirmations: StrictInt` (`>=0`, default `1`). Extra fields rejected.
- `PayoutSummary`: exact fields from Section 3.4; all `*_zatoshi` values are JSON integers;
  `distribution_mode` and `fee_bps` included.
- `AdminPayout`: `id`, `payout_addr`, `amount_zatoshi`, `status`, `payout_txid` (string or
  null), `created_at`, `settled_at` (string or null).
- `MemoPayload`: validated result of `ZcashClient.parse_memo`; never serialized to public
  responses.

### 4.2 Endpoint details

- **`GET /api/markets`** — always includes all markets (OPEN, RESOLVED, VOID). No query params
  needed; the frontend filters All / Active / Resolved client-side. Never includes `recent_bets`,
  payout data, addresses other than each market's receiving `shielded_address`, or counts.
- **`GET /api/markets/{id}`** — `recent_bets` is capped by `RECENT_BETS_LIMIT` (default 10),
  newest first, and contains exactly `side`, `amount_zatoshi`, `created_at`; no `id`, `txid`,
  `payout_addr`, memo, or source. Both real and simulated deposits in the market appear; the
  top-level `mode` labels which kind of market it is. This field is a documented deviation from
  constitution v1.0.0 (see reconciliation table).
- **`POST /api/markets`** — admin-only. If `shielded_address` is omitted in simulated mode,
  `MockZcashClient.get_market_address(id)` returns a deterministic fixture testnet UA; in real
  mode the stub requires the caller to supply a valid address. The new market is created in the
  current `ZEC_MODE`, status `OPEN`, pools `0`, `fee_bps=0`; success returns
  `201 {"market": PublicMarket}`. Duplicate `id` → `409 MARKET_EXISTS`. No update or delete
  route exists.
- **`POST /api/markets/{id}/resolve`** — admin-only. Any `OPEN` market may be resolved, even
  before `closes_at` or after it; resolution locks betting atomically. `YES`/`NO` only. If the
  selected side has zero pool (including empty market), result is `VOID`; otherwise `RESOLVED`.
  Success returns the public market plus the anonymized `payout_summary`; payout addresses and
  synthetic payout txids are not in this response (use the admin queue endpoint).
- **`GET /api/markets/{id}/payouts/summary`** — public. For `OPEN`, return
  `{"market_id", "status":"OPEN", "outcome":null, "payout_summary":null}` with `200`. For
  resolved/void, return the anonymized summary only. This is a documented deviation from
  constitution/spec v1.0.0; no addresses, job ids, or payout txids are selectable by this query.
  Frontend renders e.g. `2 simulated payouts · 2.10 ZEC distributed (simulated)` or
  `2 payouts pending — real disbursement not implemented`.
- **`GET /api/admin/markets/{id}/payouts`** — admin-only. Unknown market → 404; `OPEN` → 409
  `MARKET_NOT_RESOLVED`; resolved/void → full queue including `payout_addr` and synthetic
  `payout_txid` for simulated mode / null for real pending. `backend_status` is `ok` in
  simulated mode and `not_implemented` or `unavailable` for the real stub. Response includes the
  same `payout_summary` as the public endpoint.
- **`POST /api/dev/simulate-bet`** — first check `settings.enable_simulator_effective and settings.zec_mode == "simulated"`, else `404 SIMULATOR_UNAVAILABLE` (route existence is not
  advertised when off). Build a synthetic confirmed deposit with `MockZcashClient` (which calls
  `parse_memo`), pass through `ingest_bet`, return `{"accepted": true, "market": PublicMarket}`.
  Never echoes `payout_addr`, memo, or synthetic `txid`. Body and query never accept a `txid`
  or `source` from the caller.
- **`POST /api/zcash/ingest`** — token-gated webhook/poller entry. Route flow: authenticate
  `X-Ingest-Token`; call `client.parse_memo(body.memo)` (shared parse/validation; `MemoError` →
  422 safe code); if `body.confirmations < settings.min_confirmations`, return `202` pending and
  do not write; `source = "live" if settings.zec_mode == "real" else "simulated"`; call
  `ingest_bet`; return accepted/duplicate with the updated public market. Never echoes memo,
  payout address, or txid. Ingest works in simulated mode too (using the ingest token) so the
  shared pipeline can be exercised deterministically; `ENABLE_SIMULATOR` only gates the
  no-auth dev endpoint.
- **Error codes**: `INVALID_REQUEST`, `INVALID_MEMO_SCHEMA`, `INVALID_SIDE`,
  `INVALID_PAYOUT_ADDRESS`, `INVALID_AMOUNT`, `MARKET_NOT_FOUND`, `MARKET_EXISTS`,
  `MARKET_NOT_ACCEPTING_BETS`, `MARKET_MODE_MISMATCH`, `MARKET_NOT_RESOLVED`,
  `MARKET_ALREADY_RESOLVED`, `UNAUTHORIZED`, `SIMULATOR_UNAVAILABLE`, `INTERNAL_ERROR`.
- **HTTP edge details**: `400` only for malformed JSON where FastAPI cannot parse; validation
  issues return `422 INVALID_REQUEST` via the custom handler. `405`/`404` for unknown routes
  are FastAPI defaults. Responses use `Cache-Control: no-store` so polling never sees stale
  market data.

## 5. Pool Math & Edge Cases

### 5.1 Formulas

All amounts are integer zatoshi. `fee_bps = 0` in the MVP; no fee is deducted.

- `total_pool = yes_pool_zats + no_pool_zats`.
- Declared outcome `outcome ∈ {YES, NO}`; `winning_pool = pool_zats[outcome]`.
- **Normal case (`winning_pool > 0`)**: for every bet `b`:
  - if `b.side == outcome`: `entitlement(b) = (b.amount_zats * total_pool) // winning_pool`
    (Python integer floor division; product computed before division, arbitrary precision).
  - else: `entitlement(b) = 0`.
  - Market status `RESOLVED`, `outcome = outcome`.
- **Void case (`winning_pool == 0`, including a market with zero bets)**: for every bet `b`:
  `entitlement(b) = b.amount_zats`; `status = VOID`, `outcome = NULL`. With zero bets there are
  no bets and no payouts.
- **Per-address aggregation**: `jobs[payout_addr] = sum(entitlement(b) for b in bets where b.payout_addr == addr)`; drop zero totals (losing-only addresses, normally all losers produce
  0). One `payouts` row per address with `amount_zats = jobs[addr]`.
- **Rounding dust**: `rounding_dust_zats = total_pool - sum(entitlement(b) for all bets)`.
  It is stored on the market and never inserted into `payouts`, never paid to an address, and
  never kept as an operator fee. In the void case dust is always `0` because sum(refunds) =
  `total_pool`.
- **Bounds**: normal-case dust is `< number_of_winning_bets` zatoshi (each floor loses <1
  zatoshi); `0 ≤ total_entitled ≤ total_pool`; `total_entitled + dust == total_pool` when fee is
  0. If a single winning bet covers the entire winning pool, its entitlement equals
  `total_pool` (single-winner case) and dust is `0`.
- **Zero side pool / empty side**: Display logic (not payout) shows `—` for that side's
  multiplier and `0%` probability; if that side is declared the winner, resolution takes the
  void branch.

### 5.2 Worked examples

- **Fixture (normal, two winners with repeated address)**: YES pool `150,000,000` (A
  `50,000,000`, B `75,000,000`, A `25,000,000`); NO pool `60,000,000`; total `210,000,000`.
  Resolve YES: A's bet 1 = `50,000,000 * 210,000,000 // 150,000,000 = 70,000,000`; B =
  `105,000,000`; A's bet 3 = `35,000,000`; A job = `105,000,000`; B job = `105,000,000`;
  `rounding_dust = 0`; 2 payout rows; simulated: 2 `SIMULATED_PAID` rows, `distributed_tx_count = 2`, `total_distributed_zatoshi = 210,000,000`, `pending_job_count = 0`. Resolve NO: C job =
  `40,000,000 * 210,000,000 // 60,000,000 = 140,000,000`; D job = `70,000,000`; total
  `210,000,000`; 2 jobs; A/B receive 0 and no rows.
- **Rounding**: YES pool `300,000,000` (A `200,000,000`, B `100,000,000`); NO pool
  `100,000,000` (C); total `400,000,000`. Resolve YES: A = `266,666,666`; B = `133,333,333`;
  C = `0`; jobs: A `266,666,666`, B `133,333,333`; sum `399,999,999`; dust `1` zatoshi kept in
  `markets.rounding_dust_zats`; `payout_summary.rounding_dust_zatoshi = 1`.
- **Void with one-sided bets**: YES pool `0`; NO pool `100,000,000` (C `40,000,000`, D
  `60,000,000`). Admin resolves YES → `winning_pool = 0` → status `VOID`, outcome null; C gets
  `40,000,000`, D gets `60,000,000`; 2 rows; dust `0`.
- **Empty market**: pools `0/0`; admin resolves any outcome → `VOID`, no payout rows; summary
  all zeros, dust `0`; payout_job_count `0`.

### 5.3 Resolution algorithm and idempotency

1. API validates `outcome ∈ {YES, NO}`; service enters `write_tx` (`BEGIN IMMEDIATE`).
2. Fetch market; 404 if missing. If `status != 'OPEN'` → rollback + `409 MARKET_ALREADY_RESOLVED`. This makes resolution idempotent in effect: a second request
   cannot recompute or insert anything.
3. Fetch all bets for the market (`SELECT id, payout_addr, side, amount_zats FROM bets WHERE market_id=? ORDER BY id`); call `compute_payout_plan` from the **market's own stored pools and
   bets** (do not trust client-supplied totals).
4. Persist `entitlement_zats` on every bet (`UPDATE bets SET entitlement_zats=? WHERE id=?`).
5. Insert payout rows sorted by `payout_addr`; simulated mode → `SIMULATED_PAID` with
   `payout_txid = "sim-payout-<market_id>-<uuid4hex>"`, `settled_at = now`; real mode →
   `PENDING`, both null. `UNIQUE (market_id, payout_addr)` and `payout_txid UNIQUE` are final
   guards.
6. Update the market last: status (`RESOLVED`/`VOID`), outcome (`YES`/`NO`/NULL),
   `rounding_dust_zats`, `distribution_mode` (`simulated` for simulated mode, `pending_real`
   for real mode), `resolved_at = now`, `WHERE id=? AND status='OPEN'`; assert rowcount 1.
7. Commit; recompute/re-read `payout_summary` from committed rows and return.
8. Any failure rolls back the entire transaction: no entitlements, no payouts, market stays
   `OPEN`. Concurrent resolve attempts serialize on `BEGIN IMMEDIATE`; the loser sees `409`.
   The DB trigger `trg_markets_immutable_after_resolution` prevents any later update.
9. `compute_payout_plan` must be pure and deterministic; tests cover zero bets, zero winning
   pool, single winner, repeated address, rounding, both outcomes, and fee 0.

### 5.4 Edge-case matrix

| Case | Handling |
| --- | --- |
| Market `closes_at` passed, status `OPEN` | `accepting_bets=false`; UI `Closed — awaiting resolution`; deposits 409 `MARKET_NOT_ACCEPTING_BETS`; admin can still resolve |
| `winning_pool == 0` (declared side has no bets) | `VOID`, outcome null, full refunds for all accepted bets, dust 0 |
| Empty market | `VOID`, zero payout rows, summary zeros, dust 0 |
| Single winning bet | Gets full `total_pool`; dust 0 |
| Same payout address wins multiple bets | One job, amount = sum of per-bet floors (not floor of combined stake) |
| Same payout address has winning and losing bets | Only winning bets contribute to the job |
| Rounding remainder | Integer floor per winning bet; remainder in `markets.rounding_dust_zats`; never in `payouts` |
| Duplicate `txid` deposit | Idempotent no-op, `duplicate=true`, pools unchanged; never double-counted |
| Deposit after resolve or after `closes_at` | Rejected `409`; no bet row, no pool change |
| Deposit racing resolve | `BEGIN IMMEDIATE` serializes; deposit either commits before resolution (and gets an entitlement) or sees non-accepting and is rejected |
| Two concurrent resolves | One commits; other returns `409 MARKET_ALREADY_RESOLVED`; one set of payout rows |
| Mode mismatch (`source` vs `market.mode`) | 409 `MARKET_MODE_MISMATCH` at service; DB trigger also aborts |
| Payout profile: real mode | All jobs `PENDING`, `payout_txid`/`settled_at` null, distributed count/total 0, pending count = job count |
| Payout profile: simulated mode | All jobs `SIMULATED_PAID`, unique synthetic `payout_txid`, distributed count = job count, distributed total = entitled total |
| Zero/negative/float amount | Rejected by strict integer validators and SQLite CHECKs; no pool change |
| Huge amounts | Python arbitrary-precision integers; SQLite 64-bit covers 21M ZEC supply |

## 6. Frontend Design

One document (`static/index.html`) serves both `/` and `/admin`; `app.js` reads
`location.pathname` and shows the corresponding shell. Tailwind CDN supplies classes; dark
palette (`bg-slate-950`, `text-slate-100`, emerald YES, rose NO, amber SIMULATED badge). All
dynamic text is inserted with `textContent`/DOM APIs, never `innerHTML`; no user-supplied HTML.

### 6.1 Public view (`/`)

- **Header**: title, `SIMULATED` badge when `mode === "simulated"`, link to `/admin`.
- **Market list**: fetched from `GET /api/markets` on load and polled every 5 s while visible;
  refresh immediately after simulator submission. All / Active / Resolved filter buttons
  (`Active` = `status === "OPEN"` including closed-awaiting; `Resolved` = `RESOLVED`/`VOID`).
- **Market card**: question, status chip (`Open`, `Closed — awaiting resolution`, `Resolved YES`, `Resolved NO`, `Void`), countdown (computed from `closes_at` minus adjusted server time
  using `server_time` offset), YES/NO pool totals in ZEC (`formatZec` via BigInt integer/remainder
  formatting), total pool, implied probability bars/percentages, gross multipliers (`1.40x`, or
  `—`), recent anonymous activity preview (fetch detail on expand), and Place Bet button
  (enabled only when `accepting_bets`). For resolved/void markets, fetch
  `GET /api/markets/{id}/payouts/summary` and show anonymized payout status
  (`N simulated payouts · X ZEC distributed (simulated)` or `N pending — real disbursement not implemented`). No addresses, txids, or per-bet links.
- **Market detail drawer/panel**: fetches `GET /api/markets/{id}` when a card is expanded,
  shows market fields and "Recent anonymous bets" list: each row time, side chip, amount in ZEC
  (subject to `recent_bets` fields only). No bet ids/addresses/txids.
- **Place Bet modal**: opened from an accepting card. Fields: side toggle (YES/NO, none selected
  initially), payout address text input, optional ZEC amount input, inline errors. All validation
  follows FR-007: side required; payout address non-empty and valid for the configured network
  (client-side regex/checksum check mirroring `validate_shielded_address`; final authority is the
  backend for simulated deposits); amount optional, positive decimal ZEC with ≤8 decimals,
  validated as a string (no float math). Only when valid, render:
  - (a) market `shielded_address` + Copy button (`navigator.clipboard.writeText`, fallback
    `execCommand`, "Copied" feedback);
  - (b) canonical compact memo JSON `{"market_id":"...","side":"YES|NO","payout_addr":"..."}`
    and a Copy button;
  - (c) QR code generated locally by `qr.js` (error correction M, UTF-8 byte mode) encoding
    ZIP-321 URI `zcash:<shielded_address>?amount=<zec>&memo=<base64url(memo)>` or without
    `amount`; memo base64url is UTF-8 → base64url without `=` padding of the displayed memo
    string; amount string is used as entered/canonicalized, never added to memo;
  - helper text: optional amount is only a QR/wallet prefill; credited stake is the confirmed
    amount received on-chain; only pools/odds and limited recent tape are public; simulated
    label if applicable.
  - In simulated mode with `simulator_enabled === true`, show "Simulate this bet" button. It is
    enabled only with a positive amount; converts ZEC string to integer zats with string/BigInt
    arithmetic, calls `POST /api/dev/simulate-bet` with market id, side, `amount_zatoshi`
    (JSON number within safe integer range for demo amounts), and `payout_addr`; on success close
    and clear modal, refresh list; on error show safe message inline. Never display payout
    address in public page after modal close.
  - Closing/escaping/reset clears payout address, memo, QR, and timers from DOM; never writes
    them to URL, `localStorage`, session storage, cookies, or analytics.
  - If `qr.js` throws, show inline error and keep address/memo copy available.
- **Escape/privacy**: prevent caching of sensitive modal state; no third-party scripts except
  the Tailwind CDN script tag; QR code never uploaded. Copy buttons use real `<button>` elements
  with labels; modal traps nothing exotic, supports Escape.
- **Formatting**: `formatZec(zats)` converts integer zats to a ZEC string with up to 8 decimals
  using BigInt quotient/remainder (trim trailing zeros only for display, keep at least 2
  decimals in pools), never `zats / 1e8` floating math. Probabilities/multipliers come from the
  API display fields and are shown with `%` / `x`.

### 6.2 Collapsible Admin / Demo panel (`/` collapsed, `/admin` auto-expanded)

- **Placement and token gate**: the single `static/index.html` contains a `<details id="admin-demo-panel">` element collapsed by default on `/` and auto-expanded on `/admin` (there is no
  separate admin page). It contains a password-style token input + "Load admin" button; the
  token lives only in JS memory (never `localStorage`, cookies, URL, or HTML) and is sent only
  in `X-Admin-Token`. The panel uses public `GET /api/markets` for the market list and shows the
  `SIMULATED` badge when applicable. Missing/wrong token only matters on admin calls (`401`
  shown as a safe "Invalid admin token" message).
- **Quick-simulate form**: market select, side, ZEC amount, and payout address input; shown only
  when `simulator_enabled === true`. It converts ZEC to integer zats with string/BigInt
  arithmetic, calls `POST /api/dev/simulate-bet`, clears the result safely, refreshes markets
  immediately, and never persists the payout address. Hidden/disabled in real mode or when
  `ENABLE_SIMULATOR=false`.
- **Create market form**: fields `id`, `question`, `description`, `closes_at` (UTC ISO input),
  optional `shielded_address`; calls `POST /api/markets` with the admin header; shows safe error
  messages (duplicate, invalid input); refreshes the list on `201`. No edit/delete controls.
- **Market admin cards**: pools, status, countdown, and public payout summary (via public
  summary endpoint). For `OPEN` markets show "Resolve YES" and "Resolve NO"; clicking opens a
  confirmation naming market question/id, chosen outcome, total pool in ZEC, and "cannot be
  undone"; on confirm calls `POST /api/markets/{id}/resolve` with `{"outcome":"YES"|"NO"}` and
  refreshes. On `409`, show "Already resolved" and refresh. Never auto-retry.
- **Payout status**: resolved/void cards show the anonymized summary (`payout_job_count`,
  `distributed_tx_count`, `total_distributed` in ZEC, `rounding_dust` in zats,
  `distribution_mode` label `Simulated` or `Pending — real disbursement not implemented`). A
  "View payout queue" button calls `GET /api/admin/markets/{id}/payouts` with the token and
  renders the admin table inside the panel: payout address, amount in ZEC, status, synthetic
  payout txid or `—`, timestamps. This table is the only UI that renders payout addresses; it
  lives in the token-gated panel and successful admin call. Public cards never request or
  render it.
- The admin market list uses public markets + public summaries to stay aligned with the route
  set; there is no `GET /api/admin/markets` list endpoint. `/admin` exists only to serve the
  same page with the panel auto-expanded.

### 6.3 QR library

`static/qr.js` is a small local QR encoder (vendored MIT encoder with its license header, for
example `qrcode-generator` by Kazuhiko Arase, or a compact byte-mode implementation) exposing
exactly `window.ZPredictQR.toSvg(text, options?) -> string`. It returns an inline SVG string
for the ZIP-321 URI at error-correction level M, supports payloads of at least 600 bytes, and
makes no network calls. `app.js` inserts the returned SVG into the QR container. The legacy
`window.QRCode` name and matrix/table renderer are not used. A fixture decode check with a
QR reader (manual or decoder) is part of the demo dry run.

## 7. Scripts & Demo Data

- `scripts/seed.py`: stdlib `urllib.request` HTTP client. Adds the repo root to `sys.path`,
  imports the shared `DEMO_MARKETS` from `app/models.py`, parses CLI `--base-url` (default
  `http://127.0.0.1:8000`), and reads only `ADMIN_TOKEN` from the environment (default dev
  token). There is no `BASE_URL` environment requirement. POSTs each of the three demo markets
  to `/api/markets`; treats `201` and `409 MARKET_EXISTS` as success (idempotent), prints a
  compact summary, exits non-zero on other failures. It never imports or opens SQLite. Startup
  seeding uses the same `DEMO_MARKETS` fixture from `app/models.py` when
  `SEED_DEMO_MARKETS=true`.
- `scripts/simulate_bet.py`: stdlib HTTP client. Adds the repo root to `sys.path`, imports
  `DEMO_FIXTURE_BETS` from `app/models.py` and fixture payout addresses A–D from
  `app/zcash_client.py`, and accepts `--base-url` (default localhost) and `--market-id`
  (optional; if omitted, pick the first market from `GET /api/markets` with `status == "OPEN"`
  and `accepting_bets == true`). Sends exactly five calls to `POST /api/dev/simulate-bet` using
  internal payout addresses A, B, A, C, D (four distinct valid testnet fixture UAs):
  1. YES `50000000` zats (0.50 ZEC) — A
  2. YES `75000000` zats (0.75 ZEC) — B
  3. YES `25000000` zats (0.25 ZEC) — A
  4. NO `40000000` zats (0.40 ZEC) — C
  5. NO `20000000` zats (0.20 ZEC) — D
  Each call prints `#n side amount_zats -> accepted`; after the last call prints the returned
  pools and exits 0. Any non-200 response aborts with a clear message and exit code 1. It never
  writes SQLite or echoes payout addresses. On a fresh DB the fixture yields YES `150000000`,
  NO `60000000`, total `210000000`, probabilities `71.43%` / `28.57%`, multipliers `1.40x` /
  `3.50x`; resolving YES yields 2 simulated payout rows totaling `210000000` zats, dust 0.
- `MockZcashClient.fixture_address(label)` provides deterministic valid testnet UAs for labels
  A–D and seed markets (generated once by the Bech32m helper or taken from ZIP-321 examples;
  hard-coded fixture constants are acceptable and must pass `validate_shielded_address`).
- No background poller is shipped. `RealZcashClient` is a stub; a real poller or webhook sender
  posts normalized deposits to `/api/zcash/ingest`.

## 8. Security, Privacy & Failure Handling

- **Public data allowlist**: `GET /api/markets` selects only `markets` columns; `GET /api/markets/{id}` adds only `side, amount_zats, created_at` from `bets`; public payout summary
  selects only aggregate counts/sums from `payouts`. Never `SELECT *` from `bets`/`payouts` for a
  public response. No endpoint accepts a payout address, txid, or memo as a query parameter.
- **Sensitive data**: `payout_addr`, raw memos, `txid`, `payout_txid`, and admin/ingest tokens
  never appear in public responses, public HTML/JS, URL query strings, cookies, analytics, or
  logs. The only UI that renders `payout_addr` is the token-gated admin queue table. `GET /api/markets/{id}/payouts/summary` and the public market detail never return `txid` or
  `payout_addr`.
- **Validation error redaction**: override FastAPI's `RequestValidationError` handler so
  malformed memo/payout payloads are never echoed back; only safe codes/messages. `MemoError`
  messages are static. Do not log request bodies or exception values containing raw input.
- **Auth**: `hmac.compare_digest` for admin and ingest tokens; tokens come from environment
  only. Simulated-mode defaults are dev-only; real mode refuses to start with default/missing
  tokens. `/admin` HTML contains no token or data. No cookies/sessions/CORS.
- **Resource limits**: question ≤280, description ≤2000, id slug ≤64, txid/memo lengths capped;
  request body size can rely on default ASGI limits plus field checks. Recent bets limit 10;
  polling is read-only. No user-supplied HTML rendered as HTML.
- **Failure handling**: any DB error in `write_tx` rolls back; unexpected exceptions map to
  generic `500 INTERNAL_ERROR`; duplicate deposits are idempotent; duplicate resolution `409`;
  duplicate market `409`; missing market `404`; disabled simulator `404`; wrong token `401`;
  wrong mode `409`; insufficient confirmations `202`; never expose stack traces.
- **Mode safety**: startup mode-consistency check (existing market mode must equal `ZEC_MODE`),
  DB triggers for bet source and payout status, simulator forced off in real mode, no fallback
  to mock. Real mode remains explicitly limited: stub adapter reports `not_implemented`, jobs
  stay pending, no real broadcast.
- **Privacy tradeoffs to document**: the recent bet tape exposes side, amount, and timestamp;
  these can be correlated with on-chain transactions even without addresses. Public payout
  summaries reveal aggregate payout flows. The backend operator can read payout addresses and
  memos. README and demo must disclose these plus simulated demo labels.

## 9. Testing Strategy

`tests/conftest.py`: create a temp `DATABASE_PATH` per test, build `Settings(zec_mode="simulated", seed_demo_markets=False, enable_simulator=..., database_path=tmp)`, `create_app(settings)` with
`TestClient`; helper to create a market and post simulated bets. Use unique DB paths; close
connections. All tests offline.

- **`test_zcash_client.py`** (strict Pydantic + adapters):
  - valid memo round-trip through `MemoPayload` (strict Pydantic v2, `extra="forbid"`, `side`
    literal); malformed JSON, trailing data, >512 bytes, missing/extra/duplicate keys, wrong
    types, empty `market_id`, lowercase side;
  - payout address validation: valid testnet fixture UAs accepted; empty, whitespace, transparent
    (`t...`), Sapling-only, and wrong-network addresses rejected;
  - error messages include safe codes only and never echo the canary memo/payout address;
  - `MockZcashClient` creates unique `sim-...` txids, parsed memo matches inputs, fixture
    addresses all validate; `RealZcashClient` raises `ZcashBackendUnavailable` and fabricates
    nothing. No network calls.
- **`test_pool_math.py`** (pure + DB):
  - fixture YES `150000000` / NO `60000000` → YES payouts A `105000000`, B `105000000`, dust 0;
    NO payouts C `140000000`, D `70000000`, dust 0.
  - rounding example → A `266666666`, B `133333333`, C `0`, dust `1`.
  - single bettor winning → full pool, dust 0; single bettor on winning side among many.
  - same address multiple winning bets → sum of per-bet floors; one job per address.
  - zero-bet side (`winning_pool == 0`) → VOID, full refunds, dust 0; empty market → VOID, zero
    jobs.
  - `fee_bps == 0` and `total_entitled + dust == total_pool` for all normal cases.
  - DB resolution: entitlements persisted on all bets; payout rows only for positive jobs; status
    and timestamps set; second resolve returns `409` and does not add rows or alter pools.
- **`test_api.py`**:
  - `GET /api/markets` and detail shapes; empty pools display `0%` / null multipliers; recent
    bets capped/ordered and only allowed keys.
  - `POST /api/markets`: 401 without token, 201 with token, 409 duplicate, 422 bad slug/past
    close/bad address, idempotent seed.
  - `POST /api/dev/simulate-bet`: 404 when `ENABLE_SIMULATOR=false` or real mode; 200 valid
    updates pools; 422 invalid side/address/amount; 404 unknown market; 409 closed/resolved;
    response lacks `payout_addr`/txid/memo.
  - `POST /api/zcash/ingest`: 401 bad token; 422 malformed memo/no echo; 202 low confirmations;
    200 accepted; duplicate txid idempotent (pools unchanged, `duplicate=true`); source/mode
    mapping; 409 closed/mode mismatch.
  - `POST /api/markets/{id}/resolve`: 401/404/422/409 cases; 200 both outcomes; public summary
    and admin queue after resolve; real-mode jobs `PENDING`, distributed totals 0; simulated
    jobs `SIMULATED_PAID`.
  - concurrency: `asyncio.gather` concurrent deposits and resolve with separate connections;
    pools equal sum of accepted bets and no accepted bet lacks an entitlement.
  - mode consistency startup check: existing simulated market + real settings raises.
- **`test_privacy.py`**:
  - post bets with canary `payout_addr`, `txid`, memo; assert public list/detail/summary,
    simulated response, public summary, and 422 error bodies never contain canary strings.
  - assert recent_bets keys exactly `{"side","amount_zatoshi","created_at"}` and no `txid`,
    `payout_addr`, `source`, or bet id.
  - assert public payout summary keys exactly the 8 allowed fields and no address/txid.
  - assert admin queue returns `payout_addr`/`payout_txid` only with valid admin token; no token
    appears in `GET /admin` HTML/JS.
  - logs capture test: trigger invalid memo/address requests and assert canary strings are not
    emitted to logs.
- **Performance/timing checks (G1, recorded as verification evidence in T036)**: a market with
  100 accepted bets resolves in under 1 second; after loading 1,000 deposits, at least 20
  repeated `GET /api/markets` reads have p95 under 500 ms on localhost; initial `/` render is
  under 2 seconds; a bettor completes Place Bet → artifacts within 30 seconds. The 100-bet
  resolve and repeated-read timings may live in `test_pool_math.py`/`test_api.py` or a recorded
  verification command; keep CI assertions realistic or guard the slow benchmark.
- **CDN-fallback check (G3, T033/T036)**: block `cdn.tailwindcss.com` in the browser, reload,
  and confirm public cards, Place Bet address/memo/copy, local QR, quick simulate, admin
  resolve, and the `SIMULATED` label still work with unstyled HTML.
- **`pytest -q`** must pass without network and be part of the Definition of Done.

## 10. Local Run & `.env.example`

**Prerequisites**: Python 3.11+.

**One-time setup**:

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate    POSIX: source .venv/bin/activate
pip install -r requirements.txt
```

**Run the complete app with one command** (from the repository root):

```bash
uvicorn app.main:app --reload
```

`app/main.py` calls `load_dotenv()` before reading settings, so a `.env` file is loaded
automatically; with no `.env`, simulated-mode defaults work out of the box. Open
`http://127.0.0.1:8000/` for the public page and `http://127.0.0.1:8000/admin` for the admin
view. Startup creates `data/zpredict.db`, applies the schema, verifies mode consistency, and
seeds demo markets idempotently.

**Demo in a second terminal**:

```bash
python scripts/simulate_bet.py --market-id zec-above-100-2026
# optional: python scripts/seed.py
```

Default dev admin token for the local simulated demo: `dev-admin-token-change-me` (from the
defaults/`.env.example`). Change it before exposing the app beyond localhost.

**Optional `.env`** (copy `.env.example` to `.env`: `copy .env.example .env` on Windows,
`cp .env.example .env` on POSIX). `.env.example`:

```dotenv
# --- Core ---
ZEC_MODE=simulated                 # simulated (default) | real
ZEC_NETWORK=testnet                # testnet only in this MVP; mainnet is refused
DATABASE_PATH=data/zpredict.db

# --- Auth: dev-only defaults; real mode refuses these values ---
ADMIN_TOKEN=dev-admin-token-change-me
INGEST_TOKEN=dev-ingest-token-change-me

# --- Simulator / demo ---
ENABLE_SIMULATOR=true              # honored only when ZEC_MODE=simulated
SEED_DEMO_MARKETS=true
RECENT_BETS_LIMIT=10

# --- Zcash confirmations / real-mode stub ---
MIN_CONFIRMATIONS=1
LIGHTWALLETD_URL=
# ZEC_VIEWING_KEY=
```

Notes:

- `ZEC_MODE=real` requires setting non-default `ADMIN_TOKEN` and `INGEST_TOKEN`; it forces
  `simulator_enabled=false`, uses a separate database (startup mode-consistency check fails if
  the DB contains simulated markets), and still runs `RealZcashClient` as a fail-closed stub
  (`backend_status=not_implemented` unless a real adapter is later implemented). Use a separate
  `DATABASE_PATH` such as `data/zpredict-real.db` when switching modes.
- `requirements.txt` pins versions at implementation time (compatible current releases:
  `fastapi`, `uvicorn[standard]`, `aiosqlite`, `pydantic`, `python-dotenv`; test extras
  `pytest`, `httpx`).
- Tests: `pytest -q`.

## 11. Implementation Order & Definition of Done

1. Scaffold `requirements.txt`, `.env.example`, `.gitignore`, package `__init__` files, and
   `app/models.py` constants/models.
2. Implement `app/db.py` DDL/triggers, connection helpers, `write_tx`, `init_db`, and mode check.
3. Implement `app/zcash_client.py` (memo parse/build, Bech32m UA validation, fixtures, Mock and
   Real adapters).
4. Implement `app/services/pool.py` pure `compute_payout_plan`, market/ingest/resolve/summary
   functions, and demo seed data.
5. Implement `app/main.py` settings, lifespan, exception handlers, auth dependencies, all eight
   API routes, static serving, and `/admin` shell route.
6. Build `static/index.html`, `static/app.js`, `static/qr.js` (public + admin, QR, polling,
   modal privacy, payout queue).
7. Write `scripts/seed.py` and `scripts/simulate_bet.py` (HTTP-only).
8. Write tests; run `pytest -q`; run the timing/CDN-fallback checks; run the app and full demo
   flow; write `README.md` (run, env, modes, real vs simulated, privacy tradeoffs, known
   limitations, roadmap, demo steps).
9. Keep `constitution.md` v2.0.0 and `spec.md` mirrors aligned with the final routes/public
   data model; re-run the demo from a clean DB; complete the submission tasks in `tasks.md`.

**Definition of Done**: all eight endpoints work as specified; `uvicorn app.main:app --reload`
starts a clean simulated demo with exactly the three canonical markets; `scripts/simulate_bet.py`
produces the exact fixture pools; resolving YES in simulated mode creates two `SIMULATED_PAID`
rows totaling `210000000` zats with dust 0; a second resolve returns `409`; public surfaces pass
the canary and allowlist privacy tests (including `recent_bets` and public payout summary);
admin queue is token-gated; real-mode stub never fabricates deposits; offline `pytest -q` passes;
the G1 timing checks (100-bet resolve, repeated-read p95, initial render, bet-builder stopwatch)
and G3 CDN-blocked fallback check pass; README and `.env.example` match the code; constitution
and spec mirrors are byte-identical; the ≤3-minute video is posted, the final commit is pushed,
and the website submission reference is saved.

## Complexity Tracking

| Deviation from v1.0 docs | Why needed | Simpler alternative rejected because |
| --- | --- | --- |
| Public recent-bet tape (`GET /api/markets/{id}`) | Brief requires recent anonymized activity on market detail | Returning bet rows with addresses or txids would leak participant data; returning nothing would miss the brief |
| Public aggregate payout summary | Brief requires public anonymized summary | Reusing the admin queue would leak addresses/txids; keeping summary admin-only would miss the brief |
| Admin `POST /api/markets` | Brief requires admin market creation | Direct SQL seeding only would not provide the requested operator flow; a full CMS is still forbidden |
| Admin full payout queue | Operator needs addresses to execute real payouts later; constitution permits token-auth admin data | Reusing the public summary would hide payout addresses needed by the admin; exposing them publicly is forbidden |
| Protected `POST /api/zcash/ingest` | Brief requires a webhook/poller entry point through `ZcashClient.parse_memo()` | Only the simulator would not exercise the shared parse/ingest path or support a future real poller |
