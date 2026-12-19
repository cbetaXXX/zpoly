# zpoly — Z-Predict: Private Parimutuel Prediction Market on Zcash

> **Submission status (verified 2026-12-20): NOT READY TO SUBMIT YET.**
> **Batch 3 is implemented:** the full single-page dark UI (`static/index.html`, `static/app.js`,
> local `static/qr.js`), market cards with progress bars/odds/5s polling/countdowns/public payout
> summaries, market detail with the capped `recent_bets` tape, Place Bet modal with local inline-SVG
> QR, and the collapsible Admin / Demo panel on `/` (auto-expanded on `/admin`). The 8-route API,
> services, scripts, and **91 passing offline tests** are also in place. Browser smoke passed:
> initial render 23 ms (wall 417 ms), bet-builder stopwatch 773 ms, pool refresh 2898 ms, Tailwind-CDN
> blocked fallback PASS.
> Remaining: final README verification (T034–T035), full timing/CDN verification (T036), 3-minute
> demo video, final commit/push, and website form (T037–T040). No demo video exists yet.

- **Event**: Zcash Build Weekend Kazakhstan (December 19–20, 2026; deadline 2026-12-20 23:59 UTC+5)
- **Primary challenge**: **IV. Governance & Coordination** — the event guide explicitly lists
  "Prediction and decision markets using test credits." zpoly uses only testnet or simulated ZEC;
  real-money gambling is outside the event scope and outside this project.
- **License**: GNU General Public License v3.0 (GPL-3.0), see [`LICENSE`](./LICENSE)
- **Repository remote**: `https://github.com/cbetaXXX/zpoly.git` (configured as `origin`; public or
  judge access has not been verified)
- **Application URL**: none yet; not deployed. Planned local demo URL is `http://127.0.0.1:8000/`.
- **Current `HEAD`**: `0a33afc26f02d5f7b60f278d8131c559af004d6d` — docs/constitution/spec/plan/tasks
  commit; Batch 1 code/tests are currently uncommitted working-tree changes and must be committed
  before submission. The initial commit `145f2af` contained only `LICENSE`.

## 1. Team

| Name | Role | Public handle |
| --- | --- | --- |
| Тулегенов Султанторе | `[TO CONFIRM BEFORE SUBMISSION: role]` | `@cbetaXXX` |

- Add every teammate's name and role here before submission (maximum four members; each person
  must register separately on Luma).
- Do not put phone numbers or email addresses in this README; those belong only in the official
  submission form.

## 2. Project Description

### What problem does it solve?

On transparent prediction markets, anyone can inspect wallets and trace who bet on which outcome.
zpoly (working name: **Z-Predict**) is designed as a privacy-preserving, binary YES/NO parimutuel
prediction market where pools and implied odds are public but bettor payout addresses and bet
payloads are carried inside Zcash shielded payments and encrypted memos instead of a public
order book.

### Who is it for?

Privacy-conscious testnet users and hackathon judges evaluating applied Zcash payments. It is a
prototype for testnet or simulated funds only, not a real-money gambling product.

### How the main use case is designed to work

1. A visitor opens the public single-page market board and sees open and resolved markets with
   YES/NO pools, implied probabilities, multipliers, countdown/status, and a capped recent-bet
   tape.
2. A bettor clicks **Place Bet**, picks YES or NO, enters a testnet Zcash payout address and an
   optional ZEC amount, and receives the market's shielded address, a copyable JSON memo, and a
   locally generated ZIP-321 QR code.
3. The bet is paid as shielded testnet ZEC to the market's shielded address with that memo. The
   memo is encrypted on-chain by Zcash shielded note encryption; the application does not add its
   own memo cryptography.
4. The backend validates the memo through one `ZcashClient` boundary, credits the correct YES or
   NO pool atomically with integer zatoshi accounting, and records the deposit with a unique
   `txid`.
5. The admin resolves an `OPEN` market once with `YES` or `NO`. The backend computes each winning
   bet's payout with integer floor division, records payout rows aggregated per payout address,
   keeps rounding dust unallocated, and returns anonymized payout totals. Simulated mode marks
   jobs `SIMULATED_PAID` with synthetic references; real mode leaves jobs `PENDING`.

### What works now?

**The simulated app is runnable end to end (API + browser UI).** `tasks.md` has **33 of 40 tasks
completed (T001–T033)** and 7 open (T034–T040: final README/verification/submission). A git-ignored
Python 3.13 virtualenv (`.venv/`) was used for verification; `pytest -q` passes **91 tests**.
Browser smoke (Playwright + system Chrome) passed the public UI, QR clipboard/decode checks, admin
resolve/payout queue, create/duplicate/filters, quick simulate, flag-off check, and Tailwind-CDN-blocked
fallback. Fixture pools were YES 1.50 / NO 0.60 ZEC, 2 simulated payout jobs totaling 2.10 ZEC, dust 0.

