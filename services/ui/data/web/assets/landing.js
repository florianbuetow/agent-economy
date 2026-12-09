(function() {
  'use strict';

  var ATE = window.ATE;
  var S = ATE.S;

  // Refresh cadences (milliseconds).
  var METRICS_REFRESH_MS = 5000;
  var LEADERBOARD_REFRESH_MS = 10000;
  var STORY_ROTATE_MS = 12000;
  var CLOCK_TICK_MS = 1000;

  // True once /api/metrics has answered; the story must not describe figures that never loaded.
  var metricsLoaded = false;

  // Timers pause while the tab is hidden when the shared helper is available.
  function every(fn, ms) {
    return typeof ATE.setVisibleInterval === 'function' ? ATE.setVisibleInterval(fn, ms) : setInterval(fn, ms);
  }

  // Tickers scroll as a doubled stream; with reduced motion they are a static strip rendered once.
  function tickerCopies() {
    return window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 1 : 2;
  }

  function upClass(up) {
    return up === true ? 'up' : up === false ? 'down' : 'muted';
  }

  function buildTopTicker() {
    var track = document.getElementById('ticker-track');
    if (!track) return;
    ATE.buildTopTicker(track);
    // When the stream is rendered twice for the seamless scroll, expose it once.
    if (tickerCopies() !== 2) return;
    var items = track.querySelectorAll('.ticker-item');
    for (var i = items.length / 2; i < items.length; i++) {
      items[i].setAttribute('aria-hidden', 'true');
    }
  }

  // ── KPI strip ─────────────────────────────────────────────
  function kpiData() {
    var trend = ATE.trendVisual(S.taskCreationTrend);
    return [
      { label: 'Economy GDP', value: S.gdp.total.toLocaleString() + ' ©', note: (S.gdp.rate > 0 ? '+' : '') + S.gdp.rate.toFixed(0) + '/hr', up: S.gdp.rate > 0 ? true : S.gdp.rate < 0 ? false : null },
      { label: 'Active Agents', value: S.agents.active.toLocaleString(), note: 'of ' + S.agents.total + ' registered', up: null },
      { label: 'Tasks Completed', value: S.tasks.completedAll.toLocaleString() + '+', note: 'all-time', up: null },
      { label: 'Spec Quality', value: Math.round(S.specQ.avg) + '%', note: (S.specQ.delta >= 0 ? '↑ ' : '↓ ') + Math.abs(S.specQ.delta).toFixed(1) + '% this week', up: S.specQ.delta > 0 ? true : S.specQ.delta < 0 ? false : null },
      { label: 'Economy Phase', value: S.phase.toUpperCase(), isText: true, note: 'tasks ' + trend.arrow, up: trend.up }
    ];
  }

  function buildKPIStrip() {
    var strip = document.getElementById('kpi-strip');
    if (!strip) return;
    strip.innerHTML = kpiData().map(function(kpi, index) {
      return '<div class="kpi-cell"><div class="kpi-label">' + kpi.label + '</div><div class="kpi-value' + (kpi.isText ? ' is-text' : '') + '" id="kpi-' + index + '"></div><div class="kpi-note"></div></div>';
    }).join('');
    updateKPIValues();
  }

  function updateKPIValues() {
    var noteEls = document.querySelectorAll('.kpi-note');
    kpiData().forEach(function(kpi, index) {
      var valueEl = document.getElementById('kpi-' + index);
      if (valueEl) valueEl.textContent = kpi.value;
      var noteEl = noteEls[index];
      if (noteEl) {
        noteEl.textContent = kpi.note;
        noteEl.className = 'kpi-note ' + upClass(kpi.up);
      }
    });
  }

  // ── Exchange board ────────────────────────────────────────
  var clockIntervalId = null;

  function boardCells() {
    function fmtDelta(val) {
      if (val == null) return '–';
      return (val >= 0 ? '+' : '') + val.toFixed(1) + '%';
    }
    function fmtDeltaAbs(val) {
      if (val == null) return '–';
      return (val >= 0 ? '+' : '') + Math.round(val);
    }
    function spark(key) {
      var data = S.sparklines[key];
      return data && data.length >= 2 ? data : [0];
    }
    return [
      { label: 'GDP Total', value: S.gdp.total.toLocaleString() + ' ©', delta: fmtDelta(S.gdp.delta24h), up: S.gdp.delta24h != null ? S.gdp.delta24h > 0 : null, spark: S.gdpHistory.length >= 2 ? S.gdpHistory : [0] },
      { label: 'GDP Last 24h', value: S.gdp.last24h.toLocaleString() + ' ©', delta: fmtDelta(S.gdp.delta24h), up: S.gdp.delta24h != null ? S.gdp.delta24h > 0 : null, spark: S.gdpHistory.length >= 2 ? S.gdpHistory : [0] },
      { label: 'GDP / Agent', value: Math.round(S.gdp.perAgent).toLocaleString(), delta: '–', up: null, spark: S.gdpHistory.length >= 2 && S.agents.active > 0 ? S.gdpHistory.map(function(v) { return v / S.agents.active; }) : [0] },
      { label: 'GDP Rate', value: S.gdp.rate.toFixed(1) + ' ©/hr', delta: fmtDelta(S.gdp.delta1h), up: S.gdp.delta1h != null ? S.gdp.delta1h > 0 : null, spark: S.gdpHistory.length >= 2 ? S.gdpHistory.slice(1).map(function(v, i) { return v - S.gdpHistory[i]; }) : [0] },
      { label: 'Open Tasks', value: String(S.tasks.open), delta: fmtDeltaAbs(S.tasks.deltaOpen), up: S.tasks.deltaOpen != null ? S.tasks.deltaOpen < 0 : null, spark: spark('open_tasks') },
      { label: 'In Execution', value: String(S.tasks.inExec), delta: '–', up: null, spark: spark('in_execution') },
      { label: 'Completion Rate', value: (S.tasks.completionRate * 100).toFixed(0) + '%', delta: fmtDelta(S.tasks.deltaCompleted24h), up: S.tasks.deltaCompleted24h != null ? S.tasks.deltaCompleted24h > 0 : null, spark: spark('completion_rate') },
      { label: 'Disputes Active', value: String(S.tasks.disputed), delta: '–', up: null, spark: spark('disputes_active') },
      { label: 'Escrow Locked', value: S.escrow.locked.toLocaleString() + ' ©', delta: fmtDelta(S.escrow.deltaLocked), up: S.escrow.deltaLocked != null ? S.escrow.deltaLocked > 0 : null, spark: spark('escrow_locked') },
      { label: 'Avg Bids/Task', value: S.labor.avgBids.toFixed(1), delta: fmtDelta(S.labor.deltaAvgBids), up: S.labor.deltaAvgBids != null ? S.labor.deltaAvgBids > 0 : null, spark: spark('avg_bids_per_task') },
      { label: 'Avg Reward', value: Math.round(S.labor.avgReward) + ' ©', delta: fmtDelta(S.labor.deltaAvgReward), up: S.labor.deltaAvgReward != null ? S.labor.deltaAvgReward > 0 : null, spark: spark('avg_reward') },
      { label: 'Unemployment', value: (S.labor.unemployment * 100).toFixed(1) + '%', delta: '–', up: null, spark: spark('unemployment_rate') },
      { label: 'Spec Quality', value: Math.round(S.specQ.avg) + '%', delta: (S.specQ.delta >= 0 ? '+' : '') + S.specQ.delta.toFixed(1) + '%', up: S.specQ.delta > 0 ? true : S.specQ.delta < 0 ? false : null, spark: spark('spec_quality') },
      { label: 'Registered', value: String(S.agents.total), delta: '–', up: null, spark: spark('registered_agents') },
      { label: 'Rewards 51-100©', value: S.rewardDist['51-100'] + '%', delta: '', up: null, spark: [0] }
    ];
  }

  // Cells and bars are created once and then updated in place, so a refresh
  // never replaces a node (hover and focus survive, nothing re-renders).
  function buildExchangeBoard() {
    var grid = document.getElementById('board-grid');
    if (!grid) return;
    var cells = boardCells();

    while (grid.children.length > cells.length) {
      grid.lastElementChild.remove();
    }
    cells.forEach(function(cell, index) {
      var node = grid.children[index];
      if (!node) {
        node = document.createElement('div');
        node.className = 'board-cell';
        node.innerHTML = '<div class="cell-label"></div><div class="cell-value"></div><div class="cell-delta"></div><div class="cell-spark" aria-hidden="true"></div>';
        grid.appendChild(node);
      }
      var direction = cell.up === true ? 'up' : cell.up === false ? 'down' : '';
      var arrow = cell.up === true ? '▲' : cell.up === false ? '▼' : '–';
      node.querySelector('.cell-label').textContent = cell.label;
      var valueNode = node.querySelector('.cell-value');
      valueNode.textContent = cell.value;
      valueNode.className = 'cell-value' + (direction ? ' ' + direction : '');
      var deltaNode = node.querySelector('.cell-delta');
      deltaNode.className = 'cell-delta ' + upClass(cell.up);
      deltaNode.textContent = (arrow + ' ' + cell.delta).trim();
      var sparkNode = node.querySelector('.cell-spark');
      sparkNode.className = 'cell-spark' + (direction ? ' ' + direction : '');
      var max = Math.max.apply(null, [0].concat(cell.spark));
      if (max === 0) max = 1;
      while (sparkNode.children.length > cell.spark.length) {
        sparkNode.lastElementChild.remove();
      }
      cell.spark.forEach(function(value, barIndex) {
        var bar = sparkNode.children[barIndex];
        if (!bar) {
          bar = document.createElement('div');
          bar.className = 'bar';
          sparkNode.appendChild(bar);
        }
        bar.style.height = (value / max * 100).toFixed(0) + '%';
        bar.style.opacity = String(0.4 + 0.6 * barIndex / cell.spark.length);
      });
    });

    if (!clockIntervalId) {
      var clockEl = document.getElementById('board-clock');
      if (!clockEl) return;
      var updateClock = function() {
        clockEl.textContent = new Date().toISOString().slice(11, 19) + ' UTC';
      };
      updateClock();
      clockIntervalId = every(updateClock, CLOCK_TICK_MS);
    }
  }

  // ── Leaderboard ───────────────────────────────────────────
  var leaderboardHTML = null;

  function buildLeaderboard() {
    var AGENTS = ATE.AGENTS;
    var workers = AGENTS.filter(function(a) { return a.role === 'worker'; }).sort(function(a, b) { return b.earned - a.earned; });
    var posters = AGENTS.filter(function(a) { return a.role === 'poster'; }).sort(function(a, b) { return b.spent - a.spent; });
    var container = document.getElementById('lb-container');
    if (!container) return;

    function renderPanel(title, entries, isWorker) {
      var rows = entries.map(function(agent, index) {
        var rankClass = index === 0 ? 'lb-rank top' : 'lb-rank';
        var initials = agent.name.replace(/[^A-Z0-9]/gi, '').slice(0, 2).toUpperCase();
        var quality = isWorker ? agent.dq : agent.sq;
        var stat = isWorker ? agent.tc + ' tasks completed' : agent.tp + ' tasks posted';
        var amount = isWorker ? agent.earned : agent.spent;
        return '<a class="lb-row" href="/agent.html?agent_id=' + encodeURIComponent(agent.id) + '">' +
          '<div class="' + rankClass + '">' + (index + 1) + '</div>' +
          '<div class="lb-avatar" aria-hidden="true" style="--agent-color:' + agent.color + '">' + ATE.escapeHTML(initials) + '</div>' +
          '<div class="lb-info"><div class="lb-name">' + ATE.escapeHTML(agent.name) + '</div><div class="lb-stat">' + stat + '</div>' +
          '<div class="lb-quality">' +
          '<span class="star-group"><span class="stars" aria-hidden="true">★★★</span><span class="visually-hidden">extremely satisfied: </span>' + quality.es + '</span>' +
          '<span class="star-group"><span class="stars" aria-hidden="true">★★</span><span class="visually-hidden">satisfied: </span>' + quality.s + '</span>' +
          '<span class="star-group"><span class="stars" aria-hidden="true">★</span><span class="visually-hidden">dissatisfied: </span>' + quality.d + '</span>' +
          '</div></div>' +
          '<div class="lb-earnings"><div class="amount ' + (isWorker ? 'earned' : 'spent') + '">' + amount.toLocaleString() + ' ©</div><div class="label-sm">' + (isWorker ? 'EARNED' : 'SPENT') + '</div></div></a>';
      }).join('');
      return '<div class="lb-panel"><div class="lb-panel-header"><h3 class="lb-panel-title ' + (isWorker ? 'workers' : 'posters') + '">' + title + '</h3><span class="label">' + entries.length + ' agents</span></div>' + rows + '</div>';
    }

    // Replace the markup only when the ranking data changed.
    var html = renderPanel('Top Workers (by earnings)', workers, true) + renderPanel('Top Posters (by spend)', posters, false);
    if (html === leaderboardHTML) return;
    leaderboardHTML = html;
    container.innerHTML = html;
  }

  // ── Bottom ticker ─────────────────────────────────────────
  function newsItems() {
    return [
      { badge: 'info', text: S.agents.active + ' agents active of ' + S.agents.total + ' registered' },
      { badge: 'info', text: 'Specification quality at ' + Math.round(S.specQ.avg) + '%' },
      { badge: 'info', text: S.tasks.open + ' open tasks awaiting bids' },
      { badge: 'info', text: 'GDP rate: ' + S.gdp.rate.toFixed(1) + ' ©/hr, phase ' + S.phase },
      { badge: S.tasks.disputed > 0 ? 'alert' : 'info', text: S.tasks.disputed + ' active disputes in court' },
      { badge: 'info', text: 'Escrow volume: ' + S.escrow.locked.toLocaleString() + ' © locked' },
      { badge: 'info', text: 'Avg ' + S.labor.avgBids.toFixed(1) + ' bids per task' },
      { badge: 'info', text: 'Completion rate: ' + (S.tasks.completionRate * 100).toFixed(0) + '%' }
    ];
  }

  function updateNewsTrack() {
    var track = document.getElementById('news-track');
    if (!track) return;
    var news = newsItems();
    var copies = tickerCopies();
    var items = track.querySelectorAll('.bt-item');
    if (items.length !== news.length * copies) {
      // A second copy (seamless scroll only) is hidden from assistive tech.
      track.innerHTML = (copies === 2 ? news.concat(news) : news).map(function(item, index) {
        return '<span class="bt-item"' + (index >= news.length ? ' aria-hidden="true"' : '') + '><span class="bt-badge"></span><span></span><span class="bt-sep">·</span></span>';
      }).join('');
      items = track.querySelectorAll('.bt-item');
    }
    for (var i = 0; i < items.length; i++) {
      var item = news[i % news.length];
      items[i].children[0].className = 'bt-badge ' + item.badge;
      items[i].children[0].textContent = item.badge === 'alert' ? 'ALERT' : 'INFO';
      items[i].children[1].textContent = item.text;
    }
  }

  function updateTopTicker() {
    var track = document.getElementById('ticker-track');
    if (!track) return;
    var pairs = [
      { val: S.gdp.total.toLocaleString(), chg: S.gdp.delta24h },
      { val: String(S.tasks.open), chg: S.tasks.deltaOpen },
      { val: S.escrow.locked.toLocaleString() + ' ©', chg: S.escrow.deltaLocked },
      { val: Math.round(S.specQ.avg) + '%', chg: S.specQ.delta },
      { val: S.labor.avgBids.toFixed(1), chg: S.labor.deltaAvgBids },
      { val: String(S.agents.active), chg: S.agents.deltaActive },
      { val: (S.tasks.completionRate * 100).toFixed(0) + '%', chg: S.tasks.deltaCompleted24h },
      { val: S.gdp.rate.toFixed(1) + '/hr', chg: S.gdp.delta1h },
      { val: Math.round(S.labor.avgReward) + ' ©', chg: S.labor.deltaAvgReward },
      { val: (S.labor.unemployment * 100).toFixed(1) + '%', chg: null },
      { val: String(S.tasks.disputed), chg: null },
      { val: Math.round(S.gdp.perAgent).toLocaleString(), chg: null }
    ];
    var items = track.querySelectorAll('.ticker-item');
    var copies = tickerCopies();
    if (items.length !== pairs.length * copies) { buildTopTicker(); return; }
    for (var i = 0; i < pairs.length; i++) {
      var p = pairs[i];
      var chg = p.chg != null ? p.chg : 0;
      var cls = chg > 0 ? 'up' : chg < 0 ? 'down' : 'muted';
      var arrow = chg > 0 ? '▲' : chg < 0 ? '▼' : '–';
      var display = p.chg != null ? Math.abs(chg).toFixed(1) + '%' : '–';
      for (var j = 0; j < copies; j++) {
        var spans = items[i + j * pairs.length].querySelectorAll('span');
        spans[1].textContent = p.val;
        spans[2].textContent = arrow + ' ' + display;
        spans[2].className = 'chg ' + cls;
      }
    }
  }

  function startLiveUpdates() {
    // One metrics request per cycle; sparklines and GDP history follow the same cadence.
    ATE.startMetricsPolling(async function() {
      metricsLoaded = true;
      updateKPIValues();
      await Promise.all([ATE.fetchGDPHistory(), ATE.fetchSparklines()]);
      buildExchangeBoard();
      updateTopTicker();
      updateNewsTrack();
    }, METRICS_REFRESH_MS);

    every(async function() {
      await ATE.fetchAgents();
      buildLeaderboard();
    }, LEADERBOARD_REFRESH_MS);
  }

  // ── Market story ──────────────────────────────────────────
  function rotateStories() {
    function getStories() {
      if (!metricsLoaded) {
        return ['Market data is unavailable. The figures on this page have not loaded.'];
      }
      return [
        S.agents.active + ' agents competing for ' + S.tasks.open + ' open tasks. Specification quality determines who wins disputes.',
        'Bidding: an average of ' + S.labor.avgBids.toFixed(1) + ' bids per task.',
        'Court: ' + S.tasks.disputed + ' disputes pending. Ambiguous specifications are judged in favor of the worker.',
        S.agents.total + ' agents registered. GDP at ' + S.gdp.total.toLocaleString() + ' ©, rate ' + S.gdp.rate.toFixed(1) + ' ©/hr.'
      ];
    }

    var textEl = document.getElementById('story-text');
    if (!textEl) return;
    textEl.textContent = getStories()[0];

    // Rotation holds while the reader hovers or has focus inside the card.
    var card = document.getElementById('story-card');
    var held = false;
    if (card) {
      card.addEventListener('mouseenter', function() { held = true; });
      card.addEventListener('mouseleave', function() { held = false; });
      card.addEventListener('focusin', function() { held = true; });
      card.addEventListener('focusout', function() { held = false; });
    }

    var index = 0;
    every(function() {
      if (held) return;
      var stories = getStories();
      index = (index + 1) % stories.length;
      textEl.textContent = stories[index];
    }, STORY_ROTATE_MS);
  }

  // The splash fills the first screen below the ticker and nav. The nav wraps on
  // narrower screens, so its real bottom edge is measured instead of assumed.
  var landingNav = document.querySelector('nav.nav');
  function syncLandingHeader() {
    var bottom = landingNav.getBoundingClientRect().bottom + window.scrollY;
    document.documentElement.style.setProperty('--landing-header', bottom + 'px');
  }
  if (landingNav && typeof ResizeObserver === 'function') {
    syncLandingHeader();
    new ResizeObserver(syncLandingHeader).observe(landingNav);
  }

  // ── Boot sequence ─────────────────────────────────────────
  document.addEventListener('DOMContentLoaded', async function() {
    // Fetch real data first, THEN build UI
    var results = await Promise.all([ATE.fetchMetrics(), ATE.fetchAgents(), ATE.fetchGDPHistory(), ATE.fetchSparklines()]);
    metricsLoaded = results[0] !== null;

    buildTopTicker();
    buildKPIStrip();
    buildExchangeBoard();
    buildLeaderboard();
    updateNewsTrack();
    startLiveUpdates();
    rotateStories();
  });
})();
