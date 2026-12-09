"""T-244 acceptance: the service-health page and the nav indicator in a real browser.

This module runs its own isolated UI child process whose ``service_health``
config points at six fake upstream ``/health`` servers on ephemeral loopback
ports (``tests/fakes/t244_health_upstreams.py``). The fakes live in the pytest
process, so a test takes one service down, degrades it or brings it back while
the UI keeps running, and the browser must show the change by the next poll.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

import httpx
import pytest
from playwright.sync_api import expect

from ._fixture_support import (
    _child_environment,
    _create_server_socket,
    _stop_server,
    _wait_for_server,
    provision_e2e_operator,
)
from .pages.services import ServicesPage

FAKES_DIR = Path(__file__).resolve().parents[1] / "fakes"
if str(FAKES_DIR) not in sys.path:
    sys.path.insert(0, str(FAKES_DIR))

from t244_health_upstreams import (  # noqa: E402
    SERVICE_IDS,
    SERVICE_NAMES,
    UPSTREAM_IDS,
    FakeHealthUpstreams,
    render_ui_config_without_service_health,
)

if TYPE_CHECKING:
    from collections.abc import Iterator

    from playwright.sync_api import BrowserContext, Page, Route

pytestmark = pytest.mark.e2e

UI_SERVICE_ROOT = Path(__file__).resolve().parents[2]
E2E_SUPPORT = Path(__file__).resolve().parent

POLL_INTERVAL_SECONDS = 1
TIMEOUT_SECONDS = 1
# "By the next poll": one interval, one bounded check, and at most 1s of slack.
NEXT_POLL_MS = (POLL_INTERVAL_SECONDS + TIMEOUT_SECONDS) * 1000 + 1000

ALL_PAGES = [
    "/",
    "/observatory.html",
    "/task.html",
    "/agent.html",
    "/quarterly-report.html",
    "/services.html",
]

CHECKING = re.compile(r"^\s*Checking\b")
HEALTHY = re.compile(r"^\s*Healthy\b")
DEGRADED = re.compile(r"^\s*Degraded\b")
UNAVAILABLE = re.compile(r"^\s*Unavailable\b")
RECOVERED = re.compile(r"^\s*Healthy\b.*recovered", re.DOTALL)
CLOCK_TIME = re.compile(r"\d{1,2}:\d{2}:\d{2}")

SMALL_TEXT_SCRIPT = """
() => {
  const small = [];
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    const text = node.textContent.trim();
    const element = node.parentElement;
    if (!text || !element || ['SCRIPT', 'STYLE', 'NOSCRIPT'].includes(element.tagName)) continue;
    const style = getComputedStyle(element);
    const box = element.getBoundingClientRect();
    if (style.display === 'none' || style.visibility === 'hidden') continue;
    if (box.width === 0 || box.height === 0) continue;
    const size = parseFloat(style.fontSize);
    if (size < 11) {
      small.push(`${element.tagName}#${element.id}.${element.className} ${size}px "${text}"`);
    }
  }
  return small;
}
"""


# ---------------------------------------------------------------------------
# Fixtures: fake upstreams, the UI child wired to them, and a page
# ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def health_upstreams() -> Iterator[FakeHealthUpstreams]:
    """Six fake upstream services shared by this module's UI server."""
    fakes = FakeHealthUpstreams()
    fakes.start()
    try:
        yield fakes
    finally:
        fakes.stop()


