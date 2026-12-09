"""Controllable fake upstream ``/health`` servers for the T-244 service-health tests.

Each fake is a real loopback HTTP server on an ephemeral port, so the UI's
health endpoint is exercised through its real HTTP client and its configured
``service_health.services[*].health_url`` values. A test flips one upstream
between behaviours (healthy, non-ok body, HTTP error, unparsable body, hung,
not listening) while the UI under test keeps running.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from collections.abc import Sequence
    from pathlib import Path

UpstreamMode = Literal["ok", "non_ok", "http_error", "garbage", "hang"]

# The six services the UI checks over HTTP, in contract (dependency) order.
UPSTREAM_SERVICES: tuple[tuple[str, str], ...] = (
    ("identity", "Identity"),
    ("central-bank", "Central Bank"),
    ("task-board", "Task Board"),
    ("reputation", "Reputation"),
    ("court", "Court"),
    ("db-gateway", "DB Gateway"),
)
UPSTREAM_IDS: tuple[str, ...] = tuple(service_id for service_id, _ in UPSTREAM_SERVICES)
# The UI reports on itself in-process as the seventh entry.
SERVICE_IDS: tuple[str, ...] = (*UPSTREAM_IDS, "ui")
SERVICE_NAMES: dict[str, str] = {**dict(UPSTREAM_SERVICES), "ui": "UI"}

# Text that only ever appears in fake upstream bodies; it must never reach a UI response.
UPSTREAM_BODY_MARKER = "t244-upstream-private-body"
# A hung upstream answers only after this many seconds unless it is released earlier.
_HANG_LIMIT_SECONDS = 30.0

_CONTENT_SECURITY_POLICY = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data:; connect-src 'self'; object-src 'none'; "
    "base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
)


def render_service_health_section(
    *,
    poll_interval_seconds: object,
    timeout_seconds: object,
    services: Sequence[tuple[str, str, str]],
) -> str:
    """Render a ``service_health`` YAML section from ``(id, name, health_url)`` rows."""
    lines = [
        "service_health:",
        f"  poll_interval_seconds: {poll_interval_seconds}",
        f"  timeout_seconds: {timeout_seconds}",
        "  services:",
    ]
    lines.extend(
        f'    - {{id: "{service_id}", name: "{name}", health_url: "{health_url}"}}'
        for service_id, name, health_url in services
    )
    return "\n".join(lines) + "\n"


def render_ui_config_without_service_health(
    *,
    port: int,
    log_dir: Path,
    database_path: Path,
    web_root: Path,
    maintenance_lock_path: Path,
    allowed_hosts: Sequence[str],
    allowed_origins: Sequence[str],
    agent_config_path: Path,
    operator_handle: str,
) -> str:
    """Render every required UI config section except ``service_health``."""
    hosts = ", ".join(f'"{host}"' for host in allowed_hosts)
    origins = ", ".join(f'"{origin}"' for origin in allowed_origins)
    return f"""\
service:
  name: "ui"
  version: "0.1.0"
server:
  host: "127.0.0.1"
  port: {port}
  log_level: "warning"
telemetry:
  enabled: false
  otlp_endpoint: "http://127.0.0.1:4318"
  sample_ratio: 1.0
  excluded_urls: "health"
logging:
  level: "WARNING"
  directory: "{log_dir}"
database:
  path: "{database_path}"
sse:
  poll_interval_seconds: 1
  keepalive_interval_seconds: 15
  batch_size: 50
frontend:
  web_root: "{web_root}"
request:
  max_body_size: 1572864
recovery:
  maintenance_lock_path: "{maintenance_lock_path}"
browser_security:
  allowed_hosts: [{hosts}]
  allowed_origins: [{origins}]
  csrf_header_name: "X-ATE-CSRF"
  csrf_header_value: "local-operator"
  content_security_policy: "{_CONTENT_SECURITY_POLICY}"
user_agent:
  agent_config_path: "{agent_config_path}"
  handle: "{operator_handle}"
