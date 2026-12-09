"""T-245 review hardening: strict ``service_health`` config and isolated check failures.

Covers what the T-244 acceptance tests leave open: malformed addresses, swapped
display names and out-of-range intervals are rejected at settings load; one
check that raises unexpectedly never fails the whole report; and every served
page carries the configured poll interval.
"""

from __future__ import annotations

import sys
from pathlib import Path

import httpx
import pytest
from service_commons.config import ConfigurationError

from ui_service.app import create_app
from ui_service.config import FrontendConfig, clear_settings_cache, get_settings
from ui_service.services.service_health import HealthTarget, ServiceHealthMonitor

FAKES_DIR = Path(__file__).resolve().parents[1] / "fakes"
if str(FAKES_DIR) not in sys.path:
    sys.path.insert(0, str(FAKES_DIR))

from t244_health_upstreams import (  # noqa: E402
    SERVICE_IDS,
    UPSTREAM_SERVICES,
    render_service_health_section,
    render_ui_config_without_service_health,
)

pytestmark = pytest.mark.unit

Row = tuple[str, str, str]

CONTRACT_SERVICES: list[Row] = [
    ("identity", "Identity", "http://127.0.0.1:8001/health"),
    ("central-bank", "Central Bank", "http://127.0.0.1:8002/health"),
    ("task-board", "Task Board", "http://127.0.0.1:8003/health"),
    ("reputation", "Reputation", "http://127.0.0.1:8004/health"),
    ("court", "Court", "http://127.0.0.1:8005/health"),
    ("db-gateway", "DB Gateway", "http://127.0.0.1:8007/health"),
]


def _load(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    services: list[Row],
    poll_interval_seconds: int,
    timeout_seconds: int,
):
    config_path = tmp_path / "config.yaml"
    config_path.write_text(
        render_ui_config_without_service_health(
            port=8008,
            log_dir=tmp_path / "logs",
            database_path=tmp_path / "economy.db",
            web_root=tmp_path / "web",
            maintenance_lock_path=tmp_path / "maintenance.lock",
            allowed_hosts=["127.0.0.1"],
            allowed_origins=["http://127.0.0.1:8008"],
            agent_config_path=tmp_path / "agent-config.yaml",
            operator_handle="ui-operator-test",
        )
        + render_service_health_section(
            poll_interval_seconds=poll_interval_seconds,
            timeout_seconds=timeout_seconds,
            services=services,
        ),
    )
    monkeypatch.setenv("CONFIG_PATH", str(config_path))
    clear_settings_cache()
    try:
        return get_settings()
    finally:
        clear_settings_cache()


def _assert_rejected(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    services: list[Row],
    poll_interval_seconds: int,
    timeout_seconds: int,
) -> None:
    with pytest.raises(ConfigurationError) as exc_info:
        _load(
            tmp_path,
            monkeypatch,
            services=services,
            poll_interval_seconds=poll_interval_seconds,
            timeout_seconds=timeout_seconds,
        )
    assert "service_health" in str(exc_info.value)


def _with_court_url(health_url: str) -> list[Row]:
    return [
        (service_id, name, health_url if service_id == "court" else url)
        for service_id, name, url in CONTRACT_SERVICES
    ]


@pytest.mark.parametrize(
    "health_url",
    [
        "http://127.0.0.1:not-a-port/health",
        "http://127.0.0.1:99999/health",
        "http://127.0.0.1:0/health",
        "http://127.0.0.1:/health",
        "http://operator:secret@127.0.0.1:8005/health",
        "http://operator@127.0.0.1:8005/health",
        "http://127.0.0.1:8005/health?verbose=1",
        "http://127.0.0.1:8005/health?",
        "http://127.0.0.1:8005/health#status",
        "ftp://127.0.0.1:8005/health",
        "//127.0.0.1:8005/health",
        "127.0.0.1:8005/health",
        "http:///health",
        "http://127.0.0.1:8005/he alth",
        "http://[::1/health",
    ],
)
def test_malformed_health_url_fails_at_load(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    health_url: str,
) -> None:
    """An address the health client could not use is rejected at startup, not at request time."""
    _assert_rejected(
        tmp_path,
        monkeypatch,
        services=_with_court_url(health_url),
        poll_interval_seconds=5,
        timeout_seconds=2,
    )


@pytest.mark.parametrize(
    "health_url",
    ["https://court.internal/health", "http://[::1]:8005/health", "http://localhost:8005/health"],
)
def test_plain_http_addresses_load(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    health_url: str,
) -> None:
    """Scheme, host and optional port are all that a health address needs."""
    settings = _load(
        tmp_path,
        monkeypatch,
        services=_with_court_url(health_url),
        poll_interval_seconds=5,
        timeout_seconds=2,
    )

    assert settings.service_health.services[4].health_url == health_url