@pytest.fixture(scope="module")
def services_server(
    health_upstreams: FakeHealthUpstreams,
    e2e_db_path: Path,
    tmp_path_factory: pytest.TempPathFactory,
) -> Iterator[str]:
    """Run an isolated UI child whose service_health config targets the fakes."""
    server_socket = _create_server_socket()
    process: subprocess.Popen[str] | None = None
    server_log = None
    try:
        work_dir = tmp_path_factory.mktemp("t244_services_server")
        port = server_socket.getsockname()[1]
        web_dir = work_dir / "web"
        shutil.copytree(str(UI_SERVICE_ROOT / "data" / "web"), str(web_dir))
        log_dir = work_dir / "logs"
        log_dir.mkdir()
        agent_config_path, operator_handle = provision_e2e_operator(work_dir)

        config_path = work_dir / "config.yaml"
        config_path.write_text(
            render_ui_config_without_service_health(
                port=port,
                log_dir=log_dir,
                database_path=e2e_db_path,
                web_root=web_dir,
                maintenance_lock_path=work_dir / "maintenance.lock",
                allowed_hosts=["127.0.0.1", "localhost"],
                allowed_origins=[f"http://127.0.0.1:{port}", f"http://localhost:{port}"],
                agent_config_path=agent_config_path,
                operator_handle=operator_handle,
            )
            + health_upstreams.service_health_section(
                poll_interval_seconds=POLL_INTERVAL_SECONDS,
                timeout_seconds=TIMEOUT_SECONDS,
            ),
        )

        server_log_path = work_dir / "server.log"
        server_log = server_log_path.open("w")
        process = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "_server_app:create_app",
                "--factory",
                "--fd",
                str(server_socket.fileno()),
                "--app-dir",
                str(E2E_SUPPORT),
            ],
            cwd=str(UI_SERVICE_ROOT),
            env=_child_environment(config_path, frozen_clock=False, database_path=e2e_db_path),
            pass_fds=(server_socket.fileno(),),
            stdout=server_log,
            stderr=subprocess.STDOUT,
            text=True,
        )
        server_socket.close()
        try:
            _wait_for_server(port, process, server_log_path)
        except httpx.TransportError as exc:
            # A child that dies during startup resets the inherited socket.
            return_code = process.wait(timeout=5)
            msg = (
                f"UI child for the service-health suite exited with code {return_code} "
                f"before readiness.\nServer log ({server_log_path}):\n"
                f"{server_log_path.read_text()}"
            )
            raise RuntimeError(msg) from exc
        yield f"http://127.0.0.1:{port}"
    finally:
        server_socket.close()
        if process is not None:
            _stop_server(process)
        if server_log is not None:
            server_log.close()


@pytest.fixture(autouse=True)
def _all_upstreams_healthy(health_upstreams: FakeHealthUpstreams) -> Iterator[None]:
    """Every test starts and ends with six listening, healthy upstreams."""
    health_upstreams.reset()
    yield
    health_upstreams.reset()


@pytest.fixture
def health_page(e2e_context: BrowserContext, services_server: str) -> Iterator[Page]:
    """A fresh browser page for the service-health UI server."""
    assert services_server
    page = e2e_context.new_page()
    page.set_default_timeout(10_000)
    page.set_default_navigation_timeout(15_000)
    yield page
    page.close()


@pytest.fixture
def services_page(health_page: Page, services_server: str) -> ServicesPage:
    """Page object bound to the service-health UI server."""
    return ServicesPage(health_page, services_server)


def _expect_all_healthy(services_page: ServicesPage) -> None:
    expect(services_page.rows).to_have_count(7)
    for service_id in SERVICE_IDS:
        expect(services_page.state(service_id)).to_have_text(HEALTHY, use_inner_text=True)
        expect(services_page.row(service_id)).to_have_attribute("data-state", "healthy")
    expect(services_page.indicator).to_have_text("Services OK")
    expect(services_page.indicator).to_have_attribute("data-state", "ok")


def _mock_report(
    *,
    poll_interval_seconds: int,
    unhealthy: dict[str, tuple[str, str]],
) -> dict[str, Any]:
    """A contract-shaped health report for tests that script the endpoint itself."""
    now = datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")
    services = []
    for service_id in SERVICE_IDS:
        state, detail = unhealthy.get(service_id, ("healthy", "ok"))
        services.append(
            {
                "id": service_id,
                "name": SERVICE_NAMES[service_id],
                "state": state,
                "detail": detail,
                "checked_at": now,
                "last_healthy_at": now if state == "healthy" else None,
            }
        )
    return {
        "checked_at": now,
        "poll_interval_seconds": poll_interval_seconds,
        "services": services,
    }


# ---------------------------------------------------------------------------
# All healthy
# ---------------------------------------------------------------------------
def test_all_healthy_lists_seven_services_in_dependency_order(
    services_page: ServicesPage,
) -> None:
    """Seven rows, Identity through UI, each stating "Healthy" as text."""
    services_page.navigate()

    _expect_all_healthy(services_page)
    assert services_page.row_ids() == list(SERVICE_IDS)
    for service_id in SERVICE_IDS:
        expect(services_page.name(service_id)).to_have_text(SERVICE_NAMES[service_id])
        expect(services_page.state(service_id)).not_to_contain_text("recovered")
        expect(services_page.row(service_id)).not_to_have_attribute("data-stale", "true")
    expect(services_page.list_error).to_be_hidden()


@pytest.mark.parametrize("path", ALL_PAGES)
def test_every_page_links_to_services_and_shows_the_indicator(
    services_page: ServicesPage,
    path: str,
) -> None:
    """Each page's nav has a "Services" link and reads "Services OK" when all are healthy."""
    services_page.navigate_to(path)

    expect(services_page.nav_link).to_have_count(1)
    expect(services_page.nav_link).to_have_attribute("href", "/services.html")
    expect(services_page.indicator).to_have_count(1)
    expect(services_page.indicator).to_have_attribute("href", "/services.html")
    expect(services_page.indicator).to_have_text("Services OK")
    expect(services_page.indicator).to_have_attribute("data-state", "ok")
    assert services_page.indicator.evaluate("element => element.tagName") == "A"