| Item | Current status |
| --- | --- |
| Design and governance documents (`constitution.md`, `spec.md`, `plan.md`, `tasks.md`) | Present |
| `.env.example`, `requirements.txt`, `.gitignore`, `LICENSE` (GPL-3.0), `README.md` | Present |
| Batch 1 core: `app/db.py`, `app/models.py`, `app/zcash_client.py`, pure helpers in `app/services/pool.py` | Present |
| `app/config.py`, `app/main.py` (8 API routes + `/`/`/admin` serving the SPA), `app/services/markets.py`, `ingest.py`, `resolve.py` | Present (Batch 2) |
| `static/index.html`, `static/app.js`, local `static/qr.js` (single page, Place Bet modal, Admin / Demo panel, inline-SVG QR) | Present (Batch 3) |
| `scripts/seed.py`, `scripts/simulate_bet.py` | Present — live smoke passed |
| `tests/conftest.py`, `test_zcash_client.py`, `test_pool_math.py`, `test_api.py`, `test_privacy.py` | Present — 91 passing |
| Runnable local demo UI + API (simulated mode, local SQLite) | Present — browser smoke passed; G1/G3 checks passed |
| Demo video, final README verification, final commit/tag/push, website form | **Not done (T034–T040)** |

The planned implementation order, file list, and acceptance criteria are in
[`tasks.md`](./tasks.md). The design baseline is [`spec.md`](./spec.md) and
[`plan.md`](./plan.md), governed by [`constitution.md`](./constitution.md) (v2.0.0, amended
2026-12-20; spec clarified 2026-12-20).

### Demo data and payout example (API implemented; UI pending)

Startup seeding and `scripts/seed.py` create three demo markets: `astana-minus20-jan-2027` (Astana
temperature at or below -20°C), `kz-rate-cut-q1-2027` (National Bank of Kazakhstan base-rate cut),
and `zec-above-100-2026` (ZEC above $100 on 2026-12-31).

The reference simulated fixture bets on `zec-above-100-2026`: YES 0.50 ZEC from address A, YES 0.75
ZEC from B, YES 0.25 ZEC from A, NO 0.40 ZEC from C, and NO 0.20 ZEC from D. The API produces YES
1.50 ZEC, NO 0.60 ZEC, total 2.10 ZEC, implied probabilities 71.43% / 28.57%, and multipliers
1.40x / 3.50x. Resolving YES produces payouts of 1.05 ZEC to A (0.70 + 0.35) and 1.05 ZEC to B:
2 payout jobs, 2 simulated transactions, 2.10 ZEC total simulated distributed, 0 pending, 0 rounding
dust. **This flow works via the API and scripts; the browser UI for it is not built yet.**

## 3. Zcash Integration

### Why Zcash is relevant

Zcash shielded transactions encrypt the payment and its memo on-chain. zpoly uses that to carry a
private bet instruction (`market_id`, `side`, `payout_addr`) without exposing a public
bet-to-wallet relationship. Zcash does **not** enforce prediction-market rules: pool accounting,
resolution, and payout calculation are application logic run by a centralized operator.

### Tools, protocols, and services used or planned

- **Network**: Zcash **testnet** (`utest1...` unified addresses) or **simulation**. Mainnet is
  refused by the planned settings validation. No mainnet or real-value ZEC is used or sent; a
  future real mode would use testnet TAZ only.
- **Shielded payments and memos**: shielded outputs with a UTF-8 JSON memo of at most 512 bytes
  (the Zcash memo limit).
- **Unified addresses**: Bech32m checksum + network HRP validation over testnet `utest1...`
  addresses, implemented in planned `app/zcash_client.py` without an extra Zcash dependency.
- **ZIP-321 payment URIs**: the planned QR encodes
  `zcash:<shielded_address>?amount=<ZEC>&memo=<base64url>` (or without `amount`), with base64url
  memo encoding without `=` padding. Wallet support for memo QR codes varies.
- **lightwalletd / wallet RPC**: only a **fail-closed stub** is planned for the MVP
  (`RealZcashClient`); there is no working lightwalletd scanner or live deposit poller in this
  design.
- **No smart contracts, no AMM, no order book**: parimutuel YES/NO pools only.
- **Not yet verified**: no Zcash transaction has been sent, received, parsed, or tested by this
  repository in its current state.

### Encrypted memo schema (planned)

The memo is carried inside the shielded transaction and encrypted by Zcash note encryption. It
contains exactly these three string keys (placeholder address shown):

```json
{"market_id":"zec-above-100-2026","side":"YES","payout_addr":"utest1..."}
```

Validation rules from the design: UTF-8 JSON object with exactly `market_id`, `side`, and
`payout_addr` (no extra keys); at most 512 bytes; `side` exactly uppercase `YES` or `NO`;
`payout_addr` a non-empty valid shielded unified address for the configured network (testnet
`utest1...`); `market_id` an existing market that is `OPEN` before `closes_at`; confirmed output
amount a positive integer in zatoshi. Amount is **not** a memo field. `bets.txid` is globally
unique, so one transaction can carry at most one accepted bet.

