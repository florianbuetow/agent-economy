(function() {
  'use strict';

  // The seven rows are in the HTML; this script only fills in what the shared
  // poller (ATE.serviceHealth in shared.js) measured. It makes no request itself.
  var STATE_WORD = { healthy: 'Healthy', degraded: 'Degraded', unavailable: 'Unavailable' };
  var DETAIL_WORD = {
    non_ok_status: 'reported a non-ok status',
    timed_out: 'timed out',
    no_response: 'no response',
    error: 'error'
  };

  var list = document.getElementById('service-list');
  var listError = document.getElementById('service-list-error');
  var pollInfo = document.getElementById('service-poll-info');
  var refreshButton = document.getElementById('service-refresh');

  function pad(value) {
    return value < 10 ? '0' + value : String(value);
  }

  /** Local HH:MM:SS, with the date in front when it is not today. */
  function clockTime(iso) {
    var date = new Date(iso);
    if (isNaN(date.getTime())) return 'unknown';
    var time = pad(date.getHours()) + ':' + pad(date.getMinutes()) + ':' + pad(date.getSeconds());
    if (date.toDateString() === new Date().toDateString()) return time;
    return date.getFullYear() + '-' + pad(date.getMonth() + 1) + '-' + pad(date.getDate()) + ' ' + time;
  }

  // Writing only real changes keeps the live region quiet between polls.
  function setText(element, text) {
    if (element && element.textContent !== text) element.textContent = text;
  }

  function setTime(element, iso, missing) {
    if (!element) return;
    if (iso) {
      element.setAttribute('datetime', iso);
      setText(element, clockTime(iso));
    } else {
      element.removeAttribute('datetime');
      setText(element, missing);
    }
  }

  function previousState(report, serviceId) {
    if (!report) return null;
    var match = report.services.filter(function(service) { return service.id === serviceId; })[0];
    return match ? match.state : null;
  }

  function renderRow(row, service, snapshot) {
    var word = STATE_WORD[service.state] || 'Unknown';
    var detail = '';
    if (service.state === 'healthy') {
      var before = previousState(snapshot.previous, service.id);
      if (!snapshot.failed && before !== null && before !== 'healthy') {
        word = 'Healthy (recovered ' + clockTime(service.checked_at) + ')';
      }
    } else {
      detail = DETAIL_WORD[service.detail] || '';
    }
    if (row.getAttribute('data-state') !== service.state) row.setAttribute('data-state', service.state);
    setText(row.querySelector('.service-name'), service.name);
    setText(row.querySelector('.status-badge'), word);
    setText(row.querySelector('.svc-detail'), detail);
    setTime(row.querySelector('.svc-checked'), service.checked_at, 'unknown');
    setTime(row.querySelector('.svc-last-healthy'), service.last_healthy_at, 'not since UI start');
  }

  function render(snapshot) {
    var report = snapshot.report;
    var rows = list.querySelectorAll('[data-service-id]');

    if (report) {
      report.services.forEach(function(service) {
        var row = list.querySelector('[data-service-id="' + service.id + '"]');
        if (row) renderRow(row, service, snapshot);
      });
      var seconds = report.poll_interval_seconds;
      setText(
        pollInfo,
        'Checks every ' + seconds + (seconds === 1 ? ' second' : ' seconds') +
          ' · last result ' + clockTime(report.checked_at)
      );
    }

    rows.forEach(function(row) {
      if (snapshot.failed && report) {
        row.setAttribute('data-stale', 'true');
      } else {
        row.removeAttribute('data-stale');
      }
    });

    var again = snapshot.unconfigured
      ? ' This page has no poll interval, so it will not check again by itself; use Check now.'
      : ' Checking again automatically.';
    if (snapshot.failed) {
      setText(
        listError,
        (report
          ? 'The UI backend could not be reached. The rows below are the last results, from ' +
            clockTime(report.checked_at) + ', and may be out of date.'
          : 'The UI backend could not be reached, so no service has been checked yet.') + again
      );
      listError.hidden = false;
    } else if (snapshot.unconfigured) {
      setText(listError, 'This page was served without a poll interval, so the services are not being checked. Use Check now.');
      listError.hidden = false;
    } else {
      listError.hidden = true;
      setText(listError, '');
    }
  }

  ATE.serviceHealth.subscribe(render);
  refreshButton.addEventListener('click', function() {
    ATE.serviceHealth.refresh();
  });
})();
