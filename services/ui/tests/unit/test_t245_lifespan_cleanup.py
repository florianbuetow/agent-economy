"""T-245 review hardening: every acquired lifespan resource is released.

A resource whose close fails, or a constructor that fails part-way through
startup, must not leave the resources acquired before it open.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING

import pytest
from fastapi import FastAPI

from ui_service.core import lifespan as lifespan_module
from ui_service.core.lifespan import lifespan
from ui_service.core.state import reset_app_state

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit


class _Database:
    row_factory = None

    def __init__(self, *, fail_close: bool) -> None:
        self.closed = False
        self._fail_close = fail_close

    async def close(self) -> None:
        self.closed = True
        if self._fail_close:
            raise RuntimeError("database close failed")


class _Agent:
    agent_id = "a-test"
    name = "operator"

    def __init__(self) -> None:
        self.closed = False

    async def register(self) -> None:
        return None

    async def close(self) -> None:
        self.closed = True


class _Clients:
    """Stand-in for ``httpx.AsyncClient`` that records each client's fate."""

    def __init__(self, *, fail_health_construction: bool, fail_health_close: bool) -> None:
        self.closed: list[str] = []
        self._fail_health_construction = fail_health_construction
        self._fail_health_close = fail_health_close

    def __call__(self, **kwargs: object) -> _Client:
        role = "health" if "timeout" in kwargs else "quality"
        if role == "health" and self._fail_health_construction:
            raise RuntimeError("health client construction failed")
        return _Client(self, role, fail_close=role == "health" and self._fail_health_close)


class _Client:
    def __init__(self, owner: _Clients, role: str, *, fail_close: bool) -> None:
        self._owner = owner
        self._role = role
        self._fail_close = fail_close

    async def __aenter__(self) -> _Client:
        return self

    async def __aexit__(self, *_exc_info: object) -> None:
        self._owner.closed.append(self._role)
        if self._fail_close:
            raise RuntimeError("health client close failed")


def _patch(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    clients: _Clients,
    agent: _Agent,
    database: _Database,
) -> None:
    settings = SimpleNamespace(
        service=SimpleNamespace(name="ui-test", version="0.1.0"),
        server=SimpleNamespace(port=18008),
        logging=SimpleNamespace(level="WARNING", directory=str(tmp_path / "logs")),
        database=SimpleNamespace(path=str(tmp_path / "economy.db")),
        frontend=SimpleNamespace(web_root=str(tmp_path / "web")),
        user_agent=SimpleNamespace(
            agent_config_path=str(tmp_path / "agents.yaml"),
            handle="operator",
        ),
        recovery=SimpleNamespace(maintenance_lock_path=tmp_path / "maintenance.lock"),
        service_health=SimpleNamespace(poll_interval_seconds=5, timeout_seconds=2, services=[]),
    )

    class _Factory:
        def __init__(self, *, config_path: Path) -> None:
            del config_path

        def user_agent(self, handle: str) -> _Agent:
            del handle
            return agent

    async def _connect(*_args: object, **_kwargs: object) -> _Database:
        return database

    monkeypatch.setattr(lifespan_module, "get_settings", lambda: settings)
    monkeypatch.setattr(lifespan_module, "setup_logging", lambda *_args: None)
    monkeypatch.setattr(lifespan_module, "AgentFactory", _Factory)
    monkeypatch.setattr(lifespan_module.aiosqlite, "connect", _connect)
    monkeypatch.setattr(lifespan_module.httpx, "AsyncClient", clients)


async def test_failing_health_client_close_still_releases_everything(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The close failure surfaces, but the quality client, operator and database are closed."""
    clients = _Clients(fail_health_construction=False, fail_health_close=True)
    agent = _Agent()
    database = _Database(fail_close=False)
    _patch(monkeypatch, tmp_path, clients=clients, agent=agent, database=database)
    reset_app_state()
    try:
        with pytest.raises(RuntimeError, match="health client close failed"):
            async with lifespan(FastAPI()):
                assert not agent.closed
                assert not database.closed
    finally:
        reset_app_state()

    assert sorted(clients.closed) == ["health", "quality"]
    assert agent.closed
    assert database.closed


async def test_failing_database_close_still_releases_everything(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A database that fails to close does not strand the operator or either client."""
    clients = _Clients(fail_health_construction=False, fail_health_close=False)
    agent = _Agent()
    database = _Database(fail_close=True)
    _patch(monkeypatch, tmp_path, clients=clients, agent=agent, database=database)
    reset_app_state()
    try:
        with pytest.raises(RuntimeError, match="database close failed"):
            async with lifespan(FastAPI()):
                pass
    finally:
        reset_app_state()

    assert sorted(clients.closed) == ["health", "quality"]
    assert agent.closed
    assert database.closed


async def test_failed_health_client_construction_closes_the_quality_client(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A constructor failure during startup releases what was already acquired."""
    clients = _Clients(fail_health_construction=True, fail_health_close=False)
    agent = _Agent()
    database = _Database(fail_close=False)
    _patch(monkeypatch, tmp_path, clients=clients, agent=agent, database=database)
    reset_app_state()
    try:
        with pytest.raises(RuntimeError, match="health client construction failed"):
            async with lifespan(FastAPI()):
                pytest.fail("startup must not complete")
    finally:
        reset_app_state()

    assert clients.closed == ["quality"]
    assert not agent.closed
    assert not database.closed
