"""A malformed answer requires a decision before the review deadline."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest

from task_feeder.review import ReviewLoop

from ._runtime_fixtures import TASK_ID, runtime_commands
from .test_review_asset_fallback import (
    _make_agent_without_payload_answer,
    _make_raw_task,
    _set_assets,
)

if TYPE_CHECKING:
    from pathlib import Path


@pytest.mark.unit
@pytest.mark.asyncio
async def test_failed_download_retries_then_malformed_answer_is_disputed(tmp_path: Path) -> None:
    agent = _make_agent_without_payload_answer()
    _set_assets(agent, [{"asset_id": "asset-1"}], b"\xff")
    agent.download_asset.side_effect = [TimeoutError("download interrupted"), b"\xff"]
    with runtime_commands(tmp_path, agent) as (commands, _store):
        loop = ReviewLoop(agent, {TASK_ID: _make_raw_task()}, commands)
        await loop._review_pass()
        agent.dispute_task.assert_not_awaited()
        await loop._review_pass()
        agent.dispute_task.assert_awaited_once()
        agent.approve_task.assert_not_awaited()