### What Zcash guarantees vs. what zpoly and others control

| Layer | Responsibility |
| --- | --- |
| Zcash protocol (when a real shielded transaction is used) | Confidentiality of shielded note/memo contents on-chain; spend-key authorization of funds; testnet TAZ has no real-money value |
| zpoly backend and operator | Memo schema validation, market open/close checks, `txid` uniqueness, atomic pool updates, integer payout math, rounding policy, access tokens; the operator is trusted and centralized |
| Third parties | User's wallet must support the right testnet, shielded memo entry, and optionally ZIP-321 memo QR; `lightwalletd`/wallet RPC would be needed for a real adapter (not implemented); Tailwind CDN serves styling only and is planned to receive no bet data |
| Simulated or experimental | `MockZcashClient`, synthetic deposits/`txid`s, simulated payout jobs, fail-closed `RealZcashClient`, and all FROST multisig/decentralized-oracle ideas (roadmap only) |

The centralized operator can read memos and payout addresses, can censor or freeze deposits, can
misresolve a market, and is a single point of trust for escrow. This MVP is **not trustless**.

### What information remains private and who can see it

| Data | Public | Admin / operator | Notes |
| --- | --- | --- | --- |
| Market question, status, outcome, receiving `shielded_address` (planned) | Yes | Yes | Receiving address is public payment metadata, not a bettor address |
| Aggregate YES/NO pools, total, probabilities, multipliers | Yes | Yes | Integer zatoshi totals in the API |
| `recent_bets` tape (planned) | Yes | Yes | Max 10 newest entries, exactly `side`, `amount_zatoshi`, `created_at` (exact ingestion time) |
| Public `payout_summary` (planned) | Yes, after resolution | Yes | Aggregate counts/totals only; `null` while `OPEN`; no addresses or txids |
| `payout_addr` for each bet / payout job | **No** | Yes, via token-gated admin queue | Never in public API, public HTML/JS, or logs |
| `txid`, synthetic `payout_txid`, raw memo | **No** | Yes, internally / admin queue | Never in public responses or logs |
| Admin token / ingest token | **No** | Operator only | Shared secrets in environment variables; never in frontend or URLs |

**Privacy tradeoffs (explicit):** exact `amount_zatoshi` and exact ingestion `created_at` in
`recent_bets` can be correlated with on-chain amounts and timing; aggregate payout totals reveal
some flow information; the operator sees everything in memos and payout addresses; on-chain
amount/timing metadata still leaks; there is no Tor, mixing, or network-level anonymity. zpoly
must not be described as fully anonymous or trustless.

## 4. Real vs. Simulated

The current repository implements **neither** path. The table below separates what is planned
from what exists today.

| Aspect | Simulated mode (planned default) | Real / live mode (planned, not implemented) | Current repository (2026-12-20) |
| --- | --- | --- | --- |
| Adapter | `MockZcashClient` | `RealZcashClient` fail-closed stub (`not_implemented` / `unavailable`); never fabricates deposits | No adapter code exists |
| Activation | `ZEC_MODE=simulated` and `ENABLE_SIMULATOR=true` | `ZEC_MODE=real`, non-default `ADMIN_TOKEN`/`INGEST_TOKEN`, `ZEC_NETWORK=testnet`; simulator forced off | `.env.example` documents values; no code reads them |
| Deposit entry | `POST /api/dev/simulate-bet` and `scripts/simulate_bet.py` | `POST /api/zcash/ingest` with `X-Ingest-Token` and `confirmations >= MIN_CONFIRMATIONS`; no live lightwalletd poller exists | No endpoints or scripts exist |
| On-chain ZEC | None; synthetic deposit and synthetic `txid` | Would accept normalized live testnet deposits if a real adapter/poller is built; no such adapter is implemented | No transactions sent or received |
| Payout jobs | `SIMULATED_PAID` with synthetic `payout_txid`; distributed counts/totals report simulated amounts and are labeled simulated | `PENDING`, no `payout_txid`/`settled_at`, distributed counts/totals `0`; **no real payout broadcast in any mode** | No payout logic exists |
| Mode isolation | Default mode; visible `SIMULATED` label planned | Startup must fail if existing DB has simulated markets; no fallback to mock; separate DB when switching | Not applicable yet |
| Demo honesty | Must disclose every simulated bet and payout; never present simulated volume as on-chain activity | Must not claim live Zcash support unless a real adapter is actually implemented and tested | README states not implemented; demo video not recorded |

**Bottom line:** the planned demo is simulated only. The real adapter is a stub, not a working
testnet integration, and the application never sends real payouts. Any README, slide, or video
that says "Live Adapter Ready", "real Zcash integration", or "working payouts" would be false for
this repository today.

