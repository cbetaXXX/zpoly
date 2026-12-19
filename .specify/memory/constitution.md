<!--
SYNC IMPACT REPORT
==================
Version change: 1.0.0 → 2.0.0
Bump rationale: MAJOR amendment adopting the 2026-12-20 implementation brief and clarification
  session. Redefines the public privacy boundary and scope: adds the capped public recent-bets
  allowlist (side, amount_zatoshi, created_at), public aggregate payout summary, admin market
  creation (POST /api/markets), token-gated admin payout queue, token-gated ingest webhook, and
  the 8-route API surface with /api/markets/{market_id}/resolve and scripts/simulate_bet.py.
  Three demo markets (Astana weather, KZ base rate, ZEC price) and the collapsible Admin / Demo
  panel are now part of the governed MVP.

Principles modified:
  - III. Shielded Privacy Boundary — public allowlist and privacy tradeoffs updated
  - IV. One ZcashClient Seam, Explicit Simulation — simulator flag, script name, ingest entry
  - V. Ruthless Scope Discipline — admin create market, resolve path, three demo markets
  - VI. Deterministic Accounting, Minimal Code, Honest Evidence — privacy test gates updated

Added sections: none
Removed sections: none
Template alignment: unchanged (Spec Kit constitution structure)
Follow-up TODOs: none
-->

# Z-Predict Constitution

Z-Predict is a private prediction-market MVP for Zcash Build Weekend Kazakhstan 2026: a
parimutuel market with a centralized backend and Zcash shielded payments as its only value
rail. This constitution is binding on every specification, plan, task, commit, test, and demo
asset. When deadline pressure conflicts with these rules, reduce scope; never violate
Principles I–VI.

## Core Principles

### I. Parimutuel-Only Hybrid Architecture (NON-NEGOTIABLE)

Z-Predict combines a centralized application backend with Zcash shielded payments. It is not
a decentralized exchange, and it MUST NOT pretend to be one.

- Each market has exactly two outcomes, `YES` and `NO`, and one pool per outcome. Each
  accepted bet adds its full confirmed amount to exactly one pool.
- Payouts are proportional to the winning pool, where `total_pool = yes_pool + no_pool`:
  - Each winning bet is entitled to
    `floor(stake_zatoshi * total_pool / winning_pool_zatoshi)`; losing bets get `0`.
  - If the declared winning side has no accepted bets (including an empty market), the
    market resolves as `VOID` and every accepted bet is entitled to a full refund of its
    stake. `VOID` is a resolution consequence, not a third outcome users can bet on.
  - The MVP charges no protocol fee. Integer-division dust remains unallocated and MUST NOT
    be paid to any bettor or to the operator as a fee.
- Prohibited everywhere: smart contracts, on-chain programs or pools, AMMs, bonding curves,
  order books, limit orders, share tokens, secondary trading, liquidity provision,
  multi-outcome markets, leverage or margin, and protocol fees.
- The centralized backend and its database are the source of truth for markets, pools,
  resolution, and payout entitlements. Zcash supplies payment and the encrypted memo; no
  other chain or on-chain logic is part of the architecture.

**Rationale:** A parimutuel pool needs only two totals and one resolution rule. It removes
matching, market making, and smart-contract risk — the only architecture a 36-hour team can
build, test, explain, and demo credibly.

### II. Boring, Single-Command Stack (NON-NEGOTIABLE)

The stack is fixed. Novelty is a cost, not a feature.

- Runtime: Python 3.11+, FastAPI, and SQLite accessed through `aiosqlite`. Pydantic models
  define the HTTP contract. No PostgreSQL, Redis, message broker, worker cluster, or other
  runtime infrastructure is permitted.
- Frontend: one static HTML page served by FastAPI, styled with Tailwind CSS via CDN and
  driven by minimal vanilla JavaScript in a clean dark theme. No Node.js, npm, bundler,
  transpiler, SPA framework, component library, or separate frontend dev server.
- One process serves both the JSON API and the static frontend on the same origin.
- After installing `requirements.txt`, `uvicorn app.main:app --reload` run from the repository
  root MUST start the complete application. Schema creation and demo-market seeding MUST run
  in an idempotent startup path; no extra migration, seed, Docker, Node, or external-service
  command may be required to run the demo.
