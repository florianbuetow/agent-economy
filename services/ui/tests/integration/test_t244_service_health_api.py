"""T-244 acceptance: ``GET /api/services/health`` reports exactly seven services.

The UI app runs in-process against six fake upstream ``/health`` servers on
loopback (``tests/fakes/t244_health_upstreams.py``) wired through the required
``service_health`` config section, so the endpoint's real HTTP checks, timeout
bound and fixed result vocabulary are exercised without a live economy.
"""

from __future__ import annotations

import asyncio
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

import pytest
from httpx import ASGITransport, AsyncClient

from ui_service.app import create_app
from ui_service.config import clear_settings_cache
from ui_service.core import lifespan as lifespan_module
from ui_service.core.lifespan import lifespan
from ui_service.core.state import reset_app_state

FAKES_DIR = Path(__file__).resolve().parents[1] / "fakes"
if str(FAKES_DIR) not in sys.path:
    sys.path.insert(0, str(FAKES_DIR))

from t244_health_upstreams import (  # noqa: E402
    SERVICE_IDS,
    SERVICE_NAMES,
    UPSTREAM_BODY_MARKER,
    UPSTREAM_IDS,
    FakeHealthUpstreams,
    render_ui_config_without_service_health,
)

if TYPE_CHECKING:
    from collections.abc import AsyncIterator, Iterator

pytestmark = pytest.mark.integration

HEALTH_PATH = "/api/services/health"
POLL_INTERVAL_SECONDS = 7
TIMEOUT_SECONDS = 1
OPERATOR_HANDLE = "ui-service-health-test"
ENTRY_KEYS = {"id", "name", "state", "detail", "checked_at", "last_healthy_at"}
TOP_LEVEL_KEYS = {"checked_at", "poll_interval_seconds", "services"}
HEALTHY = ("healthy", "ok")


class _StubUserAgent:
    """Network-free operator for the service-health app."""

    agent_id = "a-test-ui"
    name = "ui-user-agent"

    async def register(self) -> None:
        return None

    async def close(self) -> None:
        return None


class _StubAgentFactory:
    """Agent factory that cannot register against a live Identity service."""

    def __init__(self, config_path: Path) -> None:
        self._config_path = config_path

    def user_agent(self, handle: str) -> _StubUserAgent:
        assert handle == OPERATOR_HANDLE
        return _StubUserAgent()


@pytest.fixture
def upstreams() -> Iterator[FakeHealthUpstreams]:
    """Six healthy fake upstream services on ephemeral loopback ports."""
    fakes = FakeHealthUpstreams()
    fakes.start()
    try:
        yield fakes
    finally:
        fakes.stop()


@asynccontextmanager
async def _ui_client(
    *,
    upstreams: FakeHealthUpstreams,
    database_path: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[AsyncClient]:
    """Run the UI app in-process with ``service_health`` pointing at the fakes."""
    web_dir = tmp_path / "web"
    web_dir.mkdir(exist_ok=True)
    (web_dir / "index.html").write_text("<html><body>Test</body></html>")
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        render_ui_config_without_service_health(
            port=8008,
            log_dir=tmp_path / "logs",
            database_path=database_path,
            web_root=web_dir,
            maintenance_lock_path=tmp_path / "maintenance.lock",
            allowed_hosts=["localhost"],
            allowed_origins=["http://localhost"],
            agent_config_path=tmp_path / "agent-config.yaml",
            operator_handle=OPERATOR_HANDLE,
        )
        + upstreams.service_health_section(
            poll_interval_seconds=POLL_INTERVAL_SECONDS,
            timeout_seconds=TIMEOUT_SECONDS,
        ),
    )
    monkeypatch.setenv("CONFIG_PATH", str(config_path))
    monkeypatch.setattr(lifespan_module, "AgentFactory", _StubAgentFactory)

    clear_settings_cache()
    reset_app_state()
    try:
        app = create_app()
        async with (
            lifespan(app),
            AsyncClient(
                transport=ASGITransport(app=app),
                base_url="http://localhost",
                headers={"Origin": "http://localhost", "X-ATE-CSRF": "local-operator"},
            ) as client,
        ):
            yield client
    finally:
        reset_app_state()
        clear_settings_cache()


