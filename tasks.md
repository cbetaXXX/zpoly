# Tasks: Z-Predict — Zcash Private Parimutuel Prediction Market MVP

**Feature**: `001-zpredict-mvp` | **Created**: 2026-12-20

**Inputs**: [constitution.md](./constitution.md) v2.0.0, [spec.md](./spec.md) (clarified 2026-12-20), [plan.md](./plan.md), and the latest implementation brief.

**Execution rule**: Execute tasks strictly in order T001 → T040. Do not start a task until the previous task's acceptance criteria pass. Mark `[x]` only after running its verification. Each task is sized for one pass.

## Brief overrides to plan (authoritative)

- Seed **3** realistic demo markets (Astana/KZ weather, KZ central-bank rate, Zcash price) instead of the plan's 2.
- Use a collapsible **Admin / Demo panel** inside the single `static/index.html` page (auto-expanded on `/admin`), so the whole demo can run from the browser.
- QR codes are generated **locally** by `static/qr.js` and rendered as inline SVG (no third-party QR CDN or image API; protects the memo from leaking to a third party).
- Memo/address unit tests live in `tests/test_zcash_client.py`.

**Standing constraints for every task**: integer zatoshi only for money (no float math); public responses never contain `payout_addr`, `txid`, memos, or raw bet rows beyond the `recent_bets` allowlist; admin queue is token-gated; simulator is gated by `ENABLE_SIMULATOR=true` and simulated mode; no real payout broadcast; tests run offline; no new dependencies without a fixed-stack reason.

## Checkpoints

- **T013**: core services complete (no HTTP yet).
- **T024**: runnable API demo via `uvicorn`, seed script, simulator script, and curl.
- **T033**: runnable browser demo with collapsible Admin / Demo panel (including G1 timing and G3 CDN-fallback checks).
- **T036**: all tests, timing checks, privacy audit, and CDN-fallback check pass.
- **T037**: mirrors synced and 3-minute dry run passes.
- **T040**: submission complete — video posted, final commit pushed, website form reference saved.

---

## Phase 1 — Skeleton & DB

- [x] **T001 — Amend constitution to v2.0.0 per plan reconciliation**
  - **Files**: `constitution.md`, `.specify/memory/constitution.md`.
  - **Work**: Applied the plan reconciliation as v2.0.0: allowed the capped public `recent_bets` tape (`side`, `amount_zatoshi`, `created_at` only), public aggregate payout summary, admin `POST /api/markets`, token-gated admin payout queue, and token-gated `POST /api/zcash/ingest`; updated Principles III–VI, the 8-route HTTP surface, `POST /api/markets/{id}/resolve`, `scripts/simulate_bet.py`, 3 demo markets, collapsible Admin / Demo panel, Definition of Done, Sync Impact Report, version line, and dates; kept `Ratified: 2026-12-19`.
  - **Acceptance**: both copies are byte-identical; version line reads `2.0.0`; Sync Impact Report lists the changes; no stale v1.0 paths/wording remain; all other non-negotiables remain intact.
  - **Verify**: compare SHA-256 hashes of both copies; `Select-String` for `Version`, `Last Amended`, `recent_bets`, `/api/zcash/ingest`, `/api/markets/{market_id}/resolve`, `simulate_bet.py`.
  - **Status (2026-12-20)**: Complete — constitution amended to v2.0.0; mirror verified byte-identical.

- [x] **T002 — Sync spec.md with plan and brief**
  - **Files**: `spec.md`, `specs/001-zpredict-mvp/spec.md`.
  - **Work**: Spec is synced to the clarified contract: three seeded demo markets; 8 JSON endpoints plus `/` and `/admin`; removed `GET /api/admin/markets` and the old `/api/admin/markets/{id}/resolve` path; added `recent_bets` allowlist, public `payout_summary` (`null` while `OPEN`), `simulator_enabled`/`ENABLE_SIMULATOR` gating, dedicated `INGEST_TOKEN`, one-bet-per-`txid`, local inline SVG QR, admin `POST /api/markets`, admin queue, and FR-027–FR-031; deduplicated FR-028 UI wording to reference FR-006.
  - **Acceptance**: no references remain to `/api/admin/markets/` resolve paths or the old seven-route surface; route list and public fields match `plan.md` Section 4 and `app/models.py` design; both copies byte-identical.
  - **Verify**: `Select-String` for old route strings; compare SHA-256 hashes; cross-check the route table against `plan.md`.
  - **Status (2026-12-20)**: Complete — spec sync confirmed after the 2026-12-20 clarification and remediation pass; mirror byte-identical.

- [x] **T003 — Create project scaffold, pinned dependencies, and ignore rules**
  - **Files**: `requirements.txt`, `.gitignore`, `app/__init__.py`, `app/services/__init__.py`, `static/`, `scripts/`, `tests/`, `.env.example` (verify existing).
  - **Work**: Create directories and package init files. Add pinned runtime deps (`fastapi`, `uvicorn[standard]`, `aiosqlite`, `pydantic`, `python-dotenv`) and test deps (`pytest`, `httpx`). Add `.gitignore` entries for `.env`, `data/`, `*.db`, `*.db-wal`, `*.db-shm`, `__pycache__/`, `*.pyc`, `.pytest_cache/`, `.venv/`. Keep `.env.example` exactly matching `plan.md` Section 10 (dev tokens, simulated default, testnet, simulator flag, limits).
  - **Acceptance**: `pip install -r requirements.txt` succeeds in a fresh Python 3.11+ environment; all listed modules import; `.gitignore` excludes `.env` and `data/`; `.env.example` parses as dotenv and contains every setting in `plan.md`.
  - **Verify**: `python -c "import fastapi, uvicorn, aiosqlite, pydantic, dotenv, pytest, httpx"`; `git check-ignore -v .env data/zpredict.db` (after creating dummy files or with `--no-index`).
  - **Status (2026-12-20)**: Complete ? `requirements.txt` pinned, `.gitignore` verified, package init files created, `.env.example` unchanged; dependencies installed/imported in a Python 3.13 virtualenv. `static/` and `scripts/` are created by their later owning tasks (T025, T006, T013).

- [x] **T004 — Implement constants, Pydantic models, and demo fixtures in `app/models.py`**
  - **Files**: `app/models.py`.
  - **Work**: Add `ZAT_PER_ZEC = 100_000_000`, `MEMO_MAX_BYTES = 512`, slug regex, limits, `AppError`, and Pydantic v2 models with `extra="forbid"`: `CreateMarketRequest` (slug, question 1–280, description ≤2000, timezone-aware `closes_at`, optional `shielded_address`), `ResolveRequest`, `SimulateBetRequest`, `IngestRequest` (`memo: str`, `confirmations >= 0` default 1), `RecentBet`, `PayoutSummary`, `AdminPayout`. Use strict integers for all zatoshi amounts (reject bool/float/string). Add `DEMO_MARKETS` with three realistic markets: `astana-minus20-jan-2027` ("Will Astana record -20°C or colder before 31 January 2027?", closes `2027-01-31T18:59:59Z`), `kz-rate-cut-q1-2027` ("Will the National Bank of Kazakhstan cut its base rate by 31 March 2027?", closes `2027-03-31T18:59:59Z`), and `zec-above-100-2026` ("Will ZEC trade above $100 on 31 December 2026?", closes `2026-12-31T23:59:59Z`), each with a one-sentence resolution description and no `shielded_address`. Add `DEMO_FIXTURE_BETS` (YES 50M/A, YES 75M/B, YES 25M/A, NO 40M/C, NO 20M/D) for scripts and tests.
  - **Acceptance**: importing `app.models` succeeds; `len(DEMO_MARKETS) == 3` with unique valid slugs; all closes are timezone-aware UTC in the future relative to 2026-12-20; strict amount validators reject `true`, `1.0`, `"1"`, `0`, `-1`; extra JSON keys are rejected; `closes_at` without timezone is rejected.
  - **Verify**: run a short `python -c` assertion snippet importing the models and checking validation failures.
  - **Status (2026-12-20)**: Complete ? constants, `AppError`, all listed Pydantic v2 models, strict `MemoPayload`, 3 `DEMO_MARKETS`, and 5 `DEMO_FIXTURE_BETS` implemented; validation snippet passed.