## 5. Repository Map & Exact File Paths

### Present in the working tree (verified 2026-12-20, Batch 3)

```text
.env.example
.gitignore
requirements.txt                     # pinned runtime + test dependencies
README.md
LICENSE                              # GNU GPL v3.0
constitution.md                      # v2.0.0 (amended 2026-12-20)
spec.md
plan.md
tasks.md                             # 40 tasks; 33 complete (T001-T033), 7 open (T034-T040)
.specify/feature.json
.specify/memory/constitution.md      # mirror of constitution.md
specs/001-zpredict-mvp/spec.md
specs/001-zpredict-mvp/plan.md
specs/001-zpredict-mvp/tasks.md
app/__init__.py
app/config.py                        # Settings (env-driven, fail-closed validation)
app/db.py                            # aiosqlite connect/init, migrations, DDL, 4 indexes, 5 triggers, write_tx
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
static/qr.js                         # local vendored MIT qrcode-generator wrapped as window.ZPredictQR.toSvg
scripts/seed.py                      # HTTP-only idempotent seeding (CLI --base-url, ADMIN_TOKEN env)
scripts/simulate_bet.py              # HTTP-only five-bet fixture client (CLI --base-url, --market-id)
tests/conftest.py                    # temp DB, Settings, TestClient, admin/ingest header, market/simulate fixtures
tests/test_zcash_client.py           # memo schema, address validation, adapters
tests/test_pool_math.py              # pure math + DB resolution/replay/rounding/VOID/real mode/concurrency/timed 100-bet
tests/test_api.py                    # public/admin routes, auth, simulate/ingest, resolve, settings, static shell
tests/test_privacy.py                # public allowlists, canary absence, admin-only queue, log redaction, static assets
data/zpredict.db                     # runtime SQLite (git-ignored; created when the app runs)
```

There is no `.env` in the checkout. The demo video, final README verification, full timing/CDN
verification (T036), mirror/dry-run check, final commit/tag/push, and website form remain open
(T034–T040).

## 6. Installation

### Current installation reality

Dependencies install from `requirements.txt`. A Python 3.13 virtualenv (`.venv/`, git-ignored) was
created and `pip install -r requirements.txt` succeeded. The API entrypoint, services, scripts, and
single-page UI assets are present; `uvicorn app.main:app --reload` serves the complete simulated app.

### Prerequisites

- Python 3.11+ (verified on Python 3.13.5 for Batches 1–3; Python 3.11/3.12 not separately tested)
- A modern browser (tested with system Chrome via Playwright; no browser automation is needed at runtime)
- No Node.js, npm, Docker, PostgreSQL, or Redis is required by the design
- Zcash testnet wallet only if manually testing real testnet payments later; not needed for
  simulated mode

### Dependencies (`requirements.txt`, pinned)

- Runtime: `fastapi==0.115.14`, `uvicorn[standard]==0.34.3`, `aiosqlite==0.21.0`,
  `pydantic==2.14.4`, `python-dotenv==1.2.4`
- Tests: `pytest==9.2.0`, `httpx==0.28.1`

### Installation commands (verified for Batch 1/2)

```bash
python -m venv .venv
# Windows (cmd/PowerShell): .venv\Scripts\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

## 7. Running the Project

### Current reality (full simulated demo runnable)

The FastAPI API, scripts, and single-page UI run. `/` serves the dark market board, Place Bet modal,
market detail, and collapsible Admin / Demo panel; `/admin` serves the same page with the panel
auto-expanded. The browser smoke passed end to end. A ≤3-minute demo video has not been recorded yet.

### Run commands (verified)

```bash
# Optional: create .env from the example
# Windows: copy .env.example .env
# macOS/Linux: cp .env.example .env

# Start the app from repository root (simulated mode defaults)
uvicorn app.main:app --reload
```

Current URLs:

- Public single-page app: `http://127.0.0.1:8000/`
- Admin view (same page, Admin / Demo panel auto-expanded): `http://127.0.0.1:8000/admin`
- Static assets: `/static/app.js` and `/static/qr.js` (local; Tailwind is the only external asset)
- JSON API: `http://127.0.0.1:8000/api/markets` etc.

Second-terminal demo commands (verified live with uvicorn):

```bash
python scripts/seed.py                                          # idempotent 3-market seed over HTTP
python scripts/simulate_bet.py --market-id zec-above-100-2026   # five simulated fixture bets
```

Both scripts accept `--base-url` (default `http://127.0.0.1:8000`) and use `ADMIN_TOKEN` from the
environment for seeding. Local dev admin token from `.env.example`: `dev-admin-token-change-me`.
It is a placeholder for local simulated demos only; change it before exposing the app, and never
commit a real `.env`.

### Environment variables from `.env.example`

