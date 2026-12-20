# zpoly — Private Parimutuel Prediction Market on Zcash

> **Submission status (verified 2026-12-20): NOT READY TO SUBMIT YET.**
> **T001–T037 are implemented and verified (37 of 40 tasks).** The simulated app runs end to end
> (FastAPI API + single-page browser UI + local QR + CLI scripts), **98 offline tests pass**, the
> G1 timing checks and G3 Tailwind-CDN-blocked fallback pass, and a clean-database checklist dry run
> completed in **6.2 s** automated (limit 3:00). Remaining before submission: record and post the
> ≤3-minute demo video (T038), fill final README placeholders and commit/tag/push (T039), and
> submit the website form (T040). No demo video exists yet.

- **Event**: Zcash Build Weekend Kazakhstan (December 19–20, 2026; deadline 2026-12-20 23:59 UTC+5)
- **Category**: **Category I — Payments, Finance & Commerce** ("Improve how people pay, earn, sell,
  and manage money"). zpoly is a payment-and-settlement use case: shielded testnet ZEC payments
  carry JSON bet memos, pools are tracked in integer zatoshi, and resolved markets produce a
  payout queue. All ZEC in the demo is testnet or simulated; this is not a real-money gambling
  product.
- **License**: GNU General Public License v3.0 (GPL-3.0), see [`LICENSE`](./LICENSE)
- **Repository remote**: `https://github.com/cbetaXXX/zpoly.git` (configured as `origin`; public /
  judge access has not been independently verified)
- **Application URL**: not deployed; localhost demo only at `http://127.0.0.1:8000/` (`/admin` for
  the admin view)
- **Submission commit**: the final 40- or 64-character commit hash is recorded in the website
  submission form and is intentionally not embedded here. Last pushed baseline: `cddd3bc`
  (Batch 3 UI, tests, and docs); earlier commits `e80737b` (Batch 1–2 API/services/scripts/tests)
  and `0a33afc` (docs/config). The initial commit `145f2af` contained only `LICENSE`.

## 1. Team

| Name | Role | Public handle |
| --- | --- | --- |
| Тулегенов Султанторе | `[TO CONFIRM BEFORE SUBMISSION: role]` | `@cbetaXXX` |

- Add every confirmed teammate's name and role here before submission (maximum four members; each
  person must register separately on Luma).
- Do not put phone numbers or email addresses in this README; those belong only in the official
  submission form.

## 2. Project Description

### What problem does it solve?

On transparent prediction markets, anyone can inspect wallets and trace who bet on which outcome.
zpoly is a privacy-preserving binary YES/NO parimutuel prediction
market where pools and implied odds are public, while bettor payout addresses and bet payloads are
designed to travel inside Zcash shielded payments and encrypted memos instead of a public order
book.

### Who is it for?

Privacy-conscious testnet users and hackathon judges evaluating applied Zcash payments. It is a
prototype for testnet or simulated funds only, not a real-money gambling product.

### How the main use case works

1. A visitor opens the public single-page market board (`/`) and sees the three seeded markets
   with YES/NO pools, implied probabilities, gross multipliers, countdown/status, and a capped
   recent-bet tape. The board polls `GET /api/markets` every 4 seconds (within the 5-second
   requirement) and refreshes immediately after admin/simulator actions.
2. A bettor clicks **Place Bet**, picks YES or NO (no default side), enters a testnet Zcash
   `utest1...` payout address and an optional ZEC amount, and receives the market's shielded
   address, a copyable canonical JSON memo, and a locally generated inline-SVG ZIP-321 QR code.
   No payout address, memo, or QR payload is written to the URL, cookies, or browser storage.
3. The bet is paid as shielded testnet ZEC (or simulated) to the market's shielded address with
   that memo. In a real deployment the memo would be encrypted on-chain by Zcash shielded note
   encryption; the application adds no memo cryptography of its own.
4. The backend validates the memo through one `ZcashClient` boundary, credits the correct YES or
   NO pool atomically with integer zatoshi accounting, and records the deposit with a unique
   `txid`. In simulated mode, `POST /api/dev/simulate-bet` (or `scripts/simulate_bet.py`) builds a
   synthetic confirmed deposit through `MockZcashClient` using the same memo parser and ingest
   pipeline as `POST /api/zcash/ingest`.
5. The admin resolves an `OPEN` market once with `YES` or `NO` through the Admin / Demo panel (or
   `POST /api/markets/{id}/resolve`). The backend computes each winning bet's payout with integer
   floor division, records payout rows aggregated per payout address, keeps rounding dust
   unallocated, and returns an anonymized aggregate payout summary. Simulated mode marks jobs
   `SIMULATED_PAID` with synthetic references; real mode leaves jobs `PENDING` and never
   broadcasts a payout.

### What works now?

**The simulated app is runnable end to end (API + browser UI + scripts).** `tasks.md` has **37 of
40 tasks completed (T001–T037)** and 3 open (T038–T040: demo video, final placeholders/commit/tag/push,
website form). A git-ignored Python 3.13.5 virtualenv (`.venv/`) was used for verification;
`pytest -q` passes **98 tests**. Browser checks (Playwright + system Chrome) passed the public UI,
QR decode/copy, modal simulator, CLI fixture, Admin / Demo resolve and payout queue, market
creation/duplicate/filters, quick simulate, simulator-flag-off behavior, and Tailwind-CDN-blocked
fallback.

| Item | Current status |
| --- | --- |
| Design and governance documents (`constitution.md`, `spec.md`, `plan.md`, `tasks.md`) | Present |
| `.env.example`, `requirements.txt`, `.gitignore`, `LICENSE` (GPL-3.0), `README.md` | Present |
| Batch 1 core: `app/db.py`, `app/models.py`, `app/zcash_client.py`, pure helpers in `app/services/pool.py` | Present |
| Batch 2: `app/config.py`, `app/main.py` (8 JSON routes + `/`/`/admin`), `app/services/markets.py`, `ingest.py`, `resolve.py`, `scripts/seed.py`, `scripts/simulate_bet.py` | Present — verified live |
| Batch 3: `static/index.html`, `static/app.js`, local `static/qr.js` (single page, Place Bet modal, Admin / Demo panel, inline-SVG QR) | Present — browser checks passed |
| Tests (`tests/conftest.py`, `test_zcash_client.py`, `test_pool_math.py`, `test_api.py`, `test_privacy.py`, `test_ingest_script.py`, `test_market_shielded_addr.py`) | Present - 98 passing |
| Runnable local demo UI + API (simulated mode, local SQLite) | Present — clean-DB dry run and G1/G3 checks passed |
| Demo video, final README placeholders, final commit/tag/push, website form | **Not done (T038–T040)** |

### Architecture

