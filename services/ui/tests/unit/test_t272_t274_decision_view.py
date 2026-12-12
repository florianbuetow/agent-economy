"""Decision summary and editing continuity on the live job page."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
import test_q_task_overview_browser as overview
from playwright.sync_api import expect

if TYPE_CHECKING:
    from playwright.sync_api import Browser

pytestmark = pytest.mark.unit
browser = overview.browser


def _review() -> overview._Harness:
    task = overview._task(
        "submitted",
        poster={"agent_id": overview.OPERATOR, "name": "Iris"},
        worker={"agent_id": "a-worker", "name": "Worker"},
        accepted_price=30,
    )
    task["deadlines"]["review_deadline"] = overview.FAR_FUTURE
    return overview._Harness(task)


@pytest.mark.parametrize("width", [390, 768, 1440])
def test_review_header_leads_to_decision_and_distinguishes_payment(
    browser: Browser, width: int
) -> None:
    page = overview._open(browser, _review())
    try:
        page.set_viewport_size({"width": width, "height": 840})
        header = page.locator("#task-orientation")
        expect(header).to_be_visible()
        summary = header.inner_text()
        assert "Poster" in summary
        assert "Review closes" in summary
        assert "2099" in summary
        assert "Offered reward 40" in summary
        assert "Accepted price 30" in summary
        assert "Held in escrow" in summary
        assert "Paid to the worker" not in summary
        header.get_by_role("link", name="Review delivery").click()
        expect(page.locator("#btn-approve")).to_be_in_viewport()
    finally:
        page.close()


def test_live_refresh_restores_selection_and_drops_ineligible_controls(browser: Browser) -> None:
    harness = _review()
    page = overview._open(browser, harness)
    try:
        page.wait_for_function("window.__sse.length === 1")
        page.locator("#btn-dispute-show").click()
        reason = page.locator("#f-dispute-reason")
        reason.fill("Missing calculation")
        reason.evaluate("el => el.setSelectionRange(2, 6)")
        harness.task["title"] = "Updated task"
        page.evaluate("window.__pushEvent({event_id:4,task_id:'t-job',event_type:'x'})")
        expect(page.locator("#task-orientation h1")).to_have_text("Updated task")
        expect(reason).to_be_focused()
        expect(reason).to_have_value("Missing calculation")
        assert reason.evaluate("el => [el.selectionStart,el.selectionEnd]") == [2, 6]
        harness.task.update(status="approved", lifecycle_version=4)
        page.evaluate("window.__pushEvent({event_id:5,task_id:'t-job',event_type:'x'})")
        expect(reason).to_have_count(0)
        expect(page.locator("#btn-approve")).to_have_count(0)
        assert not harness.writes
    finally:
        page.close()
