"""T-244 acceptance: the required ``service_health`` configuration section.

The UI checks exactly six upstream services over HTTP (the UI itself is the
seventh, reported in-process). Their addresses, the browser poll interval and
the per-service timeout come only from ``config.yaml``; a missing or invalid
section must fail at settings load, never at request time.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from service_commons.config import ConfigurationError

from ui_service.config import clear_settings_cache, get_settings

FAKES_DIR = Path(__file__).resolve().parents[1] / "fakes"
if str(FAKES_DIR) not in sys.path:
    sys.path.insert(0, str(FAKES_DIR))

from t244_health_upstreams import (  # noqa: E402
    UPSTREAM_IDS,
    render_service_health_section,
    render_ui_config_without_service_health,
)

pytestmark = pytest.mark.unit

REAL_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config.yaml"

Row = tuple[str, str, str]

CONTRACT_SERVICES: list[Row] = [
    ("identity", "Identity", "http://127.0.0.1:8001/health"),
    ("central-bank", "Central Bank", "http://127.0.0.1:8002/health"),
    ("task-board", "Task Board", "http://127.0.0.1:8003/health"),
    ("reputation", "Reputation", "http://127.0.0.1:8004/health"),
    ("court", "Court", "http://127.0.0.1:8005/health"),
    ("db-gateway", "DB Gateway", "http://127.0.0.1:8007/health"),
]


def _write_config(tmp_path: Path, service_health_section: str) -> Path:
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
        + service_health_section,
    )
    return config_path


def _section(
    *,
    services: list[Row],
    poll_interval_seconds: object,
    timeout_seconds: object,
) -> str:
    return render_service_health_section(
        poll_interval_seconds=poll_interval_seconds,
        timeout_seconds=timeout_seconds,
        services=services,
    )


def _load(config_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("CONFIG_PATH", str(config_path))
    clear_settings_cache()
    try:
        return get_settings()
    finally:
        clear_settings_cache()


def _assert_rejected_for_service_health(
    config_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Loading fails because ``service_health`` is invalid, not because it is unknown."""
    with pytest.raises(ConfigurationError) as exc_info:
        _load(config_path, monkeypatch)
    error_text = str(exc_info.value)
    assert "service_health" in error_text
    # Before T-245 the whole section is rejected as an unknown key; that is not
    # the validation this test demands.
    assert "service_health\n  Extra inputs are not permitted" not in error_text


