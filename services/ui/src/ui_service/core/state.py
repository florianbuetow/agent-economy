"""Application state management."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import aiosqlite
    from service_auth import UserAgent

    from ui_service.services.agents import QualityReader
    from ui_service.services.service_health import ServiceHealthMonitor
    from ui_service.services.task_board_reads import TaskBoardReader


@dataclass
class AppState:
    """Runtime application state."""

    start_time: datetime = field(default_factory=lambda: datetime.now(UTC))
    db: aiosqlite.Connection | None = field(default=None, repr=False)
    service_health: ServiceHealthMonitor | None = field(default=None, repr=False)
    user_agent: UserAgent | None = field(default=None, repr=False)
    task_board_reader: TaskBoardReader | None = field(default=None, repr=False)
    quality_reader: QualityReader | None = field(default=None, repr=False)

    @property
    def uptime_seconds(self) -> float:
        """Calculate uptime in seconds."""
        return (datetime.now(UTC) - self.start_time).total_seconds()

    @property
    def started_at(self) -> str:
        """ISO format start time."""
        return self.start_time.isoformat(timespec="seconds").replace("+00:00", "Z")


# Global application state instance
_state_container: dict[str, AppState | None] = {"app_state": None}


def get_app_state() -> AppState:
    """Get the current application state."""
    app_state = _state_container["app_state"]
    if app_state is None:
        msg = "Application state not initialized"
        raise RuntimeError(msg)
    return app_state


def init_app_state() -> AppState:
    """Initialize application state. Called during startup."""
    app_state = AppState()
    _state_container["app_state"] = app_state
    return app_state


def reset_app_state() -> None:
    """Reset application state. Used in testing."""
    _state_container["app_state"] = None
