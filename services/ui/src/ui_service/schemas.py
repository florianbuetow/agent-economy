"""Pydantic request/response models for the API."""

from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator


# ---------------------------------------------------------------------------
# Health / Error
# ---------------------------------------------------------------------------
class HealthResponse(BaseModel):
    """Response model for GET /health."""

    model_config = ConfigDict(extra="forbid")
    status: Literal["ok"]
    uptime_seconds: float
    started_at: str
    latest_event_id: int
    database_readable: bool


class ErrorResponse(BaseModel):
    """Standard error response model."""

    model_config = ConfigDict(extra="forbid")
    error: str
    message: str
    details: dict[str, object]


# ---------------------------------------------------------------------------
# Metrics
# ---------------------------------------------------------------------------
class RewardDistribution(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    field_0_to_10: int = Field(alias="0_to_10")
    field_11_to_50: int = Field(alias="11_to_50")
    field_51_to_100: int = Field(alias="51_to_100")
    over_100: int


class GDPMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")
    total: int
    last_24h: int
    last_7d: int
    per_agent: float
    rate_per_hour: float
    delta_1h: float | None
    delta_24h: float | None


class AgentMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")
    total_registered: int
    active: int
    with_completed_tasks: int
    delta_active: float | None


class TaskMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")
    total_created: int
    completed_all_time: int
    completed_24h: int
    open: int
    in_execution: int
    disputed: int
    completion_rate: float
    delta_open: float | None
    delta_completed_24h: float | None


class EscrowMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")
    total_locked: int
    delta_locked: float | None


class SpecQualityMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")
    avg_score: float
    extremely_satisfied_pct: float
    satisfied_pct: float
    dissatisfied_pct: float
    trend_direction: str
    trend_delta: float


class LaborMarketMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")
    avg_bids_per_task: float
    avg_reward: float
    task_posting_rate: float
    acceptance_latency_minutes: float
    unemployment_rate: float
    reward_distribution: RewardDistribution
    delta_avg_bids: float | None
    delta_avg_reward: float | None


class EconomyPhaseMetrics(BaseModel):
    model_config = ConfigDict(extra="forbid")
    phase: str
    task_creation_trend: str
    dispute_rate: float


class MetricsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    gdp: GDPMetrics
    agents: AgentMetrics
    tasks: TaskMetrics
    escrow: EscrowMetrics
    spec_quality: SpecQualityMetrics
    labor_market: LaborMarketMetrics
    economy_phase: EconomyPhaseMetrics
    computed_at: str


# ---------------------------------------------------------------------------
# GDP History
# ---------------------------------------------------------------------------
class GDPDataPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    timestamp: str
    gdp: int


class GDPHistoryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    window: str
    resolution: str
    data_points: list[GDPDataPoint]


# ---------------------------------------------------------------------------
# Sparkline History
# ---------------------------------------------------------------------------
class SparklineMetrics(BaseModel):
    """Time-series data for all exchange board sparklines."""

    model_config = ConfigDict(extra="forbid")
    open_tasks: list[float]
    in_execution: list[float]
    completion_rate: list[float]
    disputes_active: list[float]
    escrow_locked: list[float]
    avg_bids_per_task: list[float]
    avg_reward: list[float]
    spec_quality: list[float]
    registered_agents: list[float]
    unemployment_rate: list[float]


class SparklineResponse(BaseModel):
    """Response for GET /api/metrics/sparklines."""

    model_config = ConfigDict(extra="forbid")
    window: str
    buckets: list[str]
    metrics: SparklineMetrics


# ---------------------------------------------------------------------------
# Agents
# ---------------------------------------------------------------------------
class SpecQualityStats(BaseModel):
    model_config = ConfigDict(extra="forbid")
    extremely_satisfied: int
    satisfied: int
    dissatisfied: int


class DeliveryQualityStats(BaseModel):
    model_config = ConfigDict(extra="forbid")
    extremely_satisfied: int
    satisfied: int
    dissatisfied: int


class AgentStats(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tasks_posted: int
    tasks_completed_as_worker: int
    total_earned: int
    total_spent: int
    spec_quality: SpecQualityStats
    delivery_quality: DeliveryQualityStats


class AgentListItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: str
    name: str
    registered_at: str
    stats: AgentStats


class AgentListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agents: list[AgentListItem]
    total_count: int
    limit: int
    offset: int


class AgentRef(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: str
    name: str


class RecentTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    title: str
    role: str
    status: str
    reward: int
    completed_at: str | None


class FeedbackItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    feedback_id: str
    task_id: str
    from_agent_id: str
    from_agent_name: str
    category: str
    rating: str
    comment: str | None
    submitted_at: str


class AgentProfileResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: str
    name: str
    registered_at: str
    balance: int
    stats: AgentStats
    recent_tasks: list[RecentTask]
    recent_feedback: list[FeedbackItem]


class AgentFeedEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: int
    event_source: str
    event_type: str
    timestamp: str
    task_id: str | None
    agent_id: str | None
    summary: str
    payload: dict[str, object]
    badge: str
    role: str | None
    task_title: str | None
    task_reward: int | None
    poster_id: str | None
    worker_id: str | None
    poster_name: str | None
    worker_name: str | None


class AgentFeedResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: list[AgentFeedEvent]
    has_more: bool


class EarningsDataPoint(BaseModel):
    model_config = ConfigDict(extra="forbid")
    timestamp: str
    cumulative: int


class AgentEarningsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    data_points: list[EarningsDataPoint]
    total_earned: int
    last_7d_earned: int
    avg_per_task: int
    tasks_approved: int


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------
class FinancialEffect(BaseModel):
    """Strict public settlement evidence received from Task Board."""

    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal[1]
    settlement_state: Literal[
        "locked", "pending", "attention_required", "conflict", "complete", "historical"
    ]
    receipt_state: Literal["absent", "confirmed", "historical"]
    outcome: Literal["worker_paid", "poster_refunded", "split"] | None
    operation_id: str | None = Field(
        pattern=r"^op-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
    )
    receipt_reference: str | None = Field(
        pattern=r"^op-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
    )
    business_projection_pending: bool
    pending_target_status: Literal["approved", "cancelled", "expired", "ruled"] | None

    @model_validator(mode="after")
    def validate_evidence_shape(self) -> Self:
        """Reject contradictory public claims without re-auditing receipts."""
        if self.business_projection_pending != (self.pending_target_status is not None):
            raise ValueError("pending projection requires its target")
        self._validate_receipt_state()
        self._validate_settlement_state()
        self._validate_pending_target()
        return self

    def _validate_receipt_state(self) -> None:
        if self.receipt_state == "absent":
            if self.outcome is not None or self.receipt_reference is not None:
                raise ValueError("absent receipt cannot claim an outcome")
            if self.settlement_state not in {
                "locked",
                "pending",
                "attention_required",
                "conflict",
            }:
                raise ValueError("absent receipt cannot establish settlement")
        elif self.receipt_state == "confirmed":
            if (
                self.operation_id is None
                or self.receipt_reference != self.operation_id
                or self.outcome is None
                or self.settlement_state not in {"pending", "complete", "conflict"}
            ):
                raise ValueError("confirmed outcome requires its operation receipt")
        elif (
            self.settlement_state != "historical"
            or self.outcome != "worker_paid"
            or self.operation_id is not None
            or self.receipt_reference is not None
            or self.business_projection_pending
        ):
            raise ValueError("historical payment cannot claim a modern receipt")

    def _validate_settlement_state(self) -> None:
        if self.settlement_state == "locked" and (
            self.operation_id is not None or self.business_projection_pending
        ):
            raise ValueError("locked escrow cannot have an active effect")
        if self.settlement_state == "pending" and self.operation_id is None:
            raise ValueError("pending settlement requires an operation")
        if self.receipt_state == "confirmed" and (
            self.business_projection_pending != (self.settlement_state == "pending")
        ):
            raise ValueError("confirmed pending settlement must await its projection")
        if self.business_projection_pending and self.operation_id is None:
            raise ValueError("pending business projection requires an operation")
        if self.settlement_state == "conflict" and self.business_projection_pending:
            raise ValueError("conflicting evidence cannot promise a business update")

    def _validate_pending_target(self) -> None:
        if self.receipt_state == "confirmed" and self.business_projection_pending:
            targets = {
                "worker_paid": {"approved", "ruled"},
                "poster_refunded": {"cancelled", "expired", "ruled"},
                "split": {"ruled"},
            }
            if self.pending_target_status not in targets[str(self.outcome)]:
                raise ValueError("receipt outcome contradicts the pending target")


class BidderInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: str
    name: str
    delivery_quality: DeliveryQualityStats


class BidItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bid_id: str
    bidder: BidderInfo
    amount: int
    submitted_at: str
    accepted: bool


class OperatorBidListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    bids: list[BidItem]


class AssetItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    asset_id: str
    uploader_id: str
    filename: str
    content_type: str
    size_bytes: int
    content_hash: str | None
    uploaded_at: str
    role: Literal["input", "output"]


class FeedbackDetail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    feedback_id: str
    from_agent_id: str
    from_agent_name: str
    to_agent_id: str
    to_agent_name: str
    category: str
    rating: str
    comment: str | None
    visible: bool


class DisputeRebuttal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    content: str
    submitted_at: str


class DisputeRuling(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ruling_id: str
    worker_pct: int
    summary: str
    ruled_at: str


class DisputeInfo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    claim_id: str
    reason: str
    filed_at: str
    rebuttal_deadline: str | None
    rebuttal: DisputeRebuttal | None
    ruling: DisputeRuling | None


class TaskDeadlines(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bidding_deadline: str
    acceptance_deadline: str
    execution_deadline: str | None
    review_deadline: str | None


class TaskTimestamps(BaseModel):
    model_config = ConfigDict(extra="forbid")
    created_at: str
    accepted_at: str | None
    submitted_at: str | None
    approved_at: str | None


class TaskDrilldownResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    lifecycle_version: Annotated[int, Field(strict=True, ge=0, le=(1 << 63) - 1)]
    poster: AgentRef
    worker: AgentRef | None
    title: str
    spec: str
    reward: int
    status: str
    bid_count: int
    accepted_price: int | None
    worker_payment: int | None
    poster_refund: int | None
    deadlines: TaskDeadlines
    timestamps: TaskTimestamps
    bids: list[BidItem]
    assets: list[AssetItem]
    feedback: list[FeedbackDetail]
    dispute: DisputeInfo | None
    financial_effect: FinancialEffect


class CompetitiveTaskItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    title: str
    reward: int
    status: str
    bid_count: int
    poster: AgentRef
    created_at: str
    bidding_deadline: str


class CompetitiveTasksResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tasks: list[CompetitiveTaskItem]


class UncontestedTaskItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    title: str
    reward: int
    poster: AgentRef
    created_at: str
    bidding_deadline: str
    minutes_without_bids: float


class UncontestedTasksResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tasks: list[UncontestedTaskItem]


class TaskListItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    title: str
    status: str
    reward: int
    poster_id: str
    created_at: str
    bid_count: int
    financial_effect: FinancialEffect


class TaskListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    tasks: list[TaskListItem]
    total_count: int
    limit: int
    offset: int


# ---------------------------------------------------------------------------
# Events
# ---------------------------------------------------------------------------
class EventItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    event_id: int
    event_source: str
    event_type: str
    timestamp: str
    task_id: str | None
    agent_id: str | None
    summary: str
    payload: dict[str, object]


class EventsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    events: list[EventItem]
    has_more: bool
    oldest_event_id: int | None
    newest_event_id: int | None


# ---------------------------------------------------------------------------
# Quarterly
# ---------------------------------------------------------------------------
class QuarterlyPeriod(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: str
    end: str


class QuarterlyGDP(BaseModel):
    model_config = ConfigDict(extra="forbid")
    total: int
    previous_quarter: int
    delta_pct: float
    per_agent: float


class QuarterlyTasks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    posted: int
    completed: int
    disputed: int
    completion_rate: float


class QuarterlyLaborMarket(BaseModel):
    model_config = ConfigDict(extra="forbid")
    avg_bids_per_task: float
    avg_time_to_acceptance_minutes: float
    avg_reward: float


class QuarterlySpecQuality(BaseModel):
    model_config = ConfigDict(extra="forbid")
    avg_score: float
    previous_quarter_avg: float
    delta_pct: float


class QuarterlyAgents(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new_registrations: int
    total_at_quarter_end: int


class NotableTask(BaseModel):
    model_config = ConfigDict(extra="forbid")
    task_id: str
    title: str
    reward: int | None = None
    bid_count: int | None = None


class NotableAgent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_id: str
    name: str
    earned: int | None = None
    spent: int | None = None


class QuarterlyNotable(BaseModel):
    model_config = ConfigDict(extra="forbid")
    highest_value_task: NotableTask | None
    most_competitive_task: NotableTask | None
    top_workers: list[NotableAgent]
    top_posters: list[NotableAgent]


class QuarterlyReportResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")
    quarter: str
    period: QuarterlyPeriod
    gdp: QuarterlyGDP
    tasks: QuarterlyTasks
    labor_market: QuarterlyLaborMarket
    spec_quality: QuarterlySpecQuality
    agents: QuarterlyAgents
    notable: QuarterlyNotable


# ---------------------------------------------------------------------------
# Proxy (UserAgent task lifecycle)
# ---------------------------------------------------------------------------
SQLITE_MAX_INTEGER = (1 << 63) - 1
MAX_ACCEPTANCE_WINDOW_SECONDS = SQLITE_MAX_INTEGER // 1_000_000
MAX_SAFE_INTEGER = (1 << 53) - 1
OperationId = Annotated[
    str,
    Field(
        strict=True,
        pattern=r"^op-[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$",
    ),
]
LifecycleVersion = Annotated[int, Field(strict=True, ge=0, le=SQLITE_MAX_INTEGER)]


class TaskPostingPrepareRequest(BaseModel):
    """Exact user-selected terms for a new durable task posting."""

    model_config = ConfigDict(extra="forbid", strict=True)
    title: str = Field(min_length=1, max_length=200)
    spec: str = Field(min_length=1, max_length=10000)
    reward: int = Field(gt=0, le=MAX_SAFE_INTEGER)
    bidding_deadline_seconds: int = Field(gt=0, le=MAX_ACCEPTANCE_WINDOW_SECONDS)
    acceptance_window_seconds: int = Field(gt=0, le=MAX_ACCEPTANCE_WINDOW_SECONDS)
    execution_deadline_seconds: int = Field(gt=0, le=MAX_ACCEPTANCE_WINDOW_SECONDS)
    review_deadline_seconds: int = Field(gt=0, le=MAX_ACCEPTANCE_WINDOW_SECONDS)


class TaskPostingServiceUrls(BaseModel):
    """Exact service URL binding for a browser-owned posting record."""

    model_config = ConfigDict(extra="forbid", strict=True)
    identity_url: str
    bank_url: str
    task_board_url: str
    reputation_url: str
    court_url: str


class TaskPostingScope(BaseModel):
    """Operator and platform binding for a browser-owned posting record."""

    model_config = ConfigDict(extra="forbid", strict=True)
    schema_version: Literal[1]
    operator_agent_id: str = Field(min_length=1)
    operator_public_fingerprint_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    service_urls: TaskPostingServiceUrls


class TaskPostingIntentPayload(BaseModel):
    """Strict JSON projection of service-auth's immutable posting intent."""

    model_config = ConfigDict(extra="forbid", strict=True)
    protocol_version: Literal[1]
    operation_id: OperationId
    task_id: str
    actor_kind: Literal["agent"]
    actor_id: str = Field(min_length=1)
    lock_operation_id: OperationId
    title: str = Field(min_length=1, max_length=200)
    spec: str = Field(min_length=1, max_length=10000)
    reward: int = Field(gt=0, le=MAX_SAFE_INTEGER)
    bidding_deadline_seconds: int = Field(gt=0, le=MAX_ACCEPTANCE_WINDOW_SECONDS)
    acceptance_window_seconds: int = Field(gt=0, le=MAX_ACCEPTANCE_WINDOW_SECONDS)
    execution_deadline_seconds: int = Field(gt=0, le=MAX_ACCEPTANCE_WINDOW_SECONDS)
    review_deadline_seconds: int = Field(gt=0, le=MAX_ACCEPTANCE_WINDOW_SECONDS)


class TaskPostingRecord(BaseModel):
    """Complete immutable record persisted by the browser before transport."""

    model_config = ConfigDict(extra="forbid", strict=True)
    record_version: Literal[1]
    scope: TaskPostingScope
    intent: TaskPostingIntentPayload
    request_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class NativeMutationRequest(BaseModel):
    """Caller-owned identity for one native Task Board command."""

    model_config = ConfigDict(extra="forbid", strict=True)
    operation_id: OperationId
    expected_lifecycle_version: LifecycleVersion


class FileDisputeRequest(BaseModel):
    """Request to file a dispute on a task."""

    model_config = ConfigDict(extra="forbid", strict=True)
    reason: str = Field(min_length=1, max_length=5000)
    operation_id: OperationId
    expected_lifecycle_version: LifecycleVersion


class SubmitBidRequest(BaseModel):
    """Operator bid on another poster's open task."""

    model_config = ConfigDict(extra="forbid", strict=True)
    amount: int = Field(gt=0, le=MAX_SAFE_INTEGER)
    operation_id: OperationId
    expected_lifecycle_version: LifecycleVersion


class RebuttalRequest(BaseModel):
    """Worker rebuttal text; Task Board enforces its length bound."""

    model_config = ConfigDict(extra="forbid", strict=True)
    rebuttal: str = Field(min_length=1)


class FeedbackRequest(BaseModel):
    """Operator feedback; the counterpart and category follow from the operator's role."""

    model_config = ConfigDict(extra="forbid", strict=True)
    rating: Literal["dissatisfied", "satisfied", "extremely_satisfied"]
    comment: str | None


class ProxyIdentityResponse(BaseModel):
    """Response for proxy identity endpoint."""

    model_config = ConfigDict(extra="forbid")
    agent_id: str


MAX_INPUT_FILES = 1000


class TaskInputPostingPrepareRequest(TaskPostingPrepareRequest):
    """Posting terms plus the number of input files the browser will attach."""

    expected_input_count: int = Field(ge=1, le=MAX_INPUT_FILES)


class TaskInputPostingIntentPayload(BaseModel):
    """Exact protocol-2 Gateway admission request owned by the browser record."""

    model_config = ConfigDict(extra="forbid", strict=True)
    protocol_version: Literal[2]
    publication_operation_id: OperationId
    task_id: str
    actor_kind: Literal["agent"]
    actor_id: str = Field(min_length=1)
    action: Literal["task_publication_admit"]
    resource: Literal["POST /task-publications"]
    lock_operation_id: OperationId
    title: str = Field(min_length=1, max_length=200)
    spec: str = Field(min_length=1, max_length=10000)
    reward: int = Field(gt=0, le=MAX_SAFE_INTEGER)
    bidding_deadline_seconds: int = Field(gt=0, le=MAX_ACCEPTANCE_WINDOW_SECONDS)
    acceptance_window_seconds: int = Field(gt=0, le=MAX_ACCEPTANCE_WINDOW_SECONDS)
    execution_deadline_seconds: int = Field(gt=0, le=MAX_ACCEPTANCE_WINDOW_SECONDS)
    review_deadline_seconds: int = Field(gt=0, le=MAX_ACCEPTANCE_WINDOW_SECONDS)
    expected_input_count: int = Field(ge=1, le=MAX_INPUT_FILES)


class TaskInputPostingRecord(BaseModel):
    """Complete immutable protocol-2 record persisted by the browser before transport."""

    model_config = ConfigDict(extra="forbid", strict=True)
    record_version: Literal[2]
    scope: TaskPostingScope
    intent: TaskInputPostingIntentPayload
    request_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


# ---------------------------------------------------------------------------
# Service health
# ---------------------------------------------------------------------------
class ServiceHealthEntry(BaseModel):
    """The measured state of one of the seven services."""

    model_config = ConfigDict(extra="forbid")
    id: str
    name: str
    state: Literal["healthy", "degraded", "unavailable"]
    detail: Literal["ok", "non_ok_status", "timed_out", "no_response", "error"]
    checked_at: str
    last_healthy_at: str | None


class ServiceHealthResponse(BaseModel):
    """Response model for GET /api/services/health."""

    model_config = ConfigDict(extra="forbid")
    checked_at: str
    poll_interval_seconds: int
    services: list[ServiceHealthEntry]