# ---------------------------------------------------------------------------
# Outage, degradation and recovery
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("service_id", UPSTREAM_IDS)
def test_outage_names_the_service_by_the_next_poll(
    services_page: ServicesPage,
    health_upstreams: FakeHealthUpstreams,
    service_id: str,
) -> None:
    """A service that stops answering reads "Unavailable" without a reload; six stay healthy."""
    services_page.navigate()
    _expect_all_healthy(services_page)

    health_upstreams[service_id].stop()

    expect(services_page.state(service_id)).to_have_text(
        UNAVAILABLE, use_inner_text=True, timeout=NEXT_POLL_MS
    )
    expect(services_page.row(service_id)).to_have_attribute("data-state", "unavailable")
    expect(services_page.indicator).to_have_text("1 of 7 services down")
    expect(services_page.indicator).to_have_attribute("data-state", "down")
    for other in SERVICE_IDS:
        if other != service_id:
            expect(services_page.state(other)).to_have_text(HEALTHY, use_inner_text=True)
            expect(services_page.row(other)).to_have_attribute("data-state", "healthy")
    assert services_page.row_ids() == list(SERVICE_IDS)
    expect(services_page.list_error).to_be_hidden()


@pytest.mark.parametrize("path", [path for path in ALL_PAGES if path != "/services.html"])
def test_outage_is_flagged_from_any_page(
    services_page: ServicesPage,
    health_upstreams: FakeHealthUpstreams,
    path: str,
) -> None:
    """The nav indicator on every other page reports the outage by the next poll."""
    services_page.navigate_to(path)
    expect(services_page.indicator).to_have_text("Services OK")

    health_upstreams["court"].stop()

    expect(services_page.indicator).to_have_text("1 of 7 services down", timeout=NEXT_POLL_MS)
    expect(services_page.indicator).to_have_attribute("data-state", "down")


def test_indicator_counts_every_unavailable_service(
    services_page: ServicesPage,
    health_upstreams: FakeHealthUpstreams,
) -> None:
    """Two unavailable services read "2 of 7 services down"; a hung one counts as down."""
    services_page.navigate()
    _expect_all_healthy(services_page)

    health_upstreams["identity"].stop()
    health_upstreams["reputation"].set_mode("hang")

    expect(services_page.indicator).to_have_text("2 of 7 services down", timeout=NEXT_POLL_MS)
    expect(services_page.state("identity")).to_have_text(UNAVAILABLE, use_inner_text=True)
    expect(services_page.state("reputation")).to_have_text(UNAVAILABLE, use_inner_text=True)
    expect(services_page.state("task-board")).to_have_text(HEALTHY, use_inner_text=True)


def test_degraded_service_has_its_own_wording(
    services_page: ServicesPage,
    health_upstreams: FakeHealthUpstreams,
) -> None:
    """A non-ok health status reads "Degraded"; an outage elsewhere takes over the indicator."""
    services_page.navigate()
    _expect_all_healthy(services_page)

    health_upstreams["task-board"].set_mode("non_ok")

    expect(services_page.state("task-board")).to_have_text(
        DEGRADED, use_inner_text=True, timeout=NEXT_POLL_MS
    )
    expect(services_page.row("task-board")).to_have_attribute("data-state", "degraded")
    expect(services_page.indicator).to_have_text("1 of 7 services degraded")
    expect(services_page.indicator).to_have_attribute("data-state", "degraded")
    expect(services_page.state("identity")).to_have_text(HEALTHY, use_inner_text=True)

    health_upstreams["court"].stop()

    expect(services_page.indicator).to_have_text("1 of 7 services down", timeout=NEXT_POLL_MS)
    expect(services_page.indicator).to_have_attribute("data-state", "down")
    expect(services_page.state("task-board")).to_have_text(DEGRADED, use_inner_text=True)
    expect(services_page.state("court")).to_have_text(UNAVAILABLE, use_inner_text=True)


