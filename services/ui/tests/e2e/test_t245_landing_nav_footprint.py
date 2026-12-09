"""T-245: the landing nav keeps its footprint with the Services link and indicator."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from playwright.sync_api import expect

if TYPE_CHECKING:
    from playwright.sync_api import Page

pytestmark = pytest.mark.e2e

NAV_ROWS_SCRIPT = """
() => {
  const centres = [...document.querySelectorAll('nav.nav a')].map((link) => {
    const box = link.getBoundingClientRect();
    return Math.round(box.top + box.height / 2);
  });
  return new Set(centres).size;
}
"""

SPLASH_SCRIPT = """
() => {
  const nav = document.querySelector('nav.nav').getBoundingClientRect();
  const splash = document.querySelector('.viewport-splash');
  return {
    headerBottom: nav.bottom + window.scrollY,
    splashMinHeight: parseFloat(getComputedStyle(splash).minHeight),
    viewportHeight: window.innerHeight,
  };
}
"""


@pytest.mark.parametrize("width,max_rows", [(1440, 1), (1280, 2)])
def test_landing_nav_rows_and_splash_height(
    e2e_page: Page,
    e2e_server: str,
    width: int,
    max_rows: int,
) -> None:
    """One nav line at 1440px, at most two at 1280px, and the splash ends at the fold."""
    e2e_page.set_viewport_size({"width": width, "height": 900})
    e2e_page.goto(e2e_server + "/")
    indicator = e2e_page.locator("nav #service-status")
    expect(indicator).to_have_text("Services OK")
    expect(indicator).to_be_visible()
    expect(e2e_page.locator("nav").get_by_role("link", name="Services", exact=True)).to_be_visible()

    assert e2e_page.evaluate(NAV_ROWS_SCRIPT) <= max_rows

    # The splash is sized from the measured ticker + nav height, wrapped or not.
    e2e_page.wait_for_function(
        "getComputedStyle(document.documentElement).getPropertyValue('--landing-header') !== ''"
    )
    layout = e2e_page.evaluate(SPLASH_SCRIPT)
    assert layout["splashMinHeight"] == pytest.approx(
        max(layout["viewportHeight"] - layout["headerBottom"], 480), abs=1
    )