```text
Browser SPA (static/index.html + static/app.js + local static/qr.js)
        │  same-origin HTTP/JSON; polls GET /api/markets every 4 s (<=5 s guarantee)
        ▼
FastAPI routes (app/main.py)
        │  auth guards: X-Admin-Token (or ADMIN_TOKEN) for admin routes;
        │               X-Ingest-Token (or INGEST_TOKEN) for POST /api/zcash/ingest
        ├── service layer (app/services/markets.py, ingest.py, resolve.py)
        │        ▼
        │   pool math and public view (app/services/pool.py)
        │        │  integer zatoshi only; per-bet floor; dust kept on market row
        │        ▼
        │   SQLite (aiosqlite, WAL) — markets, bets, payouts (triggers guard state)
        │
        └── ZcashClient boundary (app/zcash_client.py)
                 ├── MockZcashClient  — simulated deposits + synthetic txid
                 └── RealZcashClient  — fail-closed stub, no live lightwalletd poller

Shielded memo flow:
Wallet (testnet utest1... address + encrypted JSON memo <=512 bytes)
  -> shielded payment to market shielded_address (amount is NOT in the memo)
  -> POST /api/zcash/ingest (INGEST_TOKEN, confirmations >= MIN_CONFIRMATIONS)
     or POST /api/dev/simulate-bet (simulated mode + ENABLE_SIMULATOR=true)
  -> parse_memo validation -> ingest_bet (unique txid, OPEN market, atomic pool update)
  -> admin resolve -> compute_payout_plan -> payouts rows
     (SIMULATED_PAID with synthetic payout_txid, or PENDING in real mode)
```

### Stack

- **Backend**: Python 3.11+ (verified on Python 3.13.5), FastAPI `0.115.14`, Uvicorn `0.34.3`,
  aiosqlite `0.21.0`, Pydantic `2.14.4`, python-dotenv `1.2.4`.
- **Storage**: one local SQLite file (`DATABASE_PATH`, default `data/zpoly.db`), WAL mode,
  foreign keys on, `BEGIN IMMEDIATE` write transactions.
- **Frontend**: static `static/index.html`, `static/app.js`, and `static/qr.js`; Tailwind CSS via
  CDN for styling plus inline fallback CSS so core flows work when the CDN is blocked; vanilla
  JavaScript, no Node/npm/build step; local vendored MIT QR encoder (no external QR service).
- **Tests**: pytest `9.2.0` + httpx `0.28.1`; offline, temporary SQLite databases.
- **Scripts**: `scripts/seed.py`, `scripts/simulate_bet.py`, and the optional
  `scripts/ingest_testnet_tx.py` helper are HTTP-only clients (standard library `urllib`) and
  never import the database layer.

### Demo data and payout example (implemented)

Startup seeding and `scripts/seed.py` create three demo markets:

- `astana-minus20-jan-2027` — "Will Astana record -20°C or colder before 31 January 2027?"
- `kz-rate-cut-q1-2027` — "Will the National Bank of Kazakhstan cut its base rate by 31 March 2027?"
- `zec-above-100-2026` — "Will ZEC trade above $100 on 31 December 2026?"

The reference simulated fixture bets on `zec-above-100-2026`: YES 0.50 ZEC from address A, YES
0.75 ZEC from B, YES 0.25 ZEC from A, NO 0.40 ZEC from C, and NO 0.20 ZEC from D. The API produces
YES 1.50 ZEC, NO 0.60 ZEC, total 2.10 ZEC, implied probabilities 71.43% / 28.57%, and gross
multipliers 1.40x / 3.50x. Resolving YES produces payouts of 1.05 ZEC to A (0.70 + 0.35) and
1.05 ZEC to B: 2 payout jobs, 2 simulated transactions, 2.10 ZEC total simulated distributed,
0 pending, 0 rounding dust. **This flow works through the browser UI, the API, and the CLI
scripts.**

## 3. Zcash Integration

### Why Zcash is relevant

Zcash shielded transactions encrypt the payment and its memo on-chain. zpoly uses that to carry a
private bet instruction (`market_id`, `side`, `payout_addr`) without exposing a public
bet-to-wallet relationship. Zcash does **not** enforce prediction-market rules: pool accounting,
resolution, and payout calculation are application logic run by a centralized operator.

### Tools, protocols, and services used

- **Network**: Zcash **testnet** (`utest1...` unified addresses) or **simulation**. Mainnet is
  refused at settings validation (`ZEC_NETWORK` must be `testnet`). No mainnet or real-value ZEC is
  used or sent; a future real mode would use testnet TAZ only.
- **Shielded payments and memos**: shielded outputs with a UTF-8 JSON memo of at most 512 bytes
  (the Zcash memo limit).
- **Unified addresses**: Bech32m checksum + network HRP validation over testnet `utest1...`
  addresses, implemented in `app/zcash_client.py` without an extra Zcash dependency. This checks
  encoding and network HRP, not every receiver type inside a unified address; the backend is the
  final authority.
- **ZIP-321 payment URIs**: the local QR encodes
  `zcash:<shielded_address>?amount=<ZEC>&memo=<base64url>` (or without `amount`) with base64url
  memo encoding without `=` padding. `amount` is optional and never enters the memo. Wallet
  support for memo QR codes varies; copyable address and memo are always available.
- **lightwalletd / wallet RPC**: not implemented. `RealZcashClient` is a **fail-closed stub**:
  `observe_deposits()` raises `ZcashBackendUnavailable`, and `backend_status` is `not_implemented`
  (empty `LIGHTWALLETD_URL`) or `unavailable`. The token-gated `POST /api/zcash/ingest` entry
  exists and is tested offline for externally normalized deposits, but there is no live
  lightwalletd scanner, wallet RPC, viewing-key handling, or deposit poller.
- **No smart contracts, no AMM, no order book**: parimutuel YES/NO pools only.
- **Not yet verified on-chain**: no Zcash transaction has been sent to or observed from the network
  by this repository; all deposits in the current demo are synthetic or test-supplied.

### Encrypted memo schema (implemented)

The memo is carried inside the shielded transaction and encrypted by Zcash note encryption. It
contains exactly these three string keys (placeholder address shown):

```json
{"market_id":"zec-above-100-2026","side":"YES","payout_addr":"utest1..."}
```

Validation rules from the design, implemented in `app/zcash_client.py` and `app/models.py`:

- UTF-8 JSON object with exactly `market_id`, `side`, and `payout_addr` (no extra keys); strict
  string types; at most 512 UTF-8 bytes.
- `side` exactly uppercase `YES` or `NO`.
- `payout_addr` a non-empty valid shielded unified address for the configured network (testnet
  `utest1...`).
- `market_id` an existing market that is `OPEN` before `closes_at` (checked at ingest time).
- Confirmed output amount a positive integer in zatoshi. Amount is **not** a memo field.
- `bets.txid` is globally unique, so one transaction can carry at most one accepted bet.

### What Zcash guarantees vs. what zpoly and others control

| Layer | Responsibility |
| --- | --- |
| Zcash protocol (when a real shielded transaction is used) | Confidentiality of shielded note/memo contents on-chain; spend-key authorization of funds; testnet TAZ has no real-money value |
| zpoly backend and operator | Memo schema validation, market open/close checks, `txid` uniqueness, atomic pool updates, integer payout math, rounding policy, access tokens; the operator is trusted and centralized |
| Third parties | User's wallet must support the right testnet, shielded memo entry, and optionally ZIP-321 memo QR; `lightwalletd`/wallet RPC would be needed for a live adapter (not implemented); Tailwind CDN serves styling only and receives no bet data from the app |
| Simulated or experimental | `MockZcashClient`, synthetic deposits/`txid`s, simulated payout jobs, fail-closed `RealZcashClient`, and all FROST multisig/decentralized-oracle ideas (roadmap only) |

