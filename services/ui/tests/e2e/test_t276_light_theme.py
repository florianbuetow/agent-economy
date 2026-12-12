"""T-276 E2E acceptance tests for light theme and top-right header theme toggle."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

import pytest
from playwright.sync_api import expect

if TYPE_CHECKING:
    from playwright.sync_api import Page

pytestmark = [pytest.mark.e2e, pytest.mark.integration]

ALL_ROUTES = (
    "/",
    "/observatory.html",
    "/task.html",
    "/agent.html",
    "/quarterly-report.html",
    "/services.html",
)

NAV_CONTROL_ROWS_SCRIPT = """
() => {
  const centres = [...document.querySelectorAll('nav.nav a, nav.nav button')].map((control) => {
    const box = control.getBoundingClientRect();
    return Math.round(box.top + box.height / 2);
  });
  return new Set(centres).size;
}
"""


def test_light_theme_toggle_persists_across_live_server_pages_without_csp_errors(
    e2e_page: Page,
    e2e_server: str,
) -> None:
    """Header toggle switches to light theme, persists across all served pages, and obeys CSP."""
    csp_errors: list[str] = []
    page_errors: list[str] = []
    e2e_page.on(
        "console",
        lambda msg: csp_errors.append(msg.text) if "Content Security Policy" in msg.text else None,
    )
    e2e_page.on("pageerror", lambda err: page_errors.append(str(err)))

    e2e_page.set_viewport_size({"width": 1440, "height": 900})
    e2e_page.goto(f"{e2e_server}/")

    toggle = e2e_page.locator("nav #theme-toggle")
    expect(toggle).to_be_visible()
    expect(e2e_page.locator("html")).to_have_attribute("data-theme", "dark")

    # Landing nav stays on a single row at 1440px even with the new toggle button.
    assert e2e_page.evaluate(NAV_CONTROL_ROWS_SCRIPT) == 1

    toggle.click()
    expect(e2e_page.locator("html")).to_have_attribute("data-theme", "light")
    expect(toggle).to_have_accessible_name(re.compile(r"Switch to Dark theme", re.IGNORECASE))

    for route in ALL_ROUTES:
        e2e_page.goto(f"{e2e_server}{route}")
        expect(e2e_page.locator("html")).to_have_attribute("data-theme", "light")
        route_toggle = e2e_page.locator("nav #theme-toggle")
        expect(route_toggle).to_be_visible()
        box = route_toggle.bounding_box()
        assert box is not None
        assert box["x"] > 720
        assert box["x"] + box["width"] <= 1440 + 1

    # Switch back to dark mode from an inner page and verify landing returns dark.
    e2e_page.locator("nav #theme-toggle").click()
    expect(e2e_page.locator("html")).to_have_attribute("data-theme", "dark")
    e2e_page.goto(f"{e2e_server}/")
    expect(e2e_page.locator("html")).to_have_attribute("data-theme", "dark")

    assert csp_errors == []
    assert page_errors == []