def test_recovery_is_stated_on_the_first_healthy_poll(
    services_page: ServicesPage,
    health_upstreams: FakeHealthUpstreams,
) -> None:
    """A returning service reads "Healthy" with "recovered", then plain "Healthy" again."""
    services_page.navigate()
    _expect_all_healthy(services_page)
    health_upstreams["task-board"].stop()
    expect(services_page.state("task-board")).to_have_text(
        UNAVAILABLE, use_inner_text=True, timeout=NEXT_POLL_MS
    )
    expect(services_page.indicator).to_have_text("1 of 7 services down")

    health_upstreams["task-board"].start()

    expect(services_page.state("task-board")).to_have_text(
        RECOVERED, use_inner_text=True, timeout=NEXT_POLL_MS
    )
    expect(services_page.row("task-board")).to_have_attribute("data-state", "healthy")
    expect(services_page.indicator).to_have_text("Services OK")
    expect(services_page.indicator).to_have_attribute("data-state", "ok")
    # The brief keeps the recovery note only until the next poll.
    expect(services_page.state("task-board")).not_to_contain_text("recovered", timeout=NEXT_POLL_MS)
    expect(services_page.state("task-board")).to_have_text(HEALTHY, use_inner_text=True)


# ---------------------------------------------------------------------------
# First load and failure of the health endpoint itself
# ---------------------------------------------------------------------------
def test_rows_read_checking_before_the_first_result(
    health_page: Page,
    services_page: ServicesPage,
) -> None:
    """Before any result all seven rows are present and say "Checking"."""
    held: list[Route] = []

    release = threading.Event()

    def hold(route: Route) -> None:
        if release.is_set():
            route.continue_()
        else:
            held.append(route)

    health_page.route(ServicesPage.HEALTH_API_GLOB, hold)

    services_page.navigate()

    expect(services_page.rows).to_have_count(7)
    assert services_page.row_ids() == list(SERVICE_IDS)
    for service_id in SERVICE_IDS:
        expect(services_page.name(service_id)).to_have_text(SERVICE_NAMES[service_id])
        expect(services_page.state(service_id)).to_have_text(CHECKING, use_inner_text=True)
        expect(services_page.row(service_id)).to_have_attribute("data-state", "checking")
    expect(services_page.indicator).to_have_text("Checking services")
    expect(services_page.indicator).to_have_attribute("data-state", "checking")
    assert held, "the page never asked the health endpoint"

    release.set()
    for route in list(held):
        route.continue_()

    _expect_all_healthy(services_page)


@pytest.mark.parametrize("failure", ["network", "http-500"])
def test_endpoint_failure_keeps_stale_rows_and_says_so(
    health_page: Page,
    services_page: ServicesPage,
    failure: str,
) -> None:
    """If the UI backend cannot answer, the last rows stay, marked stale, with an alert."""
    services_page.navigate()
    _expect_all_healthy(services_page)
    expect(services_page.list_error).to_be_hidden()

    def fail(route: Route) -> None:
        if failure == "network":
            route.abort()
        else:
            route.fulfill(
                status=500,
                json={"error": "internal_error", "message": "boom", "details": {}},
            )

    health_page.route(ServicesPage.HEALTH_API_GLOB, fail)

    expect(services_page.list_error).to_be_visible(timeout=NEXT_POLL_MS)
    expect(services_page.list_error).to_have_attribute("role", "alert")
    expect(services_page.list_error).not_to_be_empty()
    expect(services_page.indicator).to_have_text("Service status unknown")
    expect(services_page.indicator).to_have_attribute("data-state", "unknown")
    expect(services_page.rows).to_have_count(7)
    for service_id in SERVICE_IDS:
        expect(services_page.row(service_id)).to_have_attribute("data-stale", "true")
        expect(services_page.row(service_id)).to_have_attribute("data-state", "healthy")
        expect(services_page.state(service_id)).to_have_text(HEALTHY, use_inner_text=True)

    health_page.unroute(ServicesPage.HEALTH_API_GLOB)

    expect(services_page.list_error).to_be_hidden(timeout=NEXT_POLL_MS)
    expect(services_page.indicator).to_have_text("Services OK")
    for service_id in SERVICE_IDS:
        expect(services_page.row(service_id)).not_to_have_attribute("data-stale", "true")


@pytest.mark.parametrize("path", ["/", "/observatory.html"])
def test_indicator_reads_unknown_when_the_endpoint_fails(
    health_page: Page,
    services_page: ServicesPage,
    path: str,
) -> None:
    """Away from the services page, an unreachable endpoint reads "Service status unknown"."""
    health_page.route(ServicesPage.HEALTH_API_GLOB, lambda route: route.abort())

    services_page.navigate_to(path)

    expect(services_page.indicator).to_have_text("Service status unknown")
    expect(services_page.indicator).to_have_attribute("data-state", "unknown")


