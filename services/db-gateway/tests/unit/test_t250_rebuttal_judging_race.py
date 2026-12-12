"""T-250: rebuttal admission is fenced by claim status and deadline."""

from __future__ import annotations

import pytest

from tests.unit import test_mp07_rebuttal_projection as projection
from tests.unit.routers import test_court_ruling_lease as lease_tests

pytestmark = pytest.mark.unit


def test_first_rebuttal_is_rejected_after_judging_lease_starts(db_writer) -> None:
    dispute = projection._seed_dispute(db_writer)
    db_writer.connection.execute(
        "UPDATE court_claims SET status='judging' WHERE claim_id=?",
        (dispute.claim_id,),
    )
    db_writer.connection.commit()

    projection._assert_rejected_without_effects(
        db_writer,
        projection._rebuttal(dispute),
        409,
        "invalid_claim_status",
    )


def test_first_rebuttal_is_rejected_after_persisted_deadline(db_writer) -> None:
    dispute = projection._seed_dispute(db_writer)
    data = projection._rebuttal(dispute)
    data["submitted_at"] = "2099-01-02T00:00:05Z"

    projection._assert_rejected_without_effects(
        db_writer,
        data,
        409,
        "rebuttal_deadline_passed",
    )


def test_live_owner_can_renew_before_original_lease_expires(app_with_writer, monkeypatch) -> None:
    clock = lease_tests.BusinessClock(now_us=lease_tests._START_US)
    monkeypatch.setattr("db_gateway_service.task_time.utc_now_us", clock)
    claim_id = lease_tests._claim(app_with_writer, clock, "rebuttal_pending")
    assert lease_tests._acquire(app_with_writer, claim_id, "lease-a").status_code == 200
    clock.now_us += 30_000_000

    renewed = app_with_writer.post(
        f"/court/claims/{claim_id}/judging-lease/renew",
        json={"lease_id": "lease-a", "lease_seconds": 60},
    )

    assert renewed.status_code == 200, renewed.text
    clock.now_us += 31_000_000
    competing = lease_tests._acquire(app_with_writer, claim_id, "lease-b")
    assert competing.status_code == 409
    assert competing.json()["error"] == "judging_lease_held"
