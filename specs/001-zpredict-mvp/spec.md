# Feature Specification: Z-Predict — Zcash Private Parimutuel Prediction Market MVP

**Feature Branch**: `001-zpredict-mvp`

**Created**: 2026-12-19

**Status**: Draft

**Input**: User description: "Build the hackathon MVP for Z-Predict, a private Zcash parimutuel
prediction market with YES/NO pools, a centralized backend, and shielded memo payments."

**Governing Constitution**: [`constitution.md`](constitution.md), version 1.0.0

**Event Deadline**: 2026-12-20 23:59 UTC+5

This specification covers one hackathon MVP slice: public market discovery, a shielded bet
builder, memo deposit ingestion behind one `ZcashClient` seam, deterministic simulation, and
one admin action that resolves a market, computes proportional payouts, records payout jobs,
and shows anonymized payout status. The operator is trusted, the network is Zcash testnet or
simulated, and real payout transactions are never broadcast.

## Clarifications

### Session 2026-12-20

- Q: Should the latest implementation brief replace the v1.0 privacy and route limits — adding the public recent-bet tape, public payout summary, admin market creation, admin payout queue, and ingest webhook — or should the app stay strictly aggregates-only as originally specified? → A: A — Adopt the brief. Implement the full brief: 8 API routes, capped public recent-bet tape (side, amount, timestamp only), public aggregate payout summary, admin market creation, token-gated admin payout queue, and token-gated ingest webhook. Amend constitution/spec to v2.0.0.
- Q: How should `POST /api/zcash/ingest` be protected from unauthorized deposit injection? → A: A — Require a dedicated shared `INGEST_TOKEN` sent in `X-Ingest-Token` (alias header `INGEST_TOKEN`), separate from the admin token, in both simulated and real modes; missing/wrong token returns 401.
- Q: How precise should the public `recent_bets` tape be for each of the at most 10 newest bets shown on a market detail? → A: A — Show the exact side, exact `amount_zatoshi`, and exact ingestion timestamp (`created_at`, UTC ISO-8601), matching `plan.md` and `tasks.md`; README discloses the correlation risk.
- Q: What should `GET /api/markets/{id}/payouts/summary` return while the market is still `OPEN`? → A: A — Return `200 {market_id, status: "OPEN", outcome: null, payout_summary: null}`; no payout data before resolution; unknown market id still returns 404.
- Q: When `POST /api/zcash/ingest` receives a valid deposit with `confirmations` below `MIN_CONFIRMATIONS`, what should happen? → A: A — Return `202 {accepted: false, duplicate: false, pending: true, market: null}` and write nothing; credit the deposit only on a later call once confirmations meet the threshold.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Browse Active and Resolved Markets (Priority: P1)

As a visitor, I want to see active and resolved markets with live YES/NO pool totals, implied
probabilities, payout multipliers, and a countdown or status, so I can understand where the
money is and what has been decided.

**Why this priority**: Market discovery is the entry point for every visitor and the main
screen of the demo; it needs no wallet or account.

**Independent Test**: Open `/` with seeded markets and verify cards, totals, probabilities,
multipliers, countdown, and filters. Inject simulated bets and confirm updates. Resolve a
market and verify Resolved status, final totals, and absence of sensitive fields in responses
and DOM.

**Acceptance Scenarios**:

1. **Given** an `OPEN` market with YES pool `0.30 ZEC` (`30,000,000` zatoshi), NO pool `0.10 ZEC`
   (`10,000,000` zatoshi), and `closes_at` in the future, **When** a visitor opens `/`, **Then**
   the card shows the question, `Open` status, countdown, pools `0.30` / `0.10` / total `0.40 ZEC`,
   implied probabilities `75%` / `25%`, and gross multipliers `1.33x` / `4.00x`.
2. **Given** an `OPEN` market with zero pools, **When** viewed, **Then** each side shows `0%`
   probability with a "No bets yet" hint and `—` for its multiplier, with no division error.
3. **Given** an `OPEN` market whose `closes_at` passed, **When** viewed, **Then** it shows
   `Closed — awaiting resolution`, countdown zero, and disabled Place Bet; deposits are rejected
   and the admin can still resolve it.
4. **Given** resolved and void markets, **When** the visitor uses the All / Active / Resolved
   filters, **Then** only matching markets appear, resolved cards show `Resolved YES`,
   `Resolved NO`, or `Void` with final pools and the public aggregate payout status, and Place
   Bet is disabled.
5. **Given** a visible market, **When** a valid deposit changes pools, **Then** totals,
   probabilities, and multipliers update without reload within 5 seconds, or immediately after a
   UI simulator action.
6. **Given** any public market list, market detail, or payout summary, **When** inspected,
   **Then** it exposes no payout address, transaction reference, memo, or participant identity;
   `recent_bets` exposes only `side`, `amount_zatoshi`, and `created_at`, and the public payout
   summary exposes only aggregate counts, totals, fee, distribution mode, and rounding dust.

---

### User Story 2 - Prepare a Shielded Bet (Priority: P1)

As a bettor, I want to click "Place Bet", pick YES or NO, enter my ZEC payout address and an
optional amount, and receive the market's shielded address, copyable JSON memo, and QR code, so
I can send a correctly formed shielded payment.

**Why this priority**: This is the only way a real user can fund a bet; a wrong address or memo
loses money or credits the wrong side.

**Independent Test**: Open Place Bet on an open market, choose YES, enter a valid testnet unified
address and optional amount, and verify the shielded address, copyable memo, and decodable QR.
Repeat with the amount omitted and with invalid inputs. In simulated mode, click "Simulate this
bet" and verify the pool updates.

**Acceptance Scenarios**:

1. **Given** an accepting market, **When** the bettor selects YES, enters a valid shielded unified
   address for the configured network, and optionally enters a positive ZEC amount with at most
   8 decimal places, **Then** the panel shows (a) the market's shielded address with a working
   copy button, (b) the exact compact memo JSON with a working copy button, and (c) a locally
   generated QR code.
2. **Given** valid inputs, **When** the QR is decoded, **Then** it yields the ZIP-321 URI
   `zcash:<market_shielded_address>?amount=<ZEC>&memo=<base64url_memo>` (or without `amount`
   when omitted), where the decoded memo is byte-for-byte the displayed memo JSON and uses
   base64url without `=` padding.
3. **Given** the amount is empty, **When** instructions render, **Then** the memo is unchanged,
   the QR has no `amount` parameter, and helper text explains that the stake is the amount
   actually received on-chain, not the optional form value.
4. **Given** no side is selected, or the payout address is empty, transparent, or wrong-network,
   or the amount is zero, negative, or over-precision, **When** the bettor continues, **Then**
   inline validation explains the error, no payment artifact renders, and nothing is sent to the
   backend.