# ---------------------------------------------------------------------------
# Polling contract and "Check now"
# ---------------------------------------------------------------------------
def test_check_now_polls_immediately_and_the_api_interval_governs_polling(
    health_page: Page,
    services_page: ServicesPage,
) -> None:
    """The page polls at the interval the API returns; "Check now" does not wait for it."""
    unhealthy: dict[str, tuple[str, str]] = {}
    calls: list[str] = []

    def report(route: Route) -> None:
        calls.append(route.request.url)
        route.fulfill(json=_mock_report(poll_interval_seconds=3600, unhealthy=unhealthy))

    health_page.route(ServicesPage.HEALTH_API_GLOB, report)
    services_page.navigate()
    _expect_all_healthy(services_page)

    expect(services_page.poll_info).to_contain_text("3600")
    expect(services_page.poll_info).to_have_text(CLOCK_TIME, use_inner_text=True)

    settled = len(calls)
    unhealthy["court"] = ("unavailable", "timed_out")
    health_page.wait_for_timeout(2500)
    assert len(calls) == settled, "the page polled again long before the returned interval"
    expect(services_page.state("court")).to_have_text(HEALTHY, use_inner_text=True)

    expect(services_page.refresh_button).to_have_text("Check now")
    services_page.refresh_button.click()

    expect(services_page.state("court")).to_have_text(UNAVAILABLE, use_inner_text=True)
    expect(services_page.row("court")).to_have_attribute("data-state", "unavailable")
    expect(services_page.indicator).to_have_text("1 of 7 services down")
    assert len(calls) > settled


def test_poll_info_states_the_configured_interval(services_page: ServicesPage) -> None:
    """Against the real endpoint the page states the configured interval and a poll time."""
    services_page.navigate()
    _expect_all_healthy(services_page)

    expect(services_page.poll_info).to_be_visible()
    expect(services_page.poll_info).to_have_text(
        re.compile(rf"\b{POLL_INTERVAL_SECONDS}\s*(s|sec|second)", re.IGNORECASE),
        use_inner_text=True,
    )
    expect(services_page.poll_info).to_have_text(CLOCK_TIME, use_inner_text=True)


# ---------------------------------------------------------------------------
# Accessibility
# ---------------------------------------------------------------------------
def test_page_structure_exposes_landmarks_and_a_status_region(
    health_page: Page,
    services_page: ServicesPage,
) -> None:
    """One h1, one main landmark and a polite status region holding the rows."""
    services_page.navigate()
    _expect_all_healthy(services_page)

    expect(health_page.locator("body")).to_have_attribute("data-page", "services")
    expect(health_page.locator("h1")).to_have_count(1)
    expect(health_page.locator("h1")).to_have_text("Services")
    expect(health_page.locator("main")).to_have_count(1)
    expect(health_page.locator("main")).to_have_attribute("id", "main")
    expect(health_page.locator("main#main #service-list")).to_have_count(1)
    expect(services_page.service_list).to_have_attribute("role", "status")
    expect(health_page.locator("main#main #service-refresh")).to_have_count(1)
    assert services_page.refresh_button.evaluate("element => element.tagName") == "BUTTON"


def test_state_is_conveyed_by_words_for_every_state(
    health_page: Page,
    services_page: ServicesPage,
) -> None:
    """Each state has a distinct visible word, so colour is never the only signal."""
    unhealthy = {
        "central-bank": ("degraded", "non_ok_status"),
        "court": ("unavailable", "no_response"),
        "db-gateway": ("unavailable", "timed_out"),
    }
    health_page.route(
        ServicesPage.HEALTH_API_GLOB,
        lambda route: route.fulfill(
            json=_mock_report(poll_interval_seconds=3600, unhealthy=unhealthy)
        ),
    )

    services_page.navigate()

    expect(services_page.state("identity")).to_have_text(HEALTHY, use_inner_text=True)
    expect(services_page.state("central-bank")).to_have_text(DEGRADED, use_inner_text=True)
    expect(services_page.state("court")).to_have_text(UNAVAILABLE, use_inner_text=True)
    expect(services_page.state("db-gateway")).to_have_text(UNAVAILABLE, use_inner_text=True)
    for service_id in SERVICE_IDS:
        expect(services_page.state(service_id)).to_be_visible()
    expect(services_page.indicator).to_have_text("2 of 7 services down")
    expect(services_page.indicator).to_be_visible()
    assert services_page.row_ids() == list(SERVICE_IDS)


