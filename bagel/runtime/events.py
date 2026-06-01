"""BagelEvent schema — typed event types for the agent-loop event stream.

Every event is a Pydantic BaseModel with auto-populated ``type`` and
``timestamp`` fields.  The ``BagelEventStream`` collector provides
append + replay semantics over a run.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator


# ---------------------------------------------------------------------------
# Base
# ---------------------------------------------------------------------------


class BagelEvent(BaseModel):
    """Abstract base for all agent-loop events.

    Every event has a schema version for forward-compatible migration.
    """

    type: str = Field(default="", init=False)
    schema_version: int = Field(default=2, init=False)
    timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc), init=False
    )

    @model_validator(mode="after")
    def _auto_set_type(self) -> "BagelEvent":
        if not self.type:
            self.type = type(self).__name__
        return self


# ---------------------------------------------------------------------------
# Run lifecycle
# ---------------------------------------------------------------------------


class RunStarted(BagelEvent):
    run_id: str
    task_id: str
    model: str
    mode: str


class GoalUpdated(BagelEvent):
    """Canonical goal/routing snapshot for status reducers."""

    run_id: str
    goal: str
    phase: str | None = None
    next_action: str | None = None
    risk_level: Literal["low", "medium", "high", "critical"] | None = None


class RunFinished(BagelEvent):
    run_id: str
    exit_status: str
    total_cost: float
    total_tokens: int
    duration_s: float


class RunFailed(BagelEvent):
    run_id: str
    error_type: str
    error_msg: str
    last_checkpoint_turn: int | None = None
    terminal_reason: str | None = None


class RunBlocked(BagelEvent):
    run_id: str
    reason: str
    blocked_on: str | None = None


class RunSucceeded(BagelEvent):
    run_id: str
    reason: str = "goal_satisfied"


# ---------------------------------------------------------------------------
# Turn lifecycle
# ---------------------------------------------------------------------------


class TurnStarted(BagelEvent):
    turn_id: str
    run_id: str


class ModelStreamDelta(BagelEvent):
    turn_id: str
    delta_text: str = ""
    thinking_text: str = ""


# ---------------------------------------------------------------------------
# Tool events
# ---------------------------------------------------------------------------


class ToolQueued(BagelEvent):
    turn_id: str
    tool_name: str
    tool_input_hash: str


class ToolStarted(BagelEvent):
    turn_id: str
    tool_name: str
    run_id: str | None = None


class ToolFinished(BagelEvent):
    turn_id: str
    tool_name: str
    success: bool
    output_hash: str
    duration_ms: int
    run_id: str | None = None


class ToolDenied(BagelEvent):
    run_id: str
    tool_name: str
    reason: str
    turn_id: str | None = None
    decision_source: Literal["policy", "user", "sandbox"] = "policy"


# ---------------------------------------------------------------------------
# Permission events
# ---------------------------------------------------------------------------


class PermissionRequested(BagelEvent):
    turn_id: str
    tool_name: str
    input_summary: str
    decision_required: bool = True


class PermissionResolved(BagelEvent):
    turn_id: str
    tool_name: str
    decision: str  # "allow" | "deny" | "escalate"
    source: str  # "auto" | "user" | "policy"


# ---------------------------------------------------------------------------
# Context / recovery
# ---------------------------------------------------------------------------


class ContextCompacted(BagelEvent):
    run_id: str
    turn_id: str
    reason: str
    before_tokens: int
    after_tokens: int
    compression_ratio: float


class CheckpointWritten(BagelEvent):
    run_id: str
    turn_id: str
    path: str


class PatchApplied(BagelEvent):
    run_id: str
    patch_id: str | None = None
    files_changed: list[str] = Field(default_factory=list)
    rollback_ready: bool = True


class PatchRolledBack(BagelEvent):
    run_id: str
    reason: str
    patch_id: str | None = None
    restored_checkpoint: str | None = None


class RecoveryAttempted(BagelEvent):
    run_id: str
    turn_id: str
    error_type: str
    strategy: str


class FallbackModelUsed(BagelEvent):
    run_id: str
    original_model: str
    fallback_model: str
    reason: str


class ModelRetryScheduled(BagelEvent):
    run_id: str
    model: str
    reason: str
    attempt: int
    next_delay_s: float | None = None


# ---------------------------------------------------------------------------
# Belief / evidence
# ---------------------------------------------------------------------------


class EvidenceUpdated(BagelEvent):
    run_id: str
    belief_id: str
    signal_id: str
    evidence_value: float


class SafeRevisionTriggered(BagelEvent):
    run_id: str
    belief_id: str
    revision_id: str
    is_safe: bool


# ---------------------------------------------------------------------------
# Model / provider events
# ---------------------------------------------------------------------------


class ModelCallStarted(BagelEvent):
    turn_id: str
    model: str
    provider: str
    role: str


class ModelCallFinished(BagelEvent):
    turn_id: str
    model: str
    token_in: int
    token_out: int
    cache_creation_tokens: int = 0
    cache_read_tokens: int = 0
    cost_usd: float
    latency_ms: int


class CircuitBreakerOpened(BagelEvent):
    provider: str
    failure_count: int
    cooldown_until: datetime | None = None


class ContextOverflowDetected(BagelEvent):
    run_id: str
    turn_id: str
    token_count: int
    budget: int
    recovery_strategy: str


# ---------------------------------------------------------------------------
# Sandbox events
# ---------------------------------------------------------------------------


class SandboxStarted(BagelEvent):
    run_id: str
    sandbox_type: str  # "local" | "docker"
    workspace: str


class SandboxHealthCheck(BagelEvent):
    run_id: str
    status: str  # "healthy" | "degraded" | "error"
    latency_ms: int


class TestPassed(BagelEvent):
    run_id: str
    command: str
    suite: str | None = None
    duration_ms: int | None = None


class TestFailed(BagelEvent):
    run_id: str
    command: str
    failure_summary: str
    suite: str | None = None
    duration_ms: int | None = None
    failing_tests: int | None = None


class ReviewFindingAdded(BagelEvent):
    run_id: str
    finding: str
    severity: Literal["info", "low", "medium", "high", "critical"] = "medium"
    blocking: bool = False
    source: str = "reviewer"


class CostUpdated(BagelEvent):
    run_id: str
    cost_used: float
    cost_budget: float | None = None
    delta_cost: float | None = None


# ---------------------------------------------------------------------------
# Event stream collector
# ---------------------------------------------------------------------------


class BagelEventStream:
    """In-memory append-only event log with replay by run_id."""

    def __init__(self) -> None:
        self._events: list[BagelEvent] = []
        # Map turn_id -> run_id so turn-scoped events can be traced back.
        self._turn_to_run: dict[str, str] = {}

    # -- mutate ---------------------------------------------------------------

    def append(self, event: BagelEvent) -> None:
        """Append an event to the stream."""
        self._events.append(event)
        # Learn turn->run mapping from TurnStarted events.
        if isinstance(event, TurnStarted):
            self._turn_to_run[event.turn_id] = event.run_id
        # Also learn from any event that carries both turn_id and run_id.
        if hasattr(event, "turn_id") and hasattr(event, "run_id"):
            tid = getattr(event, "turn_id", None)
            rid = getattr(event, "run_id", None)
            if tid and rid and tid not in self._turn_to_run:
                self._turn_to_run[tid] = rid

    # -- query ----------------------------------------------------------------

    def replay(self, run_id: str) -> list[BagelEvent]:
        """Return all events for *run_id*, in insertion order.

        Events are included if they have ``run_id == run_id`` directly,
        or if their ``turn_id`` maps to *run_id* via a preceding
        ``TurnStarted`` event.
        """
        result: list[BagelEvent] = []
        for e in self._events:
            if getattr(e, "run_id", None) == run_id:
                result.append(e)
            elif hasattr(e, "turn_id") and self._turn_to_run.get(getattr(e, "turn_id")) == run_id:
                result.append(e)
        return result

    def all_events(self) -> list[BagelEvent]:
        """Return the full event list."""
        return list(self._events)

    def clear(self) -> None:
        """Remove all stored events (useful in tests)."""
        self._events.clear()
        self._turn_to_run.clear()

    # -- serialisation helpers ------------------------------------------------

    def dump(self) -> list[dict[str, Any]]:
        """Return all events as JSON-safe dicts."""
        return [e.model_dump(mode="json") for e in self._events]

    def dump_json(self) -> str:
        """Return all events as a JSON string."""
        return json.dumps(self.dump(), default=str, ensure_ascii=False)
