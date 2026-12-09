"""Bounded, read-only health checks for the seven platform services.

Six services are checked over HTTP at their configured ``/health`` address; the
UI reports itself from in-process state (whether its database is readable).
Results use a fixed vocabulary: nothing an upstream sent, no exception text and
no address ever leaves this module.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Literal, cast

import aiosqlite
import httpx

from ui_service.logging import get_logger

if TYPE_CHECKING:
    from collections.abc import Sequence

ServiceState = Literal["healthy", "degraded", "unavailable"]
ServiceDetail = Literal["ok", "non_ok_status", "timed_out", "no_response", "error"]
Outcome = tuple[ServiceState, ServiceDetail]

UI_SERVICE_ID = "ui"
UI_SERVICE_NAME = "UI"

_HEALTHY: Outcome = ("healthy", "ok")
_DEGRADED: Outcome = ("degraded", "non_ok_status")
_TIMED_OUT: Outcome = ("unavailable", "timed_out")
_NO_RESPONSE: Outcome = ("unavailable", "no_response")
_ERROR: Outcome = ("unavailable", "error")


@dataclass(frozen=True)
class HealthTarget:
    """One upstream service and the address of its health endpoint."""

    id: str
    name: str
    health_url: str


@dataclass(frozen=True)
class ServiceHealth:
    """The measured state of one service."""

    id: str
    name: str
    state: ServiceState
    detail: ServiceDetail
    checked_at: datetime
    last_healthy_at: datetime | None


@dataclass(frozen=True)
class ServiceHealthReport:
    """One poll of all seven services, in contract order."""

    checked_at: datetime
    poll_interval_seconds: int
    services: list[ServiceHealth]


def _now() -> datetime:
    """Wall-clock time of a measurement, truncated to whole seconds."""
    return datetime.now(UTC).replace(microsecond=0)


class ServiceHealthMonitor:
    """Checks the configured services and remembers when each was last healthy."""

    def __init__(
        self,
        *,
        client: httpx.AsyncClient,
        targets: Sequence[HealthTarget],
        timeout_seconds: int,
        poll_interval_seconds: int,
    ) -> None:
        self._client = client
        self._targets = tuple(targets)
        self._timeout_seconds = timeout_seconds
        self._poll_interval_seconds = poll_interval_seconds
        self._last_healthy_at: dict[str, datetime] = {}
        self._last_outcome: dict[str, Outcome] = {}

    async def check(self, db: aiosqlite.Connection | None) -> ServiceHealthReport:
        """Check every service concurrently; each check is bounded by the timeout."""
        results = await asyncio.gather(
            *(self._check_upstream(target) for target in self._targets),
            self._check_ui(db),
        )
        return ServiceHealthReport(
            checked_at=_now(),
            poll_interval_seconds=self._poll_interval_seconds,
            services=list(results),
        )

    async def _check_upstream(self, target: HealthTarget) -> ServiceHealth:
        try:
            async with asyncio.timeout(self._timeout_seconds):
                response = await self._client.get(target.health_url)
            outcome = _classify_response(response)
        except (TimeoutError, httpx.TimeoutException):
            outcome = _TIMED_OUT
        except httpx.TransportError:
            outcome = _NO_RESPONSE
        except Exception as exc:
            # Whatever else one check raises (an address the client rejects, a
            # protocol or decoding fault), it is that service's error and never
            # the report's: the other six results must still be returned.
            get_logger(__name__).error(
                "Service health check failed unexpectedly",
                extra={"checked_service": target.id, "error_type": type(exc).__name__},
            )
            outcome = _ERROR
        return self._record(target.id, target.name, outcome)

    async def _check_ui(self, db: aiosqlite.Connection | None) -> ServiceHealth:
        outcome = _DEGRADED
        if db is not None:
            try:
                async with asyncio.timeout(self._timeout_seconds):
                    async with db.execute("SELECT MAX(event_id) FROM events") as cursor:
                        await cursor.fetchone()
                outcome = _HEALTHY
            except (TimeoutError, OSError, ValueError, aiosqlite.Error):
                # ValueError: the connection was closed underneath the check.
                outcome = _DEGRADED
        return self._record(UI_SERVICE_ID, UI_SERVICE_NAME, outcome)

    def _record(self, service_id: str, name: str, outcome: Outcome) -> ServiceHealth:
        checked_at = _now()
        state, detail = outcome
        if state == "healthy":
            self._last_healthy_at[service_id] = checked_at
        if self._last_outcome.get(service_id) != outcome:
            # Log transitions only: every open page polls, a steady state is not news.
            self._last_outcome[service_id] = outcome
            log = get_logger(__name__).info if state == "healthy" else get_logger(__name__).warning
            log(
                "Service health changed",
                extra={"checked_service": service_id, "state": state, "detail": detail},
            )
        return ServiceHealth(
            id=service_id,
            name=name,
            state=state,
            detail=detail,
            checked_at=checked_at,
            last_healthy_at=self._last_healthy_at.get(service_id),
        )


def _classify_response(response: httpx.Response) -> Outcome:
    """Map an upstream answer to the fixed vocabulary without keeping its content."""
    if not response.is_success:
        return _ERROR
    try:
        body: object = response.json()
    except ValueError:
        return _ERROR
    if not isinstance(body, dict):
        return _ERROR
    status = cast("dict[str, object]", body).get("status")
    if not isinstance(status, str):
        return _ERROR
    return _HEALTHY if status == "ok" else _DEGRADED