- Runtime configuration comes from environment variables with safe local defaults documented
  in `README.md`. Secrets MUST NOT be committed.
- The UI uses `fetch` plus polling or user-triggered refresh. WebSockets, server-sent events,
  and real-time infrastructure MUST NOT be added.
- Public and admin responses MUST use separate, explicit response models. Handlers MUST NOT
  return raw database rows or dictionaries.

**Rationale:** Judges must be able to run and understand the app quickly. One process, a
small dependency surface, and zero frontend build steps remove the most common causes of
last-minute demo failure.

### III. Shielded Privacy Boundary (NON-NEGOTIABLE)

A real bet is a shielded ZEC payment to the market's shielded address with a JSON memo,
encrypted on-chain by Zcash shielded note encryption, carrying exactly:

```json
{"market_id": "...", "side": "YES", "payout_addr": "u1..."}
```

- The memo MUST be UTF-8 JSON containing only those three keys and fitting Zcash's 512-byte
  memo limit. Missing keys, unknown keys, wrong types, non-JSON content, or oversized memos
  MUST be rejected without changing any pool.
- For real bets, payment MUST be a shielded transaction to the market's shielded address.
  Transparent-address bets, memos sent through URLs or query strings, and ad-hoc application
  encryption substituted for shielded transport are prohibited. The backend trusts Zcash
  shielding and MUST NOT invent its own memo cryptography.
- Before a bet affects a pool, ingestion MUST validate the memo schema, that `market_id`
  exists and is `OPEN`, that `side` is `YES` or `NO`, that the amount is a positive integer
  in zatoshi, and that `payout_addr` is a valid shielded unified address for the configured
  network (mainnet `u1...`, testnet `utest1...`; transparent addresses are rejected).
- With respect to bets and participants, public surfaces — unauthenticated API responses,
  HTML, JavaScript, rendered DOM, static files, and public error messages — MUST expose only:
  the application mode label and `simulator_enabled` flag, `server_time`, market metadata
  (id, slug/title, question or description, status/outcome, spec-modeled timestamps,
  `closes_at`, `accepting_bets`, and the market's own receiving `shielded_address` as public
  payment metadata), aggregate `yes_pool`, `no_pool`, and `total_pool` totals, odds or
  probabilities derived solely from those aggregates, the capped `recent_bets` tape, and the
  public aggregate payout summary. They MUST NOT expose participant identity, payout
  addresses, transaction ids, memos, bet ids, deposit `source`, per-bet simulated flags,
  viewing keys, unallowlisted bet rows, or anything that links a bet to a participant.
- The public `recent_bets` tape is allowed only on `GET /api/markets/{market_id}`: at most 10
  newest bets for that market, selected server-side, with each entry containing exactly
  `side`, the exact integer `amount_zatoshi`, and the exact ingestion timestamp `created_at`
  (UTC ISO-8601). Market list responses MUST NOT include `recent_bets`. The public payout
  summary MUST contain only `distribution_mode`, `fee_bps`, `payout_job_count`,
  `distributed_tx_count`, `pending_job_count`, `total_entitled_zatoshi`,
  `total_distributed_zatoshi`, and `rounding_dust_zatoshi`; it returns `payout_summary: null`
  while a market is `OPEN`. Neither public view may be satisfied by calling the admin queue.
- The memo schema MAY appear in help text with a placeholder such as `utest1...`, but no real
  payout address may ever be rendered publicly. Per-bet data may appear publicly only through
  the capped `recent_bets` allowlist.
- Public aggregation and `recent_bets` selection MUST happen server-side through aggregate or
  column-limited queries. Sending full bet rows to the browser and hiding fields with CSS or
  JavaScript is prohibited.
- Except for the capped `recent_bets` tape, `payout_addr`, memos, transaction references,
  full per-bet rows, and payout jobs are admin-only data used solely by ingestion, payout
  computation, and the token-gated admin payout queue. They MUST be returned only through
  token-authenticated admin responses. No public endpoint may look up an address,
  transaction, memo, or participant position.