- [x] **T005 — Implement `app/db.py`: aiosqlite init, migration runner, DDL, and guards**
  - **Files**: `app/db.py`.
  - **Work**: Implement `connect(db_path)` (`isolation_level=None`, `aiosqlite.Row`, `foreign_keys=ON`, `busy_timeout=5000`), `MIGRATIONS = [(1, DDL)]` with the exact `markets`, `bets`, `payouts` schema, indexes, and triggers from `plan.md` Section 2; `init_db(db_path)` creates parent dirs, enables WAL, applies pending migrations inside transactions using `PRAGMA user_version`, and is idempotent; `write_tx(conn)` does `BEGIN IMMEDIATE`/commit/rollback; `check_mode_consistency(conn, mode)` raises on any market whose `mode` differs. Keep `bets.txid UNIQUE`, `payout_addr`/`txid`/`entitlement_zats` columns, `UNIQUE (market_id, payout_addr)` on `payouts`, and all five triggers.
  - **Acceptance**: a fresh temp DB migrates to `user_version = 1`; running `init_db` twice is a no-op; all three tables, all four indexes, and all five triggers exist; duplicate `txid`, wrong `source`, bet insertion into a non-open market, payout insert with wrong mode, and any update to a resolved market are rejected by SQLite; `check_mode_consistency` raises for a mismatch.
  - **Verify**: inline async Python script using a temp file: run `init_db` twice, query `sqlite_master`, exercise each rejection, and assert `PRAGMA user_version` equals 1.
  - **Status (2026-12-20)**: Complete ? aiosqlite connect/init, migration runner (`user_version=1`), DDL, 4 indexes, 5 triggers, `write_tx`, and `check_mode_consistency` verified on a temp DB.

- [x] **T006 — Implement `scripts/seed.py` for the three demo markets**
  - **Files**: `scripts/seed.py`.
  - **Work**: Implement a stdlib-only (`urllib.request`, `json`) HTTP client; add repo root to `sys.path` and import `DEMO_MARKETS` from `app.models`; parse `--base-url` (default `http://127.0.0.1:8000`); read `ADMIN_TOKEN` from env (default dev token); POST each market to `/api/markets` with `X-Admin-Token`; treat `201` and `409 MARKET_EXISTS` as success; print one line per market and a final summary; exit non-zero with a clear message on connection failure, `401`, `422`, or other errors. Must not import `sqlite3` or `aiosqlite`.
  - **Acceptance**: `python -m py_compile scripts/seed.py` passes; `python scripts/seed.py --help` documents `--base-url`; no SQLite imports; the market list is the three `DEMO_MARKETS` entries. Live run is verified in T024.
  - **Verify**: `python -m py_compile scripts/seed.py`; `python scripts/seed.py --help`; `Select-String -Path scripts/seed.py -Pattern 'sqlite'` returns nothing.
  - **Status (2026-12-20)**: Complete - `scripts/seed.py` implemented (CLI `--base-url`, `ADMIN_TOKEN` env) and verified live twice against uvicorn; 0 created / 3 existed on both runs.

---

## Phase 2 — Core Logic & Zcash Adapter

- [x] **T007 — Implement memo parser/builder and shielded-address validation in `app/zcash_client.py`**
  - **Files**: `app/zcash_client.py`.
  - **Work**: Define `MemoPayload` as a **strict Pydantic v2 model** (`ConfigDict(extra="forbid", strict=True)`; `market_id: StrictStr`, `side: Literal["YES","NO"]`, `payout_addr: StrictStr`), `ObservedDeposit`, `MemoError(code, message)`, `ZcashBackendUnavailable`, and the `ZcashClient` abstract interface (`parse_memo`, `build_memo`, `validate_shielded_address`, `get_market_address`, `observe_deposits`). Implement shared `parse_memo(memo: str | bytes) -> MemoPayload` that validates JSON structure and passes the parsed object through `MemoPayload.model_validate`, enforcing: UTF-8, ≤512 bytes, valid JSON with no trailing data, object with exactly `{market_id, side, payout_addr}`, string values, non-empty `market_id`/`payout_addr`, `side` exactly `"YES"` or `"NO"`, and valid testnet unified address (`utest1...`; transparent and wrong-network rejected). Implement `build_memo` as compact canonical JSON with keys in order (`separators=(",", ":")`, `ensure_ascii=False`) and a pure-Python Bech32m decoder for HRP `utest` (and optional `u` if network mainnet) with a length cap; shared error messages are static and never echo input. Never log or include memo/payout address in error text.
  - **Acceptance**: the 209-byte valid example from `spec.md` parses; malformed JSON, trailing garbage, >512 bytes, extra/missing/duplicate keys, non-string values, lowercase side, empty `market_id`, and empty/transparent/wrong-network `payout_addr` raise the matching `MemoError` code with no input echoed; canonical `build_memo` round-trips through `parse_memo`; validation rejects surrounding whitespace.
  - **Verify**: inline Python assertions covering all listed cases plus a valid fixture testnet address.
  - **Status (2026-12-20)**: Complete ? strict `MemoPayload` parser/builder and Bech32m+HRP validation implemented; `spec.md` example corrected to a 209-byte valid testnet unified address from Zcash test vectors; tests pass.

- [x] **T008 — Implement `MockZcashClient`, fail-closed `RealZcashClient`, fixtures, and factory**
  - **Files**: `app/zcash_client.py`.
  - **Work**: Add four distinct valid testnet fixture payout addresses (labels A–D) plus deterministic fixture market addresses that pass `validate_shielded_address`; implement `MockZcashClient(network)` with `get_market_address(market_id)` (deterministic from fixtures, no randomness per call), `create_simulated_deposit(market_id, side, amount_zats, payout_addr, min_confirmations)` that builds canonical memo, calls `parse_memo`, and returns `ObservedDeposit(txid=f"sim-{uuid4().hex}", ...)`, and `observe_deposits()` returning `[]`. Implement `RealZcashClient` as a fail-closed stub: `observe_deposits()` raises `ZcashBackendUnavailable`, `get_market_address()` reads an optional configured mapping or raises, `backend_status` is `"not_implemented"` when no `LIGHTWALLETD_URL` else `"unavailable"`; it never fabricates deposits and makes no network calls. Add `build_zcash_client(mode, network, ...)` returning Mock for `simulated` and Real for `real`.
  - **Acceptance**: all fixture addresses validate; mock deposit memo parses to the same market/side/payout and `txid` starts `sim-`; two mock deposits produce different txids; Real adapter `observe_deposits()` always raises and returns no deposits; no `urllib`/`httpx`/`requests` calls in either adapter; factory switches by mode.
  - **Verify**: inline Python assertions for fixture validation, memo round-trip, unique txids, and Real stub failure.
  - **Status (2026-12-20)**: Complete ? `MockZcashClient`, fail-closed `RealZcashClient`, valid testnet fixture addresses A?D/markets, and factory implemented; tests pass.

