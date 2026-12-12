"""Regressions for ruling evidence, lease renewal, and feedback conflicts."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from service_auth.errors import EconomyApiError
from service_commons.exceptions import ServiceError

from court_service.judges import DisputeContext, Judge, JudgeVote
from court_service.services.ruling_orchestrator import RulingOrchestrator
from tests.fakes.in_memory_dispute_store import InMemoryDisputeStore
from tests.helpers import make_ruling_acknowledgment

if TYPE_CHECKING:
    from pathlib import Path

pytestmark = pytest.mark.unit


def _vote() -> JudgeVote:
    return JudgeVote(
        judge_id="judge-1",
        worker_pct=50,
        spec_quality="satisfied",
        spec_quality_explanation="The specification was adequate.",
        delivery_quality="satisfied",
        delivery_quality_explanation="The delivery was adequate.",
        reasoning="Equal split.",
        voted_at="2026-12-12T12:00:00Z",
    )


def _platform() -> MagicMock:
    platform = MagicMock()
    platform.agent_id = "agent-platform"

    async def record_ruling(_task_id: str, payload: dict[str, object]) -> dict[str, object]:
        return make_ruling_acknowledgment(
            payload,
            poster_id="agent-poster",
            worker_id="agent-worker",
            escrow_id="escrow-1",
            reward=100,
            event_id=1,
        )

    platform.record_ruling = AsyncMock(side_effect=record_ruling)
    platform.submit_platform_feedback = AsyncMock(return_value={"status": "ok"})
    return platform


def _dispute(store: InMemoryDisputeStore) -> str:
    row = store.insert_dispute(
        task_id="task-1",
        claimant_id="agent-poster",
        respondent_id="agent-worker",
        claim="The delivery is incomplete.",
        escrow_id="escrow-1",
        rebuttal_deadline=datetime.now(UTC).isoformat(),
    )
    return str(row["dispute_id"])


def _orchestrator(store: InMemoryDisputeStore, lease_seconds: int = 60) -> RulingOrchestrator:
    return RulingOrchestrator(
        store=store,
        feedback_extremely_satisfied_cutoff=80,
        feedback_satisfied_cutoff=40,
        feedback_comment_max_length=256,
        judging_lease_seconds=lease_seconds,
    )


class _CaptureJudge(Judge):
    def __init__(self) -> None:
        self.rebuttal: str | None = None

    async def evaluate(self, context: DisputeContext) -> JudgeVote:
        self.rebuttal = context.evidence.rebuttal
        return _vote()


class _CommitBeforeLeaseStore(InMemoryDisputeStore):
    def acquire_judging_lease(
        self, dispute_id: str, lease_id: str, lease_seconds: int
    ) -> dict[str, object]:
        self.update_rebuttal(dispute_id, "Accepted immediately before the lease.")
        return super().acquire_judging_lease(dispute_id, lease_id, lease_seconds)


class _FailAfterLeaseStore(InMemoryDisputeStore):
    def __init__(self, db_path: str) -> None:
        super().__init__(db_path)
        self.reads = 0

    def get_dispute(self, dispute_id: str) -> dict[str, object] | None:
        self.reads += 1
        if self.reads == 2:
            raise RuntimeError("post-lease read failed")
        return super().get_dispute(dispute_id)


@pytest.mark.asyncio
async def test_ruling_reloads_evidence_after_lease_acquisition(tmp_path: Path) -> None:
    store = _CommitBeforeLeaseStore(db_path=str(tmp_path / "court.db"))
    dispute_id = _dispute(store)
    judge = _CaptureJudge()

    await _orchestrator(store).execute_ruling(
        dispute_id,
        [judge],
        {
            "title": "Task",
            "spec": "Spec",
            "deliverables": [],
            "reward": 100,
            "lifecycle_version": 3,
        },
        _platform(),
    )

    assert judge.rebuttal == "Accepted immediately before the lease."
    store.close()


def test_post_lease_evidence_read_failure_releases_ownership(tmp_path: Path) -> None:
    store = _FailAfterLeaseStore(db_path=str(tmp_path / "court.db"))
    dispute_id = _dispute(store)
    store.update_rebuttal(dispute_id, "Worker response.")

    with pytest.raises(RuntimeError, match="post-lease read failed"):
        _orchestrator(store).begin_ruling(dispute_id)

    dispute = store.get_dispute(dispute_id)
    assert dispute is not None
    assert dispute["status"] == "rebuttal_pending"
    store.close()


class _SlowJudge(Judge):
    def __init__(self, store: InMemoryDisputeStore, dispute_id: str) -> None:
        self._store = store
        self._dispute_id = dispute_id
        self.competing_owner_rejected = False

    async def evaluate(self, _context: DisputeContext) -> JudgeVote:
        await asyncio.sleep(1.1)
        try:
            self._store.acquire_judging_lease(self._dispute_id, "lease-competitor", 1)
        except ServiceError:
            self.competing_owner_rejected = True
        return _vote()


class _BlockingJudge(Judge):
    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.cancelled = False

    async def evaluate(self, _context: DisputeContext) -> JudgeVote:
        self.started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            self.cancelled = True
            raise


@pytest.mark.asyncio
async def test_slow_panel_renews_lease_before_competing_reclaim(tmp_path: Path) -> None:
    store = InMemoryDisputeStore(db_path=str(tmp_path / "court.db"))
    dispute_id = _dispute(store)
    store.update_rebuttal(dispute_id, "Worker response.")
    judge = _SlowJudge(store, dispute_id)

    ruled = await _orchestrator(store, lease_seconds=1).execute_ruling(
        dispute_id,
        [judge],
        {
            "title": "Task",
            "spec": "Spec",
            "deliverables": [],
            "reward": 100,
            "lifecycle_version": 3,
        },
        _platform(),
    )

    assert judge.competing_owner_rejected is True
    assert ruled["status"] == "ruled"
    store.close()


@pytest.mark.asyncio
async def test_cancelling_panel_stops_judge_and_releases_lease(tmp_path: Path) -> None:
    store = InMemoryDisputeStore(db_path=str(tmp_path / "court.db"))
    dispute_id = _dispute(store)
    store.update_rebuttal(dispute_id, "Worker response.")
    judge = _BlockingJudge()
    ruling = asyncio.create_task(
        _orchestrator(store, lease_seconds=1).execute_ruling(
            dispute_id,
            [judge],
            {
                "title": "Task",
                "spec": "Spec",
                "deliverables": [],
                "reward": 100,
                "lifecycle_version": 3,
            },
            _platform(),
        )
    )
    await judge.started.wait()

    ruling.cancel()
    with pytest.raises(asyncio.CancelledError):
        await ruling

    dispute = store.get_dispute(dispute_id)
    assert judge.cancelled is True
    assert dispute is not None
    assert dispute["status"] == "rebuttal_pending"
    store.close()


@pytest.mark.asyncio
async def test_conflicting_feedback_is_not_treated_as_an_exact_replay(tmp_path: Path) -> None:
    store = InMemoryDisputeStore(db_path=str(tmp_path / "court.db"))
    orchestrator = _orchestrator(store)
    platform = MagicMock()
    request = httpx.Request("POST", "http://reputation/feedback")
    response = httpx.Response(
        409,
        json={
            "error": "feedback_exists",
            "message": "Feedback already submitted",
            "details": {
                "task_id": "task-1",
                "from_agent_id": "agent-platform",
                "to_agent_id": "agent-worker",
            },
        },
        request=request,
    )
    platform.submit_platform_feedback = AsyncMock(
        side_effect=EconomyApiError(
            status_code=409,
            error="feedback_exists",
            message="Feedback already submitted",
            details=response.json()["details"],
            request=request,
            response=response,
        )
    )

    with pytest.raises(ServiceError) as raised:
        await orchestrator._submit_feedback_idempotent(
            platform,
            {
                "action": "submit_feedback",
                "task_id": "task-1",
                "from_agent_id": "agent-platform",
                "to_agent_id": "agent-worker",
                "category": "delivery_quality",
                "rating": "satisfied",
                "comment": "Expected record",
            },
        )

    assert raised.value.error == "reputation_feedback_conflict"
    store.close()
