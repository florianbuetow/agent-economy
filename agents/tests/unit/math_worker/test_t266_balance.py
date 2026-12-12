"""Both model decisions require a real balance."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, cast
from unittest.mock import AsyncMock

import pytest
from service_auth.financial_responses import SQLITE_MAX_INTEGER

from base_agent.runtime_intents import RuntimeIntentError
from tests.unit.math_worker import test_mp07_native_intents as fixtures

if TYPE_CHECKING:
    from pathlib import Path

    from base_agent.agent import BaseAgent

pytestmark = [pytest.mark.unit, pytest.mark.asyncio]
worker_agent = fixtures.worker_agent


@pytest.mark.parametrize("phase", ["scan", "bid"])
@pytest.mark.parametrize("balance", [None, True, "100", 12.5, -1, SQLITE_MAX_INTEGER + 1, "outage"])
async def test_unavailable_balance_stops_decision(
    tmp_path: Path, worker_agent: BaseAgent, phase: str, balance: object
) -> None:
    agent = cast("Any", worker_agent)
    task = fixtures._task("open", 7)
    agent.list_tasks = AsyncMock(return_value=[task])
    agent.get_task = AsyncMock(return_value=task)
    agent.get_balance = AsyncMock(return_value={} if balance is None else {"balance": balance})
    if balance == "outage":
        agent.get_balance.side_effect = TimeoutError("bank unavailable")
    llm = fixtures._llm(fixtures._TASK_ID)
    with fixtures._open_commands(tmp_path / "runtime", worker_agent) as (store, commands):
        loop = fixtures._loop(worker_agent, llm, commands)
        with pytest.raises(TimeoutError if balance == "outage" else RuntimeIntentError):
            if phase == "scan":
                await loop._phase_scanning()
            else:
                await loop._phase_bidding(fixtures._TASK_ID)
        assert store.load(fixtures._TASK_ID, "bid") is None
        llm.complete.assert_not_awaited()


async def test_real_zero_balance_allows_selection(tmp_path: Path, worker_agent: BaseAgent) -> None:
    agent = cast("Any", worker_agent)
    agent.list_tasks = AsyncMock(return_value=[fixtures._task("open", 7)])
    agent.get_balance = AsyncMock(return_value={"balance": 0})
    llm = fixtures._llm(fixtures._TASK_ID)
    with fixtures._open_commands(tmp_path / "runtime", worker_agent) as (_, commands):
        loop = fixtures._loop(worker_agent, llm, commands)
        assert await loop._phase_scanning() == fixtures._TASK_ID