- [x] **T009 — Implement pure payout math and public display math in `app/services/pool.py`**
  - **Files**: `app/services/pool.py`.
  - **Work**: Add `PayoutPlan` dataclass and pure `compute_payout_plan(market_row, bet_rows, outcome, mode)` exactly per `plan.md` Section 5: integer floor per winning bet, losing bets `0`, `VOID` + full refunds when `winning_pool == 0` (including empty market), jobs aggregated by `payout_addr` with zero totals dropped and sorted by address, `rounding_dust_zats = total_pool - sum(entitlements)`, `fee_bps = 0`, `distribution_mode = "simulated"` or `"pending_real"`. Add UTC time helpers (`utc_now_iso`, `parse_iso`) and `public_market(row, now)` returning exactly the FR-005 fields, with `accepting_bets = status == "OPEN" and closes_at > now`, display-only probabilities/multipliers via `Decimal` (`0.0`/`None` for empty pools). No floats in entitlement/job/dust math.
  - **Acceptance**: fixture YES → A `105000000`, B `105000000`, dust `0`; fixture NO → C `140000000`, D `70000000`, dust `0`; rounding example → A `266666666`, B `133333333`, C `0`, dust `1`; empty market → `VOID`, no jobs, dust `0`; one-sided bets on declared losing side → `VOID` refunds, dust `0`; single winning bet → full pool; zero pools → probabilities `0.0`, multipliers `None`; 0.30/0.10 ZEC example → `75.0`/`25.0`, `1.33`/`4.0`.
  - **Verify**: inline Python assertions on `compute_payout_plan` and `public_market` with dict rows.
  - **Status (2026-12-20)**: Complete ? `PayoutPlan`, `compute_payout_plan` (floor per bet, VOID/zero-bet side, dust, job aggregation), `public_market`, and time helpers implemented; covered by `tests/test_pool_math.py`.

- [x] **T010 — Implement market read, create, and seed services in `app/services/pool.py`**
  - **Files**: `app/services/pool.py`.
  - **Work**: Implement async `list_markets(conn, mode, now)`, `get_market_detail(conn, market_id, now, recent_limit)` (recent bets ordered `created_at DESC, id DESC`, selecting only `side, amount_zats, created_at`, mapped to `side`, `amount_zatoshi`, `created_at`), `create_market(conn, req, mode, client, now, ignore_existing=False)` (slug/length/future-UTC close validation, address validation, optional `client.get_market_address` fallback, duplicate `409 MARKET_EXISTS` unless ignored, inserts OPEN market with zero pools and `fee_bps=0`), and `seed_demo_markets(conn, mode, client, now)` inserting all three `DEMO_MARKETS` idempotently without touching existing pools. Use `AppError` codes `MARKET_NOT_FOUND`, `MARKET_EXISTS`, `INVALID_REQUEST`.
  - **Acceptance**: temp DB seeding twice yields exactly three markets, all OPEN, pools `0/0`, mode `simulated`, each with a valid testnet `shielded_address`; duplicate create returns 409; past `closes_at` or invalid address returns 422/`INVALID_REQUEST`; detail returns only the three recent-bet keys and respects the limit/order; `list_markets` never selects from `bets` or `payouts`.
  - **Verify**: inline async script with temp DB: seed twice, assert count/fields/pools, create duplicate, add >limit bets directly then check detail order/keys.
  - **Status (2026-12-20)**: Complete - implemented in `app/services/markets.py` (Batch 2 module split): list, detail with capped `recent_bets` allowlist, admin create, idempotent 3-market seed.

- [x] **T011 — Implement atomic deposit ingestion in `app/services/pool.py`**
  - **Files**: `app/services/pool.py`.
  - **Work**: Implement `IngestResult(accepted, duplicate, pending, market)` and async `ingest_bet(conn, *, txid, market_id, side, amount_zats, payout_addr, source, mode, now)` per `plan.md` Section 3.4: validate args and `source == ("simulated" if mode == "simulated" else "live")`; enter `write_tx`; fetch market (`404 MARKET_NOT_FOUND`), reject non-OPEN or `closes_at <= now` (`409 MARKET_NOT_ACCEPTING_BETS`) and mode mismatch (`409 MARKET_MODE_MISMATCH`); pre-check `txid` and return duplicate without writes; insert bet and increment the correct pool column with `WHERE id=? AND status='OPEN'` and rowcount check; commit; map duplicate/trigger IntegrityErrors to idempotent duplicate or safe 409/422. Response data never includes `payout_addr` or `txid`.
  - **Acceptance**: valid YES deposit increments only YES pool and inserts one bet; duplicate `txid` returns `duplicate=True` and leaves pools/bet count unchanged; unknown market 404; closed, past-close, and resolved markets 409; source mismatch 409; two concurrent distinct deposits both appear exactly once (totals equal sum); no partial update if the insert fails.
  - **Verify**: inline async script with temp DB and `asyncio.gather` for concurrency; assert pool sums and duplicate behavior.
  - **Status (2026-12-20)**: Complete - implemented in `app/services/ingest.py`: idempotent `txid`, 202 pending/no-write below `MIN_CONFIRMATIONS`, mode checks, shared `ingest_bet`/`ingest_request`/`ingest_simulated_bet`.

- [x] **T012 — Implement resolution, summaries, and admin payout queue in `app/services/pool.py`**
  - **Files**: `app/services/pool.py`.
  - **Work**: Implement `resolve_market(conn, market_id, outcome, mode, now)` in one `write_tx`: fetch market (404), require OPEN (409 `MARKET_ALREADY_RESOLVED`), fetch bets, call `compute_payout_plan`, update every bet's `entitlement_zats`, insert `payouts` rows sorted by `payout_addr` (simulated → `SIMULATED_PAID`, `payout_txid="sim-payout-<market_id>-<uuid4hex>"`, `settled_at=now`; real → `PENDING`, both null), update the market **last** with status/outcome/rounding dust/distribution mode/resolved_at and `WHERE id=? AND status='OPEN'` rowcount check; commit and return `{"market", "payout_summary"}`. Implement `payout_summary(conn, market_row)` (8 fields, `COALESCE` for zero rows), `get_public_payout_summary(conn, market_id)`, and `get_admin_payout_queue(conn, market_id)` (409 `MARKET_NOT_RESOLVED` while OPEN; queue fields per plan). No real payout broadcast.
  - **Acceptance**: fixture resolved YES → 2 payout rows A `105000000`/B `105000000`, both `SIMULATED_PAID`, summary `payout_job_count=2`, `distributed_tx_count=2`, `pending_job_count=0`, `total_entitled_zatoshi=total_distributed_zatoshi=210000000`, dust `0`; rounding example dust `1`; VOID and empty-market cases correct; second resolve 409 with no new rows/changes; real-mode resolve → rows `PENDING`, distributed count/total `0`, pending count = job count; public summary while OPEN returns `payout_summary=None`; admin queue includes `payout_addr`/synthetic txid while summary does not.
  - **Verify**: inline async script with temp DB covering fixture, replay, rounding, VOID, and real-mode assertions.
  - **Status (2026-12-20)**: Complete - implemented in `app/services/resolve.py`: atomic one-time resolve, VOID refunds, integer payout rows (simulated vs pending real), public summary (`null` while OPEN), token-gated admin queue.

- [x] **T013 — Implement `scripts/simulate_bet.py` demo fixture client**
  - **Files**: `scripts/simulate_bet.py`.
  - **Work**: Add repo root to `sys.path`; import `DEMO_FIXTURE_BETS` from `app.models` and fixture payout addresses A–D from `app.zcash_client`; args `--base-url` (default localhost) and optional `--market-id` (if omitted, pick first market from `GET /api/markets` with `status=="OPEN"` and `accepting_bets`). Send the five calls in order to `POST /api/dev/simulate-bet` (`market_id`, `side`, `amount_zatoshi`, `payout_addr`); print each result line and final market pools; abort non-zero on any non-200 or missing market; never import SQLite or echo payout addresses. Stdlib only.
  - **Acceptance**: `python -m py_compile scripts/simulate_bet.py` passes; `--help` documents `--base-url` and `--market-id`; fixture data comes from shared constants; no SQLite imports. Live run verified in T024.
  - **Verify**: `py_compile`; `--help`; grep for `sqlite` (none).
  - **Status (2026-12-20)**: Complete - `scripts/simulate_bet.py` implemented (CLI `--base-url`, `--market-id`) and verified live: five fixture deposits produce YES 150000000 / NO 60000000.