| Variable | Value in `.env.example` | Behavior | Current status (Batch 2) |
| --- | --- | --- | --- |
| `ZEC_MODE` | `simulated` | `simulated` (default) or `real`; invalid values fail startup; real mode is fail-closed stub only | Read by `app/config.py`; validated at startup |
| `ZEC_NETWORK` | `testnet` | Testnet only; `mainnet` is refused by the planned settings validation | Read by `app/config.py` |
| `DATABASE_PATH` | `data/zpredict.db` | SQLite file path; parent directory created on init; runtime `data/` must be git-ignored | Read by `app/config.py`; created at runtime under git-ignored `data/` |
| `ADMIN_TOKEN` | `dev-admin-token-change-me` | Shared admin secret for `X-Admin-Token` (alias `ADMIN_TOKEN`) on `POST /api/markets`, resolve, and admin payout queue; real mode must refuse default/missing value | Dev placeholder only |
| `INGEST_TOKEN` | `dev-ingest-token-change-me` | Separate shared secret for `X-Ingest-Token` (alias `INGEST_TOKEN`) on `POST /api/zcash/ingest` in both modes; real mode must refuse default/missing value | Dev placeholder only |
| `ENABLE_SIMULATOR` | `true` | Effective only when `ZEC_MODE=simulated`; gates `POST /api/dev/simulate-bet` and UI simulator controls; forced off in real mode; public `simulator_enabled` reflects it | Read by `app/config.py` |
| `SEED_DEMO_MARKETS` | `true` | Idempotently seed the three demo markets at startup; set `false` for tests/API-only runs | Read by `app/config.py` |
| `RECENT_BETS_LIMIT` | `10` | Maximum number of newest public `recent_bets` entries | Read by `app/config.py` |
| `MIN_CONFIRMATIONS` | `1` | Ingest calls below this confirmation count return `202 pending: true` without writing; no credit until met | Read by `app/config.py` |
| `LIGHTWALLETD_URL` | empty | Reserved for the real adapter; empty means real stub reports `not_implemented`; unused by simulation | Reserved; real adapter not implemented |
| `ZEC_VIEWING_KEY` | commented out (`# ZEC_VIEWING_KEY=`) | Placeholder only; not consumed by the planned MVP settings or the fail-closed real stub; never commit a real viewing key | Not used |

Secrets and privacy: keep `.env` out of Git, use placeholders in docs and videos, and never put
tokens, private keys, seed phrases, or viewing keys in screenshots, logs, or the demo video.

### API surface (implemented in `app/main.py`; UI planned)

| Method | Path | Auth | Planned behavior |
| --- | --- | --- | --- |
| `GET` | `/` | Public | Single-page market board, Place Bet modal, collapsible Admin / Demo panel |
| `GET` | `/admin` | Public shell, no data | Same page with Admin / Demo panel auto-expanded |
| `GET` | `/api/markets` | Public | Markets with aggregate pools, probabilities, multipliers, mode, `simulator_enabled` |
| `GET` | `/api/markets/{market_id}` | Public | One market + capped `recent_bets` (`side`, `amount_zatoshi`, `created_at` only) |
| `POST` | `/api/markets` | `X-Admin-Token` | Create market (`201`); duplicate `409`; invalid `422` |
| `POST` | `/api/markets/{market_id}/resolve` | `X-Admin-Token` | Resolve `YES`/`NO` once; integer payouts; replay `409` |
| `GET` | `/api/markets/{market_id}/payouts/summary` | Public | `payout_summary: null` while `OPEN`; aggregate summary after resolution |
| `GET` | `/api/admin/markets/{market_id}/payouts` | `X-Admin-Token` | Full payout queue with `payout_addr` and synthetic `payout_txid`; admin only |
| `POST` | `/api/dev/simulate-bet` | Simulator gate | Synthetic confirmed memo deposit; only when simulated mode and flag are enabled |
| `POST` | `/api/zcash/ingest` | `X-Ingest-Token` | Normalized memo deposit ingestion; `202` below `MIN_CONFIRMATIONS`; shared pipeline |

## 8. Testing

### Current testing reality

Batch 1–3 tests pass offline: **91 passed** with `.venv\Scripts\python.exe -m pytest -q`
(Python 3.13.5). Coverage includes memo/address/adapter validation, pure and DB payout math,
rounding dust, VOID, idempotent replay, concurrent deposits, deposit-vs-resolve race, timed
100-bet resolution (measured 0.019 s, limit < 1.0 s), all 8 API routes, auth headers, simulator
gating, ingest 202 pending/idempotency, startup mode consistency, public allowlists, privacy
canaries, log redaction, and static UI shell/asset checks.

Browser/time-box verification (Playwright with system Chrome, simulated mode):

- Initial `/` render: 23 ms app timing (417 ms wall from navigation, including load) — limit < 2 s
- Bet-builder stopwatch (click Place Bet → address/memo/QR rendered): 773 ms — limit < 30 s
- Fixture pool refresh latency: 2898 ms — limit < 5 s
- QR decode (jsQR): exact ZIP-321 URI matched with and without optional amount; clipboard verified
- Tailwind CDN blocked (G3): cards, Place Bet address/memo/copy, local QR, quick simulate, and admin
  resolve remained functional with inline fallback styling
