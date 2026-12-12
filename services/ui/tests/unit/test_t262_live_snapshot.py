"""A single concurrent change must reach the task page."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
import test_q_task_overview_browser as overview
from playwright.sync_api import expect

if TYPE_CHECKING:
    from playwright.sync_api import Browser

pytestmark = pytest.mark.unit
browser = overview.browser


def test_event_cursor_precedes_initial_detail_snapshot(browser: Browser) -> None:
    harness = overview._Harness(overview._task("open"))
    page = overview._open(browser, harness)
    try:
        page.wait_for_function("window.__sse.length === 1")
        cursor = harness.requested.index("/api/events?limit=1")
        snapshot = harness.requested.index("/api/tasks/t-job")
        assert cursor < snapshot
        assert page.evaluate("window.__sse[0].url").endswith("last_event_id=3")
        harness.task["title"] = "One more event"
        page.evaluate("window.__pushEvent({event_id:4, task_id:'t-job', event_type:'x'})")
        expect(page.locator("#task-orientation h1")).to_have_text("One more event")
    finally:
        page.close()


def test_old_detail_cannot_replace_newer_event_snapshot(browser: Browser) -> None:
    harness = overview._Harness(overview._task("open"))
    page = overview._open(browser, harness)
    try:
        page.wait_for_function("window.__sse.length === 1")
        page.evaluate(
            """old => {
              const fetch = window.fetch;
              window.fetch = (url, opts) => {
                if (url !== '/api/tasks/t-job') return fetch(url, opts);
                window.fetch = fetch;
                return new Promise(resolve => {
                  window.releaseOld = () => resolve(new Response(JSON.stringify(old)));
                });
              };
              window.__pushEvent({event_id:4,task_id:'t-job',event_type:'x'});
            }""",
            harness.task,
        )
        harness.task.update(title="Latest snapshot", lifecycle_version=4)
        page.evaluate("window.__pushEvent({event_id:5,task_id:'t-job',event_type:'x'})")
        title = page.locator("#task-orientation h1")
        expect(title).to_have_text("Latest snapshot")
        page.evaluate(
            "async () => { window.releaseOld(); await new Promise(requestAnimationFrame); }"
        )
        assert title.inner_text() == "Latest snapshot"
    finally:
        page.close()