- Admin authentication is one shared operator token read from the environment and sent in a
  request header (`X-Admin-Token` or alias `ADMIN_TOKEN`). The ingest webhook uses a separate
  shared ingest token (`X-Ingest-Token` or alias `INGEST_TOKEN`). Token values MUST NOT be
  embedded in or served with public frontend files, or appear in URLs, query strings, or logs.
- Logs, errors, and telemetry MUST NOT contain memos, payout addresses, viewing keys,
  private keys, or the admin/ingest tokens, and MUST NOT echo rejected memo bodies. No
  third-party analytics or trackers are permitted. The Tailwind CDN is the only allowed
  external page asset and MUST NOT receive user or bet data; QR generation MUST be local.
- The operator is trusted: the backend can read payout addresses and memos, and on-chain
  amount and timing can leak metadata. The public `recent_bets` tape (exact side, amount, and
  ingestion timestamp) and the public aggregate payout summary are deliberate, documented
  tradeoffs that can be correlated with chain data. `README.md` MUST state these limits and
  MUST NOT call the product trustless, fully anonymous, or audited.

**Rationale:** Privacy is the product's reason to exist on Zcash. One leaked field in a
public payload, log line, or browser response makes every privacy claim false, so the
boundary is enforced in API schemas and database queries, not by UI convention.

### IV. One ZcashClient Seam, Explicit Simulation (NON-NEGOTIABLE)

Reliability for the three-minute demo is a feature, and honest simulation is how we get it.

- All Zcash interaction — per-market shielded address provisioning, deposit observation,
  memo extraction and normalization, and optional payout submission — MUST pass through one
  `ZcashClient` interface. Core services MUST depend only on that interface, never on a
  specific wallet, lightwalletd, or simulator implementation.
- There are exactly two implementations: `RealZcashClient` for the configured Zcash backend
  (testnet lightwalletd or equivalent wallet RPC) and `MockZcashClient` for synthetic deposit
  events. The adapter is selected by explicit configuration documented in `README.md`.
- With no real backend configured, the app MUST start in simulated mode so the one-command
  run works out of the box. Simulated mode MUST be visibly labeled (`SIMULATED` banner) in
  the UI and admin views. Real mode is enabled only by explicit configuration (including
  non-default `ADMIN_TOKEN` and `INGEST_TOKEN`) and MUST fail closed with a clear status or
  error when its backend or credentials are missing or unreachable; it MUST NEVER silently
  fall back to `MockZcashClient`. Startup MUST fail closed when an existing database contains
  markets from a different mode.
- `RealZcashClient` MUST be a genuine adapter to the configured backend or fail closed as
  not implemented. It MUST NOT fabricate deposits. Real and simulated deposits MUST NEVER
  share a market's pools: switching to real mode against a database containing simulated
  deposits MUST fail closed or use a separate database.
- `POST /api/dev/simulate-bet` MUST exist and work only when `ZEC_MODE=simulated` and
  `ENABLE_SIMULATOR=true`; otherwise it MUST return `404 SIMULATOR_UNAVAILABLE`. It accepts a
  bet request, constructs the same memo schema with a synthetic confirmed shielded deposit
  and unique synthetic transaction reference, and feeds it through the same ingestion,
  validation, idempotency, and accounting pipeline as a real deposit. It MUST NOT update
  pools directly, MUST NOT echo `payout_addr`, memo, or the synthetic transaction reference
  (only acceptance status plus the updated public market object), and the UI simulator
  controls MUST be hidden/disabled whenever the effective `simulator_enabled` flag is false.
- `POST /api/zcash/ingest` MUST be the token-gated webhook/poller entry for normalized
  deposits. It requires the dedicated ingest token (`X-Ingest-Token` or alias
  `INGEST_TOKEN`, separate from the admin token) in both simulated and real modes, calls
  `ZcashClient.parse_memo()`, returns `202` with `pending: true` and writes nothing when
  `confirmations < MIN_CONFIRMATIONS`, then runs the same shared ingestion pipeline. It
  MUST NOT echo memo content, `payout_addr`, or `txid` in responses or logs. In simulated
  mode ingested deposits use `source='simulated'`; in real mode `source='live'`.
- The CLI script `scripts/simulate_bet.py` documented in `README.md` MUST inject the
  five-deposit demo fixture — both sides, four payout addresses, varied amounts — through
  HTTP calls to `POST /api/dev/simulate-bet` with `--base-url` and `--market-id` arguments.
  It MUST NOT write to SQLite directly. On a fresh database it MUST produce a deterministic,
  demo-ready set of pools and odds.