---

## Phase 3 — FastAPI Endpoints & Tests

- [x] **T014 — Build `app/main.py` skeleton: settings, lifespan, DB dependency, error handlers, static shell**
  - **Files**: `app/main.py`, `static/index.html` (temporary minimal placeholder).
  - **Work**: Implement `Settings` (frozen dataclass, `load_dotenv()` first) with fields/defaults from `plan.md` Section 3.1; validate mode (`simulated|real`), network (`testnet` only), real-mode non-default `ADMIN_TOKEN`/`INGEST_TOKEN`, effective `simulator_enabled = enable_simulator and mode=="simulated"`. Implement `create_app(settings=None)` with lifespan: `init_db`, `check_mode_consistency`, build `ZcashClient`, idempotent seed when `SEED_DEMO_MARKETS`; per-request aiosqlite connection dependency; `app.state.settings/client`. Add exception handlers: `AppError` → status + `{"error":{"code","message"}}`; `RequestValidationError` → 422 generic `INVALID_REQUEST` (never echo input); unexpected exception → 500 generic `INTERNAL_ERROR`. Add request logging with method/path/status/duration only, no bodies/headers. Mount `/static`, serve placeholder `/` and `/admin` via `FileResponse` with `Cache-Control: no-cache`; module-level `app = create_app()`. Create temporary `static/index.html` placeholder ("Z-Predict UI coming in Phase 4", no secrets).
  - **Acceptance**: `uvicorn app.main:app` starts against a temp `DATABASE_PATH` and seeds three markets; `GET /` and `GET /admin` return 200 HTML; simulated defaults work with no `.env`; real mode with default/missing tokens or `ZEC_NETWORK=mainnet` fails startup with a clear error; invalid JSON/validation errors return the safe generic shape without echoing inputs.
  - **Verify**: TestClient snippet or `uvicorn` + `curl`; grep logs for no request bodies; startup failure checks with env overrides.
  - **Status (2026-12-20)**: Complete - `Settings` lives in `app/config.py`; `app/main.py` implements lifespan/init/seed, DB dependency, safe error handlers, request logging, and placeholder `/` + `/admin` HTML. Full `static/` UI intentionally deferred to Batch 3 per user instruction.

- [x] **T015 — Add auth dependencies and admin market creation `POST /api/markets`**
  - **Files**: `app/main.py`.
  - **Work**: Implement `require_admin` accepting `X-Admin-Token` (or alias header `ADMIN_TOKEN`) compared with `hmac.compare_digest` to `settings.admin_token`, raising `401 UNAUTHORIZED`; implement `require_ingest` similarly with `X-Ingest-Token`/`INGEST_TOKEN`. Add `POST /api/markets` (admin) calling `create_market` with current mode/client/now, returning `201 {"market": PublicMarket}`; map duplicate to 409, validation/provisioning errors to 422 safe codes. Ensure the route is declared on the same app and `/api/markets` GET remains public.
  - **Acceptance**: `POST /api/markets` without token or with wrong token → `401 UNAUTHORIZED`; valid admin request → `201` with public market fields and zero pools; duplicate id → `409 MARKET_EXISTS`; past close, bad slug, bad address, extra field → `422 INVALID_REQUEST` without echoing input; new market mode equals current `ZEC_MODE`.
  - **Verify**: TestClient/curl: create a market, duplicate it, unauthorized case, and invalid payload; inspect JSON error body.
  - **Status (2026-12-20)**: Complete - admin/ingest header auth (`X-Admin-Token`/`ADMIN_TOKEN`, `X-Ingest-Token`/`INGEST_TOKEN`, constant-time compare) and `POST /api/markets` implemented and tested.

- [x] **T016 — Add public read endpoints `GET /api/markets` and `GET /api/markets/{market_id}`**
  - **Files**: `app/main.py`.
  - **Work**: Implement list response `{"mode","simulator_enabled","server_time","markets":[PublicMarket]}` and detail response `{"mode","simulator_enabled","server_time","market":PublicMarket,"recent_bets":[RecentBet]}` using `list_markets` / `get_market_detail`; enforce `RECENT_BETS_LIMIT`; return `404 MARKET_NOT_FOUND` for unknown id; set `Cache-Control: no-store` on API responses. No query params accept addresses or txids.
  - **Acceptance**: list returns all three seeded markets with exact `PublicMarket` fields; detail includes `recent_bets` with only `{side, amount_zatoshi, created_at}` and caps at 10 newest first; unknown id 404; no `payout_addr`, `txid`, `memo`, `source`, payout summaries, or bet ids in either response; empty-pool market shows `0.0` probabilities and `null` multipliers.
  - **Verify**: TestClient/curl after seeding; inspect raw JSON keys for list/detail/404.
  - **Status (2026-12-20)**: Complete - public list/detail routes and exact allowlists implemented; `recent_bets` cap/order/fields verified; 404 safe shape verified.

- [x] **T017 — Add resolve, public payout summary, and admin payout queue routes**
  - **Files**: `app/main.py`.
  - **Work**: Implement `POST /api/markets/{market_id}/resolve` (admin) with `ResolveRequest`, calling `resolve_market`, returning `200 {"market","payout_summary"}`, errors `401/404/409 MARKET_ALREADY_RESOLVED/422`. Implement `GET /api/markets/{market_id}/payouts/summary` (public) returning `{market_id, status, outcome, payout_summary}` (null while OPEN; 404 unknown). Implement `GET /api/admin/markets/{market_id}/payouts` (admin): 404 unknown, 409 `MARKET_NOT_RESOLVED` while OPEN, otherwise `{market_id, status, outcome, distribution_mode, backend_status, payout_summary, payouts:[AdminPayout]}`; `backend_status` is `ok` in simulated mode, Real adapter's status in real mode.
  - **Acceptance**: resolve without token 401; valid fixture resolve YES returns 200 with `RESOLVED`/`YES` and summary 2/2/0/210M/210M/0; replay returns 409 with no state change; invalid outcome 422; public summary hides addresses/txids; public summary for OPEN returns 200 with null summary; admin queue rejects missing/wrong token, returns 409 for OPEN, and returns both payout rows with `payout_addr` and synthetic `payout_txid` after resolve.
  - **Verify**: TestClient/curl run on fixture market; verify raw JSON keys/values and replay 409.
  - **Status (2026-12-20)**: Complete - resolve, public payout summary, and admin payout queue routes implemented; auth/409 replay/rounding/VOID/real-mode pending covered by tests.

- [x] **T018 — Add `POST /api/dev/simulate-bet` and `POST /api/zcash/ingest`**
  - **Files**: `app/main.py`.
  - **Work**: Simulate route: require `settings.enable_simulator_effective and settings.zec_mode == "simulated"` else `404 SIMULATOR_UNAVAILABLE`; validate `SimulateBetRequest`; call `MockZcashClient.create_simulated_deposit`, then shared `ingest_bet` with `source="simulated"`; return `200 {"accepted":true,"market":PublicMarket}`. Ingest route: `require_ingest`; validate `IngestRequest`; call `client.parse_memo(body.memo)` (`MemoError` → 422 safe code); if `confirmations < MIN_CONFIRMATIONS` return `202 {"accepted":false,"duplicate":false,"pending":true,"market":null}` without writing; set `source = "live" if mode=="real" else "simulated"`; call `ingest_bet`; return `200 {"accepted":true,"duplicate":bool,"pending":false,"market":PublicMarket}`. Never echo memo, payout address, or txid.
  - **Acceptance**: simulator disabled via `ENABLE_SIMULATOR=false` or real mode → 404; valid simulate updates the pool and response has no `payout_addr`/txid; invalid side/address/amount → 422; unknown market 404; closed/resolved 409. Ingest: missing/wrong token 401; malformed memo 422 without echoing canary; low confirmations 202 and pools unchanged; valid 200; duplicate txid returns `duplicate=true` and pools unchanged; mode/source mismatch 409.
  - **Verify**: TestClient/curl for both routes, checking status codes and raw response bodies for canary absence.
  - **Status (2026-12-20)**: Complete - `POST /api/dev/simulate-bet` (flag/mode gated) and `POST /api/zcash/ingest` (dedicated token, 202 pending, duplicate idempotent) implemented and tested.

