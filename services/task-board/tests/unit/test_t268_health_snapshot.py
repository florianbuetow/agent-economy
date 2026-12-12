"""T-268: Task Board health counts come from one coherent snapshot."""

from __future__ import annotations

import pytest

from task_board_service.services.task_helpers import VALID_STATUSES
from task_board_service.services.task_manager import TaskManager

pytestmark = pytest.mark.unit


class _GroupedSnapshotStore:
    def __init__(self) -> None:
        self.group_reads = 0
        self.total_reads = 0

    def count_tasks(self) -> int:
        self.total_reads += 1
        return 99

    def count_tasks_by_status(self) -> dict[str, int]:
        self.group_reads += 1
        return {"open": 2, "submitted": 1}


async def test_health_total_is_derived_from_one_grouped_snapshot() -> None:
    store = _GroupedSnapshotStore()
    manager = TaskManager.__new__(TaskManager)
    manager._store = store  # type: ignore[assignment]

    stats = await manager.get_stats()

    assert stats["total_tasks"] == 3
    assert stats["total_tasks"] == sum(stats["tasks_by_status"].values())
    assert set(stats["tasks_by_status"]) == VALID_STATUSES
    assert store.group_reads == 1
    assert store.total_reads == 0
