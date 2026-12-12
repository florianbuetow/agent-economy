(function() {
  'use strict';

  // ── Theme management (pre-paint restoration + top-right header toggle) ──
  var THEME_STORAGE_KEY = 'ate-theme';

  function normalizeTheme(value) {
    return value === 'light' ? 'light' : 'dark';
  }

  function readStoredTheme() {
    try {
      return normalizeTheme(window.localStorage.getItem(THEME_STORAGE_KEY));
    } catch (_err) {
      return 'dark';
    }
  }

  function syncThemeToggle(theme) {
    var nextLabel = theme === 'light' ? 'Dark' : 'Light';
    document.querySelectorAll('#theme-toggle, .theme-toggle').forEach(function(button) {
      var labelEl = button.querySelector('.theme-toggle-label');
      if (labelEl) {
        labelEl.textContent = nextLabel;
      }
      button.setAttribute('data-theme-current', theme);
      button.setAttribute('title', 'Switch to ' + nextLabel + ' theme');
    });
  }

  function applyTheme(theme) {
    var resolved = normalizeTheme(theme);
    if (document.documentElement) {
      document.documentElement.setAttribute('data-theme', resolved);
    }
    syncThemeToggle(resolved);
    return resolved;
  }

  function setTheme(theme) {
    var resolved = applyTheme(theme);
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, resolved);
    } catch (_err) {
      // Storage may be disabled in opaque origins; keep in-memory theme attribute.
    }
    return resolved;
  }

  function getTheme() {
    var current = document.documentElement && document.documentElement.getAttribute('data-theme');
    return current === 'light' || current === 'dark' ? current : readStoredTheme();
  }

  function toggleTheme() {
    return setTheme(getTheme() === 'light' ? 'dark' : 'light');
  }

  function bindThemeToggle() {
    syncThemeToggle(getTheme());
    document.querySelectorAll('#theme-toggle, .theme-toggle').forEach(function(button) {
      if (button.dataset.themeBound === '1') return;
      button.dataset.themeBound = '1';
      button.addEventListener('click', function() {
        toggleTheme();
      });
    });
  }

  applyTheme(readStoredTheme());
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bindThemeToggle);
  } else {
    bindThemeToggle();
  }
  window.addEventListener('storage', function(event) {
    if (event.key === THEME_STORAGE_KEY) {
      applyTheme(event.newValue);
    }
  });

  // ── Default empty state (populated by API calls) ──────────
  const AGENTS = [];

  const S = {
    gdp: { total: 0, last24h: 0, last7d: 0, rate: 0, perAgent: 0, delta1h: null, delta24h: null },
    agents: { total: 0, active: 0, withCompleted: 0, deltaActive: null },
    tasks: { completed24h: 0, completedAll: 0, open: 0, inExec: 0, disputed: 0, completionRate: 0, postingRate: 0, deltaOpen: null, deltaCompleted24h: null },
    escrow: { locked: 0, deltaLocked: null },
    specQ: { avg: 0, esPct: 0, sPct: 0, dPct: 0, trend: 'stable', delta: 0 },
    labor: { avgBids: 0, avgReward: 0, unemployment: 0, acceptLatency: 0, deltaAvgBids: null, deltaAvgReward: null },
    phase: 'bootstrapping',
    taskCreationTrend: 'stable',
    gdpHistory: [],
    rewardDist: { '0-10': 0, '11-50': 0, '51-100': 0, '100+': 0 },
    sparklines: {}
  };

  function timeAgo(ms) {
    const seconds = Math.floor(ms / 1000);
    if (seconds < 60) return seconds + 's ago';
    if (seconds < 3600) return Math.floor(seconds / 60) + 'm ago';
    return Math.floor(seconds / 3600) + 'h ago';
  }

  function escapeHTML(value) {
    return String(value)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function prefersReducedMotion() {
    return typeof window.matchMedia === 'function' &&
      window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  }

  function bindStaticActions() {
    document.querySelectorAll('[data-nav]').forEach(function(element) {
      if (element.tagName === 'A' && element.hasAttribute('href')) return;
      element.addEventListener('click', function() {
        window.location = element.getAttribute('data-nav');
      });
    });
    document.querySelectorAll('[data-scroll-target]').forEach(function(element) {
      element.addEventListener('click', function() {
        var target = document.getElementById(element.getAttribute('data-scroll-target'));
        if (target) target.scrollIntoView({ behavior: prefersReducedMotion() ? 'auto' : 'smooth' });
      });
    });
  }

  // Every page nav carries Jobs and Post anchors. Pages whose HTML already has them are left alone.
  function ensureJobNav() {
    document.querySelectorAll('.topnav-links').forEach(function(container) {
      if (container.querySelector('[data-job-nav]')) return;
      var legacy = container.querySelector('a[href="/task.html"], [data-nav="/task.html"]');
      var jobs = document.createElement('a');
      jobs.className = 'topnav-link';
      jobs.href = '/task.html?view=list';
      jobs.textContent = 'Jobs';
      jobs.setAttribute('data-job-nav', 'jobs');
      var post = document.createElement('a');
      post.className = 'topnav-link';
      post.href = '/task.html';
      post.textContent = 'Post';
      post.setAttribute('data-job-nav', 'post');
      if (legacy) {
        legacy.parentNode.insertBefore(jobs, legacy);
        legacy.parentNode.insertBefore(post, legacy);
        legacy.remove();
      } else {
        container.appendChild(jobs);
        container.appendChild(post);
      }
    });
  }

  document.addEventListener('DOMContentLoaded', ensureJobNav);
  document.addEventListener('DOMContentLoaded', bindStaticActions);

  var browserConfigPromise = null;

  async function proxyFetch(url, options) {
    var target = new URL(url, window.location.origin);
    var requestOptions = Object.assign({}, options || {});
    var method = String(requestOptions.method || '').toUpperCase();
    if (target.origin !== window.location.origin || target.username || target.password ||
        target.hash || !target.pathname.startsWith('/api/proxy/') ||
        ['POST', 'PUT', 'PATCH', 'DELETE'].indexOf(method) === -1) {
      throw new Error('Browser writes require a same-origin proxy target');
    }
    if (!browserConfigPromise) {
      browserConfigPromise = fetch('/api/proxy/browser-config').then(function(response) {
        if (!response.ok) throw new Error('Browser security configuration unavailable');
        return response.json();
      });
    }
    var browserConfig = await browserConfigPromise;
    requestOptions.method = method;
    requestOptions.headers = new Headers(requestOptions.headers || {});
    requestOptions.headers.set(browserConfig.csrf_header_name, browserConfig.csrf_header_value);
    return fetch(target.href, requestOptions);
  }

  // Sparklines are decorative next to the figure they accompany, so they are
  // hidden from assistive technology unless the caller passes a label.
  function renderSparkSVG(data, w, h, fill, label) {
    var a11y = label ? ' role="img" aria-label="' + escapeHTML(label) + '"' : ' aria-hidden="true"';
    var open = '<svg class="sparkline"' + a11y + ' width="' + w + '" height="' + h + '" viewBox="0 0 ' + w + ' ' + h + '">';
    if (!data || data.length < 2) {
      return open + '</svg>';
    }
    const max = Math.max(...data);
    const min = Math.min(...data);
    const range = max - min || 1;
    const points = data.map(function(v, i) {
      const x = (i / (data.length - 1)) * w;
      const y = h - ((v - min) / range) * (h - 4) - 2;
      return x.toFixed(1) + ',' + y.toFixed(1);
    });
    const polyline = points.join(' ');
    const fillPoly = fill ? '<polygon points="0,' + h + ' ' + polyline + ' ' + w + ',' + h + '" fill="var(--green-fill)" />' : '';
    return open + fillPoly + '<polyline points="' + polyline + '" fill="none" stroke="var(--green)" stroke-width="1.2" /></svg>';
  }

  function animateCounter(el, from, to, duration, suffix) {
    if (prefersReducedMotion()) {
      el.textContent = to.toLocaleString() + suffix;
      return;
    }
    var start = performance.now();
    el.classList.add('counting');

    function tick(now) {
      var progress = Math.min((now - start) / duration, 1);
      var eased = 1 - Math.pow(1 - progress, 3);
      var current = Math.round(from + (to - from) * eased);
      el.textContent = current.toLocaleString() + suffix;
      if (progress < 1) {
        requestAnimationFrame(tick);
      } else {
        el.classList.remove('counting');
      }
    }

    requestAnimationFrame(tick);
  }

  // ── API Client Functions (NEW) ────────────────────────────

  /**
   * Fetch metrics from /api/metrics and populate ATE.S.
   * Returns the raw API response or null on error.
   */
  async function fetchMetrics() {
    try {
      var response = await fetch('/api/metrics');
      if (!response.ok) {
        console.warn('[ATE] fetchMetrics failed:', response.status);
        return null;
      }
      var data = await response.json();

      // Map API response to ATE.S shape
      S.gdp.total = data.gdp.total;
      S.gdp.last24h = data.gdp.last_24h;
      S.gdp.last7d = data.gdp.last_7d;
      S.gdp.rate = data.gdp.rate_per_hour;
      S.gdp.perAgent = data.gdp.per_agent;
      S.gdp.delta1h = data.gdp.delta_1h;
      S.gdp.delta24h = data.gdp.delta_24h;

      S.agents.total = data.agents.total_registered;
      S.agents.active = data.agents.active;
      S.agents.withCompleted = data.agents.with_completed_tasks;
      S.agents.deltaActive = data.agents.delta_active;

      S.tasks.completed24h = data.tasks.completed_24h;
      S.tasks.completedAll = data.tasks.completed_all_time;
      S.tasks.open = data.tasks.open;
      S.tasks.inExec = data.tasks.in_execution;
      S.tasks.disputed = data.tasks.disputed;
      S.tasks.completionRate = data.tasks.completion_rate;
      S.tasks.postingRate = data.labor_market.task_posting_rate;
      S.tasks.deltaOpen = data.tasks.delta_open;
      S.tasks.deltaCompleted24h = data.tasks.delta_completed_24h;

      S.escrow.locked = data.escrow.total_locked;
      S.escrow.deltaLocked = data.escrow.delta_locked;

      S.specQ.avg = data.spec_quality.avg_score * 100;
      S.specQ.esPct = data.spec_quality.extremely_satisfied_pct;
      S.specQ.sPct = data.spec_quality.satisfied_pct;
      S.specQ.dPct = data.spec_quality.dissatisfied_pct;
      S.specQ.trend = data.spec_quality.trend_direction === 'improving' ? 'up' : data.spec_quality.trend_direction === 'declining' ? 'down' : 'stable';
      S.specQ.delta = data.spec_quality.trend_delta * 100;

      S.labor.avgBids = data.labor_market.avg_bids_per_task;
      S.labor.avgReward = data.labor_market.avg_reward;
      S.labor.unemployment = data.labor_market.unemployment_rate;
      S.labor.acceptLatency = data.labor_market.acceptance_latency_minutes;
      S.labor.deltaAvgBids = data.labor_market.delta_avg_bids;
      S.labor.deltaAvgReward = data.labor_market.delta_avg_reward;

      S.phase = data.economy_phase.phase;
      S.taskCreationTrend = data.economy_phase.task_creation_trend || 'stable';

      var rd = data.labor_market.reward_distribution;
      var rdTotal = (rd['0_to_10'] || 0) + (rd['11_to_50'] || 0) + (rd['51_to_100'] || 0) + (rd['over_100'] || 0);
      if (rdTotal > 0) {
        S.rewardDist['0-10'] = Math.round((rd['0_to_10'] || 0) / rdTotal * 100);
        S.rewardDist['11-50'] = Math.round((rd['11_to_50'] || 0) / rdTotal * 100);
        S.rewardDist['51-100'] = Math.round((rd['51_to_100'] || 0) / rdTotal * 100);
        S.rewardDist['100+'] = Math.round((rd['over_100'] || 0) / rdTotal * 100);
      }

      return data;
    } catch (err) {
      console.warn('[ATE] fetchMetrics error:', err.message);
      return null;
    }
  }

  /**
   * Canonical task-creation-trend -> visual mapping. The trend vocabulary
   * ('increasing'/'decreasing'/'stable', matching the API's economy_phase.
   * task_creation_trend) is defined ONLY here; every consumer (landing.js,
   * observatory.js) reads its arrow/up/color from this.
   * Returns { arrow, up, color }.
   */
  function trendVisual(trend) {
    if (trend === 'increasing') return { arrow: '↑', up: true, color: 'var(--green)' };
    if (trend === 'decreasing') return { arrow: '↓', up: false, color: 'var(--red)' };
    return { arrow: '→', up: null, color: 'var(--amber)' };
  }

  /**
   * Generate a deterministic color from an agent ID string.
   */
  function agentColor(agentId) {
    var hash = 0;
    for (var i = 0; i < agentId.length; i++) {
      hash = agentId.charCodeAt(i) + ((hash << 5) - hash);
    }
    var hue = Math.abs(hash) % 360;
    return 'hsl(' + hue + ', var(--agent-sat, 80%), var(--agent-lit, 65%))';
  }

  /**
   * Fetch agents from /api/agents and populate ATE.AGENTS.
   * Returns the raw API response or null on error.
   */
  async function fetchAgents() {
    try {
      var response = await fetch('/api/agents?sort_by=total_earned&order=desc&limit=50');
      if (!response.ok) {
        console.warn('[ATE] fetchAgents failed:', response.status);
        return null;
      }
      var data = await response.json();

      AGENTS.length = 0;
      data.agents.forEach(function(a) {
        var isWorker = a.stats.total_earned >= a.stats.total_spent;
        AGENTS.push({
          id: a.agent_id,
          name: a.name,
          role: isWorker ? 'worker' : 'poster',
          color: agentColor(a.agent_id),
          earned: a.stats.total_earned,
          spent: a.stats.total_spent,
          tc: a.stats.tasks_completed_as_worker,
          tp: a.stats.tasks_posted,
          dq: {
            es: a.stats.delivery_quality.extremely_satisfied,
            s: a.stats.delivery_quality.satisfied,
            d: a.stats.delivery_quality.dissatisfied
          },
          sq: {
            es: a.stats.spec_quality.extremely_satisfied,
            s: a.stats.spec_quality.satisfied,
            d: a.stats.spec_quality.dissatisfied
          }
        });
      });

      return data;
    } catch (err) {
      console.warn('[ATE] fetchAgents error:', err.message);
      return null;
    }
  }

  /**
   * Fetch GDP history for sparkline rendering.
   * Returns array of numeric GDP values or null on error.
   */
  async function fetchGDPHistory() {
    try {
      var response = await fetch('/api/metrics/gdp/history?window=24h&resolution=1h');
      if (!response.ok) {
        console.warn('[ATE] fetchGDPHistory failed:', response.status);
        return null;
      }
      var data = await response.json();
      S.gdpHistory = (data.data_points || []).map(function(point) { return point.gdp; });
      return S.gdpHistory;
    } catch (err) {
      console.warn('[ATE] fetchGDPHistory error:', err.message);
      return null;
    }
  }

  /**
   * Fetch all metric sparkline series from /api/metrics/sparklines.
   * Populates ATE.S.sparklines keyed by metric name.
   */
  async function fetchSparklines() {
    try {
      var response = await fetch('/api/metrics/sparklines?window=24h');
      if (!response.ok) {
        console.warn('[ATE] fetchSparklines failed:', response.status);
        return null;
      }
      var data = await response.json();
      S.sparklines = data.metrics || {};
      return S.sparklines;
    } catch (err) {
      console.warn('[ATE] fetchSparklines error:', err.message);
      return null;
    }
  }

  /**
   * Fetch recent events from /api/events.
   * Returns array of event objects or empty array on error.
   */
  async function fetchEvents(limit, before) {
    try {
      var url = '/api/events?limit=' + (limit || 50);
      if (before) {
        url += '&before=' + before;
      }
      var response = await fetch(url);
      if (!response.ok) {
        console.warn('[ATE] fetchEvents failed:', response.status);
        return { events: [], has_more: false };
      }
      return await response.json();
    } catch (err) {
      console.warn('[ATE] fetchEvents error:', err.message);
      return { events: [], has_more: false };
    }
  }

  /**
   * Connect to SSE event stream. Calls onEvent(eventData) for each event.
   * Returns the EventSource object (call .close() to disconnect).
   */
  function connectSSE(onEvent, lastEventId) {
    var url = '/api/events/stream?last_event_id=' + (lastEventId || 0);
    var source = new EventSource(url);

    source.addEventListener('economy_event', function(e) {
      try {
        var data = JSON.parse(e.data);
        onEvent(data);
      } catch (err) {
        console.warn('[ATE] SSE parse error:', err.message);
      }
    });

    source.onerror = function() {
      console.warn('[ATE] SSE connection error, will auto-reconnect');
    };

    return source;
  }

  // ── Event / badge / status taxonomies (single source of truth) ──
  // These vocabularies are declared exactly once here and consumed by every
  // page script (observatory.js, task.js) via the ATE namespace. The frontend
  // badge taxonomy is intentionally finer than the backend one; do not unify.

  // Canonical event_type -> feed type.
  var EVENT_TYPE_TO_FEED_TYPE = {
    'task.created': 'TASK',
    'bid.submitted': 'BID',
    'task.accepted': 'CONTRACT',
    'asset.uploaded': 'SUBMIT',
    'task.submitted': 'SUBMIT',
    'task.approved': 'PAYOUT',
    'task.auto_approved': 'PAYOUT',
    'task.disputed': 'DISPUTE',
    'task.ruled': 'RULING',
    'task.cancelled': 'CANCEL',
    'task.expired': 'CANCEL',
    'escrow.locked': 'ESCROW',
    'escrow.released': 'PAYOUT',
    'escrow.split': 'PAYOUT',
    'feedback.revealed': 'REP',
    'salary.paid': 'SALARY',
    'agent.registered': 'AGENT'
  };

  // Canonical feed type -> badge CSS class. The key order defines the
  // observatory filter order; SALARY is not user-filterable so it is listed
  // last and excluded from EVENT_FILTER_TYPES below.
  var FEED_TYPE_TO_BADGE_CLASS = {
    'TASK': 'badge-task',
    'BID': 'badge-bid',
    'PAYOUT': 'badge-payout',
    'CONTRACT': 'badge-contract',
    'ESCROW': 'badge-escrow',
    'SUBMIT': 'badge-submit',
    'REP': 'badge-rep',
    'DISPUTE': 'badge-dispute',
    'RULING': 'badge-ruling',
    'CANCEL': 'badge-cancel',
    'AGENT': 'badge-agent',
    'SALARY': 'badge-salary'
  };

  // Observatory feed filters: 'ALL' plus every filterable feed type (all badge
  // types except SALARY). Derived so adding a feed type updates the filters too.
  var EVENT_FILTER_TYPES = ['ALL'].concat(
    Object.keys(FEED_TYPE_TO_BADGE_CLASS).filter(function(t) { return t !== 'SALARY'; })
  );

  // Canonical task status -> { text, cls } badge mapping (frontend).
  var TASK_STATUS_BADGE = {
    'open': { text: 'OPEN', cls: 'status-open' },
    'accepted': { text: 'ACTIVE', cls: 'status-active' },
    'submitted': { text: 'SUBMITTED', cls: 'status-submitted' },
    'disputed': { text: 'DISPUTED', cls: 'status-disputed' },
    'ruled': { text: 'RULED', cls: 'status-ruled' },
    'approved': { text: 'APPROVED', cls: 'status-approved' },
    'cancelled': { text: 'CANCELLED', cls: 'status-open' },
    'expired': { text: 'EXPIRED', cls: 'status-open' }
  };

  /**
   * Map an API event object to a feed display object.
   * Returns { type, badge, text, time }.
   */
  function mapEventToFeed(event) {
    var feedType = EVENT_TYPE_TO_FEED_TYPE[event.event_type] || 'TASK';
    var payload = event.payload && typeof event.payload === 'object' ? event.payload : {};
    return {
      type: feedType,
      badge: FEED_TYPE_TO_BADGE_CLASS[feedType] || 'badge-task',
      text: event.summary || event.event_type,
      time: new Date(event.timestamp).getTime(),
      eventId: event.event_id,
      eventType: event.event_type,
      isAssetUpload: event.event_type === 'asset.uploaded',
      taskId: event.task_id || null,
      agentId: event.agent_id || null,
      assetId: event.asset_id || payload.asset_id || null
    };
  }

  /**
   * setInterval that does no work in a background tab. Ticks are skipped while
   * the document is hidden; if any were skipped, fn runs once as soon as the
   * tab is visible again. Returns the interval ID (call clearInterval() to stop).
   */
  function setVisibleInterval(fn, intervalMs) {
    var skipped = false;
    var id = setInterval(function() {
      if (document.hidden) {
        skipped = true;
        return;
      }
      fn();
    }, intervalMs);
    document.addEventListener('visibilitychange', function() {
      if (document.hidden || !skipped) return;
      skipped = false;
      fn();
    });
    return id;
  }

  /**
   * Periodically re-fetch metrics and call onUpdate callback.
   * Returns interval ID (call clearInterval() to stop).
   */
  function startMetricsPolling(onUpdate, intervalMs) {
    return setVisibleInterval(async function() {
      var result = await fetchMetrics();
      if (result !== null && typeof onUpdate === 'function') {
        onUpdate(S);
      }
    }, intervalMs);
  }

  // ── Service health (nav indicator on every page + /services.html) ──
  // One poller per page. The indicator and the services page read the same
  // snapshot, so each poll is a single request to the UI backend.
  //
  // The poll interval is configuration, never a value in this file: the UI
  // backend writes the configured seconds onto <body data-service-health-interval>,
  // and a health report restates it. Without a valid interval nothing is polled
  // and the indicator says the status is unknown.
  var SERVICE_HEALTH_URL = '/api/services/health';
  // Mirrors the range the backend accepts at startup; a value outside it is
  // refused, never clamped, so a bad number cannot become a request storm.
  var SERVICE_HEALTH_MAX_INTERVAL_SECONDS = 3600;
  var serviceHealthListeners = [];
  var serviceHealthSequence = 0;
  var serviceHealthApplied = 0;
  var serviceHealthTimer = null;
  var serviceHealthIntervalSeconds = null;
  var serviceHealthConfigured = false;
  // report: last report received. previous: the report before it.
  // failed: the most recent poll got no usable answer from the UI backend.
  // unconfigured: the page carries no valid poll interval, so nothing polls.
  var serviceHealthSnapshot = { report: null, previous: null, failed: false, unconfigured: false };

  function serviceHealthInterval(value) {
    var seconds = typeof value === 'number' ? value : Number(value === null || value === '' ? NaN : value);
    return Number.isInteger(seconds) && seconds >= 1 && seconds <= SERVICE_HEALTH_MAX_INTERVAL_SECONDS ? seconds : null;
  }

  /**
   * Indicator wording for a snapshot. Returns { text, state, parts }: parts are
   * the same words split into { text, context } pieces, where context marks the
   * words a compact nav may hide visually because the "Services" link beside the
   * indicator already says them.
   */
  function serviceHealthSummary(snapshot) {
    var state;
    var parts;
    if (snapshot.failed || snapshot.unconfigured) {
      state = 'unknown';
      parts = [{ text: 'Service ', context: true }, { text: 'status unknown' }];
    } else if (!snapshot.report) {
      state = 'checking';
      parts = [{ text: 'Checking' }, { text: ' services', context: true }];
    } else {
      var services = snapshot.report.services;
      var down = services.filter(function(service) { return service.state === 'unavailable'; }).length;
      var degraded = services.filter(function(service) { return service.state === 'degraded'; }).length;
      if (down > 0 || degraded > 0) {
        state = down > 0 ? 'down' : 'degraded';
        parts = [
          { text: (down > 0 ? down : degraded) + ' of ' + services.length + ' ' },
          { text: 'services ', context: true },
          { text: state }
        ];
      } else {
        state = 'ok';
        parts = [{ text: 'Services ', context: true }, { text: 'OK' }];
      }
    }
    return { text: parts.map(function(part) { return part.text; }).join(''), state: state, parts: parts };
  }

  function renderServiceStatus() {
    var indicator = document.getElementById('service-status');
    if (!indicator) return;
    var summary = serviceHealthSummary(serviceHealthSnapshot);
    if (indicator.textContent !== summary.text) {
      indicator.textContent = '';
      summary.parts.forEach(function(part) {
        if (!part.context) {
          indicator.appendChild(document.createTextNode(part.text));
          return;
        }
        var context = document.createElement('span');
        context.className = 'service-status-context';
        context.textContent = part.text;
        indicator.appendChild(context);
      });
    }
    if (indicator.getAttribute('data-state') !== summary.state) indicator.setAttribute('data-state', summary.state);
  }

  function publishServiceHealth() {
    renderServiceStatus();
    serviceHealthListeners.forEach(function(listener) { listener(serviceHealthSnapshot); });
  }

  // The one scheduler for normal polls and for retries after a failure: a tick
  // does nothing while the tab is hidden.
  function scheduleServiceHealth(seconds) {
    if (serviceHealthTimer !== null) clearInterval(serviceHealthTimer);
    serviceHealthIntervalSeconds = seconds;
    serviceHealthTimer = setInterval(function() {
      if (!document.hidden) pollServiceHealth();
    }, seconds * 1000);
  }

  /** Ask the UI backend for the state of the seven services, now. */
  async function pollServiceHealth() {
    var sequence = ++serviceHealthSequence;
    var report = null;
    try {
      var response = await fetch(SERVICE_HEALTH_URL, { cache: 'no-store' });
      if (response.ok) {
        report = await response.json();
      } else {
        console.warn('[ATE] service health failed:', response.status);
      }
    } catch (err) {
      console.warn('[ATE] service health error:', err.message);
    }
    // Answers can arrive out of order (a check may take longer than the poll
    // interval); one older than what is already shown is dropped.
    if (sequence < serviceHealthApplied) return;
    serviceHealthApplied = sequence;
    var seconds = report !== null && Array.isArray(report.services)
      ? serviceHealthInterval(report.poll_interval_seconds)
      : null;
    if (seconds !== null) {
      serviceHealthSnapshot = {
        report: report,
        previous: serviceHealthSnapshot.report,
        failed: false,
        unconfigured: false
      };
      // The interval the API states governs from here on.
      if (serviceHealthConfigured && seconds !== serviceHealthIntervalSeconds) scheduleServiceHealth(seconds);
    } else {
      // Retries need no timer of their own: the running schedule is the retry.
      serviceHealthSnapshot = {
        report: serviceHealthSnapshot.report,
        previous: serviceHealthSnapshot.previous,
        failed: true,
        unconfigured: !serviceHealthConfigured
      };
    }
    publishServiceHealth();
  }

  document.addEventListener('DOMContentLoaded', function() {
    if (!document.getElementById('service-status')) return;
    var seconds = serviceHealthInterval(document.body.getAttribute('data-service-health-interval'));
    if (seconds === null) {
      console.warn('[ATE] service health: this page carries no valid poll interval; not polling');
      serviceHealthSnapshot = { report: null, previous: null, failed: false, unconfigured: true };
      publishServiceHealth();
      return;
    }
    serviceHealthConfigured = true;
    scheduleServiceHealth(seconds);
    if (!document.hidden) pollServiceHealth();
  });

  // Every return to the tab checks once, straight away, and the schedule
  // restarts from that moment.
  document.addEventListener('visibilitychange', function() {
    if (document.hidden || !serviceHealthConfigured) return;
    scheduleServiceHealth(serviceHealthIntervalSeconds);
    pollServiceHealth();
  });

  // ── Ticker builders (KEEP from current shared.js) ─────────
  var TOP_TICKER_DURATION_SECONDS = 40;
  var BOTTOM_TICKER_DURATION_SECONDS = 60;

  function syncTickerScroll(trackEl, durationSeconds) {
    if (!trackEl || trackEl.dataset.tickerSynced === '1') return;
    var elapsed = (Date.now() / 1000) % durationSeconds;
    trackEl.style.animationDelay = '-' + elapsed.toFixed(3) + 's';
    trackEl.dataset.tickerSynced = '1';
  }

  function buildTopTicker(trackEl) {
    syncTickerScroll(trackEl, TOP_TICKER_DURATION_SECONDS);
    var pairs = [
      { sym: 'GDP/TOTAL', val: S.gdp.total.toLocaleString(), chg: S.gdp.delta24h },
      { sym: 'TASK/OPEN', val: S.tasks.open, chg: S.tasks.deltaOpen },
      { sym: 'ESCROW/LOCK', val: S.escrow.locked.toLocaleString() + ' \u00a9', chg: S.escrow.deltaLocked },
      { sym: 'SPEC/QUAL', val: Math.round(S.specQ.avg) + '%', chg: S.specQ.delta },
      { sym: 'BID/AVG', val: S.labor.avgBids.toFixed(1), chg: S.labor.deltaAvgBids },
      { sym: 'AGENTS/ACT', val: S.agents.active, chg: S.agents.deltaActive },
      { sym: 'COMP/RATE', val: (S.tasks.completionRate * 100).toFixed(0) + '%', chg: S.tasks.deltaCompleted24h },
      { sym: 'GDP/RATE', val: S.gdp.rate.toFixed(1) + '/hr', chg: S.gdp.delta1h },
      { sym: 'RWD/AVG', val: Math.round(S.labor.avgReward) + ' \u00a9', chg: S.labor.deltaAvgReward },
      { sym: 'UNEMP', val: (S.labor.unemployment * 100).toFixed(1) + '%', chg: null },
      { sym: 'DISPUTES', val: S.tasks.disputed, chg: null },
      { sym: 'GDP/AGENT', val: Math.round(S.gdp.perAgent).toLocaleString(), chg: null }
    ];

    // Double the items for a seamless continuous scroll loop.
    var items = pairs.concat(pairs);
    trackEl.innerHTML = items.map(function(item) {
      var chg = item.chg != null ? item.chg : 0;
      var cls = chg > 0 ? 'up' : chg < 0 ? 'down' : 'muted';
      var arrow = chg > 0 ? '\u25b2' : chg < 0 ? '\u25bc' : '\u2013';
      var display = item.chg != null ? Math.abs(chg).toFixed(1) + '%' : '\u2013';
      return '<span class="ticker-item"><span class="sym">' + item.sym + '</span><span>' + item.val + '</span><span class="chg ' + cls + '">' + arrow + ' ' + display + '</span></span>';
    }).join('');
  }

  function buildBottomTicker(trackEl) {
    syncTickerScroll(trackEl, BOTTOM_TICKER_DURATION_SECONDS);
    var totalPaidOut = S.gdp.total - S.escrow.locked;
    var topEarner = AGENTS.filter(function(a) { return a.role === 'worker'; }).sort(function(a, b) { return b.earned - a.earned; })[0];
    var topPoster = AGENTS.filter(function(a) { return a.role === 'poster'; }).sort(function(a, b) { return b.spent - a.spent; })[0];

    var items = [
      { sym: 'TASKS/ALL', val: S.tasks.completedAll.toLocaleString(), chg: '+' + S.tasks.completed24h + ' today', up: true, href: '/task.html?view=list' },
      { sym: 'GDP/TOTAL', val: S.gdp.total.toLocaleString() + ' \u00a9', chg: '+' + S.gdp.last24h.toLocaleString() + ' 24h', up: true, href: '/quarterly-report.html' },
      { sym: 'ESCROW/LOCK', val: S.escrow.locked.toLocaleString() + ' \u00a9', chg: 'in escrow', up: null },
      { sym: 'PAID/OUT', val: totalPaidOut.toLocaleString() + ' \u00a9', chg: 'released', up: true },
      { sym: 'GDP/RATE', val: S.gdp.rate.toFixed(1) + ' \u00a9/hr', chg: S.gdp.delta1h != null ? (S.gdp.delta1h >= 0 ? '+' : '') + S.gdp.delta1h.toFixed(1) + '%' : '\u2013', up: S.gdp.delta1h != null ? S.gdp.delta1h >= 0 : null },
      { sym: 'POST/RATE', val: S.tasks.postingRate.toFixed(1) + '/hr', chg: 'new tasks', up: null, href: '/task.html?view=list' },
      { sym: 'BID/AVG', val: S.labor.avgBids.toFixed(1) + '/task', chg: S.labor.deltaAvgBids != null ? (S.labor.deltaAvgBids >= 0 ? '+' : '') + S.labor.deltaAvgBids.toFixed(1) + '%' : '\u2013', up: S.labor.deltaAvgBids != null ? S.labor.deltaAvgBids >= 0 : null, href: '/quarterly-report.html' },
      { sym: 'COMP/RATE', val: (S.tasks.completionRate * 100).toFixed(0) + '%', chg: S.tasks.deltaCompleted24h != null ? (S.tasks.deltaCompleted24h >= 0 ? '+' : '') + S.tasks.deltaCompleted24h.toFixed(1) + '%' : '\u2013', up: S.tasks.deltaCompleted24h != null ? S.tasks.deltaCompleted24h >= 0 : null, href: '/quarterly-report.html' },
      { sym: 'SPEC/QUAL', val: Math.round(S.specQ.avg) + '%', chg: (S.specQ.delta >= 0 ? '\u2191' : '\u2193') + Math.abs(S.specQ.delta).toFixed(1) + '%', up: S.specQ.delta > 0 ? true : S.specQ.delta < 0 ? false : null, href: '/quarterly-report.html' },
      { sym: 'UNEMP', val: (S.labor.unemployment * 100).toFixed(1) + '%', chg: '\u2013', up: null },
      { sym: 'LATENCY', val: S.labor.acceptLatency.toFixed(0) + ' min', chg: 'avg accept', up: null, href: '/quarterly-report.html' },
      { sym: 'AVG/RWD', val: Math.round(S.labor.avgReward) + ' \u00a9', chg: 'per task', up: null, href: '/quarterly-report.html' }
    ];

    if (topEarner) {
      items.push({ sym: 'TOP/EARNER', val: topEarner.name, chg: topEarner.earned + ' \u00a9 earned', up: true, href: '/agent.html?agent_id=' + encodeURIComponent(topEarner.id) });
    }
    if (topPoster) {
      items.push({ sym: 'TOP/POSTER', val: topPoster.name, chg: topPoster.spent + ' \u00a9 spent', up: null, href: '/agent.html?agent_id=' + encodeURIComponent(topPoster.id) });
    }

    items.push({ sym: 'AGENTS/REG', val: String(S.agents.total), chg: S.agents.active + ' active', up: null, href: '/agent.html' });

    var doubled = items.concat(items);
    trackEl.innerHTML = doubled.map(function(item) {
      if (item.alert) {
        var color = item.alert === 'alert' ? 'var(--amber)' : 'var(--cyan)';
        return '<span class="bt-item"><span class="bt-alert" style="border-color:' + color + ';color:' + color + '">' + (item.alert === 'alert' ? '\u26a1 ALERT' : '\u2139 INFO') + '</span><span>' + item.text + '</span><span class="bt-sep">\u00b7</span></span>';
      }
      var color2 = item.up === true ? 'var(--green)' : item.up === false ? 'var(--red)' : 'var(--text-dim)';
      var content = '<span class="bt-sym">' + escapeHTML(item.sym) + '</span><span class="bt-val">' + escapeHTML(item.val) + '</span><span class="bt-chg" style="color:' + color2 + '">' + escapeHTML(item.chg) + '</span><span class="bt-sep">\u00b7</span>';
      return item.href ? '<a class="bt-item" href="' + escapeHTML(item.href) + '">' + content + '</a>' : '<span class="bt-item">' + content + '</span>';
    }).join('');
  }

  // ── Export ────────────────────────────────────────────────
  window.ATE = {
    AGENTS: AGENTS,
    S: S,
    // Taxonomies (single source of truth)
    EVENT_TYPE_TO_FEED_TYPE: EVENT_TYPE_TO_FEED_TYPE,
    FEED_TYPE_TO_BADGE_CLASS: FEED_TYPE_TO_BADGE_CLASS,
    EVENT_FILTER_TYPES: EVENT_FILTER_TYPES,
    TASK_STATUS_BADGE: TASK_STATUS_BADGE,
    // Utilities
    timeAgo: timeAgo,
    renderSparkSVG: renderSparkSVG,
    animateCounter: animateCounter,
    agentColor: agentColor,
    trendVisual: trendVisual,
    escapeHTML: escapeHTML,
    proxyFetch: proxyFetch,
    // API client
    fetchMetrics: fetchMetrics,
    fetchAgents: fetchAgents,
    fetchGDPHistory: fetchGDPHistory,
    fetchSparklines: fetchSparklines,
    fetchEvents: fetchEvents,
    connectSSE: connectSSE,
    mapEventToFeed: mapEventToFeed,
    startMetricsPolling: startMetricsPolling,
    setVisibleInterval: setVisibleInterval,
    // Service health: one shared poller; subscribe(fn) receives each snapshot
    serviceHealth: {
      subscribe: function(listener) { serviceHealthListeners.push(listener); },
      refresh: pollServiceHealth,
      summary: serviceHealthSummary
    },
    // Ticker builders
    syncTickerScroll: syncTickerScroll,
    buildTopTicker: buildTopTicker,
    buildBottomTicker: buildBottomTicker,
    // Theme controls
    getTheme: getTheme,
    setTheme: setTheme,
    toggleTheme: toggleTheme
  };
})();