- ENABLE_SIMULATOR=false: panel quick-simulate section and modal simulate controls hidden

### Test command

```bash
pytest -q
```

Present test files (Batch 1/2):

- `tests/conftest.py` — temp DB, Settings, TestClient, admin/ingest header, market/simulate/memo fixtures
- `tests/test_zcash_client.py` — memo parsing, strict Pydantic validation, address checks, adapters
- `tests/test_pool_math.py` — pure payout/display math + DB resolution, rounding, VOID, real-mode pending, concurrency, timed 100-bet resolve
- `tests/test_api.py` — public/admin routes, auth, simulate/ingest gating, resolve, settings, error redaction
- `tests/test_privacy.py` — public allowlists, canary absence, admin-only queue, log redaction

### Expected results once implemented (from `spec.md` / `plan.md`)

- All tests pass offline with `pytest -q`.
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
- Public responses, DOM, and logs contain no test payout-address canaries, txids, or memo bodies;
  `recent_bets` keys are exactly `side`, `amount_zatoshi`, `created_at`.

### Planned manual verification of the core demo (after implementation)

1. Start the app with a clean `DATABASE_PATH`; open `/` and check the three seeded markets,
   pools, odds, multipliers, countdown, and `SIMULATED` label.
2. Open Place Bet, choose YES, enter a valid testnet unified address and optional amount; verify
   shielded address, memo JSON, copy buttons, and scannable inline-SVG QR; verify the amount is
   absent from the memo and optional in the QR.
3. Run the five-bet CLI fixture (or the Admin / Demo quick-simulate form); verify pools, odds, and
   `recent_bets` update without exposing payout addresses.
4. In `/admin` (or the expanded Admin / Demo panel), enter the admin token, resolve YES, verify
   the summary and token-gated full payout queue, then verify a second resolve returns `409`.
5. Inspect public API responses and DOM: no `payout_addr`, `txid`, or memo; `recent_bets` and
   public payout summary contain only their allowlisted fields.
6. Repeat `pytest -q`, save command output, and record the demo video after all steps pass.

## 9. Known Limitations & Roadmap

### Critical current limitations

- **Demo video and final submission package are missing.** The simulated app (API + browser UI)
  works and 91 offline tests plus browser smoke checks pass, but no ≤3-minute video has been
  recorded, no final commit/tag/push has been done, and the website submission form is not submitted.
  These are the remaining T034–T040 blockers.
- **Uncommitted Batch 1–3 changes.** Last pushed `HEAD` (`e80737b...`) contains Batch 1+2; Batch 3
  static UI/docs/task updates are uncommitted working-tree changes that must be committed and pushed
  (T039).
- **Final README verification is still open.** README commands and claims were verified by the
  Batch 3 smoke, but T034–T036 (final doc pass, 3-minute dry run, full verification evidence) remain
  open and must be completed against the final commit before submitting.

### Design and Zcash limitations (even after implementation)

- **Centralized operator and oracle:** A single admin token selects outcomes; there is no dispute
  or appeal mechanism. The operator controls market receiving keys/escrow, can see memos and
  payout addresses, and can censor, freeze, misresolve, or fail to pay. Users must trust the
  operator. This is not trustless.
- **No real payouts:** The application never broadcasts ZEC payouts. Simulated mode marks jobs
  `SIMULATED_PAID` with synthetic references; real mode leaves jobs `PENDING` with zero
  distributed totals. Winners are not paid by this MVP.
- **Real adapter is a stub:** `RealZcashClient` is planned as a fail-closed stub with no
  lightwalletd scanner, wallet RPC, viewing-key handling, or deposit poller. Live testnet
  ingestion is only a planned token-gated HTTP entry for externally normalized deposits; it has
  not been built or tested. `ZEC_VIEWING_KEY` is a commented placeholder and unused.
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
- **Product scope:** Fixed 0% fee, manual one-time resolution, no accounts, no per-user claims,
  no order book/AMM/partial fills/multi-outcome markets, no native mobile app, no complex charts,
  no market edit/delete, only three seeded demo markets plus admin creation. ZIP-321 memo QR
  support varies by wallet; copyable address and memo are the fallback.
- **Unaudited:** No security, cryptography, or financial audit has been performed.

### Production roadmap (none of this is implemented)