5. **Given** simulated mode with `ENABLE_SIMULATOR=true` (`simulator_enabled` is true) and valid
   side, payout address, and positive amount, **When** the bettor clicks the labeled "Simulate
   this bet" button, **Then** the UI calls `POST /api/dev/simulate-bet`, closes the panel on
   success, and refreshes totals. The button never appears in real mode or when the flag is off.
6. **Given** the panel closes or the market is not accepting bets, **When** the UI updates,
   **Then** Place Bet is unavailable for non-accepting markets, and closing the panel clears
   payout address, memo, and QR from the DOM without writing them to URLs, `localStorage`,
   cookies, or logs.

---

### User Story 3 - Ingest Shielded Memo Deposits Reliably (Priority: P1)

As the system and demo operator, I want incoming shielded memo transactions — from a real adapter
stub or the simulator — validated and applied atomically, so totals are trustworthy, the demo
survives testnet lag, and payout addresses never leak.

**Why this priority**: Pool totals and payouts depend entirely on correct ingestion; simulation
keeps the three-minute demo reliable when testnet or lightwalletd lags.

**Independent Test**: Call `POST /api/dev/simulate-bet` with valid, invalid, and duplicate
requests and compare public aggregates with internal records. Exercise concurrent deposits and
resolution. Start real mode with the adapter stub and confirm it fails closed. Run the CLI
fixture on a fresh simulated database and compare totals with the Demo Walkthrough.

**Acceptance Scenarios**:

1. **Given** simulated mode and an accepting market, **When** a valid simulated YES bet of
   `50000000` zatoshi is posted, **Then** the API returns `200`, the YES pool grows by exactly
   `50000000`, a simulated deposit with a unique synthetic reference is stored, and the response
   contains only acceptance plus the updated public market object.
2. **Given** a malformed memo, extra or missing key, side other than uppercase `YES`/`NO`,
   empty/transparent/wrong-network payout address, unknown market, closed or resolved market, or
   non-positive/non-integer amount, **When** ingested, **Then** it is rejected with a safe error
   code, pools and deposits are unchanged, and errors and logs echo no memo, payout address, or
   transaction reference.
3. **Given** a replayed deposit reference or concurrent valid deposits, **When** processed,
   **Then** each distinct reference counts once, no update is lost, and totals equal the sum of
   accepted deposits.
4. **Given** a deposit racing admin resolution, **When** both execute, **Then** either the
   deposit commits first and receives an entitlement, or it is rejected as no longer accepting;
   no accepted deposit lacks an entitlement and no resolved market changes pools.
5. **Given** real mode with the fail-closed adapter stub, **When** the app runs, **Then** it
   observes and fabricates no deposits, never falls back to the simulator, and returns `404` or
   `403` from the simulator endpoint. Real and simulated deposits cannot share a market.
6. **Given** a fresh simulated database, **When** the operator runs the CLI simulator, **Then**
   it sends the five fixture deposits through `POST /api/dev/simulate-bet` (never direct SQL) and
   produces the fixture totals in the Demo Walkthrough. **When** public API responses, DOM,
   static files, and logs are inspected, **Then** no payout address value, transaction reference,
   or memo appears in a public surface, `recent_bets` contains only `side`, `amount_zatoshi`,
   and `created_at`, and the public payout summary contains only aggregate fields.

---

### User Story 4 - Resolve a Market and Monitor Payouts (Priority: P1)

As an admin, I want to create markets, resolve an open market once with a protected token, have
proportional payouts computed and payout jobs recorded, and inspect both anonymized status and
the token-gated payout queue, so settlement is fixed and reproducible without exposing payout
addresses publicly.

**Why this priority**: Resolution closes the loop and produces the outcome and payout story
shown in the demo.

**Independent Test**: Open `/admin` with wrong then valid token. Resolve the fixture market YES
and check computed payouts, jobs, and the anonymized summary. Repeat with the rounding example,
an empty winning pool, and a replay.

**Acceptance Scenarios**:

1. **Given** the admin UI, **When** the token is missing or wrong, **Then** admin endpoints
   return `401` and no data; **When** valid, **Then** `X-Admin-Token` (or alias header
   `ADMIN_TOKEN`) authorizes the request, and the admin sees markets, pools, statuses, and
   anonymized payout summaries with no payout addresses or transaction references. A separate
   token-gated "View payout queue" request returns the full payout queue including payout
   addresses and synthetic payout txids.
2. **Given** the fixture market in simulated mode, **When** the admin resolves YES, **Then** the
   market becomes `RESOLVED` / `YES`, and the summary shows `2` payout jobs, `2` simulated
   distributed transactions, `2.10 ZEC` total simulated distributed, `0` rounding dust, and no
   addresses.
3. **Given** YES pool `3 ZEC` (A `2`, B `1`) and NO pool `1 ZEC` (C `1`), **When** resolved YES,
   **Then** A is entitled to `266,666,666` zatoshi, B to `133,333,333` zatoshi, C to `0`, and `1`
   zatoshi is unallocated rounding dust.
4. **Given** no accepted bets or zero bets on the declared winning side, **When** resolved,
   **Then** the market becomes `VOID`, each accepted bet is entitled to a refund of its stake,
   jobs are aggregated per payout address, and an empty market yields zero jobs and zero
   distributed totals.
5. **Given** a resolved or void market, **When** resolved again, **Then** the API returns `409`
   and nothing changes. Missing/wrong token, unknown market, or invalid outcome returns `401`,
   `404`, or `422` with no state change.
6. **Given** real mode, **When** resolved, **Then** jobs remain `PENDING` with
   `distribution_mode = pending_real`, `distributed_tx_count = 0`, and
   `total_distributed_zatoshi = 0`; the admin UI labels payouts as computed and pending because
   real disbursement is not implemented.
7. **Given** a resolved market, **When** the public visits `/`, **Then** it shows the outcome,
   final pools, betting disabled, and the public aggregate payout summary (counts and totals
   only) with no payout addresses, transaction references, or job rows. Reloading `/admin` with
   the token shows the persisted payout summary and full payout queue.
8. **Given** the admin token, **When** the admin creates a market via `POST /api/markets` or the
   Admin / Demo panel with a valid slug, question, future UTC `closes_at`, and optional valid
   shielded address, **Then** the market appears as `OPEN` with zero pools; a duplicate id
   returns `409`, a missing/wrong token `401`, and invalid input `422`; no edit or delete route
   exists.

---

### Edge Cases

- **Time-closed market**: Stored status stays `OPEN` after `closes_at` so the admin can resolve;
  `accepting_bets` becomes `false`, deposits are rejected, and the UI shows
  `Closed — awaiting resolution`. Countdowns use `server_time`, not the client clock.
- **Empty pools and rounding**: A zero side pool shows `—` and `0%`; an empty market resolves
  `VOID` with zero jobs. Each winning bet is floored individually before aggregation, so a job is
  the sum of per-bet floors, never the floor of a combined stake.
- **Amount semantics**: The optional UI amount is advisory; simulator requests require a positive
  integer `amount_zatoshi`; a memo never contains an amount.