- [x] **T019 — Add test fixtures and memo/address unit tests**
  - **Files**: `tests/conftest.py`, `tests/test_zcash_client.py`.
  - **Work**: In `conftest.py` add fixtures for temp `DATABASE_PATH`, `Settings` (simulated defaults, `seed_demo_markets=False` by default, configurable `enable_simulator`/mode), app/TestClient factory, and helpers to create a market and post simulated bets. In `test_zcash_client.py` cover memo parse/build success and every failure class (malformed, trailing data, >512 bytes, missing/extra/duplicate keys, wrong types, empty fields, lowercase side, transparent/wrong-network address), canonical memo round-trip, error messages not containing inputs, fixture address validation, and mock/real adapter behavior.
  - **Acceptance**: `pytest -q tests/test_zcash_client.py` passes offline; every failure asserts both error code and absence of the canary input in `str(exc)`; Real stub raises; Mock txids unique.
  - **Verify**: `pytest -q tests/test_zcash_client.py`.
  - **Status (2026-12-20)**: Complete for Batch 1 ? `tests/test_zcash_client.py` memo/address/adapter tests pass; `tests/conftest.py` adds the repo-root fixture. Temp-DB/Settings/TestClient fixtures were added to `tests/conftest.py` in Batch 2 (T021/T022).

- [x] **T020 — Add payout math and resolution unit/integration tests**
  - **Files**: `tests/test_pool_math.py`.
  - **Work**: Cover pure `compute_payout_plan`: fixture YES/NO, rounding example, single winner, same-address multiple winning bets (sum of floors), winning+losing bets on one address, zero-bet side → VOID refunds, empty market → VOID/no jobs, fee 0, dust identity `sum(entitlements)+dust == total_pool`. Add DB integration tests: entitlements persisted on all bets; payout row amounts/statuses for simulated and real modes; idempotent replay 409 with unchanged rows; concurrent deposits/resolve with `asyncio.gather` and separate connections (totals consistent, no orphan entitlement); legacy check that resolved markets cannot be updated (trigger).
  - **Acceptance**: all tests pass offline; fixture totals/rows/statuses exactly match T012 acceptance; concurrency test never yields a resolved market with an unentitled accepted bet or pool drift; a local timed check resolves a market with 100 accepted bets in under 1 second and records the measured duration for T036 (G1).
  - **Verify**: `pytest -q tests/test_pool_math.py`; run the timed 100-bet resolve check once and record seconds.
  - **Status (2026-12-20)**: Complete - pure math tests plus DB integration, replay, rounding, VOID, real-mode pending, concurrent deposits/duplicate txid, deposit-vs-resolve race, and timed 100-bet resolution (measured 0.019 s, limit < 1.0 s) all pass.
  - **Status (2026-12-20)**: OPEN ? pure payout/display math tests are already present in `tests/test_pool_math.py`; DB integration, resolution/concurrency, and timed 100-bet resolve checks remain pending T010?T012/T020.

- [x] **T021 — Add API tests for public, admin, resolve, and payout routes**
  - **Files**: `tests/test_api.py`.
  - **Work**: Cover `GET /api/markets` and detail shapes/filters data, all three seeded market fixtures when seeding enabled, `POST /api/markets` auth/201/409/422, resolve auth/outcomes/replay/errors, public payout summary for OPEN and RESOLVED/VOID, admin payout queue token gating and contents, and real-mode resolve leaving jobs `PENDING` with zero distributed totals. Assert exact public field allowlists and absence of `payout_addr`/txid in public and resolve responses.
  - **Acceptance**: `pytest -q tests/test_api.py` passes offline; no test requires a live server or network.
  - **Verify**: `pytest -q tests/test_api.py`.
  - **Status (2026-12-20)**: Complete - `tests/test_api.py` covers seeded public reads, allowlists, admin create auth/validation/duplicate, resolve auth/outcomes/replay, public summary, admin queue contents.

- [x] **T022 — Add API tests for simulate, ingest, auth headers, and error redaction**
  - **Files**: `tests/test_api.py`.
  - **Work**: Cover simulator gate off/real-mode 404, valid simulate response/pool increment, invalid requests 422/404/409; ingest token auth and alias headers; `parse_memo` failure 422 without echo; confirmations 202 no write; valid ingest accepted; duplicate txid idempotent; source mapping in simulated vs real mode (via settings override); startup mode-consistency error; admin/ingest alias headers; Pydantic validation handler not echoing a canary payout address or memo.
  - **Acceptance**: `pytest -q tests/test_api.py` passes offline; canary input never appears in any 4xx/5xx response body; duplicate ingest leaves pools unchanged; 202 leaves DB empty.
  - **Verify**: `pytest -q tests/test_api.py`.
  - **Status (2026-12-20)**: Complete - `tests/test_api.py` covers simulator gate disabled/real mode, simulate validation, ingest auth/pending/duplicate/invalid memos, startup mode consistency, settings validation, and error redaction.

- [x] **T023 — Add public-surface privacy and log-redaction tests**
  - **Files**: `tests/test_privacy.py`.
  - **Work**: Using canary `payout_addr`, `txid`, and memo, run the full simulated flow and assert absence of canaries in `GET /api/markets`, `GET /api/markets/{id}`, public payout summary, simulate response, resolve response, and 422 error bodies. Assert `recent_bets` keys exactly `{"side","amount_zatoshi","created_at"}`; public payout summary keys exactly the eight FR-024 fields; `GET /admin` and `/static/*` contain no admin/ingest tokens; admin queue exposes addresses/txids only with valid admin token; captured logs from invalid requests contain no canary strings.
  - **Acceptance**: `pytest -q tests/test_privacy.py` passes offline; public allowlists are enforced by key-set equality, not substring checks only.
  - **Verify**: `pytest -q tests/test_privacy.py`.
  - **Status (2026-12-20)**: Complete - `tests/test_privacy.py` covers payout-address/txid/memo canary absence across public surfaces, exact recent_bets/summary allowlists, token-gated admin queue, placeholder HTML hygiene, and log redaction.

- [x] **T024 — Run Phase 3 API smoke: uvicorn + seed + simulator script + resolve**
  - **Files**: none (verification task; clean up `data/` after).
  - **Work**: Start `uvicorn app.main:app` on `127.0.0.1:8000` with a clean `DATABASE_PATH`; run `python scripts/seed.py` twice and confirm three markets; run `python scripts/simulate_bet.py --market-id zec-above-100-2026`; verify public detail pools `150000000`/`60000000`, probabilities `71.43`/`28.57`, multipliers `1.4`/`3.5`; resolve YES using `X-Admin-Token`; verify summary 2 jobs/2 simulated tx/210000000 distributed/0 pending/0 dust and admin queue two payout rows; replay resolve and see 409; grep public responses for payout address canary (none); stop server and delete the temp DB.
  - **Acceptance**: every API step returns the specified status and exact numbers; scripts work unmodified; `scripts/seed.py` is idempotent (second run does not duplicate the 3 markets); no sensitive data in public output. **Checkpoint: runnable API demo ready.**
  - **Verify**: commands in terminal with `curl`/PowerShell `Invoke-RestMethod`; record observed outputs.
  - **Status (2026-12-20)**: Complete - live uvicorn API smoke passed: seed twice (idempotent), simulate fixture, pools 150000000/60000000, resolve YES summary 2 jobs/210000000 distributed/0 dust, replay 409, admin queue token-gated, public privacy grep clean.

