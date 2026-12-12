"""E2E tests for live Observatory updates and scrolling ticker banners."""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import pytest

from .helpers.db_helpers import (
    get_writable_db_connection,
    insert_event,
    wait_for_sse_update,
)
from .pages.observatory import ObservatoryPage

if TYPE_CHECKING:
    from pathlib import Path

    from playwright.sync_api import Page


def _assert_ticker_scrolls(page: Page, selector: str) -> None:
    """Assert a ticker track is immediately visible and actively scrolling."""
    track = page.locator(selector)
    track.wait_for(state="visible")
    page.wait_for_function(
        "(sel) => document.querySelectorAll(sel + ' > *').length >= 10",
        arg=selector,
        timeout=10_000,
    )

    style = page.evaluate(
        """(sel) => {
            const el = document.querySelector(sel);
            const cs = window.getComputedStyle(el);
            return {
                animationName: cs.animationName,
                animationPlayState: cs.animationPlayState,
            };
        }""",
        selector,
    )
    assert style["animationName"] == "ticker-scroll"
    assert style["animationPlayState"] == "running"

    box_before = track.bounding_box()
    assert box_before is not None
    viewport = page.viewport_size
    assert viewport is not None
    assert box_before["x"] < viewport["width"]

    page.wait_for_timeout(400)
    box_after = track.bounding_box()
    assert box_after is not None
    assert box_after["x"] < box_before["x"]


@pytest.mark.e2e
def test_top_ticker_scrolls_even_with_reduced_motion(
    e2e_page: Page,
    e2e_server: str,
) -> None:
    """Landing top ticker banner scrolls continuously even under reduced motion."""
    e2e_page.emulate_media(reduced_motion="reduce")
    e2e_page.goto(f"{e2e_server}/", wait_until="domcontentloaded")
    _assert_ticker_scrolls(e2e_page, "#ticker-track")


@pytest.mark.e2e
def test_bottom_ticker_scrolls_even_with_reduced_motion(
    e2e_page: Page,
    e2e_server: str,
) -> None:
    """Observatory bottom ticker banner scrolls continuously even under reduced motion."""
    e2e_page.emulate_media(reduced_motion="reduce")
    observatory = ObservatoryPage(e2e_page, e2e_server)
    observatory.navigate()
    _assert_ticker_scrolls(e2e_page, "#bottom-ticker-track")


@pytest.mark.e2e
def test_observatory_streams_multi_step_demo_lifecycle_live(
    e2e_page: Page,
    e2e_server: str,
    e2e_db_path: Path,
) -> None:
    """Observatory receives a multi-step demo lifecycle sequence live over SSE without reload."""
    observatory = ObservatoryPage(e2e_page, e2e_server)
    with e2e_page.expect_response(
        lambda resp: "/api/events/stream" in resp.url and resp.status == 200,
        timeout=10_000,
    ):
        observatory.navigate()

    run_tag = str(int(time.time() * 1000))
    lifecycle_steps = [
        ("board", "task.created", "TASK", f"Demo {run_tag}: task posted"),
        ("board", "task.accepted", "CONTRACT", f"Demo {run_tag}: bid accepted"),
        ("board", "task.submitted", "SUBMIT", f"Demo {run_tag}: deliverable submitted"),
        ("board", "task.approved", "PAYOUT", f"Demo {run_tag}: task approved"),
        ("bank", "escrow.split", "PAYOUT", f"Demo {run_tag}: escrow settled"),
        ("board", "task.disputed", "DISPUTE", f"Demo {run_tag}: task disputed"),
        ("board", "task.ruled", "RULING", f"Demo {run_tag}: court ruled"),
    ]

    conn = get_writable_db_connection(e2e_db_path)
    try:
        for source, event_type, expected_badge, summary in lifecycle_steps:
            insert_event(
                conn,
                event_source=source,
                event_type=event_type,
                summary=summary,
                payload="{}",
                task_id="t-task1",
                agent_id="a-alice",
            )
            wait_for_sse_update(e2e_page, timeout=8_000)
            top = observatory.get_feed_items()[0]
            assert top["badge"] == expected_badge
            assert summary in top["text"]
    finally:
        conn.close()


def _read_ticker_phase_seconds(page: Page, selector: str) -> float:
    """Return the negative animationDelay magnitude in seconds for a synced ticker."""
    delay_text: str = page.evaluate(
        "(sel) => window.getComputedStyle(document.querySelector(sel)).animationDelay",
        selector,
    )
    assert delay_text.endswith("s")
    delay = float(delay_text[:-1])
    assert delay < 0.0
    return -delay


@pytest.mark.e2e
def test_bottom_ticker_continues_scrolling_across_page_navigation(
    e2e_page: Page,
    e2e_server: str,
) -> None:
    """Bottom ticker keeps scrolling without resetting to 0s when changing pages."""
    e2e_page.emulate_media(reduced_motion="reduce")

    pages_and_selectors = [
        ("/observatory.html", "#bottom-ticker-track"),
        ("/task.html?view=list", "#ticker-track"),
        ("/agent.html", "#ticker-track"),
        ("/quarterly-report.html", "#ticker-track"),
        ("/", "#news-track"),
    ]

    previous_phase: float | None = None
    for path, selector in pages_and_selectors:
        e2e_page.goto(f"{e2e_server}{path}", wait_until="domcontentloaded")
        _assert_ticker_scrolls(e2e_page, selector)
        phase = _read_ticker_phase_seconds(e2e_page, selector)
        if previous_phase is not None:
            # Wall-clock phase advances modulo 60s instead of resetting to 0.
            delta = (phase - previous_phase) % 60.0
            assert 0.0 < delta < 15.0
        previous_phase = phase
