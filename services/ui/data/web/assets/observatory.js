(function() {
  'use strict';

  var ATE = window.ATE;
  var S = ATE.S;

  var EVENT_TYPES = ATE.EVENT_FILTER_TYPES;

  var activeFilter = 'ALL';
  var paused = false;
  var currentTab = 'workers';
  var feedEvents = [];
  var lastEventId = 0;
  var sseSource = null;
  var seenEventIds = {};
  var pausedBuffer = [];

  var FEED_LIMIT = 80;

  function toneClass(tone) {
    return tone ? ' tone-' + tone : '';
  }

  function thresholdTone(value, good, fair) {
    return value > good ? 'green' : value > fair ? 'amber' : 'red';
  }

  function buildVitals() {
    var unemployment = S.labor.unemployment;
    var items = [
      { l: 'Active Agents', v: S.agents.active },
      { l: 'Open Tasks', v: S.tasks.open },
      { l: 'Completed (24h)', v: S.tasks.completed24h },
      { l: 'GDP (Total)', v: S.gdp.total.toLocaleString(), delta: '↑' + S.gdp.rate.toFixed(1) + '/hr', dt: 'green' },
      { l: 'GDP / Agent', v: Math.round(S.gdp.perAgent).toLocaleString() },
      { l: 'Unemployment', v: (unemployment * 100).toFixed(1) + '%', t: unemployment > 0.15 ? 'red' : unemployment > 0.08 ? 'amber' : 'green' },
      { l: 'Escrow Locked', v: S.escrow.locked.toLocaleString() + ' ©', t: 'amber' }
    ];

    var el = document.getElementById('vitals-bar');
    if (!el) return;
    el.innerHTML = items.map(function(item) {
      return '<div class="vital-item"><div><div class="vital-label">' + item.l + '</div><div class="vital-figures"><span class="vital-value' + toneClass(item.t) + '">' + item.v + '</span>' + (item.delta ? '<span class="vital-delta' + toneClass(item.dt) + '">' + item.delta + '</span>' : '') + '</div></div></div>';
    }).join('') + '<div class="live-indicator"><div class="live-dot" aria-hidden="true"></div><span class="live-label">LIVE</span></div>';
  }

  function detailRow(label, value, tone) {
    return '<div class="gdp-detail-row"><span class="gdp-detail-label">' + label + '</span><span class="gdp-detail-value' + toneClass(tone) + '">' + value + '</span></div>';
  }

  function buildGDPPanel() {
    var gdpSpark = S.gdpHistory.length >= 2 ? S.gdpHistory : [];
    var perAgentSpark = S.gdpHistory.length >= 2 && S.agents.active > 0 ? S.gdpHistory.map(function(v) { return v / S.agents.active; }) : [];
    var trendTone = S.gdp.rate > 0 ? 'green' : 'red';
    var phaseTone = S.phase === 'growing' ? 'green' : S.phase === 'contracting' ? 'red' : '';

    var creation = ATE.trendVisual(S.taskCreationTrend);
    var creationTone = creation.up === true ? 'green' : creation.up === false ? 'red' : 'amber';
    var disputeRate = (S.tasks.disputed / Math.max(S.tasks.completedAll, 1)) * 100;
    var disputeTone = disputeRate > 15 ? 'red' : disputeRate > 5 ? 'amber' : 'green';

    var panel = document.getElementById('gdp-panel');
    if (!panel) return;

    // The charts repeat figures stated in the text beside them, so they are hidden from assistive tech.
    panel.innerHTML =
      '<div class="gdp-section"><h2 class="gdp-section-label">Economy Output</h2><div class="gdp-spark-row"><div><div class="gdp-big' + toneClass(trendTone) + '">' + S.gdp.total.toLocaleString() + '</div><div class="gdp-unit">© total GDP</div></div><span class="gdp-rate' + toneClass(trendTone) + '">↑ ' + S.gdp.rate.toFixed(1) + '/hr</span></div><div class="gdp-chart" aria-hidden="true">' + ATE.renderSparkSVG(gdpSpark, 300, 56, true) + '</div><div class="gdp-rows">' +
        detailRow('Rate', '↑ ' + S.gdp.rate.toFixed(1) + ' ©/hr', trendTone) +
        detailRow('Last 24h', S.gdp.last24h.toLocaleString() + ' ©') +
        detailRow('Last 7d', S.gdp.last7d.toLocaleString() + ' ©') +
      '</div></div>' +
      // The inline font-size on this value is a selector the e2e suite reads (tests/e2e/test_observatory.py, O20).
      '<div class="gdp-section"><h2 class="gdp-section-label">GDP / Agent</h2><div class="gdp-spark-row"><div><div class="' + toneClass(trendTone).trim() + '" style="font-size:20px;font-weight:700">' + Math.round(S.gdp.perAgent).toLocaleString() + '</div></div></div><div class="gdp-chart" aria-hidden="true">' + ATE.renderSparkSVG(perAgentSpark, 300, 40, false) + '</div><div class="gdp-rows">' +
        detailRow('Active', S.agents.active) +
        detailRow('Registered', S.agents.total) +
        detailRow('With completed', S.agents.withCompleted) +
      '</div></div>' +
      '<div class="gdp-section"><h2 class="gdp-section-label">Economy Phase</h2><div class="gdp-phase"><span class="gdp-phase-badge' + toneClass(phaseTone) + '">' + S.phase.toUpperCase() + '</span></div>' +
        detailRow('Task creation', creation.arrow + ' ' + S.taskCreationTrend, creationTone) +
        detailRow('Dispute rate', disputeRate.toFixed(1) + '%', disputeTone) +
      '</div>' +
      '<div class="gdp-section"><h2 class="gdp-section-label">Labor Market</h2>' +
        detailRow('Avg bids / task', S.labor.avgBids.toFixed(1)) +
        detailRow('Accept latency', S.labor.acceptLatency.toFixed(0) + ' min') +
        detailRow('Completion rate', (S.tasks.completionRate * 100).toFixed(0) + '%', thresholdTone(S.tasks.completionRate, 0.8, 0.6)) +
        detailRow('Avg reward', Math.round(S.labor.avgReward) + ' ©', 'green') +
        detailRow('Posting rate', S.tasks.postingRate.toFixed(1) + ' /hr') +
      '</div>' +
      '<div class="gdp-section"><h2 class="gdp-section-label">Reward Distribution</h2>' + ['0-10', '11-50', '51-100', '100+'].map(function(bucket) {
        var pct = S.rewardDist[bucket] || 0;
        return '<div class="dist-row"><span class="dist-label">' + bucket + ' ©</span>' + fillBar('dist-bar-wrap', 'dist-bar-fill', pct) + '<span class="dist-pct">' + pct + '%</span></div>';
      }).join('') + '</div>';
  }

  // A bar whose value is also printed beside it: the fill is scaled, not resized, and hidden from assistive tech.
  function fillBar(wrapClass, fillClass, pct) {
    var scale = Math.max(0, Math.min(Number(pct) || 0, 100)) / 100;
    return '<div class="' + wrapClass + '" aria-hidden="true"><div class="' + fillClass + '" style="transform:scaleX(' + scale + ')"></div></div>';
  }

  function buildFilterButtons() {
    var el = document.getElementById('filter-btns');
    if (!el) return;
    el.innerHTML = EVENT_TYPES.map(function(type) {
      return '<button class="feed-btn' + (type === activeFilter ? ' active' : '') + '" type="button" aria-pressed="' + String(type === activeFilter) + '" data-filter="' + type + '">' + type + '</button>';
    }).join('');
    el.querySelectorAll('[data-filter]').forEach(function(button) {
      button.addEventListener('click', function() { window.setFilter(button.getAttribute('data-filter')); });
    });
  }

  function matchesFilter(event) {
    return activeFilter === 'ALL' || event.type === activeFilter;
  }

  function feedRowHTML(event, isFirst) {
    var flash = event.type === 'PAYOUT' ? ' flash-green' : event.type === 'DISPUTE' ? ' flash-red' : '';
    var highlight = isFirst ? ' highlight' : '';
    var href = event.isAssetUpload && event.taskId ? '/task.html?task_id=' + encodeURIComponent(event.taskId) + '#documents' :
      event.taskId ? '/task.html?task_id=' + encodeURIComponent(event.taskId) :
      event.agentId ? '/agent.html?agent_id=' + encodeURIComponent(event.agentId) : null;
    var text = ATE.escapeHTML(event.text);
    var content = href ? '<a class="feed-link" href="' + ATE.escapeHTML(href) + '">' + text + '</a>' : text;
    return '<div class="feed-item' + highlight + flash + '"><span class="feed-badge ' + event.badge + '">' + event.type + '</span><span class="feed-text">' + content + '</span><span class="feed-time" data-time="' + Number(event.time) + '">' + ATE.timeAgo(Date.now() - event.time) + '</span></div>';
  }

  // Full rebuild (first load, filter change, resume). The live region is
  // silenced while it happens so a screen reader is not read the whole list.
  function renderFeed() {
    var el = document.getElementById('feed-scroll');
    if (!el) return;
    el.setAttribute('aria-live', 'off');
    el.innerHTML = feedEvents.filter(matchesFilter).slice(0, FEED_LIMIT).map(function(event, index) {
      return feedRowHTML(event, index === 0);
    }).join('');
    window.requestAnimationFrame(function() { el.setAttribute('aria-live', 'polite'); });
  }

  // One new event: add a single row so only that row is announced and animated.
  function prependFeedRow(event) {
    var el = document.getElementById('feed-scroll');
    if (!el || !matchesFilter(event)) return;
    var previous = el.querySelector('.feed-item.highlight');
    if (previous) previous.classList.remove('highlight');
    el.insertAdjacentHTML('afterbegin', feedRowHTML(event, true));
    while (el.children.length > FEED_LIMIT) {
      el.removeChild(el.lastElementChild);
    }
    el.querySelectorAll('.feed-time[data-time]').forEach(function(node) {
      node.textContent = ATE.timeAgo(Date.now() - Number(node.getAttribute('data-time')));
    });
  }

  function updatePauseButton() {
    var button = document.getElementById('pause-btn');
    if (!button) return;
    var pending = pausedBuffer.length ? ' (' + pausedBuffer.length + ' new)' : '';
    button.innerHTML = paused ? '<span aria-hidden="true">▶</span> Resume' + pending : '<span aria-hidden="true">⏸</span> Pause';
    button.classList.toggle('paused', paused);
    button.setAttribute('aria-pressed', String(paused));
  }

  function storeFeedEvent(event) {
    feedEvents.unshift(event);
    if (feedEvents.length > 500) {
      feedEvents.length = 500;
    }
  }

  function addFeedEvent(event) {
    // Dedupe by event_id: an SSE reconnect must never produce duplicate rows.
    if (event.eventId) {
      if (seenEventIds[event.eventId]) return;
      seenEventIds[event.eventId] = true;
      if (event.eventId > lastEventId) {
        lastEventId = event.eventId;
      }
    }
    if (paused) {
      pausedBuffer.push(event);
      updatePauseButton();
      return;
    }
    storeFeedEvent(event);
    prependFeedRow(event);
  }

  function flushPausedBuffer() {
    var buffered = pausedBuffer;
    pausedBuffer = [];
    buffered.forEach(storeFeedEvent);
    renderFeed();
  }

  function starCount(stars, meaning, count) {
    return '<span class="s" aria-hidden="true">' + stars + '</span><span class="visually-hidden">' + meaning + ' </span>' + count;
  }

  function starCounts(quality) {
    return starCount('★★★', 'extremely satisfied', quality.es) + ' ' +
      starCount('★★', 'satisfied', quality.s) + ' ' +
      starCount('★', 'dissatisfied', quality.d);
  }

  function leaderboardRow(agent, index, meta, stars, amount, amountTone, amountLabel) {
    var initials = agent.name.replace(/[^A-Z0-9]/gi, '').slice(0, 2).toUpperCase();
    return '<a class="lb-row" href="/agent.html?agent_id=' + encodeURIComponent(agent.id) + '"><div class="lb-rank' + (index === 0 ? ' top' : '') + '">' + (index + 1) + '</div><div class="lb-avatar" aria-hidden="true" style="background:' + agent.color + '18;color:' + agent.color + ';border:1px solid ' + agent.color + '33">' + initials + '</div><div class="lb-info"><div class="lb-name">' + ATE.escapeHTML(agent.name) + '</div><div class="lb-meta">' + meta + '</div><div class="lb-stars">' + stars + '</div></div><div class="lb-right"><div class="lb-amount' + toneClass(amountTone) + '">' + amount.toLocaleString() + ' ©</div><div class="lb-amount-label">' + amountLabel + '</div></div></a>';
  }

  function specRow(stars, label, fraction) {
    var pct = (fraction * 100).toFixed(0);
    return '<div class="spec-row"><div class="spec-header"><span class="spec-label"><span class="s" aria-hidden="true">' + stars + '</span> ' + label + '</span><span class="spec-value">' + pct + '%</span></div>' + fillBar('hatch-bar', 'hatch-fill', pct) + '</div>';
  }

  function renderLeaderboard() {
    var AGENTS = ATE.AGENTS;
    var el = document.getElementById('lb-scroll');
    if (!el) return;

    if (currentTab === 'workers') {
      var workers = AGENTS.filter(function(a) { return a.role === 'worker'; }).sort(function(a, b) { return b.tc - a.tc; });
      el.innerHTML = '<h2 class="lb-section-label">By Tasks Completed</h2>' + workers.map(function(worker, index) {
        return leaderboardRow(worker, index, worker.tc + ' tasks completed', starCounts(worker.dq), worker.earned, 'green', 'earned');
      }).join('');
      return;
    }

    var posters = AGENTS.filter(function(a) { return a.role === 'poster'; }).sort(function(a, b) { return b.tp - a.tp; });
    el.innerHTML = '<h2 class="lb-section-label">By Tasks Posted</h2>' + posters.map(function(poster, index) {
      return leaderboardRow(poster, index, poster.tp + ' tasks posted', 'spec: ' + starCounts(poster.sq), poster.spent, 'amber', 'spent');
    }).join('') +
    '<div class="spec-section"><h3 class="lb-section-label">Economy Spec Quality</h3>' +
      specRow('★★★', 'Extremely satisfied', S.specQ.esPct) +
      specRow('★★', 'Satisfied', S.specQ.sPct) +
      specRow('★', 'Dissatisfied', S.specQ.dPct) +
    '</div>';
  }

  function startSSEStream() {
    sseSource = ATE.connectSSE(function(eventData) {
      var feedItem = ATE.mapEventToFeed(eventData);
      addFeedEvent(feedItem);
    }, lastEventId);
  }

  function startPeriodicUpdates() {
    // Re-fetch metrics every 10 seconds
    ATE.startMetricsPolling(function() {
      buildVitals();
      buildGDPPanel();
      ATE.buildBottomTicker(document.getElementById('bottom-ticker-track'));
    }, 10000);

    // Re-fetch agents every 30 seconds, skipping ticks while the tab is hidden
    // when the shared visibility-aware timer is available.
    var every = typeof ATE.setVisibleInterval === 'function' ? ATE.setVisibleInterval : function(fn, ms) { return setInterval(fn, ms); };
    every(async function() {
      await ATE.fetchAgents();
      renderLeaderboard();
    }, 30000);
  }

  // ── Global handlers (bound with addEventListener; the CSP forbids inline handlers) ──
  window.setFilter = function(filter) {
    activeFilter = filter;
    buildFilterButtons();
    renderFeed();
  };

  window.togglePause = function() {
    paused = !paused;
    if (!paused) {
      flushPausedBuffer();
    }
    updatePauseButton();
  };

  window.switchTab = function(tab) {
    currentTab = tab;
    var workersTab = document.getElementById('tab-workers');
    var postersTab = document.getElementById('tab-posters');
    if (workersTab) workersTab.classList.toggle('active', tab === 'workers');
    if (postersTab) postersTab.classList.toggle('active', tab === 'posters');
    if (workersTab) workersTab.setAttribute('aria-pressed', String(tab === 'workers'));
    if (postersTab) postersTab.setAttribute('aria-pressed', String(tab === 'posters'));
    renderLeaderboard();
  };

  // ── Boot sequence ─────────────────────────────────────────
  document.addEventListener('DOMContentLoaded', async function() {
    document.getElementById('pause-btn').addEventListener('click', window.togglePause);
    document.getElementById('tab-workers').addEventListener('click', function() { window.switchTab('workers'); });
    document.getElementById('tab-posters').addEventListener('click', function() { window.switchTab('posters'); });
    // Fetch real data first
    await Promise.all([ATE.fetchMetrics(), ATE.fetchAgents(), ATE.fetchGDPHistory()]);

    // Build initial UI
    buildVitals();
    buildGDPPanel();
    buildFilterButtons();
    renderLeaderboard();
    ATE.buildBottomTicker(document.getElementById('bottom-ticker-track'));

    // Load initial event history
    var history = await ATE.fetchEvents(50);
    if (history.events && history.events.length > 0) {
      history.events.forEach(function(evt) {
        var feedItem = ATE.mapEventToFeed(evt);
        feedEvents.push(feedItem);
        seenEventIds[evt.event_id] = true;
        if (evt.event_id > lastEventId) {
          lastEventId = evt.event_id;
        }
      });
      renderFeed();
    }

    // Connect to SSE for live events
    startSSEStream();

    // Start periodic metric/agent refreshes
    startPeriodicUpdates();
  });
})();