---

## Phase 4 — Clean Single-Page UI

- [x] **T025 — Build `static/index.html` single-page shell with collapsible Admin / Demo panel**
  - **Files**: `static/index.html`.
  - **Work**: Replace placeholder with a clean dark Tailwind-CDN single page: header (title, `SIMULATED` badge slot, link to `/admin`); All/Active/Resolved filter buttons; markets grid container; market detail drawer; Place Bet modal markup (side toggle, payout address input, optional amount, inline error area, hidden artifact section with shielded address, memo, copy buttons, QR container, helper text, and hidden simulator button); collapsible `<details id="admin-demo-panel">` with token password input, quick-simulate form, create-market form, admin market list/resolve/payout-summary/payout-queue containers, and a collapsed-by-default state. Load Tailwind CDN script plus local `static/qr.js` and `static/app.js` (defer); no inline tokens, payout addresses, or market data; no other external assets.
  - **Acceptance**: `/` and `/admin` serve the page; only external request is Tailwind CDN; local scripts referenced correctly; all required element IDs/roles exist; admin panel has no sensitive data in HTML; page renders dark themed without console syntax errors.
  - **Verify**: `curl`/browser check `/`, `/admin`, and `/static/app.js`; `Select-String` HTML for external URLs (only Tailwind CDN) and absence of tokens/payout addresses.
  - **Status (2026-12-20)**: Complete - `static/index.html` single-page shell with Tailwind CDN + inline fallback CSS, all required IDs, local `/static/qr.js` + `/static/app.js`, collapsible Admin / Demo panel; served via FileResponse at `/`/`/admin` with `/static` mount; tests verify Tailwind is the only external asset.

- [x] **T026 — Add local QR encoder and inline SVG renderer `static/qr.js`**
  - **Files**: `static/qr.js`.
  - **Work**: Add a small local QR encoder (vendored MIT encoder with license header, or compact byte-mode implementation) exposing `window.ZPredictQR.toSvg(text, options?)` that returns an SVG string for the ZIP-321 URI at error-correction level M. Must support at least 600-byte payloads (long unified address + memo) and make zero network calls. Render inline SVG (no external image URLs).
  - **Acceptance**: JS syntax valid; generating SVG for a 500+ character test URI returns a non-empty `<svg>` with modules; no `fetch`, `XMLHttpRequest`, `http://`, or `https://` references inside `qr.js`; a generated fixture QR is scannable by a phone/wallet reader or decoder (manual check at T030/T033).
  - **Verify**: run `node --check static/qr.js`; run a short Node/browser snippet calling `toSvg` with a long URI and assert output starts with `<svg`.
  - **Status (2026-12-20)**: Complete - local vendored MIT qrcode-generator wrapped as `window.ZPredictQR.toSvg(text, options?) -> string`; `node --check` passes, 560+ char URI renders inline SVG, no http/fetch/XMLHttpRequest in `qr.js`; browser QR decoded with jsQR for both amount-present and amount-omitted URIs.

- [x] **T027 — Implement public market list, cards, polling, filters, and resolved summaries in `static/app.js`**
  - **Files**: `static/app.js`.
  - **Work**: Add boot/router (initialize public view on `/`, admin view on `/admin`), API helper with safe error parsing, `formatZec(zats)` using BigInt quotient/remainder, and public market rendering: fetch `GET /api/markets`, poll every 5 s while visible, maintain server-time offset, tick countdowns, All/Active/Resolved filters, cards with question, status chip, countdown, YES/NO pools/total in ZEC, YES/NO progress bars from implied probabilities, probability percentages, gross multipliers (`—` when null), and enabled/disabled Place Bet. For resolved/void markets fetch `GET /api/markets/{id}/payouts/summary` and show anonymized payout status (`N simulated payouts · X ZEC distributed (simulated)` or pending real label). Show `SIMULATED` badge from `mode`; immediate refresh hook for simulator actions. All dynamic text via `textContent`/DOM creation.
  - **Acceptance**: with the server and three seeded markets, `/` renders three cards within 2 seconds of initial load on localhost (measured with browser performance timing or stopwatch); empty markets show `0%`/`—`; zero-bet side shows `—`; simulated fixture bets update pools/probabilities/multipliers within 5 s without reload; filters return matching subsets; resolved cards show summary text with no addresses/txids; no console errors.
  - **Verify**: browser smoke against running server after seeding; record initial-render time (<2 s) and pool-update latency (<5 s) for T036; check Network tab for only expected API calls and response fields.
  - **Status (2026-12-20)**: Complete - public cards with progress bars, probabilities, multipliers, closed/countdown states, filters, 4s polling (<=5s guarantee), public payout summaries on resolved/void cards; browser smoke: initial app render 23 ms (wall 417 ms), CLI fixture -> UI update 2898 ms; no addresses/txids leaked.

- [x] **T028 — Implement market detail drawer with recent anonymous bets**
  - **Files**: `static/app.js`.
  - **Work**: On card expand/"Activity", call `GET /api/markets/{id}` and render description, resolved info, and "Recent anonymous bets" list with time, side chip, and ZEC amount from `recent_bets` only; show an empty state; refresh with the market poll while open; close/collapse control. Never request or render `payout_addr`, `txid`, memo, or bet ids.
  - **Acceptance**: expanding a market with simulated bets shows the newest entries in reverse chronological order with only time/side/amount; no sensitive values appear in DOM or Network payload; empty market shows "No bets yet"; detail closes cleanly.
  - **Verify**: browser check on fixture market after simulate; inspect DOM/Network response keys.
  - **Status (2026-12-20)**: Complete - market detail drawer with description, status, pools/odds, and capped `recent_bets` list (side/amount/time only); empty state and 5-entry fixture ordering verified; no PII/addresses/txids in DOM or payload.

- [x] **T029 — Implement Place Bet modal state, validation, canonical memo, and ZIP-321 URI builder**
  - **Files**: `static/app.js`.
  - **Work**: Add modal open/close (button, close X, backdrop, Escape), side toggle with no default, payout address input, optional amount input, inline error handling, and pure client helpers: validate shielded testnet address (Bech32m check mirroring `validate_shielded_address`, final authority backend), validate optional amount as a positive decimal ZEC string with ≤8 decimals (string validation, no float money), build canonical compact memo `{"market_id":"...","side":"YES|NO","payout_addr":"..."}` (keys in order, no whitespace), and build ZIP-321 URI `zcash:<shielded_address>?amount=<zec>&memo=<base64url(memo)>` or without amount; base64url uses UTF-8 of memo without `=` padding; memo never contains amount. Open only for accepting markets; close/reset clears all state and artifacts; never write payout address/memo/QR to URL, `localStorage`, sessionStorage, cookies, or analytics.
  - **Acceptance**: valid side/address/amount produces the exact canonical memo and expected URI (verify with fixture values); omitted amount omits `amount` param; invalid side/address/amount shows inline errors and renders no artifacts; non-accepting markets cannot open modal; close/Escape clears fields and artifacts.
  - **Verify**: browser console assertions for helper outputs (memo string, base64url decode, URI with/without amount); UI validation checks.
  - **Status (2026-12-20)**: Complete - modal open/close (button, backdrop, Escape), no-default side toggle, testnet Bech32m validation, optional ZEC string validation, canonical memo and ZIP-321 URI base64url helpers; invalid inputs render no artifacts; close clears state.

