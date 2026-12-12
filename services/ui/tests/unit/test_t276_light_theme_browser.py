"""T-276 unit browser acceptance tests for light theme and top-right header toggle."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import unquote, urlparse

import pytest
from playwright.sync_api import expect, sync_playwright

if TYPE_CHECKING:
    from collections.abc import Generator

    from playwright.sync_api import Browser, BrowserContext, Page, Route

pytestmark = pytest.mark.unit

WEB = Path(__file__).resolve().parents[2] / "data/web"
BASE = "http://theme.test"
ALL_PAGES = (
    "/index.html",
    "/observatory.html",
    "/task.html",
    "/agent.html",
    "/quarterly-report.html",
    "/services.html",
)

CONTRAST_SCRIPT = """
(element) => {
  const parse = (value) => {
    const rgbMatch = value.match(/^rgba?\\(([^)]+)\\)$/);
    if (rgbMatch) {
      const parts = rgbMatch[1].split(/[\\s,\\/]+/).filter(Boolean).map(Number);
      return { r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1 };
    }
    const srgbMatch = value.match(/^color\\(srgb\\s+([^)]+)\\)$/);
    if (srgbMatch) {
      const parts = srgbMatch[1].split(/[\\s\\/]+/).filter(Boolean).map(Number);
      return {
        r: parts[0] * 255,
        g: parts[1] * 255,
        b: parts[2] * 255,
        a: parts.length > 3 ? parts[3] : 1,
      };
    }
    throw new Error('unsupported colour: ' + value);
  };
  const over = (top, bottom) => ({
    r: top.r * top.a + bottom.r * (1 - top.a),
    g: top.g * top.a + bottom.g * (1 - top.a),
    b: top.b * top.a + bottom.b * (1 - top.a),
    a: 1,
  });
  const luminance = (colour) => {
    const channel = (value) => {
      const unit = value / 255;
      return unit <= 0.03928 ? unit / 12.92 : Math.pow((unit + 0.055) / 1.055, 2.4);
    };
    return 0.2126 * channel(colour.r) + 0.7152 * channel(colour.g) + 0.0722 * channel(colour.b);
  };
  const layers = [];
  for (let node = element; node; node = node.parentElement) {
    layers.unshift(parse(getComputedStyle(node).backgroundColor));
  }
  let background = { r: 255, g: 255, b: 255, a: 1 };
  for (const layer of layers) background = over(layer, background);
  const text = over(parse(getComputedStyle(element).color), background);
  const lighter = Math.max(luminance(text), luminance(background));
  const darker = Math.min(luminance(text), luminance(background));
  return (lighter + 0.05) / (darker + 0.05);
}
"""

BG_LUMINANCE_SCRIPT = """
() => {
  const match = getComputedStyle(document.body).backgroundColor.match(/^rgba?\\(([^)]+)\\)$/);
  if (!match) throw new Error('unexpected background colour');
  const [r, g, b] = match[1].split(/[\\s,\\/]+/).filter(Boolean).map(Number);
  const channel = (value) => {
    const unit = value / 255;
    return unit <= 0.03928 ? unit / 12.92 : Math.pow((unit + 0.055) / 1.055, 2.4);
  };
  return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
}
"""


@pytest.fixture(scope="module")
def browser() -> Generator[Browser, None, None]:
    with sync_playwright() as playwright:
        instance = playwright.chromium.launch(headless=True)
        try:
            yield instance
        finally:
            instance.close()


def _attach_routes(context: BrowserContext) -> None:
    def respond(route: Route) -> None:
        parsed = urlparse(route.request.url)
        decoded = unquote(parsed.path)
        target = "/index.html" if decoded == "/" else decoded
        relative = target.removeprefix("/")
        if target in ALL_PAGES:
            route.fulfill(status=200, content_type="text/html", body=(WEB / relative).read_text())
        elif target == "/assets/style.css":
            route.fulfill(
                status=200,
                content_type="text/css",
                body=(WEB / "assets/style.css").read_text(),
            )
        elif target.startswith("/assets/") and (WEB / relative).is_file():
            route.fulfill(
                status=200,
                content_type="application/javascript",
                body=(WEB / relative).read_text(),
            )
        elif target == "/api/proxy/identity":
            route.fulfill(status=200, json={"agent_id": "a-operator"})
        elif target == "/api/proxy/browser-config":
            route.fulfill(
                status=200,
                json={"csrf_header_name": "X-ATE-CSRF", "csrf_header_value": "local-operator"},
            )
        elif target == "/api/agents":
            route.fulfill(status=200, json={"agents": []})
        elif target == "/api/events":
            route.fulfill(status=200, json={"events": [], "has_more": False})
        elif target == "/api/tasks":
            route.fulfill(status=200, json={"tasks": [], "total_count": 0})
        else:
            route.fulfill(status=503, json={"error": "unavailable"})

    context.route("**/*", respond)


def _new_context(browser: Browser) -> BrowserContext:
    context = browser.new_context(viewport={"width": 1440, "height": 900})
    context.add_init_script(
        """
        window.EventSource = class {
          addEventListener() {}
          close() {}
        };
        """
    )
    _attach_routes(context)
    return context


@pytest.mark.parametrize("page_path", ALL_PAGES)
def test_every_page_has_top_right_header_theme_toggle(
    browser: Browser,
    page_path: str,
) -> None:
    """Every page renders a visible theme toggle button at the top right of the header nav."""
    context = _new_context(browser)
    try:
        page = context.new_page()
        page.goto(BASE + page_path)
        toggle = page.locator("nav #theme-toggle")
        expect(toggle).to_be_visible()
        expect(toggle).to_have_attribute("type", "button")
        expect(toggle).to_have_accessible_name(re.compile(r"Switch to Light theme", re.IGNORECASE))

        nav_box = page.locator("nav").bounding_box()
        btn_box = toggle.bounding_box()
        brand_box = page.locator("nav a[href='/']").first.bounding_box()
        assert nav_box is not None
        assert btn_box is not None
        assert brand_box is not None
        assert btn_box["x"] > 720
        assert btn_box["x"] > brand_box["x"] + brand_box["width"]
        assert btn_box["x"] + btn_box["width"] <= 1440 + 1
    finally:
        context.close()


def test_toggle_switches_theme_and_persists_across_reload_and_pages(browser: Browser) -> None:
    """Clicking the toggle switches dark -> light -> dark and persists across navigation."""
    context = _new_context(browser)
    try:
        page = context.new_page()
        page.goto(BASE + "/index.html")

        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == "dark"
        assert page.evaluate(BG_LUMINANCE_SCRIPT) < 0.05

        toggle = page.locator("nav #theme-toggle")
        toggle.click()

        expect(page.locator("html")).to_have_attribute("data-theme", "light")
        assert page.evaluate("getComputedStyle(document.documentElement).colorScheme") == "light"
        assert page.evaluate(BG_LUMINANCE_SCRIPT) > 0.80
        expect(toggle).to_have_accessible_name(re.compile(r"Switch to Dark theme", re.IGNORECASE))
        assert page.evaluate("window.localStorage.getItem('ate-theme')") == "light"

        # Navigate across inner pages and reload: light theme remains active.
        for destination in ("/observatory.html", "/task.html", "/services.html"):
            page.goto(BASE + destination)
            expect(page.locator("html")).to_have_attribute("data-theme", "light")
            assert page.evaluate(BG_LUMINANCE_SCRIPT) > 0.80
            expect(page.locator("nav #theme-toggle")).to_have_accessible_name(
                re.compile(r"Switch to Dark theme", re.IGNORECASE)
            )

        page.reload()
        expect(page.locator("html")).to_have_attribute("data-theme", "light")

        # Keyboard activation toggles back to dark theme.
        page.locator("nav #theme-toggle").focus()
        page.locator("nav #theme-toggle").press("Enter")
        expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        assert page.evaluate(BG_LUMINANCE_SCRIPT) < 0.05
        assert page.evaluate("window.localStorage.getItem('ate-theme')") == "dark"
    finally:
        context.close()


def test_light_theme_tokens_and_badges_meet_wcag_aa_contrast(browser: Browser) -> None:
    """All light-mode text roles, buttons, status badges and feed badges meet 4.5:1 contrast."""
    context = _new_context(browser)
    try:
        page: Page = context.new_page()
        page.set_content(
            """<!DOCTYPE html>
            <html lang="en" data-theme="light">
            <head><style>"""
            + (WEB / "assets/style.css").read_text()
            + """</style></head>
            <body data-page="observatory">
              <nav class="topnav">
                <a class="topnav-brand" href="/">
                  <span class="topnav-logo">ATE</span>
                  <span class="topnav-sub">Agent Task Economy</span>
                </a>
                <div class="topnav-links">
                  <a class="topnav-link" href="/">Home</a>
                  <a class="topnav-link active" href="/observatory.html">Observatory</a>
                  <a class="service-status" id="st-ok" data-state="ok">Services OK</a>
                  <a class="service-status" id="st-down" data-state="down">1 of 7 down</a>
                  <a class="service-status" id="st-deg" data-state="degraded">1 degraded</a>
                  <a class="service-status" id="st-unk" data-state="unknown">Status unknown</a>
                  <button class="theme-toggle" id="theme-toggle" type="button">Dark</button>
                </div>
              </nav>
              <div class="card" id="sample-card" style="padding:16px">
                <p id="txt-primary">Primary body text</p>
                <p id="txt-mid" class="muted">Secondary mid text</p>
                <p id="txt-dim" class="dim">Dim metadata label</p>
                <p id="txt-up" class="up">+12.4%</p>
                <p id="txt-down" class="down">-3.2%</p>
                <p id="txt-cyan" class="cyan">Cyan link</p>
                <p id="txt-yellow" class="yellow">Yellow highlight</p>
                <p id="txt-orange" class="orange">Amber highlight</p>
                <button class="nav-btn" id="btn-outline" type="button">Outline</button>
                <button class="nav-btn solid" id="btn-solid" type="button">Solid CTA</button>
                <button class="btn btn-cyan solid" id="btn-cyan-solid" type="button">Post</button>
                <button class="btn btn-green solid" id="btn-green-solid" type="button">Pay</button>
                <span class="status-badge status-open" id="sb-open">OPEN</span>
                <span class="status-badge status-bidding" id="sb-bidding">BIDDING</span>
                <span class="status-badge status-active" id="sb-active">ACTIVE</span>
                <span class="status-badge status-submitted" id="sb-submitted">SUBMITTED</span>
                <span class="status-badge status-review" id="sb-review">REVIEW</span>
                <span class="status-badge status-approved" id="sb-approved">APPROVED</span>
                <span class="status-badge status-disputed" id="sb-disputed">DISPUTED</span>
                <span class="status-badge status-ruled" id="sb-ruled">RULED</span>
              </div>
              <div class="feed-item" style="background:var(--bg-hover)">
                <span class="feed-badge badge-task" id="fb-task">TASK</span>
                <span class="feed-badge badge-bid" id="fb-bid">BID</span>
                <span class="feed-badge badge-payout" id="fb-payout">PAYOUT</span>
                <span class="feed-badge badge-salary" id="fb-salary">SALARY</span>
                <span class="feed-badge badge-contract" id="fb-contract">CONTRACT</span>
                <span class="feed-badge badge-submit" id="fb-submit">SUBMIT</span>
                <span class="feed-badge badge-escrow" id="fb-escrow">ESCROW</span>
                <span class="feed-badge badge-rep" id="fb-rep">REP</span>
                <span class="feed-badge badge-dispute" id="fb-dispute">DISPUTE</span>
                <span class="feed-badge badge-ruling" id="fb-ruling">RULING</span>
                <span class="feed-badge badge-cancel" id="fb-cancel">CANCEL</span>
                <span class="feed-badge badge-agent" id="fb-agent">AGENT</span>
                <span class="feed-badge badge-review" id="fb-review">REVIEW</span>
              </div>
            </body></html>"""
        )

        selectors = [
            ".topnav-logo",
            ".topnav-sub",
            ".topnav-link",
            ".topnav-link.active",
            "#st-ok",
            "#st-down",
            "#st-deg",
            "#st-unk",
            "#theme-toggle",
            "#txt-primary",
            "#txt-mid",
            "#txt-dim",
            "#txt-up",
            "#txt-down",
            "#txt-cyan",
            "#txt-yellow",
            "#txt-orange",
            "#btn-outline",
            "#btn-solid",
            "#btn-cyan-solid",
            "#btn-green-solid",
            "#sb-open",
            "#sb-bidding",
            "#sb-active",
            "#sb-submitted",
            "#sb-review",
            "#sb-approved",
            "#sb-disputed",
            "#sb-ruled",
            "#fb-task",
            "#fb-bid",
            "#fb-payout",
            "#fb-salary",
            "#fb-contract",
            "#fb-submit",
            "#fb-escrow",
            "#fb-rep",
            "#fb-dispute",
            "#fb-ruling",
            "#fb-cancel",
            "#fb-agent",
            "#fb-review",
        ]
        for selector in selectors:
            ratio = page.locator(selector).first.evaluate(CONTRAST_SCRIPT)
            assert ratio >= 4.5, f"{selector} contrast in light theme is {ratio:.2f}:1 (< 4.5:1)"
    finally:
        context.close()