The centralized operator can read memos and payout addresses, can censor or freeze deposits, can
misresolve a market, and is a single point of trust for escrow. This MVP is **not trustless**.

### What information remains private and who can see it

| Data | Public | Admin / operator | Notes |
| --- | --- | --- | --- |
| Market question, status, outcome, receiving `shielded_address` | Yes | Yes | Receiving address is public payment metadata, not a bettor address |
| Aggregate YES/NO pools, total, probabilities, multipliers | Yes | Yes | Integer zatoshi totals in the API; display probabilities/multipliers are derived for display only |
| `recent_bets` tape | Yes | Yes | Max 10 newest entries (configurable), exactly `side`, `amount_zatoshi`, `created_at` (exact ingestion time) |
| Public `payout_summary` | Yes, after resolution | Yes | Aggregate counts/totals only; `null` while `OPEN`; no addresses or txids |
| `payout_addr` for each bet / payout job | **No** | Yes, via token-gated admin queue | Never in public API, public HTML/JS, or logs |
| `txid`, synthetic `payout_txid`, raw memo | **No** | Yes, internally / admin queue | Never in public responses or logs |
| Admin token / ingest token | **No** | Operator only | Shared secrets in environment variables; admin token stays in browser JS memory only, never in URLs, storage, cookies, or public DOM |

**Privacy tradeoffs (explicit):** exact `amount_zatoshi` and exact ingestion `created_at` in
`recent_bets` can be correlated with on-chain amounts and timing; aggregate payout totals reveal
some flow information; the operator sees everything in memos and payout addresses; on-chain
amount/timing metadata still leaks; the Tailwind CDN sees page-load metadata; there is no Tor,
mixing, or network-level anonymity. zpoly must not be described as fully anonymous or trustless.

## 4. Pool Math, Real vs. Simulated

### Integer payout math and dust rule

All stored and computed money values are integer zatoshi (`1 ZEC = 100_000_000 zats`); the 0% fee
is fixed (`fee_bps = 0`). The browser parses/formats ZEC strings with BigInt/string arithmetic for
display and inputs only; floats never touch accounting.

- `total_pool = yes_pool_zats + no_pool_zats`; `winning_pool = pool_zats[outcome]`.
- **Normal case (`winning_pool > 0`)**: for each bet `b`, winners get
  `entitlement = (b.amount_zats * total_pool) // winning_pool` (Python integer floor division,
  product computed before division); losers get `0`. Market status is `RESOLVED`.
- **VOID case (`winning_pool == 0`, including an empty market)**: each bet is refunded
  `entitlement = b.amount_zats`; status is `VOID`, `outcome` is `NULL`. An empty market has zero
  payout rows.
- **Per-address aggregation**: payout rows are summed per `payout_addr` (one row per address,
  sorted by address), dropping zero totals. Floors are taken per bet, not after aggregation.
- **Rounding dust**: `rounding_dust_zats = total_pool - sum(entitlements)`; it stays on the market
  row unallocated, is never paid to anyone, and is never an operator fee. Normal-case dust is
  `< number_of_winning_bets` zatoshi; VOID dust is always `0`. `total_entitled + dust == total_pool`
  in every resolution.
- **Display values** (probabilities and multipliers) are rounded decimals for the UI only and are
  never reused for payouts.

### Real vs. Simulated

| Aspect | Simulated mode (implemented, default) | Real mode (implemented fail-closed boundary, no live Zcash) |
| --- | --- | --- |
| Adapter | `MockZcashClient`: deterministic fixture testnet addresses, synthetic deposit `txid = sim-<uuid>`, `source = simulated` | `RealZcashClient` fail-closed stub (`observe_deposits()` raises; `backend_status` `not_implemented` / `unavailable`); never fabricates deposits |
| Activation | `ZEC_MODE=simulated` and `ENABLE_SIMULATOR=true` (defaults) | `ZEC_MODE=real`, non-default different `ADMIN_TOKEN`/`INGEST_TOKEN`, `ZEC_NETWORK=testnet`; simulator is forced off; startup rejects an existing DB containing simulated markets |
| Deposit entry | `POST /api/dev/simulate-bet` (no token, simulator-gated) and `scripts/simulate_bet.py`; `POST /api/zcash/ingest` also works in simulated mode with the ingest token | `POST /api/zcash/ingest` with `X-Ingest-Token` and `confirmations >= MIN_CONFIRMATIONS` for externally normalized deposits; no live lightwalletd poller exists |
| On-chain ZEC | None; synthetic deposits and synthetic `txid` | None in this repository; no transaction has been sent or observed; a future adapter would accept normalized testnet deposits |
| Payout jobs | `SIMULATED_PAID` with synthetic `payout_txid` and `settled_at`; summary reports simulated distributed counts/totals | `PENDING`, no `payout_txid`/`settled_at`; distributed counts/totals are `0`; **no real payout broadcast in any mode** |
| Mode isolation | Default; visible `SIMULATED` badge in UI; public `mode` / `simulator_enabled` metadata | Startup fails if existing DB markets have the other mode; no fallback to mock; use a separate `DATABASE_PATH` |
| Demo honesty | Every simulated bet and payout is disclosed; simulated volume is never presented as on-chain activity | Must not claim live Zcash support unless a real adapter is actually implemented and tested |

**Bottom line:** the demo is simulated only. The real adapter is a fail-closed stub, not a working
testnet integration, and the application never broadcasts real payouts. Any statement that says
"Live Adapter Ready", "real Zcash integration", or "working payouts" would be false for this
repository today.

## 5. Repository Map & Exact File Paths

