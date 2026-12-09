"""CFG-01 gap: config.yaml missing a required top-level section must fail
startup (fail-fast). tests/unit/test_config.py only tests a fully valid
config and one rejecting *extra* fields — it never tests *missing* required
fields.

``user_agent`` is included: WP-13 fixed ``ui_service.config.get_settings()``
to stop unconditionally backfilling a fully-missing ``user_agent`` block
from the service's own checked-in config.yaml — the backfill now only fires
to fill in missing *keys* within an already-present, partial ``user_agent``
block (the ratified exception #10 / WP-08 contract, still exercised by
``services/ui/tests/unit/test_treasury_funding.py``). A completely absent
section now fails fast like every other required section.
"""

from __future__ import annotations

import os

import pytest

from ui_service.config import clear_settings_cache, get_settings

pytestmark = pytest.mark.unit

_FULL_CONFIG_SECTIONS = {
    "service": 'service:\n  name: "ui"\n  version: "0.1.0"\n',
    "server": 'server:\n  host: "127.0.0.1"\n  port: 8008\n  log_level: "info"\n',
    "logging": 'logging:\n  level: "INFO"\n  directory: "data/logs"\n',
    "database": 'database:\n  path: "data/economy.db"\n',
    "sse": (
        "sse:\n  poll_interval_seconds: 1\n  keepalive_interval_seconds: 15\n  batch_size: 50\n"
    ),
    "frontend": 'frontend:\n  web_root: "data/web"\n',
    "request": "request:\n  max_body_size: 1572864\n",
    "recovery": "recovery:\n  maintenance_lock_path: maintenance.lock\n",
    "browser_security": (
        "browser_security:\n"
        '  allowed_hosts: ["127.0.0.1"]\n'
        '  allowed_origins: ["http://127.0.0.1:8008"]\n'
        '  csrf_header_name: "X-ATE-CSRF"\n'
        '  csrf_header_value: "local-operator"\n'
        "  content_security_policy: \"default-src 'self'; script-src 'self'\"\n"
    ),
    "user_agent": (
        "user_agent:\n"
        '  agent_config_path: "../../agents/config.yaml"\n'
        '  handle: "ui-operator-test"\n'
    ),
    "service_health": (
        "service_health:\n"
        "  poll_interval_seconds: 5\n"
        "  timeout_seconds: 2\n"
        "  services:\n"
        '    - {id: "identity", name: "Identity", health_url: "http://127.0.0.1:8001/health"}\n'
        '    - {id: "central-bank", name: "Central Bank", '
        'health_url: "http://127.0.0.1:8002/health"}\n'
        '    - {id: "task-board", name: "Task Board", '
        'health_url: "http://127.0.0.1:8003/health"}\n'
        '    - {id: "reputation", name: "Reputation", '
        'health_url: "http://127.0.0.1:8004/health"}\n'
        '    - {id: "court", name: "Court", health_url: "http://127.0.0.1:8005/health"}\n'
        '    - {id: "db-gateway", name: "DB Gateway", '
        'health_url: "http://127.0.0.1:8007/health"}\n'
    ),
}


@pytest.mark.parametrize(
    "omitted_section",
    [
        "server",
        "database",
        "sse",
        "frontend",
        "request",
        "recovery",
        "browser_security",
        "user_agent",
        "service_health",
    ],
)
def test_missing_required_section_fails_startup(tmp_path, omitted_section: str) -> None:
    """CFG-01: omitting server/database/sse/frontend/request/user_agent raises
    at settings-load time."""
    content = "".join(
        block for name, block in _FULL_CONFIG_SECTIONS.items() if name != omitted_section
    )
    config_path = tmp_path / "config.yaml"
    config_path.write_text(content)
    os.environ["CONFIG_PATH"] = str(config_path)

    clear_settings_cache()
    try:
        with pytest.raises(Exception):  # noqa: B017 - pydantic ValidationError via load_settings
            get_settings()
    finally:
        clear_settings_cache()
        os.environ.pop("CONFIG_PATH", None)