@pytest.mark.parametrize(
    "service_id,wrong_name",
    [
        ("court", "Identity"),
        ("identity", "Court"),
        ("central-bank", "central bank"),
        ("db-gateway", "Database Gateway"),
        ("task-board", ""),
        ("reputation", " Reputation"),
    ],
)
def test_service_names_are_fixed_by_the_contract(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    service_id: str,
    wrong_name: str,
) -> None:
    """A swapped or altered display name would misname the failed service; it is rejected."""
    services = [
        (current, wrong_name if current == service_id else name, url)
        for current, name, url in CONTRACT_SERVICES
    ]

    _assert_rejected(
        tmp_path,
        monkeypatch,
        services=services,
        poll_interval_seconds=5,
        timeout_seconds=2,
    )


@pytest.mark.parametrize(
    "poll_interval_seconds,timeout_seconds",
    [(3601, 2), (2**31, 2), (3600, 61), (5, 6), (1, 2)],
)
def test_interval_and_timeout_upper_bounds(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    poll_interval_seconds: int,
    timeout_seconds: int,
) -> None:
    """Interval above 3600s, timeout above 60s, or timeout above the interval fails at load."""
    _assert_rejected(
        tmp_path,
        monkeypatch,
        services=CONTRACT_SERVICES,
        poll_interval_seconds=poll_interval_seconds,
        timeout_seconds=timeout_seconds,
    )


@pytest.mark.parametrize(
    "poll_interval_seconds,timeout_seconds",
    [(3600, 60), (1, 1), (60, 60), (5, 2)],
)
def test_interval_and_timeout_at_their_bounds_load(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    poll_interval_seconds: int,
    timeout_seconds: int,
) -> None:
    """The bounds themselves are valid configuration."""
    settings = _load(
        tmp_path,
        monkeypatch,
        services=CONTRACT_SERVICES,
        poll_interval_seconds=poll_interval_seconds,
        timeout_seconds=timeout_seconds,
    )

    assert settings.service_health.poll_interval_seconds == poll_interval_seconds
    assert settings.service_health.timeout_seconds == timeout_seconds


@pytest.mark.parametrize(
    "failure",
    [httpx.InvalidURL("t245-private-failure-text"), RuntimeError("t245-private-failure-text")],
    ids=["invalid-url", "unexpected-exception"],
)
async def test_one_check_raising_never_fails_the_report(failure: Exception) -> None:
    """A check that raises is that service's ``error``; the other six are still reported."""

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "court.test":
            raise failure
        return httpx.Response(200, json={"status": "ok"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(answer)) as client:
        monitor = ServiceHealthMonitor(
            client=client,
            targets=[
                HealthTarget(
                    id=service_id, name=name, health_url=f"http://{service_id}.test/health"
                )
                for service_id, name in UPSTREAM_SERVICES
            ],
            timeout_seconds=1,
            poll_interval_seconds=5,
        )
        report = await monitor.check(None)

    assert [service.id for service in report.services] == list(SERVICE_IDS)
    outcomes = {service.id: (service.state, service.detail) for service in report.services}
    expected = dict.fromkeys(SERVICE_IDS, ("healthy", "ok"))
    expected["court"] = ("unavailable", "error")
    # No database was handed in, so the UI's own entry is degraded.
    expected["ui"] = ("degraded", "non_ok_status")
    assert outcomes == expected
    assert "t245-private-failure-text" not in repr(report)


async def test_served_html_carries_the_configured_poll_interval(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Each HTML page gets the configured interval on <body>; other files are untouched."""
    web = tmp_path / "web"
    (web / "assets").mkdir(parents=True)
    (web / "assets" / "app.js").write_text("document.body.dataset.loaded = '<body>';")
    (web / "index.html").write_text('<!doctype html>\n<body data-page="index"><body></body>')
    (web / "other.html").write_text("<!doctype html>\n<BODY>\n</BODY>")
    settings = get_settings().model_copy(update={"frontend": FrontendConfig(web_root=str(web))})
    monkeypatch.setattr("ui_service.app.get_settings", lambda: settings)
    interval = settings.service_health.poll_interval_seconds
    attribute = f'data-service-health-interval="{interval}"'

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app()), base_url="http://localhost:8008"
    ) as client:
        index = await client.get("/")
        other = await client.get("/other.html")
        fallback = await client.get("/no-such-page")
        script = await client.get("/assets/app.js")

    assert f'<body {attribute} data-page="index"><body></body>' in index.text
    assert f"<body {attribute}>" in other.text
    assert fallback.text == index.text
    assert "data-service-health-interval" not in script.text