def test_indicator_and_check_now_are_reachable_by_keyboard(
    health_page: Page,
    services_page: ServicesPage,
) -> None:
    """Tab reaches the nav indicator and "Check now"; Enter on the indicator opens the page."""
    services_page.navigate()
    _expect_all_healthy(services_page)

    focused: list[str] = []
    for _ in range(60):
        health_page.keyboard.press("Tab")
        focused.append(
            str(health_page.evaluate("document.activeElement ? document.activeElement.id : ''"))
        )
        if "service-status" in focused and "service-refresh" in focused:
            break
    assert "service-status" in focused
    assert "service-refresh" in focused

    services_page.navigate_to("/")
    expect(services_page.indicator).to_have_text("Services OK")
    services_page.indicator.focus()
    health_page.keyboard.press("Enter")
    expect(health_page).to_have_url(re.compile(r"/services\.html$"))
    expect(health_page.locator("h1")).to_have_text("Services")


@pytest.mark.parametrize("width,height", [(1280, 720), (375, 812)])
def test_page_fits_the_viewport_with_readable_text(
    health_page: Page,
    services_page: ServicesPage,
    health_upstreams: FakeHealthUpstreams,
    width: int,
    height: int,
) -> None:
    """No horizontal scrolling and no text under 11px, healthy or with an outage shown."""
    health_page.set_viewport_size({"width": width, "height": height})
    services_page.navigate()
    _expect_all_healthy(services_page)

    def assert_fits() -> None:
        assert health_page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert health_page.evaluate(SMALL_TEXT_SCRIPT) == []
        for control in (services_page.indicator, services_page.refresh_button):
            expect(control).to_be_visible()
            box = control.bounding_box()
            assert box is not None
            assert box["x"] >= 0
            assert box["x"] + box["width"] <= width + 1

    assert_fits()

    health_upstreams["db-gateway"].stop()
    expect(services_page.state("db-gateway")).to_have_text(
        UNAVAILABLE, use_inner_text=True, timeout=NEXT_POLL_MS
    )
    expect(services_page.indicator).to_have_text("1 of 7 services down")

    assert_fits()


@pytest.mark.parametrize("path", ALL_PAGES)
def test_indicator_stays_on_screen_on_a_narrow_viewport(
    health_page: Page,
    services_page: ServicesPage,
    path: str,
) -> None:
    """At 375px the indicator is visible inside the viewport on every page."""
    health_page.set_viewport_size({"width": 375, "height": 812})
    services_page.navigate_to(path)

    expect(services_page.indicator).to_have_text("Services OK")
    expect(services_page.indicator).to_be_visible()
    box = services_page.indicator.bounding_box()
    assert box is not None
    assert box["x"] >= 0
    assert box["x"] + box["width"] <= 375 + 1


# ---------------------------------------------------------------------------
# Review hardening: configured interval, visibility, retry and contrast
# ---------------------------------------------------------------------------
INTERVAL_ATTRIBUTE = f' data-service-health-interval="{POLL_INTERVAL_SECONDS}"'

CONTROL_VISIBILITY_SCRIPT = """
() => {
  window.__ateHidden = false;
  Object.defineProperty(document, 'hidden', {
    configurable: true,
    get: () => window.__ateHidden,
  });
}
"""

SET_HIDDEN_SCRIPT = """
(hidden) => {
  window.__ateHidden = hidden;
  document.dispatchEvent(new Event('visibilitychange'));
}
"""

