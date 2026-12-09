(function() {
  'use strict';
  var ATE = window.ATE;

  var state = {
    quarter: null // "YYYY-QN"; null until first response tells us the current quarter
  };
  var navigationQueue = Promise.resolve();

  function parseQuarter(label) {
    var m = /^(\d{4})-Q([1-4])$/.exec(label);
    return { year: parseInt(m[1], 10), q: parseInt(m[2], 10) };
  }

  function formatQuarter(year, q) {
    return year + '-Q' + q;
  }

  function shiftQuarter(label, delta) {
    var parsed = parseQuarter(label);
    var total = (parsed.year * 4 + (parsed.q - 1)) + delta;
    var year = Math.floor(total / 4);
    var q = (total % 4) + 1;
    return formatQuarter(year, q);
  }

  // ── Data fetching ────────────────────────────────────────────
  async function fetchQuarterlyReport(quarter) {
    try {
      var url = '/api/quarterly-report' + (quarter ? '?quarter=' + encodeURIComponent(quarter) : '');
      var resp = await fetch(url);
      if (resp.status === 404) {
        // The server resolves "current quarter" even when the request omits
        // it, and reports which quarter it resolved to in details.quarter —
        // use that so an implicit "no data yet" still shows the right label.
        var errorBody = await resp.json().catch(function() { return null; });
        var resolvedQuarter = (errorBody && errorBody.details && errorBody.details.quarter) || quarter;
        return { notFound: true, quarter: resolvedQuarter };
      }
      if (!resp.ok) {
        return null;
      }
      return await resp.json();
    } catch (e) {
      console.warn('[quarterly] fetchQuarterlyReport error:', e.message);
      return null;
    }
  }

  // ── Rendering ────────────────────────────────────────────────
  function deltaSpan(pct) {
    if (pct === null || pct === undefined) return '<span class="metric-delta muted">—</span>';
    var cls = pct > 0 ? 'up' : pct < 0 ? 'down' : 'muted';
    var arrow = pct > 0 ? '↑' : pct < 0 ? '↓' : '–';
    return '<span class="metric-delta ' + cls + '">' + arrow + ' ' + Math.abs(pct).toFixed(1) + '% vs prior</span>';
  }

  function renderNotableTask(label, task) {
    if (!task) {
      return '<div class="notable-row"><span class="nr-title dim">' + label + ': none this quarter</span></div>';
    }
    var meta = task.reward !== null && task.reward !== undefined
      ? task.reward + ' ©'
      : (task.bid_count !== null && task.bid_count !== undefined ? task.bid_count + ' bids' : '');
    return '<a class="notable-row" data-task-id="' + ATE.escapeHTML(task.task_id) + '" href="/task.html?task_id=' + encodeURIComponent(task.task_id) + '">' +
      '<span class="label nr-label">' + label + '</span>' +
      '<span class="nr-title" title="' + ATE.escapeHTML(task.title) + '">' + ATE.escapeHTML(task.title) + '</span>' +
      '<span class="nr-meta">' + meta + '</span>' +
    '</a>';
  }

  function renderAgentList(agents, amountKey, amountLabel) {
    if (!agents.length) {
      return '<div class="notable-empty">No data this quarter.</div>';
    }
    return agents.map(function(a, index) {
      var amount = a[amountKey];
      return '<a class="notable-row" data-agent-id="' + ATE.escapeHTML(a.agent_id) + '" href="/agent.html?agent_id=' + encodeURIComponent(a.agent_id) + '">' +
        '<span class="label nr-rank">' + (index + 1) + '</span>' +
        '<span class="nr-title" title="' + ATE.escapeHTML(a.name) + '">' + ATE.escapeHTML(a.name) + '</span>' +
        '<span class="nr-meta">' + (amount !== null && amount !== undefined ? amount.toLocaleString() + ' ©' : '') + ' ' + amountLabel + '</span>' +
      '</a>';
    }).join('');
  }

  function renderReport(report) {
    var gdp = report.gdp, tasks = report.tasks, labor = report.labor_market;
    var specQ = report.spec_quality, agents = report.agents, notable = report.notable;

    return '<div class="card">' +
        '<div class="card-header"><h2 class="card-label">Period</h2></div>' +
        '<div class="card-body qr-period">' +
          ATE.escapeHTML(report.period.start) + ' → ' + ATE.escapeHTML(report.period.end) +
        '</div>' +
      '</div>' +
      '<div class="card">' +
        '<div class="card-header"><h2 class="card-label"><span aria-hidden="true">💰</span> GDP</h2></div>' +
        '<div class="metric-grid">' +
          '<div class="metric-cell"><div class="metric-value">' + gdp.total.toLocaleString() + ' ©</div><div class="metric-label">Total</div>' + deltaSpan(gdp.delta_pct) + '</div>' +
          '<div class="metric-cell"><div class="metric-value">' + gdp.previous_quarter.toLocaleString() + ' ©</div><div class="metric-label">Previous Quarter</div></div>' +
          '<div class="metric-cell"><div class="metric-value">' + Math.round(gdp.per_agent).toLocaleString() + ' ©</div><div class="metric-label">Per Agent</div></div>' +
          '<div class="metric-cell"><div class="metric-value">' + agents.new_registrations + '</div><div class="metric-label">New Agents</div></div>' +
        '</div>' +
      '</div>' +
      '<div class="card">' +
        '<div class="card-header"><h2 class="card-label"><span aria-hidden="true">📋</span> Tasks &amp; Labor Market</h2></div>' +
        '<div class="metric-grid">' +
          '<div class="metric-cell"><div class="metric-value">' + tasks.posted + '</div><div class="metric-label">Posted</div></div>' +
          '<div class="metric-cell"><div class="metric-value">' + tasks.completed + '</div><div class="metric-label">Completed</div></div>' +
          '<div class="metric-cell"><div class="metric-value">' + tasks.disputed + '</div><div class="metric-label">Disputed</div></div>' +
          '<div class="metric-cell"><div class="metric-value">' + (tasks.completion_rate * 100).toFixed(0) + '%</div><div class="metric-label">Completion Rate</div></div>' +
          '<div class="metric-cell"><div class="metric-value">' + labor.avg_bids_per_task.toFixed(1) + '</div><div class="metric-label">Avg Bids/Task</div></div>' +
          '<div class="metric-cell"><div class="metric-value">' + labor.avg_time_to_acceptance_minutes.toFixed(0) + 'm</div><div class="metric-label">Avg Time to Accept</div></div>' +
          '<div class="metric-cell"><div class="metric-value">' + Math.round(labor.avg_reward).toLocaleString() + ' ©</div><div class="metric-label">Avg Reward</div></div>' +
          '<div class="metric-cell"><div class="metric-value">' + agents.total_at_quarter_end + '</div><div class="metric-label">Agents at Quarter End</div></div>' +
        '</div>' +
      '</div>' +
      '<div class="card">' +
        '<div class="card-header"><h2 class="card-label"><span aria-hidden="true">⭐</span> Specification Quality</h2></div>' +
        '<div class="metric-grid cols-3">' +
          '<div class="metric-cell"><div class="metric-value">' + (specQ.avg_score * 100).toFixed(0) + '%</div><div class="metric-label">Avg Score</div></div>' +
          '<div class="metric-cell"><div class="metric-value">' + (specQ.previous_quarter_avg * 100).toFixed(0) + '%</div><div class="metric-label">Previous Quarter</div></div>' +
          '<div class="metric-cell">' + deltaSpan(specQ.delta_pct) + '<div class="metric-label">Change</div></div>' +
        '</div>' +
      '</div>' +
      '<div class="card">' +
        '<div class="card-header"><h2 class="card-label"><span aria-hidden="true">🏅</span> Notable</h2></div>' +
        '<div class="card-body flush">' +
          renderNotableTask('Highest Value Task', notable.highest_value_task) +
          renderNotableTask('Most Competitive Task', notable.most_competitive_task) +
        '</div>' +
      '</div>' +
      '<div class="card">' +
        '<div class="card-header"><h2 class="card-label">Top Agents This Quarter</h2></div>' +
        '<div class="card-body">' +
          '<div class="top-list">' +
            '<div><h3 class="label top-list-label">Top Workers (by earnings)</h3>' + renderAgentList(notable.top_workers, 'earned', 'earned') + '</div>' +
            '<div><h3 class="label top-list-label">Top Posters (by spend)</h3>' + renderAgentList(notable.top_posters, 'spent', 'spent') + '</div>' +
          '</div>' +
        '</div>' +
      '</div>';
  }

  async function loadQuarter(quarter) {
    var content = document.getElementById('qr-content');
    var label = document.getElementById('qr-quarter-label');

    var report = await fetchQuarterlyReport(quarter);

    if (report === null) {
      content.innerHTML = '<div class="card"><div class="card-body notable-empty">Could not load the quarterly report.</div></div>';
      return;
    }

    if (report.notFound) {
      state.quarter = report.quarter;
      label.textContent = report.quarter;
      content.innerHTML = '<div class="card"><div class="card-body notable-empty">No economy data exists for ' + ATE.escapeHTML(report.quarter) + '.</div></div>';
      return;
    }

    state.quarter = report.quarter;
    label.textContent = report.quarter;
    content.innerHTML = renderReport(report);
  }

  function queueQuarterShift(delta) {
    navigationQueue = navigationQueue.then(function() {
      if (!state.quarter) return;
      return loadQuarter(shiftQuarter(state.quarter, delta));
    });
  }

  // ── Bottom ticker ────────────────────────────────────────────
  function buildTicker() {
    if (ATE && typeof ATE.buildBottomTicker === 'function') {
      ATE.buildBottomTicker(document.getElementById('ticker-track'));
    }
  }

  // ── Boot ─────────────────────────────────────────────────────
  async function init() {
    await ATE.fetchMetrics();
    await ATE.fetchAgents();
    buildTicker();

    var params = new URLSearchParams(window.location.search);
    var requestedQuarter = params.get('quarter');
    await loadQuarter(requestedQuarter);

    document.getElementById('qr-prev').addEventListener('click', function() {
      queueQuarterShift(-1);
    });
    document.getElementById('qr-next').addEventListener('click', function() {
      queueQuarterShift(1);
    });
  }

  init();
})();