| Area | MVP design | Production roadmap |
| --- | --- | --- |
| Custody / escrow | Centralized operator controls market receiving keys and testnet escrow | **FROST t-of-n threshold multisig** custody with separated signers and spending policy |
| Resolution | Single admin token / centralized oracle | **Decentralized oracle** with independent reporters, commit-reveal, dispute/challenge window, and fallback resolution |
| Payouts | Computed entitlements + simulated jobs; real jobs pending | Threshold-signed automated payouts with idempotent queue, retries, fee management, and reconciliation |
| Zcash ingestion | Mock by default; fail-closed real stub | Hardened lightwalletd/wallet indexer with confirmations, reorg handling, key isolation, monitoring |
| Privacy | Shielded memo, aggregate public API, capped recent tape, aggregate summary | Viewing-key separation, minimized retention, configurable tape/summary visibility, metadata hardening, independent audit |
| Operations | One process, SQLite, shared tokens | Hardened deployment, scoped operator auth/audit, TLS, rate limits, backups, monitoring, non-custodial claims |

## 10. Existing Work, Third-Party Components & AI Assistance

### Work completed before and during Build Weekend

- The repository's initial commit (`145f2afe69bd5afc44e864c4476df9e6542d32c7`) contains only
  `LICENSE` (GPL-3.0). There was no application code or README content in that commit.
- During Build Weekend (December 19–20, 2026), the team defined the Z-Predict product constraints
  and an AI coding agent drafted `constitution.md`, `spec.md`, `plan.md`, `tasks.md`,
  `.env.example`, this `README.md`, the Batch 1 core modules (`app/db.py`, `app/models.py`,
  `app/zcash_client.py`, pure helpers in `app/services/pool.py`), Batch 2 API/services/scripts/
  tests (`app/config.py`, `app/main.py`, `app/services/markets.py`, `ingest.py`, `resolve.py`,
  `scripts/seed.py`, `scripts/simulate_bet.py`, `tests/*`), and Batch 3 UI (`static/index.html`,
  `static/app.js`, local `static/qr.js`, with the MIT-licensed qrcode-generator vendored inside
  `qr.js`).
- Demo video, final verification/dry run, final commit/tag/push, and website form are still to be
  completed and must be accurately described here before submission.

### AI assistance disclosure

Significant AI assistance was used for the specification, architecture/planning, task breakdown,
documentation, and Batch 1–3 code/UI/tests in this repository (OpenCode coding agent). The team must
review every artifact, be able to explain the implementation, and disclose any AI-generated
application code added later. Do not submit code or claims the team cannot explain or demonstrate.

### Reused code and third-party components

No third-party application code is currently vendored or copied into this repository. Planned
dependencies and their expected licenses (verify exact versions and transitive licenses before
submission):

| Component | Purpose | License | Status |
| --- | --- | --- | --- |
| FastAPI | Web API | MIT | Planned dependency; not installed |
| Uvicorn (`uvicorn[standard]`) | ASGI server | BSD-3-Clause | Planned dependency; not installed |
| aiosqlite | Async SQLite access | MIT | Planned dependency; not installed |
| Pydantic | Strict request/memo models | MIT | Planned dependency; not installed |
| python-dotenv | Load `.env` for single-command run | BSD-3-Clause | Planned dependency; not installed |
| pytest | Offline tests | MIT | Planned test dependency; not installed |
| httpx | TestClient transport | BSD-3-Clause | Planned test dependency; not installed |
| Tailwind CSS (CDN) | Single-page styling | MIT | Planned CDN script; no build step |
| Local QR encoder in `static/qr.js` (for example MIT-licensed `qrcode-generator` by Kazuhiko Arase, or an original MIT implementation) | Local ZIP-321 QR SVG | MIT | Planned; file not present |
| ZIP-321 specification / Zcash protocol docs | Payment URI format and memo rules | Reference only | Consulted; no code copied |

Project license: **GPL-3.0** (`LICENSE`). Keep the license notice and any vendored library
license headers intact.

## 11. Demo Video Plan (≤ 3 minutes) & Submission Readiness

### Demo video

- **Status:** Not recorded. Required maximum length: 3 minutes, with readable screen content and
  audible explanation. Show one use case from start to finish and working Zcash-related
  functionality; if all ZEC is simulated, say so explicitly.
- **Telegram submission link:** `[TO ADD AFTER POSTING IN https://t.me/zcashkz/595]`
- **Ready to record:** the simulated app (API + browser UI) passes the browser smoke; fill the
  Telegram link and README placeholders in T038–T039.

| Time | Planned screen / action | What it must show |
| --- | --- | --- |
| 0:00–0:20 | Public `/` | `SIMULATED` label, three seeded markets (Astana weather, KZ rate, ZEC price), pools, odds, multipliers, countdown; state all demo ZEC is simulated |
| 0:20–0:55 | Place Bet modal | Pick YES, enter testnet payout address and optional amount; show shielded address + copy, exact memo JSON + copy, inline-SVG QR; explain amount is optional and not in memo |
| 0:55–1:30 | Terminal + browser | Run `python scripts/simulate_bet.py --market-id zec-above-100-2026` (or quick-simulate in Admin / Demo panel); show fixture pools/odds updating through the shared `ZcashClient` pipeline |
| 1:30–1:55 | DevTools + public page | Show public detail `recent_bets` fields only and public payout summary; confirm no payout addresses, txids, or memos publicly |
| 1:55–2:35 | Admin `/admin` or expanded Admin / Demo panel | Enter admin token, resolve YES, show summary (2 jobs, 2 simulated tx, 2.10 ZEC simulated, 0 pending, 0 dust), open token-gated payout queue; note replay `409` and real mode pending |
| 2:35–3:00 | Public `/` + closing | Show resolved market, final pools, disabled Place Bet, aggregate payout summary, roadmap FROST + decentralized oracle, and repeat that all bets/payouts are simulated |