CONTRAST_SCRIPT = """
(element) => {
  const parse = (value) => {
    const match = value.match(/^rgba?\\(([^)]+)\\)$/);
    if (!match) throw new Error('unsupported colour: ' + value);
    const parts = match[1].split(/[\\s,\\/]+/).filter(Boolean).map(Number);
    return { r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1 };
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


def _assert_readable(locator: Any, label: str) -> None:
    ratio = locator.evaluate(CONTRAST_SCRIPT)
    assert ratio >= 4.5, f"{label} text contrast is {ratio:.2f}:1, below 4.5:1"


def test_served_pages_carry_the_configured_poll_interval(
    health_page: Page,
    services_page: ServicesPage,
) -> None:
    """Every page states the configured interval on <body>, before any health report."""
    for path in ALL_PAGES:
        services_page.navigate_to(path)
        expect(health_page.locator("body")).to_have_attribute(
            "data-service-health-interval", str(POLL_INTERVAL_SECONDS)
        )


@pytest.mark.parametrize("served_interval", [None, "0", "-1", "soon", "1.5", "3601", "1e999"])
def test_page_without_a_valid_interval_reads_unknown_and_never_polls(
    health_page: Page,
    services_page: ServicesPage,
    served_interval: str | None,
) -> None:
    """No interval, or one out of range, is refused: no default and no polling."""
    calls: list[str] = []

    def count(route: Route) -> None:
        calls.append(route.request.url)
        route.continue_()

    def strip_interval(route: Route) -> None:
        response = route.fetch()
        body = response.text()
        assert INTERVAL_ATTRIBUTE in body
        replacement = (
            "" if served_interval is None else f' data-service-health-interval="{served_interval}"'
        )
        route.fulfill(response=response, body=body.replace(INTERVAL_ATTRIBUTE, replacement))

    health_page.route(ServicesPage.HEALTH_API_GLOB, count)
    health_page.route("**/services.html", strip_interval)

    services_page.navigate()

    expect(services_page.indicator).to_have_text("Service status unknown")
    expect(services_page.indicator).to_have_attribute("data-state", "unknown")
    expect(services_page.list_error).to_be_visible()
    health_page.wait_for_timeout(POLL_INTERVAL_SECONDS * 1000 + 1500)
    assert calls == [], "a page without a valid interval must not poll on a built-in default"


@pytest.mark.parametrize("path", ["/", "/services.html"])
def test_first_failure_is_retried_at_the_configured_interval(
    health_page: Page,
    services_page: ServicesPage,
    path: str,
) -> None:
    """A failed first request is retried one configured interval later, not on a fixed delay."""
    calls: list[str] = []

    def fail_first(route: Route) -> None:
        calls.append(route.request.url)
        if len(calls) == 1:
            route.abort()
        else:
            route.continue_()

    health_page.route(ServicesPage.HEALTH_API_GLOB, fail_first)

    services_page.navigate_to(path)

    expect(services_page.indicator).to_have_text("Service status unknown")
    expect(services_page.indicator).to_have_text(
        "Services OK", timeout=POLL_INTERVAL_SECONDS * 1000 + 1500
    )


def test_polling_pauses_while_hidden_and_checks_once_on_return(
    health_page: Page,
    services_page: ServicesPage,
) -> None:
    """Nothing is requested while the tab is hidden; coming back checks exactly once at once."""
    calls: list[str] = []

    def report(route: Route) -> None:
        calls.append(route.request.url)
        route.fulfill(json=_mock_report(poll_interval_seconds=POLL_INTERVAL_SECONDS, unhealthy={}))

    health_page.route(ServicesPage.HEALTH_API_GLOB, report)
    services_page.navigate()
    _expect_all_healthy(services_page)
    health_page.evaluate(CONTROL_VISIBILITY_SCRIPT)

    health_page.evaluate(SET_HIDDEN_SCRIPT, True)
    hidden_at = len(calls)
    health_page.wait_for_timeout(POLL_INTERVAL_SECONDS * 1000 * 2 + 500)
    assert len(calls) == hidden_at, "the page polled while its tab was hidden"

    health_page.evaluate(SET_HIDDEN_SCRIPT, False)
    health_page.wait_for_timeout(POLL_INTERVAL_SECONDS * 1000 // 2)
    assert len(calls) == hidden_at + 1, "returning to the tab must check exactly once, at once"

    health_page.wait_for_timeout(POLL_INTERVAL_SECONDS * 1000 + 500)
    assert len(calls) > hidden_at + 1, "polling did not resume after the tab became visible"


def test_every_return_to_the_tab_checks_once_even_without_a_missed_poll(
    health_page: Page,
    services_page: ServicesPage,
) -> None:
    """A short absence inside a long interval still checks once on each return."""
    unhealthy: dict[str, tuple[str, str]] = {}
    calls: list[str] = []

    def report(route: Route) -> None:
        calls.append(route.request.url)
        route.fulfill(json=_mock_report(poll_interval_seconds=3600, unhealthy=unhealthy))

    health_page.route(ServicesPage.HEALTH_API_GLOB, report)
    services_page.navigate()
    _expect_all_healthy(services_page)
    health_page.evaluate(CONTROL_VISIBILITY_SCRIPT)
    settled = len(calls)

    for returns in (1, 2):
        health_page.evaluate(SET_HIDDEN_SCRIPT, True)
        unhealthy["court"] = ("unavailable", "no_response") if returns == 1 else ("healthy", "ok")
        health_page.wait_for_timeout(300)
        assert len(calls) == settled + returns - 1
        health_page.evaluate(SET_HIDDEN_SCRIPT, False)
        expected_state = "unavailable" if returns == 1 else "healthy"
        expect(services_page.row("court")).to_have_attribute("data-state", expected_state)
        health_page.wait_for_timeout(1200)
        assert len(calls) == settled + returns, "each return to the tab must check exactly once"


def test_state_text_meets_the_contrast_minimum_in_every_state(
    health_page: Page,
    services_page: ServicesPage,
) -> None:
    """Checking, healthy, degraded, unavailable and stale words are all at least 4.5:1."""
    unhealthy = {
        "central-bank": ("degraded", "non_ok_status"),
        "court": ("unavailable", "no_response"),
    }
    mode = {"value": "hold"}
    held: list[Route] = []

    def respond(route: Route) -> None:
        if mode["value"] == "hold":
            held.append(route)
        elif mode["value"] == "report":
            route.fulfill(json=_mock_report(poll_interval_seconds=1, unhealthy=unhealthy))
        else:
            route.abort()

    def assert_rows_readable(label: str) -> None:
        for service_id in ("identity", "central-bank", "court"):
            row_state = services_page.row(service_id).get_attribute("data-state")
            badge = services_page.state(service_id).locator(".status-badge")
            _assert_readable(badge, f"{label} {row_state} badge")
            _assert_readable(services_page.name(service_id), f"{label} {row_state} name")
        _assert_readable(
            services_page.state("court").locator(".svc-detail"), f"{label} unavailable detail"
        )
        _assert_readable(
            services_page.state("central-bank").locator(".svc-detail"), f"{label} degraded detail"
        )
        _assert_readable(services_page.indicator, f"{label} indicator")

    health_page.route(ServicesPage.HEALTH_API_GLOB, respond)
    services_page.navigate()
    expect(services_page.row("identity")).to_have_attribute("data-state", "checking")
    _assert_readable(services_page.state("identity").locator(".status-badge"), "checking badge")
    _assert_readable(services_page.indicator, "checking indicator")

    mode["value"] = "report"
    for route in list(held):
        respond(route)
    expect(services_page.row("court")).to_have_attribute("data-state", "unavailable")
    expect(services_page.row("central-bank")).to_have_attribute("data-state", "degraded")
    expect(services_page.row("identity")).to_have_attribute("data-state", "healthy")
    expect(services_page.indicator).to_have_attribute("data-state", "down")
    assert_rows_readable("current")

    unhealthy.pop("court")
    expect(services_page.indicator).to_have_attribute(
        "data-state", "degraded", timeout=NEXT_POLL_MS
    )
    _assert_readable(services_page.indicator, "degraded indicator")
    unhealthy["court"] = ("unavailable", "no_response")
    expect(services_page.indicator).to_have_attribute("data-state", "down", timeout=NEXT_POLL_MS)

    mode["value"] = "fail"
    expect(services_page.row("court")).to_have_attribute("data-stale", "true", timeout=NEXT_POLL_MS)
    expect(services_page.indicator).to_have_attribute("data-state", "unknown")
    assert_rows_readable("stale")
    _assert_readable(services_page.list_error, "endpoint failure alert")


# ---------------------------------------------------------------------------
# T-246: the indicator's words are drawn apart, not only spelled apart
# ---------------------------------------------------------------------------
WORD_GAPS_SCRIPT = """
(indicator) => {
  const words = [];
  const walker = document.createTreeWalker(indicator, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    // Words the landing nav hides from sight stay in the accessible name only.
    if (getComputedStyle(node.parentElement).position === 'absolute') continue;
    for (const match of node.textContent.matchAll(/\\S+/g)) {
      const range = document.createRange();
      range.setStart(node, match.index);
      range.setEnd(node, match.index + match[0].length);
      const box = range.getBoundingClientRect();
      words.push({ text: match[0], left: box.left, right: box.right });
    }
  }
  return words.slice(1).map((word, index) => ({
    pair: words[index].text + '|' + word.text,
    gap: word.left - words[index].right,
  }));
}
"""
# A drawn space in the indicator's 11px monospace type is over 6px wide.
MIN_WORD_GAP_PX = 3


@pytest.mark.parametrize(
    "path,outage,visible_words",
    [
        ("/services.html", False, 2),
        ("/observatory.html", True, 5),
        ("/", True, 4),
    ],
)
def test_indicator_words_are_visibly_separated(
    services_page: ServicesPage,
    health_upstreams: FakeHealthUpstreams,
    path: str,
    outage: bool,
    visible_words: int,
) -> None:
    """ "Services OK" and "1 of 7 services down" are drawn with a space between words."""
    services_page.navigate_to(path)
    expect(services_page.indicator).to_have_text("Services OK")
    if outage:
        health_upstreams["court"].stop()
        expect(services_page.indicator).to_have_text("1 of 7 services down", timeout=NEXT_POLL_MS)

    gaps = services_page.indicator.evaluate(WORD_GAPS_SCRIPT)

    assert len(gaps) == visible_words - 1
    assert all(gap["gap"] >= MIN_WORD_GAP_PX for gap in gaps), gaps