"""


class FakeHealthUpstream:
    """One fake platform service answering ``GET /health`` on loopback."""

    def __init__(self, service_id: str) -> None:
        self.service_id = service_id
        self._mode: UpstreamMode = "ok"
        self._release = threading.Event()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._port: int | None = None

    @property
    def port(self) -> int:
        """The loopback port; stable across ``stop()``/``start()``."""
        if self._port is None:
            msg = f"fake upstream {self.service_id} was never started"
            raise RuntimeError(msg)
        return self._port

    @property
    def health_url(self) -> str:
        """The URL to put in ``service_health.services[*].health_url``."""
        return f"http://127.0.0.1:{self.port}/health"

    @property
    def listening(self) -> bool:
        """Whether the fake currently accepts connections."""
        return self._server is not None

    def set_mode(self, mode: UpstreamMode) -> None:
        """Change how the fake answers; leaving ``hang`` releases hung requests."""
        self._mode = mode
        if mode == "hang":
            self._release.clear()
        else:
            self._release.set()

    def start(self) -> None:
        """Listen (again) on the fake's port; the first start picks an ephemeral port."""
        if self._server is not None:
            return
        server = ThreadingHTTPServer(
            ("127.0.0.1", 0 if self._port is None else self._port),
            self._handler_class(),
        )
        server.daemon_threads = True
        self._port = server.server_address[1]
        thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )
        thread.start()
        self._server = server
        self._thread = thread

    def stop(self) -> None:
        """Stop listening so connections are refused (the service is down)."""
        self._release.set()
        if self._server is None or self._thread is None:
            return
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)
        self._server = None
        self._thread = None
        if self._mode == "hang":
            self._release.clear()

    def _handler_class(self) -> type[BaseHTTPRequestHandler]:
        upstream = self

        class _Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path != "/health":
                    self._reply(404, json.dumps({"error": "not_found"}))
                    return
                mode = upstream._mode
                if mode == "hang":
                    upstream._release.wait(timeout=_HANG_LIMIT_SECONDS)
                    self._reply(200, json.dumps({"status": "ok"}))
                elif mode == "ok":
                    body = {"status": "ok", "uptime_seconds": 1.0, "note": UPSTREAM_BODY_MARKER}
                    self._reply(200, json.dumps(body))
                elif mode == "non_ok":
                    body = {"status": "degraded", "note": UPSTREAM_BODY_MARKER}
                    self._reply(200, json.dumps(body))
                elif mode == "http_error":
                    body = {"error": "internal_error", "message": UPSTREAM_BODY_MARKER}
                    self._reply(500, json.dumps(body))
                else:
                    self._reply(200, f"<<{UPSTREAM_BODY_MARKER} not json")

            def _reply(self, status: int, body: str) -> None:
                payload = body.encode()
                try:
                    self.send_response(status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                except (BrokenPipeError, ConnectionResetError):
                    # The UI gave up on a hung request; nothing left to answer.
                    return

            def log_message(self, format: str, *args: object) -> None:
                del format, args

        return _Handler


class FakeHealthUpstreams:
    """The six fake upstream services, addressable by service id."""

    def __init__(self) -> None:
        self._upstreams = {
            service_id: FakeHealthUpstream(service_id) for service_id in UPSTREAM_IDS
        }

    def __getitem__(self, service_id: str) -> FakeHealthUpstream:
        return self._upstreams[service_id]

    def start(self) -> None:
        """Start every fake."""
        for upstream in self._upstreams.values():
            upstream.start()

    def stop(self) -> None:
        """Stop every fake and release hung requests."""
        for upstream in self._upstreams.values():
            upstream.stop()

    def reset(self) -> None:
        """Return every fake to listening and healthy."""
        for upstream in self._upstreams.values():
            upstream.set_mode("ok")
            upstream.start()

    @property
    def ports(self) -> list[int]:
        """Ports of all six fakes."""
        return [upstream.port for upstream in self._upstreams.values()]

    def service_health_section(self, *, poll_interval_seconds: int, timeout_seconds: int) -> str:
        """Render the ``service_health`` section that points the UI at these fakes."""
        return render_service_health_section(
            poll_interval_seconds=poll_interval_seconds,
            timeout_seconds=timeout_seconds,
            services=[
                (service_id, name, self._upstreams[service_id].health_url)
                for service_id, name in UPSTREAM_SERVICES
            ],
        )