- **Malformed memo or address**: Invalid JSON, trailing content, non-UTF-8 bytes, more than 512
  bytes, extra/missing/wrong-type/duplicate fields, lowercase sides, and empty, transparent,
  Sapling-only, or wrong-network addresses are rejected.
- **Concurrency, replay, and uniqueness**: `bets.txid` is globally UNIQUE, so one transaction
  contributes at most one bet; re-observed references never double-count; concurrent deposits
  never lose updates; deposit-versus-resolution is serialized.
- **Mode isolation and simulator flag**: Real mode refuses a database containing simulated
  markets or uses a separate database; a stub real backend starts degraded and reports no
  ingestion capability; real outages never fall back to simulation. The no-auth simulator route
  exists only when `ZEC_MODE=simulated` and `ENABLE_SIMULATOR=true`; otherwise it returns `404`.
- **Ingest webhook**: `POST /api/zcash/ingest` requires the ingest token, parses the memo through
  `ZcashClient.parse_memo()`, returns `202` with no write when `confirmations < MIN_CONFIRMATIONS`,
  and assigns source `live` in real mode or `simulated` in simulated mode. Duplicate `txid`
  returns `200` with `duplicate=true` and no pool change.
- **Public tape and summary**: `GET /api/markets/{id}` returns at most 10 newest `recent_bets`
  with fields exactly `{side, amount_zatoshi, created_at}`; no bet id, `txid`, `payout_addr`,
  memo, or source. The public payout summary returns `payout_summary: null` while `OPEN` and
  only aggregate fields after resolution. Recent events and aggregate payouts can be correlated
  with on-chain metadata; this tradeoff is documented in README.
- **QR and rendering**: If local QR generation fails, an inline error appears while address and
  memo copy remain usable. Market text and all dynamic values render as text, never as HTML.

## Requirements *(mandatory)*

### Exact JSON Memo Schema

A real bet is a shielded ZEC output to the market's shielded address whose memo is a UTF-8 JSON
object encrypted on-chain by Zcash shielded note encryption. It contains exactly three keys. This
valid testnet example is 209 bytes (within the 512-byte limit) and uses a testnet unified address
derived from the Zcash unified-address test vectors:

```json
{"market_id":"zec-above-100-2026","side":"YES","payout_addr":"utest1l8xunezsvhq8fgzfl7404m450nwnd76zshscn6nfys7vyz2ywyh4cc5daaq0c7q2su5lqfh23sp7fkf3kt27ve5948mzpfdvckzaect2jtte308mkwlycj2u0eac077wu70vqrc6tw6"}
```

| Aspect | Validation rule | Error code |
| --- | --- | --- |
| Encoding | UTF-8 JSON object, valid with no trailing content, at most 512 bytes | `INVALID_MEMO_SCHEMA` |
| Keys | Exactly `market_id`, `side`, `payout_addr`; string values; no extra, missing, or duplicate keys | `INVALID_MEMO_SCHEMA` |
| `market_id` | Non-empty string matching an existing market with stored status `OPEN` and `closes_at` in the future | `MARKET_NOT_FOUND` / `MARKET_NOT_ACCEPTING_BETS` |
| `side` | Exact, case-sensitive `YES` or `NO` | `INVALID_SIDE` |
| `payout_addr` | Non-empty valid shielded unified address for the configured network; mainnet `u1...`, testnet `utest1...`; transparent addresses forbidden | `INVALID_PAYOUT_ADDRESS` |
| Amount | Not a memo field. The confirmed shielded output value MUST be a positive integer in zatoshi (`> 0`); the UI's optional amount is only a QR prefill | `INVALID_AMOUNT` |

The UI generates the canonical compact memo with keys in the order shown and no extra whitespace.
Backend parsing accepts any whitespace or key order that satisfies the table.

### Functional Requirements

#### Markets and Public Display

