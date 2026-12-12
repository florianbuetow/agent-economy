"""DB Gateway-backed dispute storage."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

import httpx
from service_commons.exceptions import ServiceError

from court_service.judges.output import QUALITY_RATINGS, median_rating
from court_service.services.errors import DuplicateDisputeError

if TYPE_CHECKING:
    from service_auth.gateway import GatewayRequestSigner


class DisputeDbClient:
    """Dispute storage backed by the DB Gateway HTTP API."""

    def __init__(
        self,
        base_url: str,
        timeout_seconds: int,
        signer: GatewayRequestSigner,
    ) -> None:
        self._client = httpx.Client(
            base_url=base_url,
            timeout=httpx.Timeout(timeout_seconds),
        )
        self._signer = signer

    def _request(
        self,
        method: str,
        path: str,
        *,
        action: str,
        json: dict[str, Any] | None,
        params: dict[str, Any] | None,
    ) -> httpx.Response:
        request = self._client.build_request(method, path, json=json, params=params)
        return self._client.send(self._signer.sign_request(request, action=action))

    def _court_request(
        self,
        method: str,
        path: str,
        *,
        json: dict[str, Any] | None,
        params: dict[str, Any] | None,
    ) -> httpx.Response:
        access = "read" if method == "GET" else "write"
        return self._request(
            method,
            path,
            action=f"gateway.court.{access}",
            json=json,
            params=params,
        )

    def _now_iso(self) -> str:
        return datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")

    def _new_dispute_id(self) -> str:
        return f"disp-{uuid.uuid4()}"

    def _new_rebuttal_id(self) -> str:
        return f"reb-{uuid.uuid4()}"

    def _json(self, response: httpx.Response) -> dict[str, Any]:
        try:
            data = response.json()
            if isinstance(data, dict):
                return data
            return {}
        except Exception:
            return {}

    def _get_claim(self, dispute_id: str) -> dict[str, Any] | None:
        response = self._court_request("GET", f"/court/claims/{dispute_id}", json=None, params=None)
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            msg = f"Gateway error: {response.status_code} {response.text}"
            raise RuntimeError(msg)
        return self._json(response)

    def _get_rebuttal(self, dispute_id: str) -> dict[str, Any] | None:
        response = self._court_request(
            "GET", f"/court/claims/{dispute_id}/rebuttal", json=None, params=None
        )
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            msg = f"Gateway error: {response.status_code} {response.text}"
            raise RuntimeError(msg)
        return self._json(response)

    def _get_ruling(self, dispute_id: str) -> dict[str, Any] | None:
        response = self._court_request(
            "GET", f"/court/rulings/{dispute_id}", json=None, params=None
        )
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            msg = f"Gateway error: {response.status_code} {response.text}"
            raise RuntimeError(msg)
        return self._json(response)

    def _get_escrow_id(self, task_id: str) -> str:
        """Look up escrow_id from the board task record."""
        response = self._request(
            "GET",
            f"/board/tasks/{task_id}",
            action="gateway.board.task.read",
            json=None,
            params=None,
        )
        if response.status_code != 200:
            return ""
        data = self._json(response)
        return str(data.get("escrow_id", ""))

    def _parse_votes(self, dispute_id: str, judge_votes_raw: object) -> list[dict[str, Any]]:
        if isinstance(judge_votes_raw, str):
            try:
                parsed: object = json.loads(judge_votes_raw)
            except json.JSONDecodeError:
                return []
        else:
            parsed = judge_votes_raw

        if not isinstance(parsed, list):
            return []

        votes: list[dict[str, Any]] = []
        for index, vote in enumerate(parsed):
            if not isinstance(vote, dict):
                continue
            judge_id = str(vote.get("judge_id", ""))
            worker_pct_raw = vote.get("worker_pct")
            worker_pct = int(worker_pct_raw) if isinstance(worker_pct_raw, int) else 50
            reasoning = str(vote.get("reasoning", ""))
            voted_at = str(vote.get("voted_at", self._now_iso()))
            votes.append(
                {
                    "vote_id": f"vote-{dispute_id}-{index}",
                    "dispute_id": dispute_id,
                    "judge_id": judge_id,
                    "worker_pct": worker_pct,
                    "spec_quality": self._optional_str(vote, "spec_quality"),
                    "spec_quality_explanation": self._optional_str(
                        vote, "spec_quality_explanation"
                    ),
                    "delivery_quality": self._optional_str(vote, "delivery_quality"),
                    "delivery_quality_explanation": self._optional_str(
                        vote, "delivery_quality_explanation"
                    ),
                    "reasoning": reasoning,
                    "voted_at": voted_at,
                }
            )
        return votes

    @staticmethod
    def _optional_str(vote: dict[str, Any], field: str) -> str | None:
        value = vote.get(field)
        return value if isinstance(value, str) else None

    @staticmethod
    def _panel_quality(votes: list[dict[str, Any]]) -> dict[str, str | None]:
        """Panel findings: the median rating per category, as the orchestrator computes."""
        findings: dict[str, str | None] = {}
        for field in ("spec_quality", "delivery_quality"):
            ratings = [vote[field] for vote in votes if vote.get(field) in QUALITY_RATINGS]
            findings[field] = (
                median_rating(ratings) if ratings and len(ratings) == len(votes) else None
            )
        return findings

    def _compose_dispute(
        self,
        dispute_id: str,
        claim: dict[str, Any],
        rebuttal: dict[str, Any] | None,
        ruling: dict[str, Any] | None,
    ) -> dict[str, Any]:
        # A decision row exists while deliveries are pending (status "judging");
        # it becomes the public ruling only once the claim is "ruled".
        if str(claim["status"]) != "ruled":
            ruling = None
        judge_votes = ruling.get("judge_votes") if ruling is not None else []
        votes = self._parse_votes(dispute_id, judge_votes)
        return {
            "dispute_id": dispute_id,
            "task_id": str(claim["task_id"]),
            "claimant_id": str(claim["claimant_id"]),
            "respondent_id": str(claim["respondent_id"]),
            "claim": str(claim["reason"]),
            "rebuttal": str(rebuttal["content"]) if rebuttal is not None else None,
            "status": str(claim["status"]),
            "rebuttal_deadline": str(claim.get("rebuttal_deadline", "")),
            "worker_pct": int(ruling["worker_pct"]) if ruling is not None else None,
            "ruling_summary": str(ruling["summary"]) if ruling is not None else None,
            "escrow_id": self._get_escrow_id(str(claim["task_id"])),
            "filed_at": str(claim["filed_at"]),
            "rebutted_at": str(rebuttal["submitted_at"]) if rebuttal is not None else None,
            "ruled_at": str(ruling["ruled_at"]) if ruling is not None else None,
            "votes": votes,
            **self._panel_quality(votes),
        }

    def get_dispute_row(self, dispute_id: str) -> Any:
        return self.get_dispute(dispute_id)

    def get_votes(self, dispute_id: str) -> list[dict[str, Any]]:
        ruling = self._get_ruling(dispute_id)
        if ruling is None:
            return []
        return self._parse_votes(dispute_id, ruling.get("judge_votes"))

    def insert_dispute(
        self,
        task_id: str,
        claimant_id: str,
        respondent_id: str,
        claim: str,
        escrow_id: str,
        rebuttal_deadline: str,
    ) -> dict[str, Any]:
        dispute_id = self._new_dispute_id()
        filed_at = self._now_iso()
        payload: dict[str, Any] = {
            "claim_id": dispute_id,
            "task_id": task_id,
            "claimant_id": claimant_id,
            "respondent_id": respondent_id,
            "reason": claim,
            "status": "rebuttal_pending",
            "rebuttal_deadline": rebuttal_deadline,
            "filed_at": filed_at,
            "event": {
                "event_source": "court",
                "event_type": "claim.filed",
                "timestamp": filed_at,
                "task_id": task_id,
                "agent_id": claimant_id,
                "summary": f"Claim filed for task {task_id}",
                "payload": json.dumps({"claim_id": dispute_id, "escrow_id": escrow_id}),
            },
        }

        response = self._court_request("POST", "/court/claims", json=payload, params=None)
        if response.status_code == 409:
            raise DuplicateDisputeError(f"A dispute already exists for task_id={task_id}")
        if response.status_code not in (200, 201):
            msg = f"Gateway error: {response.status_code} {response.text}"
            raise RuntimeError(msg)

        created = self.get_dispute(dispute_id)
        if created is None:
            msg = "Failed to load newly created dispute"
            raise RuntimeError(msg)
        return created

    def get_dispute(self, dispute_id: str) -> dict[str, Any] | None:
        claim = self._get_claim(dispute_id)
        if claim is None:
            return None
        rebuttal = self._get_rebuttal(dispute_id)
        ruling = self._get_ruling(dispute_id)
        return self._compose_dispute(dispute_id, claim, rebuttal, ruling)

    def update_rebuttal(self, dispute_id: str, rebuttal: str) -> None:
        claim = self._get_claim(dispute_id)
        if claim is None:
            return

        submitted_at = self._now_iso()
        payload: dict[str, Any] = {
            "rebuttal_id": self._new_rebuttal_id(),
            "claim_id": dispute_id,
            "agent_id": str(claim["respondent_id"]),
            "content": rebuttal,
            "submitted_at": submitted_at,
            "event": {
                "event_source": "court",
                "event_type": "rebuttal.submitted",
                "timestamp": submitted_at,
                "agent_id": str(claim["respondent_id"]),
                "summary": f"Rebuttal submitted for claim {dispute_id}",
                "payload": json.dumps({"claim_id": dispute_id}),
            },
        }

        response = self._court_request("POST", "/court/rebuttals", json=payload, params=None)
        if response.status_code not in (200, 201):
            msg = f"Gateway error: {response.status_code} {response.text}"
            raise RuntimeError(msg)

    def _error_code(self, response: httpx.Response) -> str:
        return str(self._json(response).get("error", ""))

    def _gateway_failure(self, response: httpx.Response) -> RuntimeError:
        return RuntimeError(f"Gateway error: {response.status_code} {response.text}")

    def _ruling_conflict(self, response: httpx.Response) -> ServiceError | RuntimeError:
        """Map a Gateway ruling-progress rejection onto Court's public errors."""
        if response.status_code == 404:
            return ServiceError("dispute_not_found", "Dispute not found", 404, {})
        if response.status_code != 409:
            return self._gateway_failure(response)
        error = self._error_code(response)
        if error == "judging_lease_held":
            return ServiceError(
                "dispute_not_ready", "A ruling for this dispute is already in progress", 409, {}
            )
        if error == "invalid_claim_status":
            details = self._json(response).get("details")
            current = details.get("current_status") if isinstance(details, dict) else None
            if current == "ruled":
                return ServiceError(
                    "dispute_already_ruled", "Dispute has already been ruled", 409, {}
                )
            return ServiceError("dispute_not_ready", "Dispute is not ready for ruling", 409, {})
        return ServiceError(
            "ruling_lease_lost",
            "This ruling run no longer owns the dispute",
            409,
            {"reason": error},
        )

    def _ruling_post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = self._court_request("POST", path, json=payload, params=None)
        if response.status_code not in (200, 201):
            raise self._ruling_conflict(response)
        return self._json(response)

    def acquire_judging_lease(
        self, dispute_id: str, lease_id: str, lease_seconds: int
    ) -> dict[str, Any]:
        return self._ruling_post(
            f"/court/claims/{dispute_id}/judging-lease",
            {"lease_id": lease_id, "lease_seconds": lease_seconds},
        )

    def release_judging_lease(self, dispute_id: str, lease_id: str) -> None:
        self._ruling_post(
            f"/court/claims/{dispute_id}/judging-lease/release", {"lease_id": lease_id}
        )

    def renew_judging_lease(self, dispute_id: str, lease_id: str, lease_seconds: int) -> None:
        self._ruling_post(
            f"/court/claims/{dispute_id}/judging-lease/renew",
            {"lease_id": lease_id, "lease_seconds": lease_seconds},
        )

    def claim_decision(
        self,
        dispute_id: str,
        lease_id: str,
        worker_pct: int,
        ruling_summary: str,
        votes: list[dict[str, Any]],
        request: dict[str, Any],
    ) -> None:
        self._ruling_post(
            f"/court/claims/{dispute_id}/decision",
            {
                "lease_id": lease_id,
                "worker_pct": worker_pct,
                "summary": ruling_summary,
                "judge_votes": json.dumps(votes),
                "request": request,
            },
        )

    def record_acknowledgment(self, dispute_id: str, lease_id: str, step: str) -> None:
        self._ruling_post(
            f"/court/claims/{dispute_id}/acknowledgments",
            {"lease_id": lease_id, "step": step},
        )

    def complete_ruling(self, dispute_id: str, lease_id: str) -> None:
        self._ruling_post(f"/court/claims/{dispute_id}/ruled", {"lease_id": lease_id})

    def get_ruling_progress(self, dispute_id: str) -> dict[str, Any]:
        response = self._court_request(
            "GET", f"/court/claims/{dispute_id}/ruling-progress", json=None, params=None
        )
        if response.status_code != 200:
            raise self._ruling_conflict(response)
        return self._json(response)

    def list_disputes(self, task_id: str | None, status: str | None) -> list[dict[str, Any]]:
        params: dict[str, str] = {}
        if status is not None:
            params["status"] = status

        response = self._court_request("GET", "/court/claims", json=None, params=params)
        if response.status_code != 200:
            msg = f"Gateway error: {response.status_code} {response.text}"
            raise RuntimeError(msg)

        claims_raw = self._json(response).get("claims", [])
        claims = claims_raw if isinstance(claims_raw, list) else []
        disputes: list[dict[str, Any]] = []
        for claim in claims:
            if not isinstance(claim, dict):
                continue
            claim_task_id = str(claim.get("task_id", ""))
            if task_id is not None and claim_task_id != task_id:
                continue
            dispute_id = str(claim.get("claim_id", ""))
            claim_status = str(claim.get("status", ""))
            ruling = self._get_ruling(dispute_id) if claim_status == "ruled" else None
            panel = self._panel_quality(
                self._parse_votes(dispute_id, ruling.get("judge_votes"))
                if ruling is not None
                else []
            )
            disputes.append(
                {
                    "dispute_id": dispute_id,
                    "task_id": claim_task_id,
                    "claimant_id": str(claim.get("claimant_id", "")),
                    "respondent_id": str(claim.get("respondent_id", "")),
                    "status": claim_status,
                    "worker_pct": int(ruling["worker_pct"]) if ruling is not None else None,
                    "filed_at": str(claim.get("filed_at", "")),
                    "ruled_at": str(ruling["ruled_at"]) if ruling is not None else None,
                    **panel,
                }
            )
        return disputes

    def count_disputes(self) -> int:
        response = self._court_request("GET", "/court/claims/count", json=None, params=None)
        if response.status_code != 200:
            msg = f"Gateway error: {response.status_code} {response.text}"
            raise RuntimeError(msg)
        return int(self._json(response)["count"])

    def count_active(self) -> int:
        response = self._court_request("GET", "/court/claims/count-active", json=None, params=None)
        if response.status_code != 200:
            msg = f"Gateway error: {response.status_code} {response.text}"
            raise RuntimeError(msg)
        return int(self._json(response)["count"])

    def close(self) -> None:
        self._client.close()


__all__ = ["DisputeDbClient"]