- [x] **T030 — Render Place Bet artifacts: shielded address, memo JSON, copy buttons, and inline SVG QR**
  - **Files**: `static/app.js`.
  - **Work**: When modal inputs are valid, show (a) market `shielded_address` with working Copy button, (b) canonical memo JSON with working Copy button, (c) QR inline SVG via `window.ZPredictQR.toSvg(uri)` (error correction M), helper text (optional amount is only a QR prefill, stake is confirmed amount received, pools/odds and limited recent tape are public), and label as simulated when applicable. Copy uses `navigator.clipboard.writeText` with fallback (`document.execCommand("copy")` or selection hint) and visible "Copied" feedback; if QR generation throws, show inline error while copy options remain usable.
  - **Acceptance**: valid inputs render all three artifacts; Copy buttons place exact address/memo on clipboard and show feedback; QR decodes to the exact ZIP-321 URI for both amount-present and amount-omitted cases; changing any input updates or hides artifacts appropriately; QR failure path leaves copyable address/memo; closing clears artifacts from DOM.
  - **Verify**: browser manual check with a QR reader/decoder and clipboard; inspect DOM after close for cleared values.
  - **Status (2026-12-20)**: Complete - shielded address, memo JSON, copy buttons with clipboard verification/fallback feedback, and local inline-SVG QR via `window.ZPredictQR.toSvg`; QR decoded to exact URI with and without optional amount; QR failure fallback keeps copyable fields.

- [x] **T031 — Add "Simulate this bet" button in the Place Bet modal**
  - **Files**: `static/app.js`.
  - **Work**: Render the button only when `simulator_enabled === true` and `mode === "simulated"`. Enable only when side, valid payout address, and a positive amount are present; convert ZEC amount string to integer zats with string/BigInt arithmetic (reject > `Number.MAX_SAFE_INTEGER`), POST `/api/dev/simulate-bet` with `{market_id, side, amount_zatoshi, payout_addr}`; disable button while pending; on success clear/close modal and trigger immediate market + detail refresh; on failure show safe inline error. Never display the payout address or txid in public market content after close.
  - **Acceptance**: valid modal click updates correct pool and closes modal; empty amount leaves button disabled with hint; `ENABLE_SIMULATOR=false` or real mode hides button; API error shows message without breaking page; no `payout_addr` appears in DOM after modal close.
  - **Verify**: browser check in simulated mode; toggle server `ENABLE_SIMULATOR=false` and confirm hidden; inspect Network request/response.
  - **Status (2026-12-20)**: Complete - simulator button shown only when simulated mode + effective flag, enabled only with positive amount, posts `/api/dev/simulate-bet`, closes/clears modal, refreshes pools; ENABLE_SIMULATOR=false run confirmed modal and panel simulator controls hidden.

- [x] **T032 — Build collapsible Admin / Demo panel core: token, create market, resolve, payout summary/queue**
  - **Files**: `static/app.js`.
  - **Work**: Auto-open `<details id="admin-demo-panel">` on `/admin`; password token input kept only in JS memory (not localStorage/cookies/URL); load admin state (market list is public; create form posts `POST /api/markets` with admin header and refreshes; each OPEN market has Resolve YES/NO with confirmation naming market, outcome, total pool in ZEC, and irreversibility; resolve posts `/api/markets/{id}/resolve`; on 409 show "Already resolved" and refresh; show public payout summary; "View payout queue" calls `GET /api/admin/markets/{id}/payouts` with token and renders admin table with payout address, ZEC amount, status, synthetic txid/—, timestamps). Never auto-retry resolve. Wrong token shows safe error. Public cards never receive admin queue data.
  - **Acceptance**: in browser, valid token resolves fixture YES and shows summary 2 simulated jobs/2 tx/2.10 ZEC/0 pending/0 dust; 409 replay handled; create market works and duplicate shows safe message; admin queue renders only after successful admin call; token absent from URL/storage/cookies/DOM; wrong token returns 401 message; panel works collapsed/expanded and auto-open on `/admin`.
  - **Verify**: browser manual flow on `/admin` and `/`; inspect Network, Application storage, and DOM.
  - **Status (2026-12-20)**: Complete - collapsible Admin / Demo panel collapsed on `/`, auto-expanded on `/admin`; in-memory-only token, wrong-token 401 path, create market + duplicate 409 message, confirm-guarded resolve, token-gated payout queue with addresses cleared on close; token absent from URL/storage/cookies/serialized DOM.

- [x] **T033 — Add quick-simulate form in Admin / Demo panel and run browser end-to-end smoke**
  - **Files**: `static/app.js` (and minor `static/index.html` if needed).
  - **Work**: Add panel quick-simulate form: market select, side, ZEC amount, payout address input, submit; convert to integer zats via string/BigInt and call `POST /api/dev/simulate-bet`; show safe result; hide/disable when `simulator_enabled` is false; do not persist payout address. Then run the full browser smoke on a clean DB: three seeded markets load; Place Bet modal produces address/memo/QR; modal simulator is exercised on one market; CLI fixture on `zec-above-100-2026` updates that market to 1.50/0.60 ZEC; recent-bets drawer updates; admin resolves YES; public summary shows 2 tx/2.10 ZEC simulated; admin queue shows payout addresses without leaking to public DOM; refresh preserves resolved state. Also run the G1 bet-builder stopwatch and the G3 Tailwind-CDN-blocked check below.
  - **Acceptance**: all smoke steps pass in a browser with no console errors; `zec-above-100-2026` reaches the exact fixture pools from the CLI run; public DOM/network never contains canary payout address/txid from admin queue; quick simulate hidden when flag off; G1: stopwatch from clicking Place Bet to rendering shielded address, memo, and QR is under 30 seconds; G3: with `cdn.tailwindcss.com` blocked in DevTools/request blocking, reload leaves public cards, Place Bet address/memo/copy, local QR, quick simulate, resolve, and the `SIMULATED` label functional with unstyled HTML. **Checkpoint: runnable browser demo ready.**
  - **Verify**: manual browser run plus `pytest -q` regression; record stopwatch time and CDN-blocked pass/fail for T036; note any issues for T036.
  - **Status (2026-12-20)**: Complete - quick-simulate form + full Playwright browser smoke passed (3 seeded markets, modal QR decode, modal simulator on Astana, CLI fixture on zec, recent-bets drawer, admin resolve/queue, create/duplicate, filters, quick simulate). G1: initial render 23 ms (<2 s), bet-builder stopwatch 773 ms (<30 s), pool refresh 2898 ms (<5 s). G3: Tailwind CDN blocked fallback PASS (cards, Place Bet copy/QR, quick simulate, resolve functional with inline fallback CSS). Checkpoint: runnable browser demo ready.

---

## Phase 5 — Submission Prep

- [ ] **T034 — Write README core: overview, architecture diagram, setup, API, tests, modes, privacy**
  - **Files**: `README.md`.
  - **Work**: Update the existing honest README draft (currently marked docs-only) into the final judge-ready core: project overview; plain Markdown architecture diagram (Browser SPA → FastAPI routes → pool service → SQLite; `ZcashClient` → Mock / fail-closed Real; shielded memo flow); stack; quick start (venv, `pip install -r requirements.txt`, single command `uvicorn app.main:app --reload`); URLs (`/`, `/admin`); `.env.example`/env var table and dev-token warning; demo data (three markets, CLI fixture); API table with all eight endpoints and auth headers; scripts usage (`scripts/seed.py`, `scripts/simulate_bet.py`); test commands (`pytest -q`); Real vs. Simulated table (what is real, what is mocked, env switching, no fallback, simulated payouts vs pending real); privacy model including the public recent-bet tape and public payout summary tradeoffs, operator seeing memos/addresses, metadata leakage; integer payout math and dust rule.
  - **Acceptance**: every command shown works as written against the implemented code; no forbidden claims (`trustless`, `fully anonymous`, `production-ready`, `audited`, `mainnet-ready`) as product claims; README matches final code/routes/env values; mentions all 3 seeded markets and the collapsible Admin / Demo panel. Keep this task open until the code exists and commands are verified, even though a draft README is already present.
  - **Verify**: run each command from a clean environment/shell; compare README route/env tables against code and `.env.example`.