@pytest.fixture
async def health_client(
    upstreams: FakeHealthUpstreams,
    db_path: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[AsyncClient]:
    """UI client with a readable seeded database and six healthy upstreams."""
    async with _ui_client(
        upstreams=upstreams,
        database_path=db_path,
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
    ) as client:
        yield client


async def _fetch(client: AsyncClient) -> dict[str, Any]:
    """Fetch the health report, demanding the JSON contract rather than the page fallback."""
    response = await client.get(HEALTH_PATH)
    assert response.status_code == 200
    content_type = response.headers.get("content-type", "")
    assert content_type.startswith("application/json"), (
        f"GET {HEALTH_PATH} must return the service-health JSON, got {content_type!r}"
    )
    body = response.json()
    assert isinstance(body, dict)
    return body


def _results(body: dict[str, Any]) -> dict[str, tuple[str, str]]:
    return {entry["id"]: (entry["state"], entry["detail"]) for entry in body["services"]}


def _entry(body: dict[str, Any], service_id: str) -> dict[str, Any]:
    matches = [entry for entry in body["services"] if entry["id"] == service_id]
    assert len(matches) == 1
    return matches[0]


def _parse_utc(value: object) -> datetime:
    assert isinstance(value, str)
    parsed = datetime.fromisoformat(value)
    assert parsed.utcoffset() == timedelta(0), f"{value!r} is not a UTC timestamp"
    return parsed


def _all_healthy_except(**overrides: tuple[str, str]) -> dict[str, tuple[str, str]]:
    expected = dict.fromkeys(SERVICE_IDS, HEALTHY)
    expected.update({key.replace("_", "-"): value for key, value in overrides.items()})
    return expected


async def test_all_healthy_reports_exactly_seven_services_in_order(
    health_client: AsyncClient,
) -> None:
    """Identity through DB Gateway plus the UI itself, each healthy, in contract order."""
    body = await _fetch(health_client)

    assert [entry["id"] for entry in body["services"]] == list(SERVICE_IDS)
    assert [entry["name"] for entry in body["services"]] == [
        SERVICE_NAMES[service_id] for service_id in SERVICE_IDS
    ]
    assert _results(body) == _all_healthy_except()


async def test_response_carries_only_the_contract_fields(health_client: AsyncClient) -> None:
    """The report exposes the configured poll interval and UTC timestamps, nothing else."""
    before = datetime.now().astimezone()
    body = await _fetch(health_client)
    after = datetime.now().astimezone()

    assert set(body) == TOP_LEVEL_KEYS
    assert body["poll_interval_seconds"] == POLL_INTERVAL_SECONDS
    # Timestamps may be truncated to whole seconds.
    assert before - timedelta(seconds=1) <= _parse_utc(body["checked_at"]) <= after
    for entry in body["services"]:
        assert set(entry) == ENTRY_KEYS
        assert before - timedelta(seconds=1) <= _parse_utc(entry["checked_at"]) <= after
        assert _parse_utc(entry["last_healthy_at"]) <= after


@pytest.mark.parametrize("service_id", UPSTREAM_IDS)
async def test_unreachable_service_is_named_while_the_others_stay_healthy(
    health_client: AsyncClient,
    upstreams: FakeHealthUpstreams,
    service_id: str,
) -> None:
    """A refused connection marks only that service unavailable; six remain healthy."""
    upstreams[service_id].stop()

    body = await _fetch(health_client)

    assert [entry["id"] for entry in body["services"]] == list(SERVICE_IDS)
    expected = dict.fromkeys(SERVICE_IDS, HEALTHY)
    expected[service_id] = ("unavailable", "no_response")
    assert _results(body) == expected


async def test_non_ok_status_body_is_degraded(
    health_client: AsyncClient,
    upstreams: FakeHealthUpstreams,
) -> None:
    """A 2xx answer whose body status is not ``ok`` is degraded, not unavailable."""
    upstreams["task-board"].set_mode("non_ok")

    body = await _fetch(health_client)

    assert _results(body) == _all_healthy_except(task_board=("degraded", "non_ok_status"))


async def test_non_2xx_answer_is_unavailable_error(
    health_client: AsyncClient,
    upstreams: FakeHealthUpstreams,
) -> None:
    """An HTTP error answer is unavailable with the fixed word ``error``."""
    upstreams["court"].set_mode("http_error")

    body = await _fetch(health_client)

    assert _results(body) == _all_healthy_except(court=("unavailable", "error"))


async def test_unparsable_body_is_unavailable_error(
    health_client: AsyncClient,
    upstreams: FakeHealthUpstreams,
) -> None:
    """A 2xx answer that is not the health JSON is unavailable with ``error``."""
    upstreams["reputation"].set_mode("garbage")

    body = await _fetch(health_client)

    assert _results(body) == _all_healthy_except(reputation=("unavailable", "error"))


async def test_hung_services_time_out_without_delaying_the_response(
    health_client: AsyncClient,
    upstreams: FakeHealthUpstreams,
) -> None:
    """Two hung services cost about one timeout in total because checks run concurrently."""
    upstreams["identity"].set_mode("hang")
    upstreams["db-gateway"].set_mode("hang")

    started = time.monotonic()
    body = await _fetch(health_client)
    elapsed = time.monotonic() - started

    assert _results(body) == _all_healthy_except(
        identity=("unavailable", "timed_out"),
        db_gateway=("unavailable", "timed_out"),
    )
    assert elapsed < TIMEOUT_SECONDS * 1.8, (
        f"two hung services took {elapsed:.2f}s; the bound is one {TIMEOUT_SECONDS}s timeout"
    )


async def test_partial_failure_keeps_every_service_visible(
    health_client: AsyncClient,
    upstreams: FakeHealthUpstreams,
) -> None:
    """Mixed outcomes are reported per service, in place, alongside the healthy ones."""
    upstreams["identity"].stop()
    upstreams["central-bank"].set_mode("non_ok")
    upstreams["court"].set_mode("http_error")
    upstreams["db-gateway"].set_mode("hang")

    body = await _fetch(health_client)

    assert [entry["id"] for entry in body["services"]] == list(SERVICE_IDS)
    assert _results(body) == _all_healthy_except(
        identity=("unavailable", "no_response"),
        central_bank=("degraded", "non_ok_status"),
        court=("unavailable", "error"),
        db_gateway=("unavailable", "timed_out"),
    )


async def test_ui_reports_itself_degraded_when_its_database_is_unreadable(
    upstreams: FakeHealthUpstreams,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The seventh entry comes from in-process state: no readable database is degraded."""
    async with _ui_client(
        upstreams=upstreams,
        database_path=tmp_path / "does-not-exist.db",
        tmp_path=tmp_path,
        monkeypatch=monkeypatch,
    ) as client:
        body = await _fetch(client)

    assert [entry["id"] for entry in body["services"]] == list(SERVICE_IDS)
    assert _results(body) == _all_healthy_except(ui=("degraded", "non_ok_status"))
    assert _entry(body, "ui")["last_healthy_at"] is None


async def test_last_healthy_at_is_null_until_a_service_was_healthy(
    health_client: AsyncClient,
    upstreams: FakeHealthUpstreams,
) -> None:
    """A service that has never answered healthy since startup has no last-healthy time."""
    upstreams["central-bank"].stop()

    body = await _fetch(health_client)

    assert _entry(body, "central-bank")["last_healthy_at"] is None
    assert _entry(body, "identity")["last_healthy_at"] is not None


async def test_last_healthy_at_survives_an_outage_and_advances_on_recovery(
    health_client: AsyncClient,
    upstreams: FakeHealthUpstreams,
) -> None:
    """The last healthy time is retained while a service is down and moves on when it returns."""
    first = _entry(await _fetch(health_client), "identity")
    assert first["state"] == "healthy"
    healthy_at = _parse_utc(first["last_healthy_at"])

    upstreams["identity"].stop()
    # Long enough that whole-second timestamps differ between the calls.
    await asyncio.sleep(1.1)
    down = _entry(await _fetch(health_client), "identity")
    assert down["state"] == "unavailable"
    assert down["last_healthy_at"] == first["last_healthy_at"]
    assert _parse_utc(down["checked_at"]) > healthy_at

    upstreams["identity"].start()
    recovered = _entry(await _fetch(health_client), "identity")
    assert recovered["state"] == "healthy"
    assert _parse_utc(recovered["last_healthy_at"]) > healthy_at


async def test_response_never_leaks_addresses_bodies_or_exception_text(
    health_client: AsyncClient,
    upstreams: FakeHealthUpstreams,
) -> None:
    """Failures are a fixed vocabulary: no URL, host, port, upstream body or traceback."""
    upstreams["identity"].stop()
    upstreams["central-bank"].set_mode("non_ok")
    upstreams["task-board"].set_mode("http_error")
    upstreams["reputation"].set_mode("garbage")
    upstreams["court"].set_mode("hang")

    response = await health_client.get(HEALTH_PATH)
    assert response.status_code == 200
    assert response.headers.get("content-type", "").startswith("application/json")
    text = response.text
    lowered = text.lower()

    assert UPSTREAM_BODY_MARKER not in text
    for port in upstreams.ports:
        assert f":{port}" not in text
    for forbidden in (
        "127.0.0.1",
        "localhost",
        "http://",
        "/health",
        "traceback",
        "exception",
        "errno",
        "refused",
        "httpx",
        "internal_error",
    ):
        assert forbidden not in lowered, f"{forbidden!r} leaked into the health report"
    details = {entry["detail"] for entry in response.json()["services"]}
    assert details <= {"ok", "non_ok_status", "timed_out", "no_response", "error"}
    assert {entry["state"] for entry in response.json()["services"]} <= {
        "healthy",
        "degraded",
        "unavailable",
    }


async def test_report_has_no_agent_feeder_or_worker_state(health_client: AsyncClient) -> None:
    """Agents are independently launched participants, never part of the health contract."""
    response = await health_client.get(HEALTH_PATH)
    assert response.headers.get("content-type", "").startswith("application/json")
    body = response.json()

    assert len(body["services"]) == 7
    assert set(body) == TOP_LEVEL_KEYS
    for word in ("agent", "feeder", "worker"):
        assert word not in response.text.lower()


@pytest.mark.parametrize(
    "method,path",
    [
        ("POST", "/api/services/health"),
        ("PUT", "/api/services/health"),
        ("DELETE", "/api/services/health"),
        ("POST", "/api/services/restart"),
        ("POST", "/api/services/identity/restart"),
        ("POST", "/api/services/task-board/start"),
        ("POST", "/api/services/court/stop"),
        ("DELETE", "/api/services/identity"),
    ],
)
async def test_no_control_or_restart_route_exists(
    health_client: AsyncClient,
    method: str,
    path: str,
) -> None:
    """The dashboard observes only: nothing under /api/services accepts a write."""
    read = await health_client.get(HEALTH_PATH)
    assert read.headers.get("content-type", "").startswith("application/json"), (
        f"GET {HEALTH_PATH} must exist before its write surface can be judged"
    )

    response = await health_client.request(method, path)

    assert response.status_code in {404, 405}