- Real and simulated deposits MUST obey identical invariants: validation, a globally unique
  `txid` (one bet per transaction), idempotency under replay or concurrency, `OPEN`-market
  check, atomic pool update, and payout formula. A duplicate or re-observed deposit MUST be
  counted exactly once.
- `README.md` MUST include a "Real vs. Simulated" section covering what is real, what is
  mocked, how to switch modes, environment variables, what is untested or unimplemented, and
  whether payouts are broadcast or only computed. The demo video MUST disclose simulated
  bets. Simulated volume MUST NEVER be presented as real on-chain activity, and the
  fail-closed real adapter stub MUST NEVER be described as a working live adapter.

**Rationale:** Testnet and lightwalletd can lag at the worst moment. One adapter seam lets
the demo use deterministic events without duplicating business logic, while explicit mode
selection and honest labeling keep the project truthful.

### V. Ruthless Scope Discipline (NON-NEGOTIABLE)

Z-Predict has one happy path, one admin market-creation action, and one resolution action.
Everything else is out of scope.

- The complete MVP path: view the three seeded open markets with aggregate pools, odds, and
  the capped `recent_bets` tape → bet by shielded testnet payment or simulator → pools and
  odds update → the admin may create additional markets and resolves a market once and
  payouts are computed → the public sees final status/outcome plus the aggregate payout
  summary while the token-gated admin queue shows payout entitlements.
- No user accounts, registration, login, profiles, identity cookies, per-user portfolios,
  leaderboards, chat, comments, notifications, mobile apps, or social features. The wallet
  and memo are the identity; no user table is needed. Admin access is one shared token, with
  no roles, teams, password resets, OAuth, or admin accounts.
- Admin market creation is limited to one endpoint: `POST /api/markets` (admin token
  required; slug, question/description length, future UTC `closes_at`, and shielded-address
  rules validated; returns `201 {"market": PublicMarket}`). Editing, pausing, and deletion
  routes and any general admin CMS are prohibited.
- The only resolution operation is `POST /api/markets/{market_id}/resolve` with body
  `{"outcome": "YES" | "NO"}`. In one atomic transaction it MUST verify the admin token,
  require an `OPEN` market, record the outcome, transition to `RESOLVED` (or `VOID` with
  outcome null when the winning pool is zero), compute and persist every accepted bet's
  entitlement, aggregate positive entitlements into payout jobs per payout address, and
  apply simulated settlement in simulated mode. Partial resolution is forbidden. Resolving
  a non-`OPEN` market MUST return `409` and change nothing.
- Demo markets are the three canonical fixtures `astana-minus20-jan-2027`,
  `kz-rate-cut-q1-2027`, and `zec-above-100-2026`, created idempotently by startup seeding
  and `scripts/seed.py` over HTTP.
- Automated real payout broadcasting, mainnet custody, fees, market categories, and multiple
  currencies are out of scope. Simulated mode marks payout jobs `SIMULATED_PAID` with unique
  synthetic references; real mode leaves them `PENDING` with zero distributed totals. The UI
  and `README.md` MUST label simulated amounts as simulated and say real payouts are not
  broadcast or paid.
- Any feature not required for the happy path MUST be rejected. When time runs short, cut
  extra markets, visual polish, or optional endpoints; never cut privacy, payout correctness,
  tests, or simulation reliability.

**Rationale:** A hackathon submission is judged on a coherent three-minute demo. Optional
features add failure modes and dilute the privacy story.

### VI. Deterministic Accounting, Minimal Code, Honest Evidence

The small codebase must be obviously correct and must prove its claims.

- Monetary values are stored and computed as integer zatoshi (`1 ZEC = 100_000_000 zatoshi`).
  Floating-point arithmetic is prohibited for storage, pool totals, and payouts.
  Decimals or formatted strings MAY appear only at display boundaries. Odds and implied
  probabilities MUST derive from integer pool totals and handle zero pools without division
  by zero.