- [ ] **T035 — Add README Known Limitations & Roadmap and the 3-minute demo checklist**
  - **Files**: `README.md`.
  - **Work**: Add **Known Limitations & Roadmap** covering centralized oracle/escrow in MVP → FROST t-of-n threshold multisig custody + decentralized oracle in production, no real payout broadcasting (simulated jobs vs pending real), real adapter stub/optional lightwalletd, one-bet-per-txid rule, operator metadata visibility, recent-tape/public summary leakage tradeoff, SQLite/single-process scale, Tailwind CDN dependency, unaudited status. Add a numbered **3-minute demo checklist** with timestamps (0:00–0:20 public markets, 0:20–0:55 Place Bet, 0:55–1:30 fixture/quick simulate, 1:30–1:55 privacy check, 1:55–2:35 Admin / Demo panel resolve + payout queue, 2:35–3:00 public resolved outcome + roadmap/closing disclosure), each step naming UI screen and endpoint; include a "say all demo bets and payouts are simulated" reminder.
  - **Acceptance**: all limitation topics and the FROST/decentralized-oracle roadmap are explicit; demo checklist totals ≤180 s, maps each step to actual UI/endpoints, and matches the working app; no forbidden claims; developer can run the demo from the README alone. Keep this task open until the app exists and the checklist/Timestamps are verified against T033/T037, even though a draft README already contains these sections.
  - **Verify**: read-through against T033 smoke; stopwatch/run-through in T037.

- [ ] **T036 ? Run final verification: tests, compile, clean DB demo, timing checks, CDN fallback, privacy audit, repo hygiene**
  - **Files**: none (fixes only if failures; no new features).
  - **Work**: Run `pytest -q`; `python -m compileall -q app scripts`; start with a fresh temp `DATABASE_PATH`, run `scripts/seed.py` twice and `scripts/simulate_bet.py --market-id zec-above-100-2026`, resolve YES via UI/curl, confirm exact fixture values and 409 replay; run the T033 browser smoke. Run the G1 timing checks and record measurements: (a) timed resolve of a market with 100 accepted bets under 1 second; (b) after loading 1,000 deposits, at least 20 repeated `GET /api/markets` reads with p95 under 500 ms on localhost; (c) initial `/` render under 2 seconds; (d) Place Bet ? address/memo/QR stopwatch under 30 seconds. Run the G3 check: block `cdn.tailwindcss.com`, reload, and confirm public cards, copy actions, local QR, quick simulate, admin resolve, and `SIMULATED` label still work unstyled. Audit public responses/DOM/static files/logs for canary payout addresses/txids/memos and exact `recent_bets`/public payout summary allowlists; confirm `.env`, `data/`, SQLite files, and caches are untracked; confirm `.env.example` contains only dev defaults; confirm mirror files identical; check README commands one final time.
  - **Acceptance**: all tests pass offline; compile succeeds; all exact fixture/payout numbers match; G1 measurements pass (100-bet resolve <1 s, repeated-read p95 <500 ms, initial render <2 s, bet-builder <30 s) and are recorded; G3 blocked-Tailwind-CDN fallback passes; zero sensitive canaries or unallowlisted fields in public surfaces/logs; no secrets or runtime DB tracked; no failing console/network errors; any discovered bug fixed with a regression test.
  - **Verify**: command outputs + timing numbers + browser smoke/CDN-block evidence recorded; `git status --short`.

- [ ] **T037 ? Sync mirrors and run the 3-minute dry run**
  - **Files**: `constitution.md` ? `.specify/memory/constitution.md`; `spec.md` ? `specs/001-zpredict-mvp/spec.md`; `plan.md` ? `specs/001-zpredict-mvp/plan.md`; `tasks.md` ? `specs/001-zpredict-mvp/tasks.md`; `.specify/feature.json`.
  - **Work**: Copy root docs to mirror paths and verify hashes; verify `.specify/feature.json` points to `specs/001-zpredict-mvp`; run the 3-minute demo dry run from a clean DB following the T035 README checklist, confirm it finishes within 3:00 with audible/visual simulated disclosure, and fix any doc drift. Do not create the final `submission` tag yet; final README placeholder fill, commit, tag, and push happen in T039 after the video link exists.
  - **Acceptance**: all four doc pairs are byte-identical; `feature.json` valid; dry run ?180 s and every checklist item passes; no final submission tag exists yet. **Checkpoint: dry run and mirrors ready for video recording.**
  - **Verify**: hash comparisons, timed dry run, `git status --short`.

- [ ] **T038 ? Record and post the ?3-minute demo video in Telegram**
  - **Files**: none in the app; capture the Telegram message link for `README.md` (filled in T039).
  - **Work**: From a clean database in simulated mode with the T036-verified build, record a demo no longer than 3:00 with readable screen content and an audible explanation, following the T035 checklist: public board with three markets and `SIMULATED` label; Place Bet address/memo/QR; simulate fixture/quick-simulate; privacy check of `recent_bets` and no addresses/txids/memos; Admin / Demo resolve YES and token-gated payout queue; public resolved outcome/aggregate summary; FROST/decentralized-oracle roadmap close. Explicitly state that all demo bets and payouts are simulated. Do not show `.env`, real tokens, private contact details, or real payout addresses. Post the video in the Telegram Submission topic `https://t.me/zcashkz/595` and copy the actual video message link.
  - **Acceptance**: duration ?180 seconds; audio audible and screen text readable; one use case runs start to finish on the working app; simulated disclosure is spoken and visible; posted in the correct Telegram topic; no secrets or private contact details shown; actual Telegram message link captured for T039/T040.
  - **Verify**: check file duration ?180 s, play back audio/video, open the Telegram message link in a browser/Telegram, record link.

- [ ] **T039 ? Finalize README, commit, tag, push the final commit, and capture the full hash**
  - **Files**: `README.md`, `.env.example` (verify only), all four root docs + mirrors, `.specify/feature.json`.
  - **Work**: Fill final README placeholders: team role/any confirmed teammate names, configured repository URL, captured Telegram demo-video link, and application URL (or state "not deployed; localhost demo only"). Do not embed the commit's own hash inside README; the full hash is recorded in the website form. Sync all mirror copies, mark completed tasks `[x]`, verify `git status` shows no `.env`, `data/`, SQLite files, caches, or real secrets. Commit all files, tag `submission` at the verified commit, push `main` and tags to `origin`, verify the remote commit/tag matches local and is public/judge-accessible, and capture the full 40- or 64-character `git rev-parse HEAD` hash.
  - **Acceptance**: README has no unresolved placeholders except the full commit hash intentionally kept out of the repo; all mirrors byte-identical; working tree clean; `submission` tag points at the pushed commit; remote `origin` commit matches local full hash; repository is accessible to judges; no secrets/private contact details tracked; full commit hash captured.
  - **Verify**: `git rev-parse HEAD`, `git tag --points-at HEAD`, `git ls-remote origin`, `git status --short`, GitHub browser/access check, hash comparison script.

- [ ] **T040 ? Complete the website submission form and save the submission reference**
  - **Files**: none in the repo; retain the submission confirmation/reference outside the repository.
  - **Work**: Complete `https://buildz.cash/submit` before **2026-12-20 23:59 UTC+5** using the T039 commit hash and T038 Telegram video link: submitter full name, personal email matching Luma registration, Kazakhstan phone number starting with +7, up to three teammate emails matching registrations, university/organization, one selected challenge option (Challenge IV. Governance & Coordination, prediction and decision markets using test credits), HTTPS repo URL, full commit hash, and Telegram demo-video message link. Wait for a successful submission confirmation and save the submission reference. Do not create new commits after the submitted hash unless re-submitting the form.
  - **Acceptance**: website form accepted before the deadline; confirmation and submission reference saved; submitted repo URL/video link/full commit hash match T038/T039 exactly; no private phone/email/contact details added to the public repo; final official checklist complete. **Checkpoint: submission complete.**
  - **Verify**: successful confirmation screen/email/reference retained; cross-check form fields against T038/T039 outputs.