def test_valid_service_health_section_loads(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The six configured services load in order with explicit interval and timeout."""
    config_path = _write_config(
        tmp_path,
        _section(services=CONTRACT_SERVICES, poll_interval_seconds=5, timeout_seconds=2),
    )

    settings = _load(config_path, monkeypatch)

    assert settings.service_health.poll_interval_seconds == 5
    assert settings.service_health.timeout_seconds == 2
    assert [
        (service.id, service.name, service.health_url)
        for service in settings.service_health.services
    ] == CONTRACT_SERVICES


def test_checked_in_config_declares_the_six_upstream_services(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The real ``services/ui/config.yaml`` carries the section the service needs to start."""
    settings = _load(REAL_CONFIG_PATH, monkeypatch)

    assert settings.service_health.poll_interval_seconds > 0
    assert settings.service_health.timeout_seconds > 0
    assert [
        (service.id, service.name, service.health_url)
        for service in settings.service_health.services
    ] == CONTRACT_SERVICES


def test_missing_service_health_section_fails_at_load(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A config without ``service_health`` cannot start the service."""
    config_path = _write_config(tmp_path, "")

    with pytest.raises(ConfigurationError) as exc_info:
        _load(config_path, monkeypatch)

    assert "service_health" in str(exc_info.value)


def _without(service_id: str) -> list[Row]:
    return [row for row in CONTRACT_SERVICES if row[0] != service_id]


def _renamed(service_id: str, new_id: str) -> list[Row]:
    return [
        (new_id, name, url) if current == service_id else (current, name, url)
        for current, name, url in CONTRACT_SERVICES
    ]


def _swapped(first: int, second: int) -> list[Row]:
    rows = list(CONTRACT_SERVICES)
    rows[first], rows[second] = rows[second], rows[first]
    return rows


INVALID_SERVICE_LISTS: dict[str, list[Row]] = {
    **{f"missing-{service_id}": _without(service_id) for service_id in UPSTREAM_IDS},
    "empty": [],
    "extra-feeder-agent": [
        *CONTRACT_SERVICES,
        ("task-feeder", "Task Feeder", "http://127.0.0.1:9001/health"),
    ],
    "extra-ui-over-http": [*CONTRACT_SERVICES, ("ui", "UI", "http://127.0.0.1:8008/health")],
    "duplicate-identity": [CONTRACT_SERVICES[0], *CONTRACT_SERVICES],
    "duplicate-replaces-court": _renamed("court", "identity"),
    "unknown-id": _renamed("central-bank", "bank"),
    "reordered-adjacent": _swapped(0, 1),
    "reordered-ends": _swapped(0, 5),
}


@pytest.mark.parametrize("case", sorted(INVALID_SERVICE_LISTS))
def test_service_list_must_be_exactly_the_six_ids_in_order(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    case: str,
) -> None:
    """A missing, extra, duplicate, unknown or reordered service id fails at load."""
    config_path = _write_config(
        tmp_path,
        _section(
            services=INVALID_SERVICE_LISTS[case],
            poll_interval_seconds=5,
            timeout_seconds=2,
        ),
    )

    _assert_rejected_for_service_health(config_path, monkeypatch)


@pytest.mark.parametrize("poll_interval_seconds", [0, -1, "null", '"soon"'])
def test_poll_interval_must_be_positive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    poll_interval_seconds: object,
) -> None:
    """A non-positive or non-numeric poll interval fails at load."""
    config_path = _write_config(
        tmp_path,
        _section(
            services=CONTRACT_SERVICES,
            poll_interval_seconds=poll_interval_seconds,
            timeout_seconds=2,
        ),
    )

    _assert_rejected_for_service_health(config_path, monkeypatch)


@pytest.mark.parametrize("timeout_seconds", [0, -1, "null", '"brief"'])
def test_timeout_must_be_positive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    timeout_seconds: object,
) -> None:
    """A non-positive or non-numeric per-service timeout fails at load."""
    config_path = _write_config(
        tmp_path,
        _section(
            services=CONTRACT_SERVICES,
            poll_interval_seconds=5,
            timeout_seconds=timeout_seconds,
        ),
    )

    _assert_rejected_for_service_health(config_path, monkeypatch)


@pytest.mark.parametrize(
    "omitted_line",
    ["  poll_interval_seconds: 5\n", "  timeout_seconds: 2\n"],
)
def test_interval_and_timeout_have_no_code_default(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    omitted_line: str,
) -> None:
    """Omitting the interval or the timeout fails at load; no default fills it in."""
    section = _section(services=CONTRACT_SERVICES, poll_interval_seconds=5, timeout_seconds=2)
    assert omitted_line in section
    config_path = _write_config(tmp_path, section.replace(omitted_line, ""))

    _assert_rejected_for_service_health(config_path, monkeypatch)


@pytest.mark.parametrize("omitted_key", ["name", "health_url"])
def test_each_service_needs_a_name_and_a_health_url(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    omitted_key: str,
) -> None:
    """A service row without a name or an address fails at load."""
    section = _section(services=CONTRACT_SERVICES, poll_interval_seconds=5, timeout_seconds=2)
    fragments = {
        "name": 'name: "Court", ',
        "health_url": ', health_url: "http://127.0.0.1:8005/health"',
    }
    assert fragments[omitted_key] in section
    config_path = _write_config(tmp_path, section.replace(fragments[omitted_key], ""))

    _assert_rejected_for_service_health(config_path, monkeypatch)
