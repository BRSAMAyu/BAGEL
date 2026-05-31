"""Event reducers — project event streams into aggregated state.

Reducers fold over sequences of BagelEvents to produce summary views
used by /status, /cost, /graph, and other inspection commands.

Design follows OpenCode's session summary pattern and extends it with
BAGEL-specific FIG, evidence, and cost tracking.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any


@dataclass
class RunSummary:
    """Aggregated run state from event stream projection."""
    run_id: str = ""
    status: str = "unknown"
    total_turns: int = 0
    completed_turns: int = 0
    failed_turns: int = 0
    total_tokens_in: int = 0
    total_tokens_out: int = 0
    total_cost_usd: float = 0.0
    total_tool_calls: int = 0
    tool_successes: int = 0
    tool_failures: int = 0
    fallback_count: int = 0
    compaction_count: int = 0
    recovery_attempts: int = 0
    recovery_successes: int = 0
    belief_count: int = 0
    active_beliefs: int = 0
    revision_count: int = 0
    model_usage: dict[str, int] = field(default_factory=dict)
    tool_usage: dict[str, int] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)
    started_at: str = ""
    finished_at: str = ""


@dataclass
class CostBreakdown:
    """Detailed cost breakdown by model, role, and category."""
    total_usd: float = 0.0
    by_model: dict[str, float] = field(default_factory=dict)
    by_role: dict[str, float] = field(default_factory=dict)
    by_turn: list[dict[str, Any]] = field(default_factory=list)
    total_tokens_in: int = 0
    total_tokens_out: int = 0


def reduce_run_summary(events: list[dict[str, Any]]) -> RunSummary:
    """Project events into a RunSummary.

    Handles all BagelEvent types and produces a comprehensive summary.
    """
    summary = RunSummary()

    for event in events:
        event_type = event.get("event_type", event.get("type", ""))
        payload = event.get("payload", event)

        if event_type == "RunStarted":
            summary.run_id = payload.get("run_id", "")
            summary.status = "running"
            summary.started_at = payload.get("timestamp", "")

        elif event_type == "RunFinished":
            summary.status = "completed"
            summary.finished_at = payload.get("timestamp", "")

        elif event_type == "RunFailed":
            summary.status = "failed"
            summary.finished_at = payload.get("timestamp", "")
            error = payload.get("error", "unknown")
            summary.errors.append(error)

        elif event_type == "TurnStarted":
            summary.total_turns += 1

        elif event_type == "TurnFinished":
            summary.completed_turns += 1

        elif event_type == "TurnFailed":
            summary.failed_turns += 1
            error = payload.get("error", "unknown")
            summary.errors.append(error)

        elif event_type == "ModelResponseReceived":
            model = payload.get("model_id", "unknown")
            summary.model_usage[model] = summary.model_usage.get(model, 0) + 1
            tokens_in = payload.get("tokens_in", 0)
            tokens_out = payload.get("tokens_out", 0)
            cost = payload.get("cost_usd", 0.0)
            summary.total_tokens_in += tokens_in
            summary.total_tokens_out += tokens_out
            summary.total_cost_usd += cost

        elif event_type == "ToolFinished":
            tool = payload.get("tool_name", "unknown")
            summary.tool_usage[tool] = summary.tool_usage.get(tool, 0) + 1
            summary.total_tool_calls += 1
            if payload.get("success"):
                summary.tool_successes += 1
            else:
                summary.tool_failures += 1

        elif event_type == "FallbackModelUsed":
            summary.fallback_count += 1

        elif event_type == "ContextCompacted":
            summary.compaction_count += 1

        elif event_type == "RecoveryAttempted":
            summary.recovery_attempts += 1
            if payload.get("success"):
                summary.recovery_successes += 1

        elif event_type == "SafeRevisionTriggered":
            summary.revision_count += 1

        elif event_type == "BeliefCommitted":
            summary.belief_count += 1

        elif event_type == "BeliefRevised":
            summary.revision_count += 1

        elif event_type == "BeliefInvalidated":
            summary.active_beliefs = max(0, summary.active_beliefs - 1)

    summary.active_beliefs = summary.belief_count - summary.revision_count
    return summary


def reduce_cost_breakdown(events: list[dict[str, Any]]) -> CostBreakdown:
    """Project events into a CostBreakdown."""
    breakdown = CostBreakdown()
    turn_costs: dict[int, dict[str, Any]] = {}

    for event in events:
        event_type = event.get("event_type", event.get("type", ""))
        payload = event.get("payload", event)

        if event_type == "ModelResponseReceived":
            model = payload.get("model_id", "unknown")
            role = payload.get("role", "default")
            cost = payload.get("cost_usd", 0.0)
            tokens_in = payload.get("tokens_in", 0)
            tokens_out = payload.get("tokens_out", 0)
            turn_num = payload.get("turn_number", 0)

            breakdown.total_usd += cost
            breakdown.total_tokens_in += tokens_in
            breakdown.total_tokens_out += tokens_out
            breakdown.by_model[model] = breakdown.by_model.get(model, 0.0) + cost
            breakdown.by_role[role] = breakdown.by_role.get(role, 0.0) + cost

            if turn_num:
                if turn_num not in turn_costs:
                    turn_costs[turn_num] = {"turn": turn_num, "cost": 0.0, "tokens": 0}
                turn_costs[turn_num]["cost"] += cost
                turn_costs[turn_num]["tokens"] += tokens_in + tokens_out

    breakdown.by_turn = sorted(turn_costs.values(), key=lambda x: x["turn"])
    return breakdown


def reduce_tool_stats(events: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Project events into per-tool statistics."""
    stats: dict[str, dict[str, Any]] = {}

    for event in events:
        event_type = event.get("event_type", event.get("type", ""))
        payload = event.get("payload", event)

        if event_type == "ToolFinished":
            tool = payload.get("tool_name", "unknown")
            if tool not in stats:
                stats[tool] = {
                    "name": tool,
                    "calls": 0,
                    "successes": 0,
                    "failures": 0,
                    "total_duration_ms": 0,
                }
            stats[tool]["calls"] += 1
            if payload.get("success"):
                stats[tool]["successes"] += 1
            else:
                stats[tool]["failures"] += 1
            stats[tool]["total_duration_ms"] += payload.get("duration_ms", 0)

    return stats


def reduce_fig_snapshot(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Project events into a FIG state snapshot."""
    beliefs: list[dict[str, Any]] = []
    revisions: list[dict[str, Any]] = []
    active_belief_ids: set[str] = set()
    invalidated_ids: set[str] = set()

    for event in events:
        event_type = event.get("event_type", event.get("type", ""))
        payload = event.get("payload", event)

        if event_type == "BeliefCommitted":
            belief_id = payload.get("belief_id", "")
            beliefs.append({
                "id": belief_id,
                "hypothesis": payload.get("hypothesis", ""),
                "evidence_count": payload.get("evidence_count", 0),
                "confidence": payload.get("confidence", 0.0),
            })
            active_belief_ids.add(belief_id)

        elif event_type == "BeliefInvalidated":
            bid = payload.get("belief_id", "")
            invalidated_ids.add(bid)

        elif event_type == "SafeRevisionTriggered":
            revisions.append({
                "belief_id": payload.get("belief_id", ""),
                "reason": payload.get("reason", ""),
                "timestamp": payload.get("timestamp", ""),
            })

    current_active = active_belief_ids - invalidated_ids
    return {
        "total_beliefs": len(beliefs),
        "active_beliefs": len(current_active),
        "invalidated_beliefs": len(invalidated_ids),
        "revisions": len(revisions),
        "beliefs": beliefs,
        "revisions": revisions,
    }