- **FR-001**: Startup MUST idempotently seed three `OPEN` demo markets, and `scripts/seed.py` MUST create the same three over HTTP idempotently. The default demo data MUST include `astana-minus20-jan-2027` (Astana temperature at or below -20?C), `kz-rate-cut-q1-2027` (National Bank of Kazakhstan base-rate cut), and `zec-above-100-2026` (ZEC above $100 on 2026-12-31). Each market MUST have a stable slug id, question, short resolution description, UTC `closes_at` after the event deadline, a market-specific valid testnet receiving `shielded_address`, zero initial pools, and the current mode. Restarts and repeated seeding MUST NOT duplicate markets, deposits, or jobs.
- **FR-002**: The public SPA at `/` MUST provide All / Active / Resolved filters and show for each market: question, status or outcome, countdown when accepting, YES pool, NO pool, total pool, YES/NO progress bars, implied probabilities, and gross multipliers, with ZEC values derived from integer zatoshi.
- **FR-003**: For side `S`, implied probability is `pool_S / total_pool` (`0%` when total is zero) and gross multiplier is `total_pool / pool_S` (`?` when `pool_S` is zero). Display rounding MUST NOT affect accounting.
- **FR-004**: Public cards MUST refresh from `GET /api/markets` at least every 5 seconds while visible and immediately after a UI simulator action, without a full reload. Once `closes_at` passes, the UI MUST show `Closed ? awaiting resolution` and disable Place Bet.
- **FR-005**: `GET /api/markets` and `GET /api/markets/{market_id}` MUST return top-level `mode`, `simulator_enabled`, and `server_time`, and market objects containing exactly: `id`, `question`, `description`, `closes_at`, `status` (`OPEN`, `RESOLVED`, `VOID`), `outcome` (`YES`, `NO`, null), `accepting_bets`, `shielded_address` (the market's receiving address only), `yes_pool_zatoshi`, `no_pool_zatoshi`, `total_pool_zatoshi`, `yes_probability_pct`, `no_probability_pct`, `yes_multiplier`, and `no_multiplier`. Public market responses MUST NOT include payout addresses, transaction references, memos, bet ids, `source`, simulated flags, payout jobs, or unallowlisted bet rows; `recent_bets` is governed by FR-030. Aggregates MUST be computed server-side; sending rows and hiding fields in CSS or JavaScript is prohibited. `shielded_address` is public payment metadata, not a participant address, and is the only address any public market endpoint may return.
- **FR-006**: Resolved and void market cards MUST show the public aggregate payout status from `GET /api/markets/{market_id}/payouts/summary` (FR-028), labeled `Simulated` or `Pending ? real disbursement not implemented`. The UI MUST NOT request the admin payout queue from public view.

#### Bet Builder (Place Bet)

- **FR-007**: Place Bet on an accepting market MUST open a panel with a required YES/NO choice (no default), a required payout address, an optional ZEC amount, and a summary of market and side. Validate the payout address as a non-empty valid shielded unified address for the configured network, and the optional amount as a positive decimal ZEC value with at most 8 decimal places. Invalid inputs show inline errors, and no payment artifact renders until inputs are valid.
- **FR-008**: Valid inputs MUST render (a) the market's shielded address with copy button, (b) the exact compact memo JSON with copy button, and (c) a QR code generated locally with no third-party call carrying the address, memo, or amount. Copy buttons show copied feedback. The QR MUST be rendered as inline SVG from local JS and encode `zcash:<market_shielded_address>?amount=<ZEC>&memo=<b64url>` when an amount is entered, or `zcash:<market_shielded_address>?memo=<b64url>` when omitted; `memo` is base64url without `=` padding of the exact displayed UTF-8 memo. The optional amount is never added to the memo.
- **FR-009**: The panel MUST state that the optional amount is only a wallet/QR prefill, that the credited stake is the confirmed amount received, and that public views show aggregate pools/odds, a capped recent anonymous bet tape, and aggregate payout status, never payout addresses, transaction references, or memos.
- **FR-010**: When `mode == "simulated"` and `simulator_enabled == true`, a clearly labeled "Simulate this bet" button MUST be enabled only when side, payout address, and a positive amount are valid. It calls `POST /api/dev/simulate-bet`, closes and clears the panel on success, and immediately refreshes markets. The button MUST NOT render in real mode or when `ENABLE_SIMULATOR` is false.
- **FR-011**: Place Bet MUST be unavailable for closed, resolved, or void markets. Closing or resetting the panel MUST clear payout address, memo, and QR from the DOM; they MUST NOT be written to URLs, cookies, `localStorage`, session storage, analytics, or logs. If QR generation fails, an inline error appears while address and memo copy remain usable.

#### Deposits, `ZcashClient`, and Simulation

- **FR-012**: All Zcash interaction ? per-market shielded address provisioning, deposit observation, memo extraction, and optional payout submission ? MUST pass through one `ZcashClient` interface implemented by exactly `RealZcashClient` and `MockZcashClient`. Both adapters MUST feed the same ingestion service, validation, idempotency, atomic pool update, and error handling. `parse_memo` MUST validate through a strict Pydantic `MemoPayload` model (extra fields forbidden; `side` literal `YES`/`NO`).
- **FR-013**: Before a deposit affects a pool, ingestion MUST validate the memo and market rules in Exact JSON Memo Schema, the positive integer zatoshi amount, the shielded payout address for the configured network, and the unique deposit reference. Rejections MUST NOT change pools or deposits and MUST NOT echo rejected memos, payout addresses, or references in responses or logs.
- **FR-014**: Accepting a deposit MUST atomically insert the deposit with its unique reference and add its full amount to exactly one pool in one transaction; any failure rolls back completely. `bets.txid` is globally UNIQUE, so one transaction contributes at most one bet. Duplicate or replayed txids MUST leave pools unchanged. Concurrent deposits and resolution MUST be serialized so totals always equal the sum of accepted deposits and no accepted bet lacks an entitlement.
- **FR-015**: `POST /api/dev/simulate-bet` MUST exist and work only when `ZEC_MODE=simulated` and `ENABLE_SIMULATOR=true`; otherwise it MUST return `404 SIMULATOR_UNAVAILABLE`. Its JSON body MUST contain `market_id` (string), `side` (`YES` or `NO`), `amount_zatoshi` (strict positive integer), and `payout_addr` (valid shielded address for the configured network). It MUST build the canonical memo, create a synthetic confirmed deposit with a unique synthetic reference, run the shared pipeline, and return `200` with `{"accepted": true, "market": PublicMarket}`. It MUST NOT update pools directly, MUST NOT echo `payout_addr`, memo, or synthetic reference, and MUST use `422` for invalid body/memo/side/address/amount, `404` for unknown market, `409` for closed/resolved/void market or mode mismatch. Simulated deposits MUST be stored with `source='simulated'`.
- **FR-016**: `RealZcashClient` MUST be a genuine lightwalletd/wallet-RPC adapter for the configured testnet backend or fail closed as not implemented; it MUST NOT fabricate deposits. Real mode MUST require explicit configuration (non-default `ADMIN_TOKEN` and `INGEST_TOKEN`, `ZEC_NETWORK=testnet`), MUST NOT silently fall back to the simulator, and MUST NOT mix real and simulated deposits in one market or database. Startup MUST fail closed when any existing market's `mode` differs from `ZEC_MODE`. Simulated mode is the default and MUST be visibly labeled `SIMULATED` in public and admin UIs. The real adapter's `backend_status` is `ok` only for a real adapter, otherwise `not_implemented` or `unavailable`.
- **FR-017**: The simulator CLI script `scripts/simulate_bet.py` MUST inject the five-deposit fixture in the Demo Walkthrough through HTTP calls to `POST /api/dev/simulate-bet` for a configurable base URL and market id, MUST NOT write to SQLite directly, MUST exit non-zero with a clear message on any failed call, and MUST produce the fixture totals deterministically on a fresh simulated database.
- **FR-030**: `GET /api/markets/{market_id}` MUST include `recent_bets`: at most 10 newest bets for that market ordered by `created_at DESC, id DESC`, each containing exactly `side`, the exact integer `amount_zatoshi`, and the exact ingestion timestamp `created_at` (UTC ISO-8601). It MUST NOT include bet id, `txid`, `payout_addr`, memo, `source`, or any other field. This public tape is limited to the market's current mode and is a documented privacy tradeoff.
- **FR-031**: `ENABLE_SIMULATOR` MUST be effective only when `ZEC_MODE=simulated`; in real mode it is ignored/forced false. The public top-level `simulator_enabled` value MUST reflect this effective flag so the UI hides the simulator action when disabled.

#### Admin Resolution and Payout Jobs

- **FR-018**: `/admin` and the collapsible Admin / Demo panel on `/` MUST be served without embedded admin data. The panel is collapsed by default on `/` and auto-expanded on `/admin`. The operator enters the shared admin token in a password-style input; the frontend keeps it only in memory and sends it in `X-Admin-Token` (alias header `ADMIN_TOKEN` is accepted). The token value MUST NOT appear in HTML, JS files, URLs, cookies, `localStorage`, or logs.
- **FR-019**: `GET /api/admin/markets/{market_id}/payouts` MUST require the admin token. Unknown market returns `404`; an `OPEN` market returns `409 MARKET_NOT_RESOLVED`; missing/wrong token returns `401` with no data. For a resolved/void market it MUST return `{market_id, status, outcome, distribution_mode, backend_status, payout_summary, payouts}` where each payout contains `id`, `payout_addr`, `amount_zatoshi`, `status`, `payout_txid` (synthetic string or null), `created_at`, and `settled_at`. This full queue includes addresses and synthetic txids only for authenticated admins and MUST NEVER be exposed publicly.
- **FR-020**: `POST /api/markets/{market_id}/resolve` MUST require the admin token and a JSON body with `outcome` exactly `YES` or `NO`; it is the only market-resolution operation (market creation is FR-027). It returns `401` for missing/wrong token, `404` for unknown market, `422` for invalid outcome, and `409 MARKET_ALREADY_RESOLVED` for an already `RESOLVED` or `VOID` market, changing nothing on failure. After resolution, public market responses show final outcome/status and pools with `accepting_bets = false`; replaying resolve returns `409` without changing jobs or settlement fields.
- **FR-021**: A valid resolve MUST run in one transaction that locks the market, requires stored status `OPEN` (even if `closes_at` passed), records the outcome, transitions to `RESOLVED` (or `VOID` when the winning pool is zero and outcome null), computes and persists every accepted deposit's `entitlement_zatoshi`, aggregates positive entitlements into payout jobs per unique payout address, and applies simulated settlement in simulated mode. After commit the market is immutable through the API.
- **FR-022**: Payout math MUST be: `total_pool = yes_pool + no_pool`; if `winning_pool > 0`, each winning deposit gets `entitlement_zatoshi = floor(amount_zatoshi * total_pool / winning_pool)` and losing deposits get `0`; if `winning_pool = 0` (including an empty market), status becomes `VOID` and every accepted deposit gets `entitlement_zatoshi = amount_zatoshi`. Protocol fee is fixed at `0%` (`fee_bps = 0`). `rounding_dust_zatoshi = total_pool - sum(all deposit entitlements)` remains unallocated in the market row and is never paid to a bettor, job, or operator. Each job amount is the sum of `entitlement_zatoshi` for its payout address; zero-amount jobs are not created.
- **FR-023**: Payout jobs MUST persist market id, payout address, amount, status, optional synthetic payout reference, and timestamps, with at most one job per `(market_id, payout_addr)`. Status is `PENDING` or `SIMULATED_PAID`. In simulated mode, every job from a successful resolve is marked `SIMULATED_PAID` in the same transaction with a unique synthetic `payout_txid` and `distribution_mode = simulated`. In real mode, every job stays `PENDING` with no reference and `distribution_mode = pending_real`; no real payout transaction is broadcast.
- **FR-024**: `payout_summary` MUST contain only `distribution_mode`, `fee_bps` (`0`), `payout_job_count`, `distributed_tx_count`, `pending_job_count`, `total_entitled_zatoshi`, `total_distributed_zatoshi`, and `rounding_dust_zatoshi`. In simulated mode, distributed count and total equal job count and total, with zero pending; in real mode, distributed count and total are zero and pending count equals job count. It MUST NOT contain addresses, job ids, or transaction references.
- **FR-025**: The Admin / Demo panel MUST list markets with pools, status, resolved payout summaries, and labels `Simulated` or `Pending ? real disbursement not implemented`; offer Resolve YES / NO only for `OPEN` markets with confirmation naming market, outcome, total pool, and irreversibility; offer an admin market creation form; and fetch the full payout queue only after a token-gated "View payout queue" action. It MUST include a quick-simulate form (market, side, ZEC amount, payout address) that calls `POST /api/dev/simulate-bet` only when `simulator_enabled` is true, without persisting the payout address; the form is hidden/disabled otherwise. Public cards MUST NOT render payout addresses or transaction references.
- **FR-026**: `README.md` and the demo video MUST honestly document the real-vs-simulated adapter status, mode switching, environment variables (including `ENABLE_SIMULATOR`, `ADMIN_TOKEN`, `INGEST_TOKEN`), payout limitations, privacy model and recent-tape/public-summary tradeoffs, the three demo markets, local inline-SVG QR generation, and simulated bets. The video MUST disclose that all demo bets and payouts are simulated.
- **FR-027**: `POST /api/markets` MUST require the admin token and accept `{id, question, description?, closes_at, shielded_address?}`: `id` slug `^[a-z0-9][a-z0-9-]{2,63}$`, question 1?280 chars, description ?2000 chars, timezone-aware future UTC `closes_at`, and `shielded_address` optional only when the active adapter can provision one (Mock does; Real stub requires an explicit valid testnet address). It returns `201 {"market": PublicMarket}`; duplicate id returns `409 MARKET_EXISTS`; missing/wrong token `401`; invalid input `422 INVALID_REQUEST`. The market is created in the current mode with status `OPEN`, zero pools, and `fee_bps=0`. No edit, pause, or delete market route is permitted.
- **FR-028**: `GET /api/markets/{market_id}/payouts/summary` MUST be public. Unknown market returns `404`. An `OPEN` market returns `200` with `{market_id, status, outcome, payout_summary: null}`. A resolved/void market returns `200` with `{market_id, status, outcome, payout_summary}` using only the FR-024 fields; no payout addresses, job ids, or transaction references. Frontend display of this status on resolved/void cards is governed by FR-006.
- **FR-029**: `POST /api/zcash/ingest` MUST require the dedicated ingest token in `X-Ingest-Token` (alias `INGEST_TOKEN`), separate from the admin token, in both simulated and real modes; missing or wrong token returns `401`. Its JSON body MUST contain `txid` (1?128 chars, non-blank), `memo` (string), `amount_zatoshi` (strict positive integer), and optional `confirmations` (strict integer ?0, default 1). It MUST call `ZcashClient.parse_memo(memo)` (`MemoError` ? `422` safe code without echoing input); if `confirmations < MIN_CONFIRMATIONS`, return `202 {"accepted": false, "duplicate": false, "pending": true, "market": null}` without a write; otherwise assign `source='live'` when `ZEC_MODE=real` and `source='simulated'` when `ZEC_MODE=simulated`, run shared ingestion, and return `200 {"accepted": true, "duplicate": bool, "pending": false, "market": PublicMarket}`. Duplicate `txid` is idempotent; errors are `401`, `404`, `409`, or `422` with safe codes and never echo memo, payout address, or txid.

### Key Entities

- **Market**: Binary parimutuel question. Attributes: stable `id` slug, question, optional
  description, `closes_at` (UTC), receiving `shielded_address`, `mode` (`simulated` or `real`),
  stored `status` (`OPEN`, `RESOLVED`, `VOID`), `outcome` (`YES`, `NO`, null), `yes_pool_zatoshi`,
  `no_pool_zatoshi`, `total_pool_zatoshi`, resolution timestamp, `rounding_dust_zatoshi`,
  `distribution_mode` (`simulated` or `pending_real`), and `fee_bps = 0`. `accepting_bets` is
  derived as `status == OPEN and now < closes_at`.
- **Deposit (Bet)**: One accepted shielded output or simulated equivalent. Attributes: `txid`
  (globally unique; one bet per transaction), market id, side, `amount_zatoshi`, `payout_addr`
  (sensitive, admin/internal only), `source` (`simulated` or `live`; `live` in real mode),
  created timestamp, and one-time `entitlement_zatoshi` assigned at resolution.
- **Payout Job**: One planned payout per unique payout address in a resolved market. Attributes:
  id, market id, `payout_addr` (sensitive, returned only in the token-gated admin queue),
  `amount_zatoshi`, status (`PENDING` or `SIMULATED_PAID`), optional synthetic `payout_txid`,
  created and settled timestamps. Unique per `(market_id, payout_addr)`.
- **Payout Summary**: Derived anonymized read model containing only the fields in FR-024,
  returned by the public summary endpoint and by admin endpoints; never includes addresses, job
  ids, or transaction references.
- **Recent Bet (public read model)**: A single entry in `recent_bets` containing only `side`,
  `amount_zatoshi`, and `created_at` (ingestion time, UTC ISO-8601).
- **App Mode / Backend Status**: Runtime configuration (`simulated` or `real`; real backend `ok`,
  `unavailable`, or `not_implemented`). No user, account, session, role, or wallet entity exists.

### API & UI Surface Contract

The API surface is fixed to the eight JSON endpoints below plus the static pages `GET /` and
`GET /admin` (both serve `static/index.html`; `app.js` selects the view). Any additional API route
is prohibited. All times are UTC ISO-8601; all `*_zatoshi` values are JSON integers.

| Method & path | Auth | Request / response |
| --- | --- | --- |
| `GET /` | Public | Single-page public view + collapsible Admin / Demo panel |
| `GET /admin` | Public shell, no data | Same single-page shell; Admin / Demo panel auto-expanded |
| `GET /api/markets` | Public | `{"mode", "simulator_enabled", "server_time", "markets": [PublicMarket]}` |
| `GET /api/markets/{market_id}` | Public | `{"mode", "simulator_enabled", "server_time", "market": PublicMarket, "recent_bets": [RecentBet]}`; `404` if unknown |
| `POST /api/markets` | Admin | `CreateMarketRequest` ? `201 {"market": PublicMarket}`; `401`, `409 MARKET_EXISTS`, `422 INVALID_REQUEST` |
| `POST /api/markets/{market_id}/resolve` | Admin | `{"outcome": "YES" or "NO"}` ? `200 {"market": PublicMarket, "payout_summary": PayoutSummary}`; `401`, `404`, `409 MARKET_ALREADY_RESOLVED`, `422` |
| `GET /api/markets/{market_id}/payouts/summary` | Public | `200 {"market_id", "status", "outcome", "payout_summary": PayoutSummary or null}`; `404` |
| `GET /api/admin/markets/{market_id}/payouts` | Admin | `200 {"market_id", "status", "outcome", "distribution_mode", "backend_status", "payout_summary", "payouts": [AdminPayout]}`; `401`, `404`, `409 MARKET_NOT_RESOLVED` |
| `POST /api/dev/simulate-bet` | None; `ZEC_MODE=simulated` and `ENABLE_SIMULATOR=true` only | `SimulateBetRequest` ? `200 {"accepted": true, "market": PublicMarket}`; `404 SIMULATOR_UNAVAILABLE`, `404`, `409`, `422` |
| `POST /api/zcash/ingest` | `X-Ingest-Token` (alias `INGEST_TOKEN`) | `IngestRequest` ? `200 {"accepted": true, "duplicate": bool, "pending": false, "market": PublicMarket}` or `202 {"accepted": false, "duplicate": false, "pending": true, "market": null}`; `401`, `404`, `409`, `422` |

`PublicMarket` contains exactly the fields in FR-005. `RecentBet` contains exactly `side`,
`amount_zatoshi`, `created_at`. `PayoutSummary` contains exactly the eight FR-024 fields.
`AdminPayout` contains `id`, `payout_addr`, `amount_zatoshi`, `status`, `payout_txid`,
`created_at`, `settled_at`. Admin routes accept `X-Admin-Token` (or alias `ADMIN_TOKEN`) whose
value equals `ADMIN_TOKEN`.

Simulate request example (use a valid testnet address in live calls):

```json
{"market_id":"zec-above-100-2026","side":"YES","amount_zatoshi":50000000,"payout_addr":"utest1..."}
```

Ingest request example (the memo is the JSON string from the Exact JSON Memo Schema):

```json
{"txid":"sim-or-live-txid","memo":"{\"market_id\":\"zec-above-100-2026\",\"side\":\"YES\",\"payout_addr\":\"utest1...\"}","amount_zatoshi":50000000,"confirmations":1}
```

Resolve request:

```json
{"outcome":"YES"}
```

Errors use `{"error":{"code":"SAFE_CODE","message":"Message without sensitive values"}}`. Safe
codes: `INVALID_REQUEST`, `INVALID_MEMO_SCHEMA`, `INVALID_SIDE`, `INVALID_PAYOUT_ADDRESS`,
`INVALID_AMOUNT`, `MARKET_NOT_FOUND`, `MARKET_EXISTS`, `MARKET_NOT_ACCEPTING_BETS`,
`MARKET_MODE_MISMATCH`, `MARKET_NOT_RESOLVED`, `MARKET_ALREADY_RESOLVED`, `INVALID_OUTCOME`,
`UNAUTHORIZED`, `SIMULATOR_UNAVAILABLE`, `INTERNAL_ERROR`. Validation error responses MUST NOT
echo request input.

## Non-Functional & Hackathon Requirements

- **NFR-001 (Fixed stack, one command)**: Python 3.11+, FastAPI, SQLite via `aiosqlite`, one static
  HTML page with Tailwind CSS via CDN and vanilla JavaScript (`static/index.html`, `static/app.js`,
  local `static/qr.js`). No Node/npm at runtime, no frontend build, no Docker requirement, no
  external database or broker. After installing `requirements.txt`, `uvicorn app.main:app --reload`
  MUST start the complete app, run schema migrations, and seed the three demo markets.
- **NFR-002 (Persistence)**: Committed markets, deposits, pools, resolutions, and payout jobs MUST
  survive restarts; startup seeding MUST be idempotent and never duplicate markets, deposits, or
  jobs.
- **NFR-003 (Local demo performance)**: With up to 1,000 deposits, market reads and
  simulator/resolve requests MUST complete under 500 ms at p95 on localhost, and resolving a
  market with 100 accepted bets MUST complete under 1 second.
- **NFR-004 (Offline tests)**: `pytest -q` MUST pass without network access and cover memo parsing
  and strict Pydantic validation (`tests/test_zcash_client.py`), address validation, ingestion
  idempotency and concurrency, payout math including rounding and VOID, one-time resolution and
  `409` replay, simulator/ingest mode gating and auth, validation-error redaction, and public
  privacy contracts over responses, rendered data paths, and logs. The real adapter stub is tested
  to fail closed; no test makes a live network call.
- **NFR-005 (Privacy and security gates)**: FR-005, FR-011, FR-013, FR-018, FR-019, FR-020,
  FR-024, FR-025, FR-028, FR-029, and FR-030 are hard release gates. Dynamic text is rendered as
  text, not HTML. No secrets, memos, payout addresses, or transaction references are logged; the
  admin payout queue has addresses and synthetic txids only behind the admin token.
- **NFR-006 (Minimal code)**: One flat `app/` package with obvious homes for routes, database,
  schemas, `ZcashClient` and adapters, and services; business rules testable without HTTP. No
  speculative layers, background queues, WebSockets, or extra routes.
- **NFR-007 (Demo resilience)**: Simulated mode works from a clean database on localhost plus the
  Tailwind CDN. The single page includes the collapsible Admin / Demo panel for quick simulation,
  resolution, market creation, and the payout queue, auto-expanded on `/admin`. If the CDN is
  unreachable, core instructions, copy actions, QR, and admin flows still work with unstyled HTML.
  `SIMULATED` labels remain visible.
- **NFR-008 (Deadline and honesty)**: Code, README, and the 3-minute video MUST be ready by
  2026-12-20 23:59 UTC+5. Out-of-scope items MUST NOT appear as hidden, placeholder, or "coming
  soon" features. Forbidden claims: trustless, fully anonymous, production-ready, audited,
  mainnet-ready. If time runs short, cut polish or extra demo data, never privacy, payout
  correctness, tests, or simulation reliability.

## Known Limitations & Roadmap

The MVP is a centralized, trusted-operator prototype. Production replaces centralized oracle and
centralized escrow with FROST threshold multisig custody and a decentralized oracle; neither is
implemented in this MVP.

| Area | MVP limitation (current) | Production roadmap |
| --- | --- | --- |
| Custody / escrow | Centralized operator controls market receiving keys and testnet escrow; users trust the operator not to lose, freeze, or misuse funds | FROST t-of-n threshold multisig with separated signers and spending policy |
| Resolution | Single shared admin token and centralized oracle pick the outcome; no dispute or appeal | Decentralized oracle with independent reporters, commit-reveal, dispute window, and fallback |
| Payout execution | Entitlements and jobs recorded; simulated mode marks jobs `SIMULATED_PAID` with synthetic txids; real mode leaves jobs `PENDING` and broadcasts nothing | Threshold-signed automated payouts with idempotent queue, retries, and reconciliation |
| Zcash ingestion | Simulator by default; real adapter is a fail-closed stub or optional lightly tested testnet lightwalletd adapter; `txid` is globally unique so only one bet per transaction is supported | Hardened indexer with confirmations, reorg handling, multi-output parsing, monitoring, and key isolation |
| Privacy | Shielded memo; public API exposes aggregates, a capped recent-bet tape (`side`, `amount_zatoshi`, `created_at`), and an aggregate payout summary; operator reads memos and payout addresses; amount/timing metadata can be correlated on-chain; no mixing | Viewing-key separation, minimized retention, metadata hardening, configurable tape/summary visibility, independent audit |
| Operations / product | Single process, SQLite, shared admin and ingest tokens, no TLS/rate limits/per-operator audit, no per-user claims, ZIP-321 QR support varies by wallet | Hardened operations, scoped auth and audit trail, non-custodial claims, audited governance and mainnet readiness |

No real ZEC payout is sent in any mode; only testnet or simulated ZEC is supported; the app
targets one local demo instance; one bet per `txid` is supported (a transaction with multiple
qualifying memo outputs is not split into multiple bets); public recent-bet events and payout
summaries reveal side, amount, timing, and aggregate flows that can be correlated with chain data;
styling depends on Tailwind CDN reachability; the product is unaudited and must not be described
as trustless, fully anonymous, production-ready, or mainnet-ready.

## Out of Scope

- User accounts, registration, profiles, login/logout, sessions, JWT, OAuth, password recovery,
  roles, or admin accounts.
- Order books, limit/market orders, matching engines, partial fills, order cancellation, AMMs,
  bonding curves, share tokens, secondary trading, liquidity provision, leverage, or margin.
- Multi-outcome markets (more than two sides); only binary YES/NO parimutuel pools exist.
- Fees or fee configuration; protocol fee is fixed at 0%.
- Native mobile apps (iOS/Android) or app-store packaging.
- Complex charts and charting libraries (candlesticks, price history, volume charts, advanced
  analytics); only pool totals, progress bars, implied probabilities, multipliers, and status
  indicators.
- Real automated ZEC payout broadcasting, mainnet custody, KYC/AML, fiat on-ramps, tax reporting,
  cross-chain bridges, or legal compliance tooling.
- Per-user bet history, per-user claim pages, wallet connection, notifications, chat, comments,
  leaderboards, social sharing, or gamification.
- Market editing, pausing, or deletion UI and a full admin CMS; market creation is limited to the
  admin-only `POST /api/markets` route and the Admin / Demo form, and startup/`scripts/seed.py`
  provide the three demo markets.
- Third-party analytics, trackers, ads, or external QR/CDN image services; WebSockets, server-sent
  events, background job queues, microservices, Kafka/Redis, PostgreSQL, Docker/Kubernetes
  requirements, or a Node frontend build.
- Dispute resolution, decentralized oracles, FROST multisig, and privacy-hardening research.

## Demo Walkthrough (3 Minutes)

Start from a clean simulated database with `uvicorn app.main:app --reload` running, the browser on
`http://127.0.0.1:8000`, and a second terminal for the CLI. Startup seeds three demo markets:
`astana-minus20-jan-2027`, `kz-rate-cut-q1-2027`, and `zec-above-100-2026`.

### Reference CLI Fixture

`scripts/simulate_bet.py` targets any seeded open market via `--market-id` (for example
`zec-above-100-2026`) and sends five `POST /api/dev/simulate-bet` calls using four valid testnet
payout addresses internally labeled A, B, C, and D:

| # | Side | Amount (ZEC) | `amount_zatoshi` | Payout address label |
| --- | --- | --- | --- | --- |
| 1 | YES | 0.50 | 50000000 | A |
| 2 | YES | 0.75 | 75000000 | B |
| 3 | YES | 0.25 | 25000000 | A |
| 4 | NO | 0.40 | 40000000 | C |
| 5 | NO | 0.20 | 20000000 | D |
| **Totals** | **YES 1.50 / NO 0.60 / Total 2.10** | | **YES 150000000 / NO 60000000 / Total 210000000** | |

Expected display: YES `1.50 ZEC`, NO `0.60 ZEC`, total `2.10 ZEC`, probabilities `71.43%` /
`28.57%`, multipliers `1.40x` / `3.50x`. Resolving YES produces two simulated jobs: A gets
`0.70 + 0.35 = 1.05 ZEC` (two winning bets summed), B gets `1.05 ZEC`; summary: `2` jobs, `2`
simulated distributed transactions, `2.10 ZEC` simulated total distributed, `0` pending, `0` dust.

### Timed Steps and API Mapping

| Time | UI screen / terminal | Action | API endpoint(s) | Expected result |
| --- | --- | --- | --- | --- |
| 0:00?0:20 | Public `/` | Show `SIMULATED` banner, three seeded market cards (Astana weather, KZ rate, ZEC price), pools/odds/countdown, empty/resolved states | `GET /api/markets` | Aggregates, probabilities, multipliers, countdown/status; state that all demo ZEC is simulated |
| 0:20?0:55 | Place Bet on `/` | Click Place Bet, pick YES, enter a valid testnet payout address, optionally enter `1.0` ZEC | Uses `shielded_address` from `GET /api/markets/{market_id}` | Shows shielded address + copy, exact memo + copy, inline-SVG QR; explain optional amount, memo has no amount, stake is amount actually sent, simulator button is demo-only |
| 0:55?1:30 | Terminal + public `/` (or Admin / Demo panel quick simulate) | Run `python scripts/simulate_bet.py --market-id zec-above-100-2026` | Five `POST /api/dev/simulate-bet` calls | Pools update to YES `1.50`, NO `0.60`, total `2.10`; `71.43%` / `28.57%`; `1.40x` / `3.50x`; UI refreshes within 5 seconds; explain shared `ZcashClient` pipeline and atomic idempotent ingestion |
| 1:30?1:55 | DevTools + public `/` | Inspect `GET /api/markets/{market_id}` and DOM | `GET /api/markets`, `GET /api/markets/{market_id}` | No payout address values, tx references, memos, or payout job rows; `recent_bets` shows only side, amount, ingestion timestamp; only aggregates, odds, status, mode publicly |
| 1:55?2:35 | Admin `/admin` (or expanded Admin / Demo panel) | Enter token, Resolve YES and confirm; then View payout queue | `POST /api/markets/{market_id}/resolve` with `{"outcome":"YES"}`; `GET /api/admin/markets/{market_id}/payouts` | `Resolved YES`; summary shows `2` jobs, `2` simulated tx, `2.10 ZEC` simulated distributed, `0` pending, `0` dust; token-gated queue lists payout addresses; replay returns `409`; real mode stays pending |
| 2:35?3:00 | Public `/` | Open resolved market; show final pools, disabled Place Bet, and public payout summary; close with roadmap | `GET /api/markets`, `GET /api/markets/{market_id}`, `GET /api/markets/{market_id}/payouts/summary` | Public sees outcome/final aggregates and aggregate simulated payout status, no addresses/txids; summarize shielded memo ? `ZcashClient` ? parimutuel pools ? one admin resolve; roadmap FROST multisig + decentralized oracle; "all demo bets and payouts simulated" |

The demo MUST finish within 3:00 from a clean database using only localhost and the Tailwind CDN.
A terminal replay of resolve may optionally show `409`, but it is not required.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On localhost, `/` shows the three seeded markets with pools, probabilities,
  multipliers, and countdown/status within 2 seconds, and updates changed pools within 5 seconds
  without reload.
- **SC-002**: A first-time bettor reaches a valid copyable memo, shielded address, and scannable
  inline-SVG QR within 30 seconds of clicking Place Bet, without external help. Every tested valid
  input, including amount omitted, produces a QR that decodes to the exact ZIP-321 URI.
- **SC-003**: 100% of valid deposits update the correct pool exactly once; 0% of malformed,
  invalid, duplicate, closed-market, resolved-market, or wrong-network deposits change pools;
  concurrent deposits and resolution never lose an update or leave an accepted deposit without an
  entitlement.
- **SC-004**: A privacy audit of public API responses, rendered DOM, static files, and logs after
  the full demo finds zero test payout-address canaries, transaction references, memo bodies, or
  unallowlisted bet fields; `recent_bets` matches the FR-030 key set, public payout summary
  matches the FR-024 key set, and public JSON matches the FR-005/FR-028 allowlists.
- **SC-005**: 100% of payout tests match FR-022, including A `266,666,666` zatoshi, B `133,333,333`
  zatoshi, and `1` zatoshi dust for the rounding example, and full-refund `VOID` cases; fee is `0`
  in every case.
- **SC-006**: Resolving 100 accepted bets takes under 1 second; 100% of unauthorized, invalid,
  unknown-market, and replay attempts change no state and return `401`, `422`, `404`, or `409` as
  specified; admin queue and ingest endpoints reject missing/wrong tokens with `401`.
- **SC-007**: The CLI fixture yields exactly YES `1.50 ZEC`, NO `0.60 ZEC`, `71.43%` / `28.57%`,
  `1.40x` / `3.50x`; resolving YES in simulated mode reports `2` jobs, `2` distributed
  transactions, `2.10 ZEC` distributed, `0` pending, `0` dust in the summary, with no addresses in
  the summary or public DOM; the token-gated admin queue lists exactly two payout addresses.
- **SC-008**: The 3-minute demo completes in 180 seconds or less from a clean database;
  `uvicorn app.main:app --reload` starts the full app and seeds exactly three markets (also created
  idempotently by `scripts/seed.py`), `pytest -q` passes offline, and the real adapter stub
  fabricates zero deposits.

## Assumptions

- **Network and asset**: Zcash testnet (`utest1...` addresses) or simulated mode only; mainnet and
  real funds are out of scope.
- **Seeded markets**: Three demo markets (`astana-minus20-jan-2027`, `kz-rate-cut-q1-2027`,
  `zec-above-100-2026`) with stable slug ids, close times after the event deadline, and
  testnet-format fixture shielded addresses in simulated mode; the admin's outcome is final for
  the demo.
- **Amounts and jobs**: Accounting is integer zatoshi (`1 ZEC = 100,000,000 zatoshi`). One job per
  unique payout address per resolved market uses the sum of per-deposit floors. Simulated jobs
  become `SIMULATED_PAID` with synthetic references; real jobs stay `PENDING`. `bets.txid` is
  globally unique (one bet per transaction).
- **Admin and ingest auth**: One shared `ADMIN_TOKEN` for admin endpoints (`X-Admin-Token` header,
  alias `ADMIN_TOKEN`) and one shared `INGEST_TOKEN` for `POST /api/zcash/ingest`
  (`X-Ingest-Token`, alias `INGEST_TOKEN`). Local simulated mode may use documented dev-only
  defaults; real mode requires explicit non-default tokens and fails closed otherwise. The token
  stays in browser memory only.
- **Simulator and mode isolation**: Simulated mode is the default. `ENABLE_SIMULATOR=true` and
  `ZEC_MODE=simulated` are both required for `POST /api/dev/simulate-bet` and the UI simulator
  button; real mode forces simulator off, requires explicit config, and refuses a database
  containing markets from another mode.
- **Public data tradeoff**: The 2026-12-20 clarification adopts the public `recent_bets` tape
  (side, amount, ingestion timestamp; max 10) and the public aggregate payout summary. Both are
  disclosed as privacy tradeoffs in README and hidden-address data remains admin-only.
- **QR compatibility**: ZIP-321 is the QR format; QR is generated locally in `static/qr.js` and
  rendered as inline SVG with no third-party QR service. Wallet support for memo QR varies, so the
  copyable address and memo are the canonical fallback.
- **Environment**: The demo uses one local FastAPI process, one SQLite file, and one browser; the
  Tailwind CDN supplies styling while core flows work unstyled without it.
- **Scope priority**: If time is short, cut seeded market count or visual polish first; never cut
  privacy, payout correctness, atomic ingestion, simulation reliability, or honest labels.