```text
.env.example
.gitignore
requirements.txt                     # pinned runtime + test dependencies
README.md
LICENSE                              # GNU GPL v3.0
constitution.md                      # v2.0.0 (amended 2026-12-20)
spec.md
plan.md
tasks.md                             # 40 tasks; 37 complete (T001-T037), 3 open (T038-T040)
.specify/feature.json                # points to specs/001-zpoly-mvp
.specify/memory/constitution.md      # mirror of constitution.md
specs/001-zpoly-mvp/spec.md
specs/001-zpoly-mvp/plan.md
specs/001-zpoly-mvp/tasks.md
app/__init__.py
app/config.py                        # Settings (env-driven, fail-closed validation)
app/db.py                            # aiosqlite connect/init, schema DDL, indexes, triggers, write_tx
app/models.py                        # constants, AppError, Pydantic models, strict MemoPayload, 3 markets, 5 fixture bets
app/zcash_client.py                  # ZcashClient, Bech32m validation, memo parse/build, Mock/Real stub, factory
app/main.py                          # FastAPI app factory, lifespan, auth, error handlers, 8 JSON routes, static/SPA serving
app/services/__init__.py
app/services/pool.py                 # pure PayoutPlan/compute_payout_plan/public_market/time helpers
app/services/markets.py              # list/detail (recent_bets allowlist), admin create, idempotent seed
app/services/ingest.py               # idempotent txid ingestion, 202 pending below MIN_CONFIRMATIONS, mode checks
app/services/resolve.py              # atomic resolve, VOID, payout rows, public summary, admin payout queue
static/index.html                    # single-page public + collapsible Admin / Demo panel (Tailwind CDN + fallback CSS)
static/app.js                        # polling, cards, filters, countdowns, detail, Place Bet modal, admin panel, QR
static/qr.js                         # local vendored MIT qrcode-generator wrapped as window.ZpolyQR.toSvg
scripts/seed.py                      # HTTP-only idempotent seeding (CLI --base-url, ADMIN_TOKEN env)
scripts/simulate_bet.py              # HTTP-only five-bet fixture client (CLI --base-url, --market-id)
scripts/ingest_testnet_tx.py         # optional HTTP-only helper: forward a Testnet tx payload to /api/zcash/ingest
tests/conftest.py                    # temp DB, Settings, TestClient, admin/ingest header, market/simulate fixtures
tests/test_zcash_client.py           # memo schema, address validation, adapters
tests/test_pool_math.py              # pure math + DB resolution/replay/rounding/VOID/real mode/concurrency/timed 100-bet
tests/test_api.py                    # public/admin routes, auth, simulate/ingest, resolve, settings, static shell
tests/test_privacy.py                # public allowlists, canary absence, admin-only queue, log redaction, static assets
tests/test_ingest_script.py          # unit tests for optional ingest_testnet_tx.py helper (no network)
tests/test_market_shielded_addr.py   # fixture default vs MARKET_SHIELDED_ADDR override tests
data/zpoly.db                     # runtime SQLite (git-ignored; created when the app runs)
```

There is no `.env` in the checkout; `.env`, `.env.*` (except `.env.example`), `data/`, SQLite
files, caches, and `.venv/` are git-ignored. Runtime files are not tracked.

## 6. Installation

### Prerequisites

- Python 3.11+ (verified on Python 3.13.5; Python 3.11/3.12 not separately tested)
- A modern browser (tested with system Chrome via Playwright; no browser automation is needed at
  runtime). A network connection is optional: Tailwind CDN is used for styling, and the app has
  inline fallback CSS so core flows work when the CDN is blocked.
- No Node.js, npm, Docker, PostgreSQL, or Redis is required to run the app. (Playwright/browser
  checks used only a temporary external test harness, not runtime dependencies.)
- A Zcash testnet wallet only if manually testing real testnet payments later; not needed for
  simulated mode.

### Dependencies (`requirements.txt`, pinned)

- Runtime: `fastapi==0.115.14`, `uvicorn[standard]==0.34.3`, `aiosqlite==0.21.0`,
  `pydantic==2.14.4`, `python-dotenv==1.2.4`
- Tests: `pytest==9.2.0`, `httpx==0.28.1`

### Installation commands (verified on Python 3.13.5)

```bash
python -m venv .venv
# Windows (cmd/PowerShell): .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

## 7. Running the Project

### Quick start (one command)

```bash
# Optional: copy the example environment file
# Windows (cmd/PowerShell): copy .env.example .env
# macOS/Linux: cp .env.example .env

# Start the complete simulated app from the repository root
uvicorn app.main:app --reload
```

With no `.env`, simulated-mode defaults work out of the box. Startup creates
`data/zpoly.db`, applies the schema, verifies mode consistency with any existing database, and
idempotently seeds the three demo markets. To bind a different port, add `--port 8012` and pass
`--base-url http://127.0.0.1:8012` to the scripts.

Current URLs (default port 8000):

- Public single-page app: `http://127.0.0.1:8000/`
- Admin view (same page, Admin / Demo panel auto-expanded): `http://127.0.0.1:8000/admin`
- Static assets: `/static/app.js` and `/static/qr.js` (local; Tailwind is the only external asset)
- JSON API: `http://127.0.0.1:8000/api/markets` etc.

### Second-terminal demo commands (verified live)

```bash
# Idempotent 3-market seed over HTTP (reads ADMIN_TOKEN from the environment; dev default works)
python scripts/seed.py

# Five simulated fixture bets on the ZEC market via POST /api/dev/simulate-bet
python scripts/simulate_bet.py --market-id zec-above-100-2026
```

Both scripts accept `--base-url` (default `http://127.0.0.1:8000`). `scripts/seed.py` sends
`X-Admin-Token` from the `ADMIN_TOKEN` environment variable (falling back to the dev default
`dev-admin-token-change-me`), so set `ADMIN_TOKEN` if you changed it in `.env`. The dev admin
token is a placeholder for local simulated demos only; change it before exposing the app, and
never commit a real `.env`.

### Optional helper: forward a real Testnet transaction payload

`scripts/ingest_testnet_tx.py` is an optional HTTP-only helper for a real Zcash Testnet
transaction observed externally. It builds the canonical JSON memo from the CLI arguments and
sends the normalized payload to `POST /api/zcash/ingest` with `X-Ingest-Token`; it never queries
the chain and never hardcodes a token. Read the token from the `INGEST_TOKEN` environment
variable (preferred) or pass `--ingest-token`:

```bash
export INGEST_TOKEN="your-ingest-token"   # PowerShell: $env:INGEST_TOKEN = "your-ingest-token"
python scripts/ingest_testnet_tx.py \
  --base-url http://127.0.0.1:8000 \
  --txid <real-testnet-txid> \
  --market-id zec-above-100-2026 \
  --side YES \
  --amount-zatoshi 50000000 \
  --payout-addr utest1... \
  --confirmations 3
```

