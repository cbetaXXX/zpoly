/* Z-Predict single-page UI (vanilla JS, no build step). */
(function () {
  'use strict';

  const ZAT_PER_ZEC = 100000000n;
  const MAX_SAFE_ZATS = BigInt(Number.MAX_SAFE_INTEGER);
  const BECH32_CHARSET = 'qpzry9x8gf2tvdw0s3jn54khce6mua7l';
  const BECH32_GENERATOR = [0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3];
  const NETWORK_HRP = 'utest'; // the MVP refuses mainnet in settings
  const POLL_MS = 4000; // <= 5s refresh guarantee, with margin for request time
  const bootStartedAt = (typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now();

  const state = {
    mode: 'simulated',
    simulatorEnabled: false,
    serverOffsetMs: 0,
    markets: [],
    filter: 'all',
    summaries: new Map(), // market id -> PayoutSummary | null | {error}
    summaryLoading: new Set(),
    detailMarketId: null,
    modalMarket: null,
    selectedSide: null,
    modalArtifacts: null,
    adminToken: '',
    adminQueueMarketId: null,
    pollInFlight: false,
    refreshQueued: false,
    pollTimer: null,
    countdownTimer: null,
    toastTimer: null,
    simBusy: false,
    initialRenderMs: null,
    initialRenderRecorded: false,
  };

  let els = {};

  // ---------------------------------------------------------------------------
  // Pure helpers (exposed on window.ZPredictApp for browser checks)
  // ---------------------------------------------------------------------------

  function formatZec(zats, minDecimals) {
    const minimum = (typeof minDecimals === 'number' && minDecimals >= 0) ? minDecimals : 2;
    let value;
    try {
      value = BigInt(zats === null || zats === undefined ? 0 : zats);
    } catch (err) {
      return '0.' + '0'.repeat(minimum);
    }
    const negative = value < 0n;
    const abs = negative ? -value : value;
    const whole = abs / ZAT_PER_ZEC;
    let frac = (abs % ZAT_PER_ZEC).toString().padStart(8, '0');
    frac = frac.replace(/0+$/, '');
    while (frac.length < minimum) frac += '0';
    return (negative ? '-' : '') + whole.toString() + (frac.length ? '.' + frac : '');
  }

  function parseZecToZats(raw) {
    const text = String(raw === null || raw === undefined ? '' : raw).trim();
    if (text === '') {
      return { valid: false, empty: true, error: 'Enter an amount in ZEC.' };
    }
    if (!/^(?:0|[1-9][0-9]*)(?:\.[0-9]{1,8})?$/.test(text)) {
      return { valid: false, empty: false, error: 'Enter a positive ZEC amount with at most 8 decimal places.' };
    }
    const parts = text.split('.');
    const whole = BigInt(parts[0]);
    const fracText = parts.length > 1 ? parts[1] : '';
    const frac = BigInt((fracText + '00000000').slice(0, 8));
    const zatsBig = whole * ZAT_PER_ZEC + frac;
    if (zatsBig <= 0n) {
      return { valid: false, empty: false, error: 'Amount must be greater than 0 ZEC.' };
    }
    if (zatsBig > MAX_SAFE_ZATS) {
      return { valid: false, empty: false, error: 'Amount is too large to submit safely.' };
    }
    return { valid: true, empty: false, zats: Number(zatsBig), zatsBig: zatsBig };
  }

  function bech32Polymod(values) {
    let chk = 1;
    for (let i = 0; i < values.length; i++) {
      const top = chk >>> 25;
      chk = (((chk & 0x1ffffff) << 5) ^ values[i]) >>> 0;
      for (let g = 0; g < 5; g++) {
        if ((top >>> g) & 1) chk = (chk ^ BECH32_GENERATOR[g]) >>> 0;
      }
    }
    return chk >>> 0;
  }

  function hrpExpand(hrp) {
    const out = [];
    for (let i = 0; i < hrp.length; i++) out.push(hrp.charCodeAt(i) >> 5);
    out.push(0);
    for (let i = 0; i < hrp.length; i++) out.push(hrp.charCodeAt(i) & 31);
    return out;
  }

  function bech32mHrp(address) {
    if (typeof address !== 'string' || address.length === 0) return null;
    if (address !== address.trim() || address !== address.toLowerCase()) return null;
    if (address.length > 512) return null;
    const pos = address.lastIndexOf('1');
    if (pos < 1 || pos + 7 > address.length) return null;
    const hrp = address.slice(0, pos);
    const dataPart = address.slice(pos + 1);
    for (let i = 0; i < hrp.length; i++) {
      const code = hrp.charCodeAt(i);
      if (code < 33 || code > 126) return null;
    }
    const data = [];
    for (let i = 0; i < dataPart.length; i++) {
      const idx = BECH32_CHARSET.indexOf(dataPart[i]);
      if (idx < 0) return null;
      data.push(idx);
    }
    if (data.length < 6) return null;
    if (bech32Polymod(hrpExpand(hrp).concat(data)) !== 0x2bc830a3) return null;
    return hrp;
  }

  function validateShieldedAddress(address) {
    return bech32mHrp(address) === NETWORK_HRP;
  }

  function utf8ToBase64Url(text) {
    const bytes = new TextEncoder().encode(text);
    let binary = '';
    for (let i = 0; i < bytes.length; i++) binary += String.fromCharCode(bytes[i]);
    return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
  }

  function buildMemo(marketId, side, payoutAddr) {
    return JSON.stringify({ market_id: marketId, side: side, payout_addr: payoutAddr });
  }

  function buildZip321Uri(shieldedAddress, memo, amountZec) {
    const memoParam = utf8ToBase64Url(memo);
    const amount = String(amountZec || '').trim();
    if (amount) return 'zcash:' + shieldedAddress + '?amount=' + amount + '&memo=' + memoParam;
    return 'zcash:' + shieldedAddress + '?memo=' + memoParam;
  }

  function formatProbability(value) {
    const n = Number(value);
    return Number.isFinite(n) ? n.toFixed(2) + '%' : '0.00%';
  }

  function formatMultiplier(value) {
    if (value === null || value === undefined) return '—';
    const n = Number(value);
    return Number.isFinite(n) ? n.toFixed(2) + 'x' : '—';
  }

  function formatTimestamp(value) {
    if (!value) return '—';
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return String(value);
    try {
      return date.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'medium' });
    } catch (err) {
      return date.toISOString();
    }
  }

  function countdownText(ms) {
    if (ms <= 0) return 'Closed — awaiting resolution';
    const totalSeconds = Math.floor(ms / 1000);
    const days = Math.floor(totalSeconds / 86400);
    const hours = Math.floor((totalSeconds % 86400) / 3600);
    const minutes = Math.floor((totalSeconds % 3600) / 60);
    const seconds = totalSeconds % 60;
    const clock = [hours, minutes, seconds].map(function (n) { return String(n).padStart(2, '0'); }).join(':');
    return 'Closes in ' + (days > 0 ? days + 'd ' : '') + clock;
  }

  function remainingMs(market) {
    const closeMs = Date.parse(market.closes_at);
    if (!Number.isFinite(closeMs)) return -1;
    return closeMs - (Date.now() + state.serverOffsetMs);
  }

  function summaryText(summary) {
    if (!summary || summary.error) return '';
    const jobs = summary.payout_job_count;
    const dust = summary.rounding_dust_zatoshi;
    if (summary.distribution_mode === 'simulated') {
      return jobs + ' payout job' + (jobs === 1 ? '' : 's') + ' · ' + summary.distributed_tx_count +
        ' simulated tx · ' + formatZec(summary.total_distributed_zatoshi) + ' ZEC distributed (simulated) · ' +
        summary.pending_job_count + ' pending · dust ' + dust + ' zats';
    }
    return jobs + ' payout job' + (jobs === 1 ? '' : 's') + ' · ' + summary.distributed_tx_count +
      ' distributed · ' + summary.pending_job_count + ' pending — real disbursement not implemented · dust ' + dust + ' zats';
  }

  // ---------------------------------------------------------------------------
  // DOM helpers
  // ---------------------------------------------------------------------------

  function make(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clear(node) {
    if (!node) return;
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function setHidden(node, hidden) {
    if (node) node.hidden = Boolean(hidden);
  }

  function setText(node, text) {
    if (node) node.textContent = text === undefined || text === null ? '' : String(text);
  }

  function showToast(message) {
    if (!els.toast) return;
    els.toast.textContent = message;
    els.toast.hidden = false;
    if (state.toastTimer) clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(function () { if (els.toast) els.toast.hidden = true; }, 3500);
  }

  function setStatusClass(node, kind) {
    if (!node) return;
    node.className = 'text-sm ' + (kind === 'error' ? 'error' : kind === 'success' ? 'success' : 'text-slate-400');
  }

  function setAdminStatus(text, kind) {
    setStatusClass(els.adminStatus, kind);
    setText(els.adminStatus, text);
  }

  function showModalError(message) {
    if (!els.modalError) return;
    if (message) {
      els.modalError.textContent = message;
      els.modalError.hidden = false;
    } else {
      els.modalError.textContent = '';
      els.modalError.hidden = true;
    }
  }

  function showCreateError(message) {
    if (!els.createMarketError) return;
    els.createMarketError.textContent = message || '';
    els.createMarketError.hidden = !message;
  }

  function showQuickError(message) {
    if (!els.quickSimulateError) return;
    els.quickSimulateError.textContent = message || '';
    els.quickSimulateError.hidden = !message;
  }

  // ---------------------------------------------------------------------------
  // API
  // ---------------------------------------------------------------------------

  async function apiFetch(path, options) {
    const opts = options || {};
    const headers = Object.assign({ Accept: 'application/json' }, opts.headers || {});
    const init = { method: opts.method || 'GET', headers: headers, cache: 'no-store' };
    if (opts.body !== undefined) {
      headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body);
    }
    let response;
    try {
      response = await fetch(path, init);
    } catch (err) {
      const networkError = new Error('Network error — is the server running?');
      networkError.code = 'NETWORK_ERROR';
      throw networkError;
    }
    let body = null;
    try {
      const text = await response.text();
      body = text ? JSON.parse(text) : null;
    } catch (err) {
      body = null;
    }
    if (!response.ok) {
      const apiError = body && body.error ? body.error : null;
      const requestError = new Error(apiError && apiError.message ? apiError.message : 'Request failed (HTTP ' + response.status + ')');
      requestError.code = apiError && apiError.code ? apiError.code : 'HTTP_' + response.status;
      requestError.status = response.status;
      throw requestError;
    }
    return body;
  }

  // ---------------------------------------------------------------------------
  // Mode badge and simulator gating
  // ---------------------------------------------------------------------------

  function simulatorAvailable() {
    return state.mode === 'simulated' && state.simulatorEnabled === true;
  }

  function applyModeUI() {
    if (els.modeBadge) {
      if (state.mode === 'simulated') {
        els.modeBadge.hidden = false;
        els.modeBadge.textContent = 'SIMULATED';
      } else {
        els.modeBadge.hidden = false;
        els.modeBadge.textContent = 'REAL MODE';
      }
    }
    const simOn = simulatorAvailable();
    if (els.quickSimulateSection) els.quickSimulateSection.hidden = !simOn;
    if (els.simulatorOffNote) els.simulatorOffNote.hidden = simOn;
    if (!simOn) {
      showQuickError('');
      setText(els.quickSimulateResult, '');
    }
  }

  // ---------------------------------------------------------------------------
  // Public market list, cards, filters, countdowns, resolved summaries
  // ---------------------------------------------------------------------------

  function statusInfo(market) {
    if (market.status === 'RESOLVED') return { label: 'Resolved ' + (market.outcome || ''), cls: 'border-sky-500/40 bg-sky-500/10 text-sky-200' };
    if (market.status === 'VOID') return { label: 'Void', cls: 'border-slate-500/50 bg-slate-500/10 text-slate-300' };
    if (!market.accepting_bets || remainingMs(market) <= 0) return { label: 'Closed — awaiting resolution', cls: 'border-amber-500/40 bg-amber-500/10 text-amber-200' };
    return { label: 'Open', cls: 'border-emerald-500/40 bg-emerald-500/10 text-emerald-200' };
  }

  function marketVisible(market, filter) {
    if (filter === 'active') return market.status === 'OPEN';
    if (filter === 'resolved') return market.status === 'RESOLVED' || market.status === 'VOID';
    return true;
  }

  function createProgressBar(market) {
    const track = make('div', 'progress-track');
    track.setAttribute('role', 'img');
    track.setAttribute('aria-label', 'YES pool ' + formatZec(market.yes_pool_zatoshi) + ' ZEC, NO pool ' + formatZec(market.no_pool_zatoshi) + ' ZEC');
    const yes = make('div', 'progress-yes');
    const no = make('div', 'progress-no');
    const yesPct = Number(market.yes_probability_pct) || 0;
    const noPct = Number(market.no_probability_pct) || 0;
    yes.style.width = Math.max(0, Math.min(100, yesPct)) + '%';
    no.style.width = Math.max(0, Math.min(100, noPct)) + '%';
    track.appendChild(yes);
    track.appendChild(no);
    return track;
  }

  function summaryNodeText(marketId) {
    const entry = state.summaries.get(marketId);
    if (entry === undefined) return 'Loading public payout status…';
    if (entry === null) return 'Payout status unavailable.';
    if (entry.error) return 'Payout status unavailable: ' + entry.error;
    return summaryText(entry);
  }

  function updateSummaryInDom(marketId) {
    const text = summaryNodeText(marketId);
    const nodes = document.querySelectorAll('[data-summary-for]');
    for (let i = 0; i < nodes.length; i++) {
      if (nodes[i].getAttribute('data-summary-for') === marketId) nodes[i].textContent = text;
    }
  }

  async function ensureSummary(marketId) {
    if (state.summaries.has(marketId) || state.summaryLoading.has(marketId)) return;
    state.summaryLoading.add(marketId);
    try {
      const data = await apiFetch('/api/markets/' + encodeURIComponent(marketId) + '/payouts/summary');
      state.summaries.set(marketId, data && data.payout_summary ? data.payout_summary : null);
    } catch (err) {
      state.summaries.set(marketId, { error: err.message });
    } finally {
      state.summaryLoading.delete(marketId);
    }
    updateSummaryInDom(marketId);
  }

  function createMarketCard(market) {
    const card = make('article', 'market-card flex flex-col gap-3');
    card.setAttribute('data-market-id', market.id);

    const top = make('div', 'flex items-start justify-between gap-2');
    top.appendChild(make('h3', 'text-base font-semibold leading-snug', market.question));
    const info = statusInfo(market);
    const badge = make('span', 'text-xs font-semibold px-2 py-1 rounded-full border whitespace-nowrap ' + info.cls, info.label);
    badge.setAttribute('data-role', 'status-badge');
    top.appendChild(badge);
    card.appendChild(top);

    if (market.description) card.appendChild(make('p', 'text-sm text-slate-400', market.description));

    const pools = make('div', 'flex flex-wrap justify-between gap-x-4 gap-y-1 text-sm');
    pools.appendChild(make('span', 'text-emerald-300 font-medium', 'YES ' + formatZec(market.yes_pool_zatoshi) + ' ZEC'));
    pools.appendChild(make('span', 'text-rose-300 font-medium', 'NO ' + formatZec(market.no_pool_zatoshi) + ' ZEC'));
    pools.appendChild(make('span', 'text-slate-300', 'Total ' + formatZec(market.total_pool_zatoshi) + ' ZEC'));
    card.appendChild(pools);

    card.appendChild(createProgressBar(market));
    if (Number(market.total_pool_zatoshi) === 0) {
      card.appendChild(make('p', 'text-xs text-slate-500', 'No bets yet.'));
    }

    const odds = make('div', 'flex flex-wrap justify-between gap-x-4 gap-y-1 text-xs text-slate-300');
    odds.appendChild(make('span', '', 'YES: ' + formatProbability(market.yes_probability_pct) + ' · ' + formatMultiplier(market.yes_multiplier)));
    odds.appendChild(make('span', '', 'NO: ' + formatProbability(market.no_probability_pct) + ' · ' + formatMultiplier(market.no_multiplier)));
    card.appendChild(odds);

    const countdown = make('p', 'text-xs text-slate-400 countdown');
    countdown.setAttribute('data-closes-at', market.closes_at);
    countdown.setAttribute('data-status', market.status);
    countdown.setAttribute('data-accepting', market.accepting_bets ? 'true' : 'false');
    if (market.status === 'OPEN') {
      countdown.textContent = (market.accepting_bets && remainingMs(market) > 0)
        ? countdownText(remainingMs(market))
        : 'Closed — awaiting resolution';
    } else {
      countdown.textContent = market.status === 'RESOLVED' ? 'Final status: Resolved ' + (market.outcome || '') : 'Final status: Void';
    }
    card.appendChild(countdown);

    if (market.status !== 'OPEN') {
      const summary = make('p', 'text-xs text-slate-400 break-any', summaryNodeText(market.id));
      summary.setAttribute('data-summary-for', market.id);
      card.appendChild(summary);
    }

    const actions = make('div', 'flex flex-wrap gap-2 mt-auto pt-1');
    const placeBtn = make('button', 'bg-sky-500 text-slate-950 border-sky-400 font-semibold hover:bg-sky-400', 'Place Bet');
    placeBtn.type = 'button';
    placeBtn.setAttribute('data-action', 'place-bet');
    const canBet = market.status === 'OPEN' && market.accepting_bets === true && remainingMs(market) > 0;
    placeBtn.disabled = !canBet;
    placeBtn.title = canBet ? 'Open the shielded bet builder' : 'Market is not accepting bets';
    placeBtn.addEventListener('click', function () { openBetModal(market); });
    actions.appendChild(placeBtn);

    const activityBtn = make('button', 'text-sm', 'Activity');
    activityBtn.type = 'button';
    activityBtn.setAttribute('data-action', 'activity');
    activityBtn.addEventListener('click', function () { openMarketDetail(market.id); });
    actions.appendChild(activityBtn);
    card.appendChild(actions);

    return card;
  }

  function renderMarkets() {
    if (!els.marketsGrid) return;
    clear(els.marketsGrid);
    const filtered = state.markets.filter(function (m) { return marketVisible(m, state.filter); });
    if (!state.marketsLoadedOnce) return;
    if (state.markets.length === 0) {
      setText(els.marketsStatus, 'No markets are available yet.');
      return;
    }
    if (filtered.length === 0) {
      els.marketsStatus.textContent = 'No markets match this filter.';
      return;
    }
    els.marketsStatus.textContent = 'Showing ' + filtered.length + ' of ' + state.markets.length + ' markets.';
    filtered.forEach(function (market) { els.marketsGrid.appendChild(createMarketCard(market)); });
    updateCountdowns();
  }

  function updateCountdowns() {
    if (!document.querySelectorAll) return;
    const now = Date.now() + state.serverOffsetMs;
    const nodes = document.querySelectorAll('.countdown[data-closes-at]');
    for (let i = 0; i < nodes.length; i++) {
      const el = nodes[i];
      if (el.getAttribute('data-status') !== 'OPEN') continue;
      const closeMs = Date.parse(el.getAttribute('data-closes-at'));
      if (!Number.isFinite(closeMs)) continue;
      const remaining = closeMs - now;
      const card = el.closest('[data-market-id]');
      if (remaining > 0 && el.getAttribute('data-accepting') === 'true') {
        el.textContent = countdownText(remaining);
        if (card) {
          const badge = card.querySelector('[data-role="status-badge"]');
          if (badge) badge.textContent = 'Open';
        }
      } else {
        el.textContent = 'Closed — awaiting resolution';
        if (card) {
          const badge = card.querySelector('[data-role="status-badge"]');
          if (badge) badge.textContent = 'Closed — awaiting resolution';
          const placeBtn = card.querySelector('[data-action="place-bet"]');
          if (placeBtn) {
            placeBtn.disabled = true;
            placeBtn.title = 'Market is closed';
          }
        }
        if (state.modalMarket && state.modalMarket.id === el.closest('[data-market-id]')?.getAttribute('data-market-id')) {
          closeBetModal();
          showToast('Market is closed — awaiting resolution.');
        }
      }
    }
  }

  function setFilter(filter) {
    state.filter = filter;
    ['all', 'active', 'resolved'].forEach(function (name) {
      const btn = els['filter' + name.charAt(0).toUpperCase() + name.slice(1)];
      if (btn) btn.setAttribute('aria-pressed', name === filter ? 'true' : 'false');
    });
    renderMarkets();
  }

  function applyMarketsPayload(data) {
    state.mode = data && data.mode === 'real' ? 'real' : 'simulated';
    state.simulatorEnabled = Boolean(data && data.simulator_enabled);
    const serverNow = data && data.server_time ? Date.parse(data.server_time) : NaN;
    if (Number.isFinite(serverNow)) state.serverOffsetMs = serverNow - Date.now();
    state.markets = data && Array.isArray(data.markets) ? data.markets : [];
    state.marketsLoadedOnce = true;
    applyModeUI();
    renderMarkets();
    renderAdminMarkets();
    populateQuickMarkets();
    state.markets.forEach(function (market) {
      if (market.status !== 'OPEN') ensureSummary(market.id);
    });
    if (!state.initialRenderRecorded) {
      state.initialRenderRecorded = true;
      state.initialRenderMs = ((typeof performance !== 'undefined' && performance.now) ? performance.now() : Date.now()) - bootStartedAt;
      if (els.marketsGrid) els.marketsGrid.setAttribute('data-initial-render-ms', state.initialRenderMs.toFixed(1));
    }
    if (state.detailMarketId) refreshDetail(true);
    if (state.modalMarket) {
      const updated = state.markets.find(function (m) { return m.id === state.modalMarket.id; });
      if (updated) {
        state.modalMarket = updated;
        if (!(updated.status === 'OPEN' && updated.accepting_bets && remainingMs(updated) > 0)) {
          closeBetModal();
          showToast('Market is no longer accepting bets.');
        } else {
          setText(els.modalMarketSummary, modalMarketSummaryText(updated));
        }
      }
    }
  }

  async function refreshMarkets() {
    if (state.pollInFlight) {
      state.refreshQueued = true;
      return;
    }
    state.pollInFlight = true;
    try {
      const data = await apiFetch('/api/markets');
      applyMarketsPayload(data);
    } catch (err) {
      if (els.marketsStatus) {
        els.marketsStatus.textContent = 'Could not load markets: ' + err.message + ' Retrying every 5 seconds.';
      }
    } finally {
      state.pollInFlight = false;
      if (state.refreshQueued) {
        state.refreshQueued = false;
        refreshMarkets();
      }
    }
  }

  // ---------------------------------------------------------------------------
  // Market detail drawer (recent anonymous bets)
  // ---------------------------------------------------------------------------

  function renderDetail(data) {
    const market = data.market;
    setText(els.detailTitle, market.question);
    clear(els.detailSummary);
    if (market.description) els.detailSummary.appendChild(make('p', 'mb-2', market.description));
    const info = statusInfo(market);
    els.detailSummary.appendChild(make('p', 'mb-1', 'Status: ' + info.label + (market.outcome ? ' · Outcome: ' + market.outcome : '')));
    els.detailSummary.appendChild(make('p', 'mb-1', 'YES ' + formatZec(market.yes_pool_zatoshi) + ' ZEC (' + formatProbability(market.yes_probability_pct) + ', ' + formatMultiplier(market.yes_multiplier) + ') · NO ' + formatZec(market.no_pool_zatoshi) + ' ZEC (' + formatProbability(market.no_probability_pct) + ', ' + formatMultiplier(market.no_multiplier) + ')'));
    els.detailSummary.appendChild(make('p', 'text-xs text-slate-500', 'Market id: ' + market.id));

    clear(els.detailRecentBets);
    const recent = Array.isArray(data.recent_bets) ? data.recent_bets : [];
    if (recent.length === 0) {
      els.detailRecentBets.appendChild(make('li', 'text-slate-500', 'No bets yet.'));
      return;
    }
    recent.forEach(function (entry) {
      const li = make('li', 'flex flex-wrap items-center gap-2 border-b border-slate-800 py-1');
      li.setAttribute('data-side', entry.side);
      li.setAttribute('data-amount-zatoshi', String(entry.amount_zatoshi));
      li.setAttribute('data-created-at', entry.created_at);
      li.appendChild(make('span', 'text-slate-500 text-xs', formatTimestamp(entry.created_at)));
      li.appendChild(make('span', entry.side === 'YES' ? 'text-emerald-300 font-semibold' : 'text-rose-300 font-semibold', entry.side));
      li.appendChild(make('span', '', formatZec(entry.amount_zatoshi) + ' ZEC'));
      els.detailRecentBets.appendChild(li);
    });
  }

  async function refreshDetail(silent) {
    const marketId = state.detailMarketId;
    if (!marketId) return;
    try {
      const data = await apiFetch('/api/markets/' + encodeURIComponent(marketId));
      if (state.detailMarketId !== marketId) return;
      renderDetail(data);
    } catch (err) {
      if (state.detailMarketId !== marketId) return;
      clear(els.detailSummary);
      els.detailSummary.appendChild(make('p', 'error', 'Could not load market detail: ' + err.message));
      if (!silent) setText(els.detailTitle, 'Market detail');
    }
  }

  function openMarketDetail(marketId) {
    state.detailMarketId = marketId;
    setHidden(els.marketDetail, false);
    setText(els.detailTitle, 'Loading market…');
    clear(els.detailSummary);
    clear(els.detailRecentBets);
    refreshDetail(false);
    if (els.marketDetail && els.marketDetail.scrollIntoView) {
      try { els.marketDetail.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); } catch (err) { /* ignore */ }
    }
  }

  function closeMarketDetail() {
    state.detailMarketId = null;
    setHidden(els.marketDetail, true);
    setText(els.detailTitle, 'Market');
    clear(els.detailSummary);
    clear(els.detailRecentBets);
  }

  // ---------------------------------------------------------------------------
  // Place Bet modal
  // ---------------------------------------------------------------------------

  function modalMarketSummaryText(market) {
    return market.question + ' · Total pool ' + formatZec(market.total_pool_zatoshi) + ' ZEC · YES ' +
      formatProbability(market.yes_probability_pct) + ' / NO ' + formatProbability(market.no_probability_pct) +
      '. Side is required; amount is optional.';
  }

  function resetModalArtifacts() {
    state.modalArtifacts = null;
    setHidden(els.betArtifacts, true);
    setText(els.shieldedAddressOutput, '');
    setText(els.memoOutput, '');
    clear(els.qrOutput);
    setHidden(els.qrError, true);
    setText(els.qrError, '');
    setHidden(els.modalSimulatorArea, true);
    setText(els.modalSimulateHint, '');
    setText(els.modalStatus, '');
    setText(els.copyAddressBtn, 'Copy address');
    setText(els.copyMemoBtn, 'Copy memo');
    els.modalSimulateBtn.disabled = true;
  }

  function openBetModal(market) {
    if (!market || market.status !== 'OPEN' || market.accepting_bets !== true || remainingMs(market) <= 0) {
      showToast('Market is not accepting bets.');
      return;
    }
    state.modalMarket = market;
    state.selectedSide = null;
    state.simBusy = false;
    els.betForm.reset();
    els.sideYes.setAttribute('aria-pressed', 'false');
    els.sideNo.setAttribute('aria-pressed', 'false');
    showModalError('');
    resetModalArtifacts();
    setText(els.modalMarketSummary, modalMarketSummaryText(market));
    setHidden(els.placeBetModal, false);
    document.body.classList.add('modal-open');
    updateBetPreview(false);
    try { (els.sideYes || els.modalClose).focus(); } catch (err) { /* ignore */ }
  }

  function closeBetModal() {
    if (!els.placeBetModal) return;
    setHidden(els.placeBetModal, true);
    document.body.classList.remove('modal-open');
    state.modalMarket = null;
    state.selectedSide = null;
    state.simBusy = false;
    if (els.betForm) els.betForm.reset();
    if (els.sideYes) els.sideYes.setAttribute('aria-pressed', 'false');
    if (els.sideNo) els.sideNo.setAttribute('aria-pressed', 'false');
    showModalError('');
    resetModalArtifacts();
  }

  function computeBetInputs(showErrors) {
    const side = state.selectedSide;
    const rawAddress = els.payoutAddress.value || '';
    const payout = rawAddress.trim();
    const amountRaw = (els.betAmount.value || '').trim();
    const payoutValid = validateShieldedAddress(payout);
    const amountParsed = amountRaw === ''
      ? { valid: true, empty: true, zats: null, zatsBig: null }
      : parseZecToZats(amountRaw);
    const sideValid = side === 'YES' || side === 'NO';
    const errors = [];
    if (!sideValid) errors.push('Select YES or NO.');
    if (!payoutValid) errors.push(payout ? 'Enter a valid testnet shielded unified address (utest1...).' : 'Enter your Zcash payout address.');
    if (!amountParsed.valid) errors.push(amountParsed.error);
    const touched = Boolean(side) || rawAddress.length > 0 || amountRaw.length > 0;
    if (errors.length > 0 && (showErrors || touched)) showModalError(errors[0]);
    else showModalError('');
    return {
      side: sideValid ? side : null,
      payout: payout,
      payoutValid: payoutValid,
      amountRaw: amountRaw,
      amountEmpty: amountRaw === '',
      amountValid: amountParsed.valid,
      amountZats: amountParsed.valid && !amountParsed.empty ? amountParsed.zats : null,
      ready: sideValid && payoutValid && amountParsed.valid,
      errors: errors,
    };
  }

  function updateSimulatorButton(inputs) {
    if (!els.modalSimulatorArea) return;
    const simOn = simulatorAvailable();
    if (!simOn || !state.modalMarket || !inputs || !inputs.ready) {
      setHidden(els.modalSimulatorArea, true);
      els.modalSimulateBtn.disabled = true;
      return;
    }
    setHidden(els.modalSimulatorArea, false);
    const canSim = !state.simBusy && inputs.amountZats !== null && inputs.amountZats > 0;
    els.modalSimulateBtn.disabled = !canSim;
    els.modalSimulateBtn.textContent = state.simBusy ? 'Simulating…' : 'Simulate this bet';
    if (inputs.amountEmpty) setText(els.modalSimulateHint, 'Enter a positive ZEC amount to enable simulation.');
    else if (!canSim) setText(els.modalSimulateHint, 'Simulation requires a positive amount.');
    else setText(els.modalSimulateHint, 'Demo only: calls POST /api/dev/simulate-bet with a synthetic deposit. Real mode hides this control.');
  }

  function updateBetPreview(showErrors) {
    if (!state.modalMarket) return;
    const inputs = computeBetInputs(Boolean(showErrors));
    if (!inputs.ready) {
      resetModalArtifacts();
      updateSimulatorButton(inputs);
      return;
    }
    const memo = buildMemo(state.modalMarket.id, inputs.side, inputs.payout);
    const uri = buildZip321Uri(
      state.modalMarket.shielded_address,
      memo,
      inputs.amountEmpty ? '' : inputs.amountRaw
    );
    state.modalArtifacts = {
      side: inputs.side,
      payout: inputs.payout,
      amountRaw: inputs.amountRaw,
      amountZats: inputs.amountZats,
      memo: memo,
      uri: uri,
    };
    setHidden(els.betArtifacts, false);
    setText(els.shieldedAddressOutput, state.modalMarket.shielded_address);
    setText(els.memoOutput, memo);
    renderQr(uri);
    updateSimulatorButton(inputs);
  }

  function renderQr(uri) {
    clear(els.qrOutput);
    setHidden(els.qrError, true);
    setText(els.qrError, '');
    try {
      if (!window.ZPredictQR || typeof window.ZPredictQR.toSvg !== 'function') {
        throw new Error('QR encoder unavailable');
      }
      const svgText = window.ZPredictQR.toSvg(uri, { errorCorrectionLevel: 'M', margin: 4, scale: 6 });
      if (typeof svgText !== 'string' || svgText.indexOf('<svg') !== 0) {
        throw new Error('QR encoder returned invalid SVG');
      }
      // Locally generated markup from our own numeric QR encoder (no user text is interpolated).
      els.qrOutput.innerHTML = svgText;
    } catch (err) {
      els.qrError.textContent = 'Could not generate the QR code. The copyable address and memo above still work.';
      els.qrError.hidden = false;
    }
  }

  async function copyText(text) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch (err) { /* fall through to legacy path */ }
    }
    try {
      const area = document.createElement('textarea');
      area.value = text;
      area.setAttribute('readonly', '');
      area.style.position = 'fixed';
      area.style.top = '-1000px';
      area.style.opacity = '0';
      document.body.appendChild(area);
      area.select();
      const ok = document.execCommand('copy');
      document.body.removeChild(area);
      return ok;
    } catch (err) {
      return false;
    }
  }

  async function handleCopy(kind) {
    if (!state.modalMarket || !state.modalArtifacts) return;
    const text = kind === 'address' ? state.modalMarket.shielded_address : state.modalArtifacts.memo;
    const button = kind === 'address' ? els.copyAddressBtn : els.copyMemoBtn;
    const original = kind === 'address' ? 'Copy address' : 'Copy memo';
    const ok = await copyText(text);
    if (ok) {
      setText(els.modalStatus, kind === 'address' ? 'Address copied.' : 'Memo copied.');
      els.modalStatus.className = 'text-sm success';
      button.textContent = 'Copied!';
      setTimeout(function () { if (button) button.textContent = original; }, 1500);
    } else {
      setText(els.modalStatus, 'Copy failed — select the text and copy it manually.');
      els.modalStatus.className = 'text-sm error';
    }
  }

  async function handleModalSimulate() {
    if (!state.modalMarket || !state.modalArtifacts || !simulatorAvailable() || state.simBusy) return;
    const inputs = computeBetInputs(true);
    if (inputs.amountEmpty) {
      showModalError('Enter a positive ZEC amount to simulate this bet.');
      updateSimulatorButton(inputs);
      return;
    }
    if (!inputs.ready || inputs.amountZats === null) return;
    const art = state.modalArtifacts;
    const marketId = state.modalMarket.id;
    state.simBusy = true;
    updateSimulatorButton(inputs);
    setText(els.modalStatus, 'Simulating bet…');
    els.modalStatus.className = 'text-sm text-slate-400';
    try {
      await apiFetch('/api/dev/simulate-bet', {
        method: 'POST',
        body: {
          market_id: marketId,
          side: art.side,
          amount_zatoshi: art.amountZats,
          payout_addr: art.payout,
        },
      });
      const side = art.side;
      closeBetModal();
      showToast('Simulated ' + side + ' bet accepted for ' + marketId + '.');
      await refreshMarkets();
      if (state.detailMarketId) await refreshDetail(true);
    } catch (err) {
      state.simBusy = false;
      setText(els.modalStatus, '');
      showModalError('Simulation failed: ' + err.message);
      const latestInputs = computeBetInputs(false);
      updateSimulatorButton(latestInputs);
    }
  }

  // ---------------------------------------------------------------------------
  // Admin / Demo panel
  // ---------------------------------------------------------------------------

  function renderAdminMarkets() {
    if (!els.adminMarkets) return;
    clear(els.adminMarkets);
    if (state.markets.length === 0) {
      els.adminMarkets.appendChild(make('p', 'text-sm text-slate-500', 'No markets loaded.'));
      return;
    }
    state.markets.forEach(function (market) {
      const card = make('div', 'admin-card');
      const head = make('div', 'flex flex-wrap items-start justify-between gap-2');
      const titleWrap = make('div');
      titleWrap.appendChild(make('h4', 'font-semibold', market.question));
      titleWrap.appendChild(make('p', 'text-xs text-slate-500 mono', market.id));
      head.appendChild(titleWrap);
      const info = statusInfo(market);
      head.appendChild(make('span', 'text-xs font-semibold px-2 py-1 rounded-full border ' + info.cls, info.label));
      card.appendChild(head);

      card.appendChild(make('p', 'text-sm text-slate-300 mt-2', 'YES ' + formatZec(market.yes_pool_zatoshi) + ' ZEC · NO ' + formatZec(market.no_pool_zatoshi) + ' ZEC · Total ' + formatZec(market.total_pool_zatoshi) + ' ZEC'));

      if (market.status === 'OPEN') {
        const actions = make('div', 'flex flex-wrap gap-2 mt-3');
        ['YES', 'NO'].forEach(function (outcome) {
          const btn = make('button', 'text-sm', 'Resolve ' + outcome);
          btn.type = 'button';
          btn.setAttribute('data-action', 'resolve');
          btn.setAttribute('data-market-id', market.id);
          btn.setAttribute('data-outcome', outcome);
          btn.addEventListener('click', function () { resolveMarketAction(market, outcome, btn); });
          actions.appendChild(btn);
        });
        card.appendChild(actions);
      } else {
        const summary = make('p', 'text-xs text-slate-400 mt-2 break-any', summaryNodeText(market.id));
        summary.setAttribute('data-admin-summary-for', market.id);
        summary.setAttribute('data-summary-for', market.id);
        card.appendChild(summary);
        const actions = make('div', 'flex flex-wrap gap-2 mt-3');
        const queueBtn = make('button', 'text-sm', 'View payout queue');
        queueBtn.type = 'button';
        queueBtn.setAttribute('data-action', 'view-queue');
        queueBtn.setAttribute('data-market-id', market.id);
        queueBtn.addEventListener('click', function () { loadAdminQueue(market.id); });
        actions.appendChild(queueBtn);
        const detailBtn = make('button', 'text-sm', 'Public activity');
        detailBtn.type = 'button';
        detailBtn.addEventListener('click', function () { openMarketDetail(market.id); });
        actions.appendChild(detailBtn);
        card.appendChild(actions);
      }
      els.adminMarkets.appendChild(card);
    });
  }

  async function resolveMarketAction(market, outcome, button) {
    if (!state.adminToken) {
      setAdminStatus('Enter the admin token first.', 'error');
      return;
    }
    const message = 'Resolve "' + market.question + '" as ' + outcome + '?\n\nTotal pool: ' +
      formatZec(market.total_pool_zatoshi) + ' ZEC\nThis action cannot be undone.';
    if (!window.confirm(message)) return;
    if (button) button.disabled = true;
    setAdminStatus('Resolving ' + market.id + ' as ' + outcome + '…', 'muted');
    try {
      const result = await apiFetch('/api/markets/' + encodeURIComponent(market.id) + '/resolve', {
        method: 'POST',
        headers: { 'X-Admin-Token': state.adminToken },
        body: { outcome: outcome },
      });
      state.summaries.delete(market.id);
      setAdminStatus('Resolved ' + market.id + ' as ' + outcome + '.', 'success');
      await refreshMarkets();
      const resolutionSummary = result && result.payout_summary ? summaryText(result.payout_summary) : '';
      showToast('Resolved ' + market.id + ' as ' + outcome + '. ' + resolutionSummary);
      if (state.adminQueueMarketId === market.id) await loadAdminQueue(market.id);
    } catch (err) {
      if (err.status === 401) {
        setAdminStatus('Invalid admin token (401).', 'error');
        if (button) button.disabled = false;
      } else if (err.status === 409) {
        setAdminStatus('Already resolved — refreshing.', 'muted');
        await refreshMarkets();
      } else {
        setAdminStatus('Resolve failed: ' + err.message, 'error');
        if (button) button.disabled = false;
      }
    }
  }

  function renderAdminQueue(data) {
    setHidden(els.adminPayoutQueue, false);
    setText(els.adminQueueTitle, 'Payout queue — ' + data.market_id);
    setText(els.adminQueueMeta, 'Status ' + data.status + (data.outcome ? ' (' + data.outcome + ')' : '') +
      ' · distribution ' + data.distribution_mode + ' · backend ' + data.backend_status + ' · ' + summaryText(data.payout_summary));
    clear(els.adminQueueContent);
    const payouts = Array.isArray(data.payouts) ? data.payouts : [];
    if (payouts.length === 0) {
      els.adminQueueContent.appendChild(make('p', 'text-slate-400', 'No payout jobs were created for this market.'));
      return;
    }
    const table = make('table', 'text-xs');
    const thead = make('thead');
    const headRow = make('tr');
    ['Payout address', 'Amount (ZEC)', 'Status', 'Payout tx', 'Created', 'Settled'].forEach(function (label) {
      headRow.appendChild(make('th', '', label));
    });
    thead.appendChild(headRow);
    table.appendChild(thead);
    const tbody = make('tbody');
    payouts.forEach(function (payout) {
      const tr = make('tr');
      tr.setAttribute('data-payout-addr', payout.payout_addr);
      const addr = make('td', 'mono', payout.payout_addr);
      const amount = make('td', '', formatZec(payout.amount_zatoshi));
      const status = make('td', '', payout.status);
      const tx = make('td', 'mono', payout.payout_txid || '—');
      const created = make('td', '', formatTimestamp(payout.created_at));
      const settled = make('td', '', payout.settled_at ? formatTimestamp(payout.settled_at) : '—');
      [addr, amount, status, tx, created, settled].forEach(function (td) { tr.appendChild(td); });
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    els.adminQueueContent.appendChild(table);
  }

  function closeAdminQueue() {
    state.adminQueueMarketId = null;
    setHidden(els.adminPayoutQueue, true);
    setText(els.adminQueueTitle, 'Payout queue');
    setText(els.adminQueueMeta, '');
    clear(els.adminQueueContent);
  }

  async function loadAdminQueue(marketId) {
    if (!state.adminToken) {
      setAdminStatus('Enter the admin token first.', 'error');
      return;
    }
    setAdminStatus('Loading payout queue for ' + marketId + '…', 'muted');
    try {
      const data = await apiFetch('/api/admin/markets/' + encodeURIComponent(marketId) + '/payouts', {
        headers: { 'X-Admin-Token': state.adminToken },
      });
      state.adminQueueMarketId = marketId;
      renderAdminQueue(data);
      setAdminStatus('Payout queue loaded for ' + marketId + '.', 'success');
    } catch (err) {
      state.adminQueueMarketId = null;
      setHidden(els.adminPayoutQueue, true);
      clear(els.adminQueueContent);
      if (err.status === 401) setAdminStatus('Invalid admin token (401).', 'error');
      else setAdminStatus('Payout queue unavailable: ' + err.message, 'error');
    }
  }

  function populateQuickMarkets() {
    if (!els.quickMarket) return;
    const previous = els.quickMarket.value;
    const open = state.markets.filter(function (m) { return m.status === 'OPEN' && m.accepting_bets === true && remainingMs(m) > 0; });
    clear(els.quickMarket);
    if (open.length === 0) {
      const option = make('option', '', 'No open accepting markets');
      option.value = '';
      els.quickMarket.appendChild(option);
      els.quickMarket.disabled = true;
      if (els.quickSimulateBtn) els.quickSimulateBtn.disabled = true;
      return;
    }
    els.quickMarket.disabled = false;
    open.forEach(function (market) {
      const option = make('option', '', market.question + ' (' + market.id + ')');
      option.value = market.id;
      els.quickMarket.appendChild(option);
    });
    if (open.some(function (m) { return m.id === previous; })) els.quickMarket.value = previous;
    if (els.quickSimulateBtn) els.quickSimulateBtn.disabled = false;
  }

  async function handleQuickSimulate(event) {
    event.preventDefault();
    showQuickError('');
    setStatusClass(els.quickSimulateResult, 'muted');
    setText(els.quickSimulateResult, '');
    if (!simulatorAvailable()) {
      showQuickError('Simulator is disabled (ENABLE_SIMULATOR=false or real mode).');
      return;
    }
    const marketId = els.quickMarket.value;
    const side = els.quickSide.value;
    const amount = parseZecToZats(els.quickAmount.value);
    const payout = (els.quickPayoutAddress.value || '').trim();
    if (!marketId) { showQuickError('Select an open accepting market.'); return; }
    if (side !== 'YES' && side !== 'NO') { showQuickError('Select YES or NO.'); return; }
    if (!amount.valid) { showQuickError(amount.error || 'Enter a positive ZEC amount.'); return; }
    if (!validateShieldedAddress(payout)) { showQuickError('Enter a valid testnet shielded unified address (utest1...).'); return; }
    els.quickSimulateBtn.disabled = true;
    setText(els.quickSimulateResult, 'Submitting simulated bet…');
    try {
      await apiFetch('/api/dev/simulate-bet', {
        method: 'POST',
        body: { market_id: marketId, side: side, amount_zatoshi: amount.zats, payout_addr: payout },
      });
      setStatusClass(els.quickSimulateResult, 'success');
      els.quickSimulateResult.textContent = 'Accepted simulated ' + side + ' bet for ' + marketId + '.';
      els.quickAmount.value = '';
      els.quickPayoutAddress.value = '';
      await refreshMarkets();
      if (state.detailMarketId) await refreshDetail(true);
    } catch (err) {
      showQuickError('Simulation failed: ' + err.message);
      setStatusClass(els.quickSimulateResult, 'muted');
      setText(els.quickSimulateResult, '');
    } finally {
      els.quickSimulateBtn.disabled = !simulatorAvailable() || !els.quickMarket.value;
    }
  }

  async function handleCreateMarket(event) {
    event.preventDefault();
    showCreateError('');
    setStatusClass(els.createMarketResult, 'muted');
    setText(els.createMarketResult, '');
    if (!state.adminToken) {
      showCreateError('Enter the admin token first.');
      return;
    }
    const payload = {
      id: (els.createMarketId.value || '').trim(),
      question: (els.createMarketQuestion.value || '').trim(),
      description: (els.createMarketDescription.value || '').trim(),
      closes_at: (els.createMarketClosesAt.value || '').trim(),
    };
    const address = (els.createMarketAddress.value || '').trim();
    if (address) payload.shielded_address = address;
    els.createMarketBtn.disabled = true;
    setText(els.createMarketResult, 'Creating market…');
    try {
      const data = await apiFetch('/api/markets', {
        method: 'POST',
        headers: { 'X-Admin-Token': state.adminToken },
        body: payload,
      });
      els.createMarketForm.reset();
      setStatusClass(els.createMarketResult, 'success');
      els.createMarketResult.textContent = 'Created ' + data.market.id + '.';
      setAdminStatus('Created market ' + data.market.id + '.', 'success');
      await refreshMarkets();
    } catch (err) {
      els.createMarketResult.textContent = '';
      if (err.status === 401) showCreateError('Invalid admin token (401).');
      else if (err.status === 409) showCreateError('Market already exists.');
      else if (err.status === 422) showCreateError('Invalid market input. Check the lowercase slug, question, and future UTC closes_at.');
      else showCreateError('Create failed: ' + err.message);
    } finally {
      els.createMarketBtn.disabled = false;
    }
  }

  // ---------------------------------------------------------------------------
  // Events and boot
  // ---------------------------------------------------------------------------

  function cacheElements() {
    els = {
      modeBadge: document.getElementById('mode-badge'),
      marketsStatus: document.getElementById('markets-status'),
      marketsGrid: document.getElementById('markets-grid'),
      filterAll: document.getElementById('filter-all'),
      filterActive: document.getElementById('filter-active'),
      filterResolved: document.getElementById('filter-resolved'),
      marketDetail: document.getElementById('market-detail'),
      detailTitle: document.getElementById('detail-title'),
      detailSummary: document.getElementById('detail-summary'),
      detailRecentBets: document.getElementById('detail-recent-bets'),
      detailClose: document.getElementById('detail-close'),
      adminPanel: document.getElementById('admin-demo-panel'),
      adminToken: document.getElementById('admin-token'),
      adminLoadBtn: document.getElementById('admin-load-btn'),
      adminStatus: document.getElementById('admin-status'),
      quickSimulateSection: document.getElementById('quick-simulate-section'),
      quickSimulateForm: document.getElementById('quick-simulate-form'),
      quickMarket: document.getElementById('quick-market'),
      quickSide: document.getElementById('quick-side'),
      quickAmount: document.getElementById('quick-amount'),
      quickPayoutAddress: document.getElementById('quick-payout-address'),
      quickSimulateBtn: document.getElementById('quick-simulate-btn'),
      quickSimulateError: document.getElementById('quick-simulate-error'),
      quickSimulateResult: document.getElementById('quick-simulate-result'),
      simulatorOffNote: document.getElementById('simulator-off-note'),
      createMarketForm: document.getElementById('create-market-form'),
      createMarketId: document.getElementById('create-market-id'),
      createMarketQuestion: document.getElementById('create-market-question'),
      createMarketDescription: document.getElementById('create-market-description'),
      createMarketClosesAt: document.getElementById('create-market-closes-at'),
      createMarketAddress: document.getElementById('create-market-address'),
      createMarketBtn: document.getElementById('create-market-btn'),
      createMarketError: document.getElementById('create-market-error'),
      createMarketResult: document.getElementById('create-market-result'),
      adminMarkets: document.getElementById('admin-markets'),
      adminPayoutQueue: document.getElementById('admin-payout-queue'),
      adminQueueTitle: document.getElementById('admin-queue-title'),
      adminQueueMeta: document.getElementById('admin-queue-meta'),
      adminQueueContent: document.getElementById('admin-queue-content'),
      adminQueueClose: document.getElementById('admin-queue-close'),
      placeBetModal: document.getElementById('place-bet-modal'),
      modalBackdrop: document.getElementById('modal-backdrop'),
      modalClose: document.getElementById('modal-close'),
      modalMarketSummary: document.getElementById('modal-market-summary'),
      betForm: document.getElementById('bet-form'),
      sideYes: document.getElementById('side-yes'),
      sideNo: document.getElementById('side-no'),
      payoutAddress: document.getElementById('payout-address'),
      betAmount: document.getElementById('bet-amount'),
      modalError: document.getElementById('modal-error'),
      betArtifacts: document.getElementById('bet-artifacts'),
      shieldedAddressOutput: document.getElementById('shielded-address-output'),
      copyAddressBtn: document.getElementById('copy-address-btn'),
      memoOutput: document.getElementById('memo-output'),
      copyMemoBtn: document.getElementById('copy-memo-btn'),
      qrOutput: document.getElementById('qr-output'),
      qrError: document.getElementById('qr-error'),
      modalSimulatorArea: document.getElementById('modal-simulator-area'),
      modalSimulateBtn: document.getElementById('modal-simulate-btn'),
      modalSimulateHint: document.getElementById('modal-simulate-hint'),
      modalStatus: document.getElementById('modal-status'),
      toast: document.getElementById('toast'),
    };
  }

  function bindEvents() {
    els.filterAll.addEventListener('click', function () { setFilter('all'); });
    els.filterActive.addEventListener('click', function () { setFilter('active'); });
    els.filterResolved.addEventListener('click', function () { setFilter('resolved'); });
    els.detailClose.addEventListener('click', closeMarketDetail);

    els.adminToken.addEventListener('input', function () {
      state.adminToken = (els.adminToken.value || '').trim();
    });
    els.adminLoadBtn.addEventListener('click', async function () {
      state.adminToken = (els.adminToken.value || '').trim();
      if (!state.adminToken) {
        setAdminStatus('Enter the admin token first.', 'error');
        return;
      }
      setAdminStatus('Admin token loaded in memory for this tab.', 'success');
      await refreshMarkets();
    });
    els.quickSimulateForm.addEventListener('submit', handleQuickSimulate);
    els.createMarketForm.addEventListener('submit', handleCreateMarket);
    els.adminQueueClose.addEventListener('click', closeAdminQueue);

    els.sideYes.addEventListener('click', function () {
      state.selectedSide = 'YES';
      els.sideYes.setAttribute('aria-pressed', 'true');
      els.sideNo.setAttribute('aria-pressed', 'false');
      updateBetPreview(false);
    });
    els.sideNo.addEventListener('click', function () {
      state.selectedSide = 'NO';
      els.sideNo.setAttribute('aria-pressed', 'true');
      els.sideYes.setAttribute('aria-pressed', 'false');
      updateBetPreview(false);
    });
    els.payoutAddress.addEventListener('input', function () { updateBetPreview(false); });
    els.betAmount.addEventListener('input', function () { updateBetPreview(false); });
    els.betForm.addEventListener('submit', function (event) { event.preventDefault(); });
    els.modalClose.addEventListener('click', closeBetModal);
    els.modalBackdrop.addEventListener('click', closeBetModal);
    els.copyAddressBtn.addEventListener('click', function () { handleCopy('address'); });
    els.copyMemoBtn.addEventListener('click', function () { handleCopy('memo'); });
    els.modalSimulateBtn.addEventListener('click', handleModalSimulate);

    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape' && els.placeBetModal && !els.placeBetModal.hidden) {
        closeBetModal();
      }
    });
    document.addEventListener('visibilitychange', function () {
      if (!document.hidden) refreshMarkets();
    });
  }

  function announceInitialMode() {
    applyModeUI();
    if (els.adminPanel) {
      if (window.location.pathname === '/admin' || window.location.pathname.indexOf('/admin/') === 0) {
        els.adminPanel.open = true;
        document.title = 'Z-Predict — Admin / Demo';
      } else {
        els.adminPanel.open = false;
      }
    }
  }

  async function init() {
    cacheElements();
    if (!els.marketsGrid || !els.placeBetModal) return;
    announceInitialMode();
    bindEvents();
    await refreshMarkets();
    state.pollTimer = setInterval(function () {
      if (!document.hidden) refreshMarkets();
    }, POLL_MS);
    state.countdownTimer = setInterval(updateCountdowns, 1000);
  }

  // Public, non-sensitive test/debug surface used by browser timing checks.
  window.ZPredictApp = {
    formatZec: formatZec,
    parseZecToZats: parseZecToZats,
    validateShieldedAddress: validateShieldedAddress,
    utf8ToBase64Url: utf8ToBase64Url,
    buildMemo: buildMemo,
    buildZip321Uri: buildZip321Uri,
    getTiming: function () {
      return {
        initialRenderMs: state.initialRenderMs,
        mode: state.mode,
        simulatorEnabled: state.simulatorEnabled,
        markets: state.markets.length,
      };
    },
    getViewState: function () {
      return {
        mode: state.mode,
        simulatorEnabled: state.simulatorEnabled,
        filter: state.filter,
        markets: state.markets.length,
        detailMarketId: state.detailMarketId,
        modalOpen: Boolean(els.placeBetModal && !els.placeBetModal.hidden),
        adminPanelOpen: Boolean(els.adminPanel && els.adminPanel.open),
        adminQueueMarketId: state.adminQueueMarketId,
      };
    },
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
