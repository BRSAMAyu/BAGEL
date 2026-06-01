"""Unified run status reducer for REPL/TUI/bench/Genesis surfaces.

This module keeps a minimal in-memory event log and projects runtime events into
the canonical RunStatusView.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol, Sequence

from bagel.runtime.events import BagelEvent


EventLike = BagelEvent | Mapping[str, Any]

_RISK_ORDER = {
    "unknown": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}


@dataclass
class RunStatusView:
    goal: str = ""
    mode: str = "unknown"
    phase: str = "initializing"
    next_action: str = "await_goal"
    risk_level: str = "unknown"
    verification_state: str = "pending"
    cost_budget: float | None = None
    cost_used: float = 0.0
    sandbox_state: str = "unknown"
    review_state: str = "idle"
    rollback_state: str = "not_ready"
    terminal_reason: str | None = None
    recent_events_summary: list[str] = field(default_factory=list)


class RunEventStore(Protocol):
    """Store protocol used by RunStatusReducer."""

    def append(self, event: EventLike) -> None:
        ...

    def replay(self, run_id: str) -> list[EventLike]:
        ...

    def all_events(self) -> list[EventLike]:
        ...


class InMemoryRunEventStore:
    """Append-only in-memory event store for reducer MVP."""

    def __init__(self) -> None:
        self._events: list[EventLike] = []
        self._turn_to_run: dict[str, str] = {}

    def append(self, event: EventLike) -> None:
        self._events.append(event)
        _, payload = _extract_type_and_payload(event)
        turn_id = _str_or_none(payload.get("turn_id"))
        run_id = _str_or_none(payload.get("run_id"))
        if turn_id and run_id:
            self._turn_to_run[turn_id] = run_id

    def replay(self, run_id: str) -> list[EventLike]:
        result: list[EventLike] = []
        for event in self._events:
            _, payload = _extract_type_and_payload(event)
            event_run_id = _str_or_none(payload.get("run_id"))
            if event_run_id == run_id:
                result.append(event)
                continue
            turn_id = _str_or_none(payload.get("turn_id"))
            if turn_id and self._turn_to_run.get(turn_id) == run_id:
                result.append(event)
        return result

    def all_events(self) -> list[EventLike]:
        return list(self._events)


class RunStatusReducer:
    """Stateful append/reduce API over an event store."""

    def __init__(self, store: RunEventStore | None = None, recent_limit: int = 8) -> None:
        self._store = store or InMemoryRunEventStore()
        self._recent_limit = recent_limit

    def append(self, event: EventLike) -> RunStatusView:
        self._store.append(event)
        run_id = _event_run_id(event)
        return self.reduce(run_id=run_id)

    def reduce(self, run_id: str | None = None) -> RunStatusView:
        events = self._store.replay(run_id) if run_id else self._store.all_events()
        return reduce_run_status_view(events, recent_limit=self._recent_limit)

    def events(self, run_id: str | None = None) -> list[EventLike]:
        return self._store.replay(run_id) if run_id else self._store.all_events()


def reduce_run_status_view(events: Sequence[EventLike], recent_limit: int = 8) -> RunStatusView:
    """Fold events into the unified status surface."""
    status = RunStatusView()
    recent = deque(maxlen=max(1, recent_limit))

    for raw in events:
        event_type, payload = _extract_type_and_payload(raw)
        if not event_type:
            continue
        recent.append(_summarize_event(event_type, payload))

        if event_type == "RunStarted":
            status.mode = _str_or_default(payload.get("mode"), status.mode)
            status.goal = status.goal or _str_or_default(payload.get("task_id"), status.goal)
            status.phase = "running"
            status.next_action = "plan_next_step"

        elif event_type == "GoalUpdated":
            status.goal = _str_or_default(payload.get("goal"), status.goal)
            if payload.get("phase"):
                status.phase = _str_or_default(payload.get("phase"), status.phase)
            if payload.get("next_action"):
                status.next_action = _str_or_default(payload.get("next_action"), status.next_action)
            if payload.get("risk_level"):
                status.risk_level = _merge_risk(status.risk_level, _str_or_default(payload.get("risk_level"), "unknown"))

        elif event_type == "ToolStarted":
            tool = _str_or_default(payload.get("tool_name"), "tool")
            status.phase = "tooling"
            status.next_action = f"wait_tool:{tool}"

        elif event_type == "ToolFinished":
            tool = _str_or_default(payload.get("tool_name"), "tool")
            if payload.get("success"):
                status.next_action = f"continue_after_tool:{tool}"
            else:
                status.next_action = f"investigate_tool_failure:{tool}"
                status.risk_level = _merge_risk(status.risk_level, "medium")

        elif event_type == "ToolDenied":
            tool = _str_or_default(payload.get("tool_name"), "tool")
            status.sandbox_state = "denied"
            status.risk_level = _merge_risk(status.risk_level, "high")
            status.next_action = f"request_permission:{tool}"

        elif event_type == "PatchApplied":
            status.phase = "patch_applied"
            status.rollback_state = "ready" if payload.get("rollback_ready", True) else status.rollback_state
            status.next_action = "run_verification"

        elif event_type == "PatchRolledBack":
            status.phase = "recovery"
            status.rollback_state = "rolled_back"
            status.next_action = "replan_after_rollback"

        elif event_type == "TestPassed":
            status.phase = "verification"
            status.verification_state = "passed"
            status.next_action = "final_review"

        elif event_type == "TestFailed":
            status.phase = "verification"
            status.verification_state = "failed"
            status.risk_level = _merge_risk(status.risk_level, "high")
            status.next_action = "repair_and_retry_tests"

        elif event_type == "ModelRetryScheduled":
            status.phase = "recovery"
            status.next_action = "retry_model_call"

        elif event_type == "FallbackModelUsed":
            fallback = _str_or_default(payload.get("fallback_model"), "fallback")
            status.phase = "recovery"
            status.next_action = f"continue_with:{fallback}"

        elif event_type == "ReviewFindingAdded":
            blocking = bool(payload.get("blocking", False))
            severity = _str_or_default(payload.get("severity"), "medium")
            status.review_state = "blocked" if blocking else "findings_present"
            status.risk_level = _merge_risk(status.risk_level, severity if severity in _RISK_ORDER else "medium")
            status.next_action = "resolve_review_blockers" if blocking else status.next_action

        elif event_type == "CheckpointWritten":
            status.rollback_state = "checkpoint_ready"

        elif event_type == "CostUpdated":
            if payload.get("cost_budget") is not None:
                status.cost_budget = float(payload["cost_budget"])
            if payload.get("cost_used") is not None:
                status.cost_used = float(payload["cost_used"])
            if status.cost_budget is not None and status.cost_used > status.cost_budget:
                status.risk_level = _merge_risk(status.risk_level, "high")
                if status.terminal_reason is None:
                    status.next_action = "reduce_cost_or_stop"

        elif event_type == "SandboxHealthCheck":
            state = _str_or_default(payload.get("status"), "unknown")
            status.sandbox_state = state

        elif event_type == "RunBlocked":
            status.phase = "blocked"
            status.terminal_reason = _str_or_default(payload.get("reason"), "blocked")
            status.next_action = _str_or_default(payload.get("blocked_on"), "await_user_input")

        elif event_type == "RunSucceeded":
            status.phase = "succeeded"
            status.terminal_reason = _str_or_default(payload.get("reason"), "goal_satisfied")
            status.next_action = "none"

        elif event_type == "RunFailed":
            status.phase = "failed"
            status.verification_state = "failed"
            status.terminal_reason = (
                _str_or_none(payload.get("terminal_reason"))
                or _str_or_none(payload.get("error_type"))
                or _str_or_none(payload.get("error_msg"))
                or "run_failed"
            )
            status.next_action = "none"

        elif event_type == "RunFinished":
            exit_status = _str_or_default(payload.get("exit_status"), "completed")
            status.phase = "succeeded"
            status.terminal_reason = exit_status
            status.next_action = "none"

    status.recent_events_summary = list(recent)
    return status


def _event_run_id(event: EventLike) -> str | None:
    _, payload = _extract_type_and_payload(event)
    return _str_or_none(payload.get("run_id"))


def _extract_type_and_payload(event: EventLike) -> tuple[str, dict[str, Any]]:
    if isinstance(event, BagelEvent):
        payload = event.model_dump(mode="json")
        return event.type, payload
    if isinstance(event, Mapping):
        event_type = event.get("event_type") or event.get("type") or ""
        payload_raw = event.get("payload", event)
        if isinstance(payload_raw, Mapping):
            return str(event_type), dict(payload_raw)
        return str(event_type), {}
    return "", {}


def _summarize_event(event_type: str, payload: dict[str, Any]) -> str:
    if event_type in {"ToolStarted", "ToolFinished", "ToolDenied"}:
        return f"{event_type}:{_str_or_default(payload.get('tool_name'), 'tool')}"
    if event_type in {"PatchApplied", "PatchRolledBack"}:
        return event_type
    if event_type in {"TestPassed", "TestFailed"}:
        return f"{event_type}:{_str_or_default(payload.get('command'), 'tests')}"
    if event_type in {"RunBlocked", "RunFailed", "RunSucceeded"}:
        reason = _str_or_none(payload.get("reason")) or _str_or_none(payload.get("error_type"))
        return f"{event_type}:{reason}" if reason else event_type
    return event_type


def _merge_risk(current: str, new: str) -> str:
    if _RISK_ORDER.get(new, 0) > _RISK_ORDER.get(current, 0):
        return new
    return current


def _str_or_default(value: Any, default: str) -> str:
    text = _str_or_none(value)
    return text if text is not None else default


def _str_or_none(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None
