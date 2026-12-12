"""Browser regressions for job navigation and complete operator obligations."""

from __future__ import annotations

from typing import TYPE_CHECKING
from urllib.parse import parse_qs, urlparse

import pytest
import test_g1_task_page_browser as jobs
from playwright.sync_api import expect

if TYPE_CHECKING:
    from playwright.sync_api import Browser

pytestmark = pytest.mark.unit
browser = jobs.browser


def test_stale_list_response_cannot_replace_the_latest_filter(browser: Browser) -> None:
    page, _ = jobs._open(
        browser, "/task.html?view=list", lambda *_: {"tasks": [], "total_count": 0}
    )
    try:
        expect(page.locator("#needs-action")).to_contain_text("Nothing needs")
        page.evaluate("""() => {
          const fetch = window.fetch;
          window.fetch = (url, opts) => {
            if (!url.startsWith('/api/tasks?')) return fetch(url, opts);
            const status = new URL(url, location.href).searchParams.get('status');
            const reply = () => new Response(JSON.stringify({total_count:1,tasks:[
              {task_id:'t-' + status, title:'Result ' + status, status, reward:20}
            ]}));
            if (status === 'open') return new Promise(resolve => {
              window.releaseOld = () => resolve(reply());
            });
            return Promise.resolve(reply());
          };
        }""")
        status = page.locator("#task-filter-status")
        status.select_option("open")
        status.select_option("submitted")
        listing = page.locator("#task-list")
        expect(listing).to_contain_text("Result submitted")
        page.evaluate(
            "async () => { window.releaseOld(); await new Promise(requestAnimationFrame); }"
        )
        assert "Result submitted" in listing.inner_text()
        assert parse_qs(urlparse(page.url).query)["status"] == ["submitted"]
        page.go_back()
        expect(status).to_have_value("open")
    finally:
        page.close()


def test_job_filters_survive_direct_navigation(browser: Browser) -> None:
    page, _ = jobs._open(
        browser,
        "/task.html?view=list&scope=worker&status=accepted",
        lambda *_: {"tasks": [], "total_count": 0},
    )
    try:
        expect(page.locator("#task-filter-status")).to_have_value("accepted", timeout=2000)
        expect(page.locator("#task-filter-scope")).to_have_value("worker")
    finally:
        page.close()


@pytest.mark.parametrize("fail_second_page", [False, True])
def test_my_work_includes_later_bids_and_actionable_worker_tasks(
    browser: Browser, fail_second_page: bool
) -> None:
    def api(path: str, query: dict[str, list[str]]) -> dict[str, object] | None:
        if path.startswith("/api/tasks/"):
            return jobs._task(
                path.rsplit("/", maxsplit=1)[-1],
                "disputed",
                worker={"agent_id": jobs.OPERATOR},
                dispute={
                    "rebuttal_deadline": "2099-01-01T00:00:00Z",
                    "rebuttal": {"content": "sent"} if path.endswith("sent") else None,
                },
            )
        if query.get("poster_id") and query.get("status") == ["open"]:
            offset = int(query.get("offset", ["0"])[0])
            if offset and fail_second_page:
                return None
            rows = [jobs._list_item(f"quiet-{i}", "open") for i in range(100)]
            rows.append(jobs._list_item("last-bid", "open", 2))
            return {"tasks": rows[offset : offset + 100], "total_count": len(rows)}
        if query.get("worker_id"):
            status = query["status"][0]
            ids = ["deliver"] if status == "accepted" else ["respond", "sent"]
            return {"tasks": [jobs._list_item(i, status) for i in ids], "total_count": len(ids)}
        return {"tasks": [], "total_count": 0}

    page, _ = jobs._open(browser, "/task.html?view=list", api)
    try:
        panel = page.locator("#needs-action")
        expect(panel).to_contain_text("Title deliver", timeout=3000)
        expect(panel).to_contain_text("Title respond")
        expect(panel).not_to_contain_text("Title sent")
        expect(panel).not_to_contain_text("Nothing needs")
        if fail_second_page:
            expect(panel).to_contain_text("could not be loaded")
        else:
            expect(panel).to_contain_text("Title last-bid")
    finally:
        page.close()