### Submission readiness checklist (official rules + README checklist)

| Requirement | Status (2026-12-20) | Action / evidence |
| --- | --- | --- |
| Working implementation with meaningful Zcash use | **PARTIAL** | Full simulated API + browser UI, 91 passing tests, browser smoke passed; real lightwalletd adapter remains a stub and demo video is missing |
| Public GitHub repo accessible to judges | **NOT MET** | Remote is `https://github.com/cbetaXXX/zpoly.git`; Batch 1+2 commit `e80737b` is pushed, Batch 3 UI/doc changes are uncommitted; commit/push all files and verify public access |
| Root `README.md` with setup, testing, limitations, attribution | **PARTIAL** | This file covers required sections and commands are verified; team role, demo link, and final commit hash remain unresolved |
| Team names and roles | **PARTIAL** | One member listed; role and any teammates to confirm; no private contact details |
| One primary challenge selected | **MET** | Challenge IV. Governance & Coordination (confirm with team before form) |
| Project license | **MET** | GPL-3.0 in `LICENSE` and README |
| Problem, audience, what works now, main use case | **MET in docs** | Sections 2–3; "what works now" matches the runnable simulated app |
| Zcash integration: tools, network, guarantees, trust, privacy | **MET in docs** | Section 3; memo/address/adapters/ingest/UI implemented and tested; no real lightwalletd or on-chain demo |
| Installation: prerequisites, dependencies, install commands | **MET** | `pip install -r requirements.txt` verified on Python 3.13.5 |
| Running: configuration and run commands | **MET** | `uvicorn app.main:app --reload`, scripts, and browser UI smoke verified |
| Testing: commands, expected results, reproduction | **PARTIAL** | 91 offline tests pass incl. API/privacy/concurrency/timing; browser smoke/G1/G3 passed; final T036 evidence/dry run pending |
| Limitations: incomplete, known issues, trust, mocked parts | **MET in docs** | Section 9; honest about docs-only state, stub adapter, simulated payouts, privacy tradeoffs |
| Existing work, third-party code, AI assistance | **MET in docs** | Section 10; Batch 1–3 code/UI identified as AI-assisted; vendored MIT qrcode-generator disclosed |
| Real vs. simulated transparency | **MET in docs** | Section 4; simulated-only demo, real adapter is a stub, no real payouts |
| Demo video ≤3 minutes posted in Telegram submission topic | **NOT MET** | Not recorded; link placeholder above |
| Website form completed and reference saved | **NOT DONE** | Team action at `https://buildz.cash/submit`; requires registration email, KZT phone, full commit hash, Telegram video link; do not put these in README |
| Secrets/private contact details absent from public repo | **MET so far** | Only dummy dev tokens in `.env.example`; no `.env` present; never commit real secrets |
| Full final commit hash ready | **PENDING** | Last pushed `HEAD` is `0a33afc26f02d5f7b60f278d8131c559af004d6d`; add the final 40/64-char hash after committing everything |

### Judging criteria — current honest coverage

| Criterion | Weight | What exists now | Current assessment |
| --- | --- | --- | --- |
| Functionality | 30% | Working simulated API + browser UI, 91 passing tests, browser smoke passed; no demo video yet | **Good/Partial — working simulated product; real testnet and video missing** |
| Use of Zcash | 25% | Memo parsing/address validation/adapters/ingest/UI bet builder implemented and tested; no real lightwalletd integration, live deposits stubbed; no on-chain transaction demonstrated | **Partial — core boundary + simulated demo, not real testnet** |
| Usefulness & Creativity | 20% | Clear problem (private parimutuel prediction market) and audience; working simulated browser prototype | **Promising — real-world validation pending** |
| Privacy & Security | 15% | Public allowlists, privacy canary tests, log redaction, token gates, fail-closed modes, admin-only queue tested; operator remains trusted | **Partial/Good — strong tests/docs, centralized trust** |
| Code Quality & Documentation | 10% | Detailed docs, tested Batch 1–3 modules, API/DB/UI tests, honest limitations; final T036 evidence/dry run pending | **Good — final verification/submission steps pending** |

## License

This project is licensed under the **GNU General Public License v3.0 (GPL-3.0)**. See
[`LICENSE`](./LICENSE) for the full text. Third-party components and their licenses are listed in
Section 10; verify them again when dependencies and any QR encoder are added.