- The database MUST enforce a unique deposit reference, `side IN ('YES', 'NO')`, positive
  stakes, and valid market statuses. Pool totals MUST be updated in the same transaction as
  the bet insert, or derived directly from accepted bets; stored totals MUST NEVER drift
  from the sum of accepted bets.
- Resolution and payout persistence MUST be atomic and idempotent under retry: after a
  committed resolution, repeating the request returns `409` and recalculates nothing.
- Code lives in a small, flat `app/` package with one obvious home per concern: application
  entry and routes, database access, request/response schemas, the `ZcashClient` interface
  and adapters, and market/ingestion/resolution services. Business rules MUST be testable
  without HTTP or a real Zcash backend. Extra abstractions MUST remove concrete duplication
  or isolate the Zcash boundary; speculative layers are prohibited.
- Offline `pytest` tests MUST cover at minimum:
  - strict Pydantic memo parsing and validation (`tests/test_zcash_client.py`): valid,
    malformed, unknown/duplicate key, oversized, wrong network, non-shielded address,
    invalid side, and a closed/unknown market at ingestion;
  - ingestion: duplicate `txid`/replay, concurrent double-submit, atomic rollback,
    confirmations `202` with no write, and real/simulated mode isolation;
  - payout math: exact division, integer rounding, unequal pools, single bettor, many bets
    on one address, empty winning pool, empty market, `VOID` refunds, and dust identity;
  - resolution: admin-token rejection, one-time atomic resolution, and `409` on replay;
  - a privacy contract test over actual public API responses and public page data paths
    that asserts no payout addresses, transaction references, memos, or unallowlisted bet
    fields appear, that `recent_bets` contains exactly `side`, `amount_zatoshi`, and
    `created_at` (at most 10), that the public payout summary contains exactly its eight
    aggregate fields, and that the admin queue and tokens stay admin-only;
  - simulator/ingest gating: simulator only with `ZEC_MODE=simulated` and
    `ENABLE_SIMULATOR=true`, ingest token required in both modes, and shared pipeline via
    the mock adapter.
- `README.md` and the demo video MUST match the submitted code: setup and one-command run,
  architecture and money flow, memo schema, all eight API routes, admin create/resolve and
  token-gated payout queue, the three demo markets, real vs. simulated status, privacy model
  and limitations (including recent-bets correlation and public aggregate payout summary),
  what is tested, what is not, and what "payout" means. Claims such as "trustless", "fully
  anonymous", "production-ready", "audited", or "mainnet-ready" are prohibited unless
  literally true and evidenced.

**Rationale:** Prediction markets fail through accounting bugs and false claims. Integer
zatoshi math, atomic transitions, privacy tests, and honest documentation are cheap now and
impossible to retrofit after the demo.

## Hackathon Constraints & Demo Contract

- **Deadline:** Code, documentation, and the three-minute demo video MUST be ready for
  submission by **2026-12-20 23:59 UTC+5**. The build targets Zcash testnet or simulated
  mode; mainnet custody is prohibited.
- **Required HTTP surface:** The app is limited to these 8 JSON endpoints plus the static
  page shells `/` and `/admin`: `GET /api/markets`, `GET /api/markets/{market_id}`,
  `POST /api/markets` (admin), `POST /api/markets/{market_id}/resolve` (admin),
  `GET /api/markets/{market_id}/payouts/summary` (public aggregate only),
  `GET /api/admin/markets/{market_id}/payouts` (admin full queue),
  `POST /api/dev/simulate-bet` (only when `ZEC_MODE=simulated` and `ENABLE_SIMULATOR=true`),
  and `POST /api/zcash/ingest` (dedicated ingest token required in both modes). Both `/` and
  `/admin` serve the same single-page shell, with `/admin` auto-expanding the collapsible
  Admin / Demo panel. No other API route is permitted.