The helper validates `side` (`YES`/`NO`), positive integer `amount_zatoshi`, and non-empty
`payout_addr` before sending. It prints `ACCEPTED` for HTTP `200`/`201`, `PENDING confirmations`
for HTTP `202` (below the server's `MIN_CONFIRMATIONS`; no pool change), and `DUPLICATE txid` for
an idempotent replay (the ingest endpoint returns HTTP `200` with `duplicate: true`, or a `409`
duplicate error if a deployment maps it that way). Other errors (for example `401` or a closed
market) go to stderr with a non-zero exit code. The default simulated mode is unchanged.

To resolve the fixture market from a terminal (or use the Admin / Demo panel in `/admin`):

```bash
curl -X POST http://127.0.0.1:8000/api/markets/zec-above-100-2026/resolve \
  -H "Content-Type: application/json" \
  -H "X-Admin-Token: dev-admin-token-change-me" \
  -d '{"outcome":"YES"}'
```

Windows PowerShell equivalent (verified; `Invoke-RestMethod` avoids PowerShell's native-argument
quote handling):

```powershell
$headers = @{ "X-Admin-Token" = "dev-admin-token-change-me" }
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:8000/api/markets/zec-above-100-2026/resolve" -Headers $headers -ContentType "application/json" -Body '{"outcome":"YES"}'
```

You can also resolve from the Admin / Demo panel in `/admin`. A second identical resolve returns
`409` with `{"error":{"code":"MARKET_ALREADY_RESOLVED",...}}`.

### Environment variables from `.env.example`

| Variable | Value in `.env.example` | Behavior | Implementation status |
| --- | --- | --- | --- |
| `ZEC_MODE` | `simulated` | `simulated` (default) or `real`; invalid values fail startup; real mode is the fail-closed stub only | Read by `app/config.py`; validated at startup |
| `ZEC_NETWORK` | `testnet` | Testnet only; `mainnet` is refused at settings validation | Read by `app/config.py` |
| `DATABASE_PATH` | `data/zpoly.db` | SQLite file path; parent directory created on init; runtime `data/` is git-ignored | Read by `app/config.py`; created at runtime |
| `ADMIN_TOKEN` | `dev-admin-token-change-me` | Shared admin secret for `X-Admin-Token` (alias `ADMIN_TOKEN`) on `POST /api/markets`, resolve, and admin payout queue; real mode refuses default/missing value; must differ from `INGEST_TOKEN` | Read by `app/config.py`; dev-only default, rejected in real mode |
| `INGEST_TOKEN` | `dev-ingest-token-change-me` | Separate shared secret for `X-Ingest-Token` (alias `INGEST_TOKEN`) on `POST /api/zcash/ingest` in both modes; real mode refuses default/missing value | Read by `app/config.py`; dev-only default, rejected in real mode |
| `ENABLE_SIMULATOR` | `true` | Effective only when `ZEC_MODE=simulated`; gates `POST /api/dev/simulate-bet` and UI simulator controls; forced off in real mode; public `simulator_enabled` reflects the effective value | Read by `app/config.py` |
| `SEED_DEMO_MARKETS` | `true` | Idempotently seed the three demo markets at startup in simulated mode; real mode skips demo seeding and logs a warning; set `false` for tests / script-driven seeding | Read by `app/config.py` |
| `RECENT_BETS_LIMIT` | `10` | Maximum number of newest public `recent_bets` entries | Read by `app/config.py` |
| `MIN_CONFIRMATIONS` | `1` | Ingest calls below this confirmation count return `202 pending: true` without writing; no credit until met | Read by `app/config.py` |
| `LIGHTWALLETD_URL` | empty | Reserved for the real adapter; empty means the real stub reports `not_implemented`; non-empty reports `unavailable`; unused by simulation | Reserved; real adapter not implemented |
| `MARKET_SHIELDED_ADDR` | commented out (`# MARKET_SHIELDED_ADDR=utest1...`) | Optional live Testnet unified address; when set, validated with the existing Bech32m/HRP validator and returned as market `shielded_address` for new/seeded markets (Place Bet modal and ZIP-321 QR); unset keeps fixture addresses | Read by `app/config.py`; validated by `app/zcash_client.py` at client creation |
| `ZEC_VIEWING_KEY` | commented out (`# ZEC_VIEWING_KEY=`) | Placeholder only; not consumed by MVP settings or the fail-closed real stub; never commit a real viewing key | Not used |

Secrets and privacy: keep `.env` out of Git, use placeholders in docs and videos, and never put
tokens, private keys, seed phrases, or viewing keys in screenshots, logs, or the demo video.

### API surface (implemented in `app/main.py`)

All JSON errors use `{"error":{"code":"SAFE_CODE","message":"Human-readable static message"}}`;
responses never echo request bodies or sensitive inputs. JSON responses carry
`Cache-Control: no-store`.

| # | Method | Path | Auth | Behavior |
| --- | --- | --- | --- | --- |
| 1 | `GET` | `/` | Public | Single-page market board, Place Bet modal, market detail, collapsible Admin / Demo panel (`Cache-Control: no-cache`) |
| 2 | `GET` | `/admin` | Public shell, no data | Same page with Admin / Demo panel auto-expanded |
| 3 | `GET` | `/api/markets` | Public | `mode`, `simulator_enabled`, `server_time`, and markets with aggregate pools, probabilities, multipliers |
| 4 | `GET` | `/api/markets/{market_id}` | Public | One market plus capped `recent_bets` (`side`, `amount_zatoshi`, `created_at` only); `404` if missing |
| 5 | `POST` | `/api/markets` | `X-Admin-Token` | Create an `OPEN` market (`201`); duplicate `409 MARKET_EXISTS`; invalid `422`; omitted `shielded_address` uses `MARKET_SHIELDED_ADDR` if configured, else Mock fixture in simulated mode (required in real mode without override) |
| 6 | `POST` | `/api/markets/{market_id}/resolve` | `X-Admin-Token` | Resolve `OPEN` market `YES`/`NO` once; integer payouts; `200` market + anonymized summary; replay `409 MARKET_ALREADY_RESOLVED` |
| 7 | `GET` | `/api/markets/{market_id}/payouts/summary` | Public | `payout_summary: null` while `OPEN`; aggregate 8-field summary after resolution/VOID; no addresses or txids |
| 8 | `GET` | `/api/admin/markets/{market_id}/payouts` | `X-Admin-Token` | Full payout queue with `payout_addr`, `payout_txid`, status, timestamps, `backend_status`; `409 MARKET_NOT_RESOLVED` while `OPEN`; admin only |
| 9 | `POST` | `/api/dev/simulate-bet` | Simulator gate (no token) | Synthetic confirmed memo deposit (`market_id`, `side`, `amount_zatoshi`, `payout_addr`); only when simulated mode and `ENABLE_SIMULATOR` are enabled, else `404 SIMULATOR_UNAVAILABLE` |
| 10 | `POST` | `/api/zcash/ingest` | `X-Ingest-Token` | Externally normalized memo deposit (`txid`, `memo`, `amount_zatoshi`, `confirmations`); `202` pending below `MIN_CONFIRMATIONS`; `200` accepted/duplicate; shared ingest pipeline |

The **collapsible Admin / Demo panel** on `/` and `/admin` contains: a password token input kept
only in JS memory, market creation, one-time YES/NO resolution with confirmation, a token-gated
payout queue view, and a quick-simulate form (hidden when the effective simulator flag is off).

## 8. Testing

### Current testing reality

Batch 1-3 tests pass offline: **98 passed** with `pytest -q` (verified with
`.venv\Scripts\python.exe -m pytest -q`, Python 3.13.5, 1 existing Starlette TestClient
deprecation warning). Coverage includes memo/address/adapter validation, pure and DB payout math,
rounding dust, VOID, idempotent replay, concurrent deposits, deposit-vs-resolve race, timed
100-bet resolution, all 8 JSON API routes, auth headers, simulator gating, ingest 202
pending/idempotency, startup mode consistency, public allowlists, privacy canaries, log redaction,
and static UI shell/asset checks.

Final verification (T036/T037, 2026-12-20):

- `pytest -q`: **98 passed** (6.3 s); `python -m compileall -q app scripts tests`: exit 0;
  `node --check static/app.js` and `node --check static/qr.js`: exit 0.
- G1 (a) timed resolve of 100 accepted bets: **0.019 s** (limit < 1.0 s), measured by
  `tests/test_pool_math.py::test_timed_100_bet_resolution_under_one_second`.
- G1 (b) after loading 1,000 deposits, 30 repeated `GET /api/markets` reads: **p95 5.2 ms**
  (median 4.19 ms, max 5.44 ms; limit < 500 ms), live uvicorn on localhost.
- G1 (c) initial `/` render: **23 ms** app timing / 594 ms wall including navigation (limit < 2 s).
- G1 (d) Place Bet → address/memo/QR stopwatch: **832 ms** (limit < 30 s).
- Fixture pool refresh latency in browser: **2831 ms** (also 3722 ms in the timed dry run; limit
  < 5 s). QR decoded with jsQR to the exact ZIP-321 URI with and without optional `amount`;
  clipboard copy verified.
- G3 Tailwind CDN blocked (`cdn.tailwindcss.com` aborted in Playwright): **PASS** — `SIMULATED`
  badge, public cards, Place Bet address/memo/copy, local QR, quick simulate, and admin resolve
  all worked with inline fallback styling.
- `ENABLE_SIMULATOR=false`: panel quick-simulate section and modal simulator controls hidden.
- Clean-DB dry run (T037): `scripts/seed.py` twice (3 created, then 0 created / 3 existed), CLI
  five-bet fixture, exact pools/summary, admin queue (2 rows, A/B, 1.05 ZEC each, `SIMULATED_PAID`),
  replay `409`, privacy checks and server-log audit all passed; automated checklist flow **6.2 s**
  (limit 180 s).
- Privacy audit: public API responses, `/`, `/admin`, `/static/app.js`, `/static/qr.js`, and
  server logs contained no tokens, fixture payout addresses, memos, or txids; public payout
  summary allowlist and `recent_bets` allowlist verified.

### Test commands

```bash
pytest -q
python -m compileall -q app scripts tests
node --check static/app.js
node --check static/qr.js
```

Test files:

- `tests/conftest.py` — temp DB, Settings, TestClient, admin/ingest header, market/simulate/memo fixtures
- `tests/test_zcash_client.py` — memo parsing, strict Pydantic validation, address checks, adapters
- `tests/test_pool_math.py` — pure payout/display math + DB resolution, rounding, VOID, real-mode pending, concurrency, timed 100-bet resolve
- `tests/test_api.py` — public/admin routes, auth, simulate/ingest gating, resolve, settings, static shell
- `tests/test_privacy.py` - public allowlists, canary absence, admin-only queue, log redaction, static assets
- `tests/test_ingest_script.py` - optional ingest helper validation, token source, canonical payload, status output
- `tests/test_market_shielded_addr.py` - default fixture address vs `MARKET_SHIELDED_ADDR` override and validation

### Verified expected results

- Valid fixture deposits update the correct pool exactly once; duplicate `txid`, malformed memo,
  invalid address, closed market, and wrong-mode deposits change nothing.
- The simulated fixture on `zec-above-100-2026` reaches YES 1.50 ZEC, NO 0.60 ZEC, total 2.10 ZEC,
  probabilities 71.43% / 28.57%, multipliers 1.40x / 3.50x.
- Resolving YES produces two `SIMULATED_PAID` payout rows of 1.05 ZEC each (A and B), summary
  `payout_job_count=2`, `distributed_tx_count=2`, `pending_job_count=0`,
  `total_entitled_zatoshi=total_distributed_zatoshi=210000000`, `rounding_dust_zatoshi=0`; a second
  resolve returns `409` with no changes.
- The rounding example (YES pool 3 ZEC: A 2, B 1; NO pool 1 ZEC: C 1; resolve YES) gives A
  `266,666,666` zatoshi, B `133,333,333` zatoshi, C `0`, and `1` zatoshi unallocated dust.
- Paying only on the declared winning side with zero bets resolves `VOID` with full refunds; an
  empty market resolves `VOID` with zero payout rows.
- Public responses, DOM, and logs contain no fixture payout-address canaries, txids, or memo
  bodies; `recent_bets` keys are exactly `side`, `amount_zatoshi`, `created_at`.

### Manual verification of the core demo

1. Start the app with a clean `DATABASE_PATH`; open `/` and check the three seeded markets, pools,
   odds, multipliers, countdown, and `SIMULATED` label.
2. Open Place Bet, choose YES, enter a valid testnet unified address and optional amount; verify
   shielded address, memo JSON, copy buttons, and scannable inline-SVG QR; verify the amount is
   absent from the memo and optional in the QR.
3. Run the five-bet CLI fixture (or the Admin / Demo quick-simulate form); verify pools, odds, and
   `recent_bets` update within 5 s without exposing payout addresses.
4. In `/admin` (or the expanded Admin / Demo panel), enter the admin token, resolve YES, verify
   the summary (2 jobs, 2 simulated tx, 2.10 ZEC simulated, 0 pending, 0 dust) and token-gated full
   payout queue, then verify a second resolve returns `409`.
5. Inspect public API responses and DOM: no `payout_addr`, `txid`, or memo; `recent_bets` and
   public payout summary contain only their allowlisted fields.
6. Run `pytest -q`; record the demo video after T038.

## 9. Known Limitations & Roadmap

### Current submission gaps (T038–T040)

- **Demo video and final submission package are missing.** The simulated app, 98 offline tests,
  browser smoke, G1/G3 checks, and dry run pass, but no ≤3-minute video has been recorded, final
  README placeholders (team role, Telegram demo link) are not filled, the final commit/tag/push has
  not been done, and the website submission form is not submitted.
- **README updates for T034–T037 are in the working tree.** Last pushed `HEAD` is `cddd3bc`
  (Batch 3); the final verification README/tasks updates still need to be committed and pushed in
  T039 together with the video link and placeholders.
- **No on-chain Zcash transaction has been demonstrated.** All deposits in the demo are simulated
  or test-supplied through the normalized ingest entry.

### Design and Zcash limitations (even after implementation)

- **Centralized operator and oracle:** A single admin token selects outcomes; there is no dispute
  or appeal mechanism. The operator controls market receiving keys/escrow, can see memos and
  payout addresses, and can censor, freeze, misresolve, or fail to pay. Users must trust the
  operator. This is not trustless.
- **No real payouts:** The application never broadcasts ZEC payouts. Simulated mode marks jobs
  `SIMULATED_PAID` with synthetic references; real mode leaves jobs `PENDING` with zero
  distributed totals. Winners are not paid by this MVP.
- **Real adapter is a stub:** `RealZcashClient` is a fail-closed stub with no lightwalletd scanner,
  wallet RPC, viewing-key handling, or deposit poller. The token-gated `POST /api/zcash/ingest`
  entry exists and is tested offline for externally normalized deposits, but no live testnet
  deposit has been ingested. `ZEC_VIEWING_KEY` is a commented placeholder and unused.
- **Testnet/simulation only:** Mainnet is refused. No mainnet custody, real funds, fiat,
  real-money gambling, KYC/AML, or legal compliance tooling.
- **One bet per transaction:** `bets.txid` is globally unique; a transaction with multiple
  qualifying memo outputs is not split into multiple bets. Reorg/confirmation handling is a
  simple threshold (`MIN_CONFIRMATIONS`), not a production indexer.
- **Privacy tradeoffs:** The public `recent_bets` tape exposes exact side, exact amount, and exact
  ingestion timestamp, which can be correlated with chain metadata. The public payout summary
  exposes aggregate payout flows. The operator sees all memos and payout addresses. On-chain
  amount/timing metadata, Tailwind CDN page-load metadata, and lack of Tor/mixing remain. Do not
  claim full anonymity, "trustless", "production-ready", "audited", or "mainnet-ready".
- **Shared static credentials:** One admin token and one ingest token, no roles, per-operator
  audit trail, rotation, 2FA, or HSM. Dev defaults in `.env.example` are public placeholders and
  must never be used for an exposed deployment.
- **Scale and operations:** Single FastAPI process and SQLite single-writer database; target is a
  local demo (~50 concurrent visitors, up to 1,000 deposits). No TLS termination, rate limiting,
  backups, monitoring, horizontal scaling, or DDoS protection.
- **Tailwind CDN dependency:** Styling loads from `https://cdn.tailwindcss.com`; the inline
  fallback CSS keeps core flows usable unstyled if the CDN is blocked, but the page is not
  pixel-identical offline.
- **Product scope:** Fixed 0% fee, manual one-time resolution, no accounts, no per-user claims,
  no order book/AMM/partial fills/multi-outcome markets, no native mobile app, no complex charts,
  no market edit/delete, only three seeded demo markets plus admin creation. ZIP-321 memo QR
  support varies by wallet; copyable address and memo are the fallback.
- **Unaudited:** No security, cryptography, or financial audit has been performed.

### Production roadmap (none of this is implemented)

| Area | MVP implementation | Production roadmap |
| --- | --- | --- |
| Custody / escrow | Centralized operator controls market receiving keys and testnet escrow | **FROST t-of-n threshold multisig** custody with separated signers and spending policy |
| Resolution | Single admin token / centralized oracle | **Decentralized oracle** with independent reporters, commit-reveal, dispute/challenge window, and fallback resolution |
| Payouts | Computed entitlements + simulated jobs; real jobs pending | Threshold-signed automated payouts with idempotent queue, retries, fee management, and reconciliation |
| Zcash ingestion | Mock by default; fail-closed real stub; token-gated normalized ingest entry | Hardened lightwalletd/wallet indexer with confirmations, reorg handling, key isolation, monitoring |
| Privacy | Shielded memo, aggregate public API, capped recent tape, aggregate summary | Viewing-key separation, minimized retention, configurable tape/summary visibility, metadata hardening, independent audit |
| Operations | One process, SQLite, shared tokens | Hardened deployment, scoped operator auth/audit, TLS, rate limits, backups, monitoring, non-custodial claims |

## 10. Existing Work, Third-Party Components & AI Assistance

### Work completed before and during Build Weekend

- The repository's initial commit (`145f2afe69bd5afc44e864c4476df9e6542d32c7`) contains only
  `LICENSE` (GPL-3.0). There was no application code or README content in that commit.
- During Build Weekend (December 19–20, 2026), the team defined the zpoly product constraints
  and an AI coding agent drafted `constitution.md`, `spec.md`, `plan.md`, `tasks.md`,
  `.env.example`, this `README.md`, the Batch 1 core modules (`app/db.py`, `app/models.py`,
  `app/zcash_client.py`, pure helpers in `app/services/pool.py`), Batch 2 API/services/scripts/
  tests (`app/config.py`, `app/main.py`, `app/services/markets.py`, `ingest.py`, `resolve.py`,
  `scripts/seed.py`, `scripts/simulate_bet.py`, `tests/*`), and Batch 3 UI (`static/index.html`,
  `static/app.js`, local `static/qr.js`, with the MIT-licensed qrcode-generator vendored inside
  `qr.js`).
- Demo video, final README placeholders, final commit/tag/push, and website form are still to be
  completed and must be accurately described here before submission.

### AI assistance disclosure

Significant AI assistance was used for the specification, architecture/planning, task breakdown,
documentation, Batch 1–3 code/UI/tests, and T034–T037 verification in this repository (OpenCode
coding agent). The team must review every artifact, be able to explain the implementation, and
disclose any AI-generated application code added later. Do not submit code or claims the team
cannot explain or demonstrate.

### Reused code and third-party components

Dependencies are installed from `requirements.txt` (verified on Python 3.13.5). The QR encoder is
vendored locally into `static/qr.js`; no external QR service is used.

| Component | Purpose | License | Status |
| --- | --- | --- | --- |
| FastAPI | Web API | MIT | Installed dependency (`0.115.14`) |
| Uvicorn (`uvicorn[standard]`) | ASGI server | BSD-3-Clause | Installed dependency (`0.34.3`) |
| aiosqlite | Async SQLite access | MIT | Installed dependency (`0.21.0`) |
| Pydantic | Strict request/memo models | MIT | Installed dependency (`2.14.4`) |
| python-dotenv | Load `.env` for single-command run | BSD-3-Clause | Installed dependency (`1.2.4`) |
| pytest | Offline tests | MIT | Installed test dependency (`9.2.0`) |
| httpx | TestClient transport | BSD-3-Clause | Installed test dependency (`0.28.1`) |
| Tailwind CSS (CDN) | Single-page styling | MIT | CDN script at runtime; no build step; inline fallback CSS included |
| Local QR encoder in `static/qr.js` (`qrcode-generator` by Kazuhiko Arase, Copyright (c) 2009 Kazuhiko Arase) | Local ZIP-321 QR SVG | MIT | Vendored in `static/qr.js`; copyright/license header preserved; no network calls |
| ZIP-321 specification / Zcash protocol docs | Payment URI format and memo rules | Reference only | Consulted; no code copied |

Project license: **GPL-3.0** (`LICENSE`). Keep the license notice and the vendored library license
header intact.

## 11. Demo Video Plan (≤ 3 minutes) & Submission Readiness

### Demo video

- **Status:** Not recorded. Required maximum length: 3 minutes, with readable screen content and
  audible explanation. Show one use case from start to finish and working Zcash-related
  functionality; all ZEC in the demo is simulated, so say so explicitly.
- **Telegram submission link:** `[TO ADD AFTER POSTING IN https://t.me/zcashkz/595]`
- **Ready to record:** the simulated app passes the browser smoke, G1/G3 checks, and clean-DB
  dry run. Fill the Telegram link and README placeholders in T038–T039.

**Say aloud (and keep the `SIMULATED` badge visible): "All demo bets and payouts are simulated.
No real ZEC is sent or received."** Repeat it at the close.

#### 3-minute demo checklist (≤180 s total)

1. **0:00–0:20 — Public board (`/`).** Open `/` with a clean DB. Point out the `SIMULATED` badge,
   three seeded markets (Astana weather, KZ rate, ZEC price), pools, probabilities, multipliers,
   and countdown. Cards load from `GET /api/markets` and poll every 4 s (within 5 s).
2. **0:20–0:55 — Place Bet modal (public `/`).** Click Place Bet on the ZEC market, pick YES,
   enter a testnet `utest1...` payout address and optional amount. Show the market shielded
   address, exact JSON memo, copy buttons, and inline-SVG QR; explain the amount is optional and
   never part of the memo. (Client-side builder only; wallet payment would use the ZIP-321 URI,
   while simulated submission calls `POST /api/dev/simulate-bet`.)
3. **0:55–1:30 — Fixture simulate (terminal + public `/`).** Run
   `python scripts/simulate_bet.py --market-id zec-above-100-2026` (5 bets to
   `POST /api/dev/simulate-bet`). Show the card updating through `GET /api/markets` to YES 1.50 /
   NO 0.60 / total 2.10 ZEC, 71.43% / 28.57%, 1.40x / 3.50x. Optional: quick-simulate in the
   Admin / Demo panel (`POST /api/dev/simulate-bet`).
4. **1:30–1:55 — Privacy check (public detail + DevTools Network).** Open Activity/detail; show
   `GET /api/markets/zec-above-100-2026` returning only `recent_bets` fields `side`,
   `amount_zatoshi`, `created_at`, and `GET /api/markets/zec-above-100-2026/payouts/summary`
   returning `payout_summary: null` while `OPEN`. Confirm no payout addresses, txids, or memos in
   the public DOM/network.
5. **1:55–2:35 — Admin / Demo panel (`/admin` or expanded panel on `/`).** Enter the admin token
   (in-memory only), resolve YES (`POST /api/markets/zec-above-100-2026/resolve` with
   `X-Admin-Token`). Show summary: 2 payout jobs, 2 simulated tx, 2.10 ZEC distributed
   (simulated), 0 pending, dust 0 zats. Open the token-gated payout queue
   (`GET /api/admin/markets/zec-above-100-2026/payouts`): two 1.05 ZEC `SIMULATED_PAID` rows. Show
   that a replay resolve returns `409 MARKET_ALREADY_RESOLVED` and note real mode leaves jobs
   `PENDING` (no real payout broadcast).
6. **2:35–3:00 — Resolved public board + closing (`/`).** Reload `/`; show the resolved market
   card (Resolved YES, final pools, aggregate payout summary from
   `GET /api/markets/zec-above-100-2026/payouts/summary`, disabled Place Bet, `SIMULATED` badge).
   Close with the FROST t-of-n threshold multisig + decentralized oracle roadmap and repeat that
   all demo bets and payouts are simulated.

### Remaining placeholders for T038–T040

- **T038**: record and post the ≤3-minute video in `https://t.me/zcashkz/595`; capture the actual
  Telegram message link.
- **T039**:
  - team role: `[TO CONFIRM BEFORE SUBMISSION: role]` in Section 1; add any confirmed teammates;
  - Telegram demo-video link: `[TO ADD AFTER POSTING IN https://t.me/zcashkz/595]`;
  - application URL: confirm "not deployed; localhost demo only" (already stated above);
  - sync mirrors, mark T038–T039 complete, commit, tag `submission`, push `main` and tags, verify
    remote, capture full commit hash for the form (do not embed the final commit's own hash in
    README).
- **T040**: submit the website form at `https://buildz.cash/submit` with the full commit hash and
  Telegram video link; save the submission reference.

### Submission readiness checklist (official rules + README checklist)

| Requirement | Status (2026-12-20) | Action / evidence |
| --- | --- | --- |
| Working implementation with meaningful Zcash use | **MET for simulated demo** | Full simulated API + browser UI, 98 passing tests, browser smoke, G1/G3 checks, and clean-DB dry run passed; real lightwalletd adapter remains a stub, no on-chain transaction demonstrated, demo video missing |
| Public GitHub repo accessible to judges | **PARTIAL** | Remote is `https://github.com/cbetaXXX/zpoly.git`; Batch 3 commit `cddd3bc` is pushed; T034–T037 updates are uncommitted and final commit/tag/push plus judge access verification remain (T039) |
| Root `README.md` with setup, testing, limitations, attribution | **MET except final placeholders** | Sections 1–11 reviewed for T034–T035; commands verified; team role and Telegram demo link remain for T039 |
| Team names and roles | **PARTIAL** | One member listed; role and any teammates to confirm; no private contact details |
| One primary challenge selected | **MET** | Category I — Payments, Finance & Commerce (prediction/settlement payment flow; confirm on form at T040) |
| Project license | **MET** | GPL-3.0 in `LICENSE` and README |
| Problem, audience, what works now, main use case | **MET in docs** | Sections 2–3; "what works now" matches the runnable simulated app |
| Zcash integration: tools, network, guarantees, trust, privacy | **MET in docs** | Section 3; memo/address/adapters/ingest/UI implemented and tested; no real lightwalletd or on-chain demo (disclosed) |
| Installation: prerequisites, dependencies, install commands | **MET** | `pip install -r requirements.txt` verified on Python 3.13.5 |
| Running: configuration and run commands | **MET** | `uvicorn app.main:app --reload`, scripts, curl resolve, and browser UI verified |
| Testing: commands, expected results, reproduction | **MET** | 98 offline tests pass incl. API/privacy/concurrency/timing; browser G1/G3 checks and clean-DB dry run passed and recorded |
| Limitations: incomplete, known issues, trust, mocked parts | **MET in docs** | Section 9; honest about stub adapter, simulated payouts, no on-chain transaction, privacy tradeoffs |
| Existing work, third-party code, AI assistance | **MET in docs** | Section 10; Batch 1–3 code/UI identified as AI-assisted; vendored MIT qrcode-generator disclosed |
| Real vs. simulated transparency | **MET in docs** | Section 4; simulated-only demo, real adapter is a stub, no real payouts |
| Demo video ≤3 minutes posted in Telegram submission topic | **NOT MET** | Not recorded; link placeholder above (T038) |
| Website form completed and reference saved | **NOT DONE** | Team action at `https://buildz.cash/submit`; requires registration email, KZT phone, full commit hash, Telegram video link; do not put these in README (T040) |
| Secrets/private contact details absent from public repo | **MET so far** | Only dummy dev tokens in `.env.example`; no `.env` present; `.env`, `data/`, SQLite files, and caches are untracked; never commit real secrets |
| Full final commit hash ready | **PENDING** | Last pushed `HEAD` is `cddd3bc`; T039 commits/tags/pushes and captures the final 40/64-char hash for the website form |

### Judging criteria — current honest coverage

| Criterion | Weight | What exists now | Current assessment |
| --- | --- | --- | --- |
| Functionality | 30% | Working simulated API + browser UI, 98 passing tests, browser smoke, G1/G3 checks, clean-DB dry run; no demo video yet | **Good/Partial - working simulated product; real testnet and video missing** |
| Use of Zcash | 25% | Memo parsing/address validation/adapters/ingest/UI bet builder implemented and tested; no real lightwalletd integration, live deposits stubbed; no on-chain transaction demonstrated | **Partial — core boundary + simulated demo, not real testnet** |
| Usefulness & Creativity | 20% | Clear problem (private parimutuel prediction market) and audience; working simulated browser prototype | **Promising — real-world validation pending** |
| Privacy & Security | 15% | Public allowlists, privacy canary tests, log redaction, token gates, fail-closed modes, admin-only queue tested; operator remains trusted | **Partial/Good — strong tests/docs, centralized trust** |
| Code Quality & Documentation | 10% | Detailed docs, tested Batch 1–3 modules, API/DB/UI tests, honest limitations, recorded verification evidence | **Good — demo video and final submission steps pending** |

## License

This project is licensed under the **GNU General Public License v3.0 (GPL-3.0)**. See
[`LICENSE`](./LICENSE) for the full text. Third-party components and their licenses are listed in
Section 10.