- **Definition of Done:** All of the following MUST hold on the submitted commit:
  1. A fresh environment with dependencies installed starts via
     `uvicorn app.main:app --reload`; the dark single-page UI loads the three seeded open
     markets (`astana-minus20-jan-2027`, `kz-rate-cut-q1-2027`, `zec-above-100-2026`) with
     aggregate pools/odds, a visible `SIMULATED` label, and the collapsible Admin / Demo
     panel (collapsed on `/`, auto-expanded on `/admin`).
  2. Simulated YES and NO bets via endpoint, Place Bet button, quick-simulate form, and
     `scripts/simulate_bet.py` change the correct pools and odds; public responses and DOM
     expose no payout address, `txid`, or memo, and `recent_bets` carries exactly `side`,
     `amount_zatoshi`, and `created_at` (at most 10 newest).
  3. Malformed, invalid, duplicate, and closed-market deposits are rejected without changing
     pool totals; duplicate `txid` is idempotent; ingest below `MIN_CONFIRMATIONS` returns
     `202` and writes nothing.
  4. Admin market creation requires the admin token and returns `201`; resolution without
     the correct admin token is rejected; one valid resolve computes integer payouts and
     payout rows atomically; a second resolve returns `409`; the admin payout queue requires
     the admin token and returns the full queue including `payout_addr`.
  5. A public-surface audit of API responses, HTML, JavaScript, rendered DOM, and logs finds
     no payout address values, transaction references, memos, or unallowlisted bet fields;
     `recent_bets` and public `payout_summary` match their allowlists exactly, and the admin
     queue is never fetched or rendered publicly.
  6. Real mode either starts against its configured backend or fails closed with a clear
     error; the simulator endpoint/UI are unavailable in real mode or when
     `ENABLE_SIMULATOR=false`; real and simulated deposits cannot mix; real-mode payout jobs
     remain `PENDING` with zero distributed totals and no real broadcast.
  7. The three-minute demo runs end-to-end from a clean database using simulation, resolves
     the fixture market YES with the documented payouts, and the video and `README.md`
     disclose that simulated bets and payouts are used.
- **Non-goals:** Everything prohibited or out of scope in Principles I and V is a non-goal
  and MUST NOT appear as hidden, placeholder, or "coming soon" functionality.

## Development Workflow & Quality Gates

- Work proceeds in Spec Kit order: constitution → specify → plan → tasks → implement →
  verify. Every plan MUST include a Constitution Check recording PASS or an approved,
  explicit justification for each principle; any conflict with a `MUST` is blocking.
- Before each commit or merge: `pytest -q` MUST pass, the app MUST boot with the one-command
  run, and the happy path MUST be exercised in the browser when UI or routes change. Runtime
  databases, `.env` files, and secrets MUST be git-ignored.
- New runtime dependencies require a fixed-stack need or a documented reason no existing
  dependency suffices; they MUST be pinned in `requirements.txt` and justified in the change.
  Frontend build tools and infrastructure services are never allowed.
- Bugs in accounting, idempotency, privacy, mode switching, or resolution MUST first be
  reproduced by a failing regression test. Copy-only UI changes MAY skip new tests but need a
  smoke check.
- Every change MUST be reviewed against this constitution by a teammate when available, or
  self-reviewed by a solo builder. Deadline pressure never waives a gate.
- The submitted commit MUST be tagged (for example `submission`), pushed to the public
  repository with judge access, and recorded as a full 40- or 64-character commit hash for the
  website form so the video and README tie to an exact revision.

## Governance

- **Authority:** This constitution supersedes ad-hoc preferences, prompts, plans, and README
  wording where they conflict. Principles I–VI are binding; if a requirement conflicts with
  this document, the constitution wins.
- **Scope cuts vs. waivers:** Reducing scope is always permitted; waiving a principle is not.
  Any conflict between the deadline and a principle MUST be resolved by cutting scope.
- **Amendments:** Before submission, an amendment requires a documented rationale, team (or
  sole maintainer) agreement, a version bump, and updates to affected specs, plans, tests,
  and README in the same change. After the submission deadline, version 2.0.0 is frozen;
  later changes require a new version and rationale.
- **Versioning:** Governance versions follow semantic versioning. MAJOR: principle removal
  or redefinition, or a backward-incompatible rule. MINOR: a new principle or section, or
  materially expanded guidance. PATCH: clarifications and non-semantic wording fixes.
- **Compliance review:** Every plan, change, and demo dry run MUST be checked against the
  Definition of Done and these principles; unjustified non-compliance blocks the change. The
  final submission MUST include passing test output and a completed public-surface privacy
  audit.

**Version**: 2.0.0 | **Ratified**: 2026-12-19 | **Last Amended**: 2026-12-20
