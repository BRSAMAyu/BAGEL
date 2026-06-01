"""Tests for unified runtime events + RunStatusView reducer."""

from __future__ import annotations

from bagel.runtime.events import (
    CheckpointWritten,
    CostUpdated,
    FallbackModelUsed,
    GoalUpdated,
    ModelRetryScheduled,
    PatchApplied,
    PatchRolledBack,
    ReviewFindingAdded,
    RunBlocked,
    RunStarted,
    RunSucceeded,
    TestFailed as RuntimeTestFailed,
    TestPassed as RuntimeTestPassed,
    ToolDenied,
    ToolFinished,
    TurnStarted,
)
from bagel.runtime.status_view import RunStatusReducer, reduce_run_status_view


def test_unified_event_types_are_typed() -> None:
    events = [
        GoalUpdated(run_id="r1", goal="fix auth"),
        ToolDenied(run_id="r1", tool_name="run_command", reason="policy"),
        PatchApplied(run_id="r1", files_changed=["auth.py"]),
        PatchRolledBack(run_id="r1", reason="test regression"),
        RuntimeTestPassed(run_id="r1", command="pytest -q"),
        RuntimeTestFailed(run_id="r1", command="pytest -q", failure_summary="2 failed"),
        ModelRetryScheduled(run_id="r1", model="gpt-5.3-codex", reason="429", attempt=1),
        FallbackModelUsed(run_id="r1", original_model="gpt-5.3-codex", fallback_model="gpt-5-mini", reason="rate_limit"),
        ReviewFindingAdded(run_id="r1", finding="missing regression test", severity="high", blocking=True),
        CostUpdated(run_id="r1", cost_used=0.21, cost_budget=1.0),
        RunBlocked(run_id="r1", reason="human checkpoint required"),
        RunSucceeded(run_id="r1"),
    ]
    assert all(event.type == type(event).__name__ for event in events)


def test_status_reduction_failure_recovery_cost_and_verification() -> None:
    events = [
        RunStarted(run_id="r1", task_id="task-auth", model="gpt-5.3-codex", mode="agentic"),
        GoalUpdated(
            run_id="r1",
            goal="stabilize auth pipeline",
            phase="analysis",
            next_action="inspect failing tests",
            risk_level="low",
        ),
        ToolDenied(run_id="r1", tool_name="run_command", reason="needs approval"),
        ModelRetryScheduled(run_id="r1", model="gpt-5.3-codex", reason="timeout", attempt=2),
        FallbackModelUsed(
            run_id="r1",
            original_model="gpt-5.3-codex",
            fallback_model="gpt-5-mini",
            reason="retry budget exceeded",
        ),
        PatchApplied(run_id="r1", patch_id="p1", files_changed=["auth.py"], rollback_ready=True),
        RuntimeTestFailed(run_id="r1", command="pytest -q", failure_summary="login test failed", failing_tests=1),
        CheckpointWritten(run_id="r1", turn_id="t7", path="/tmp/ckpt.json"),
        CostUpdated(run_id="r1", cost_budget=0.50, cost_used=0.55),
        ReviewFindingAdded(
            run_id="r1",
            finding="edge case still failing",
            severity="high",
            blocking=True,
        ),
        PatchRolledBack(run_id="r1", patch_id="p1", reason="regression"),
        PatchApplied(run_id="r1", patch_id="p2", files_changed=["auth.py"], rollback_ready=True),
        RuntimeTestPassed(run_id="r1", command="pytest -q"),
        RunSucceeded(run_id="r1", reason="all target tests passed"),
    ]

    view = reduce_run_status_view(events)
    assert view.goal == "stabilize auth pipeline"
    assert view.mode == "agentic"
    assert view.phase == "succeeded"
    assert view.terminal_reason == "all target tests passed"
    assert view.verification_state == "passed"
    assert view.review_state == "blocked"
    assert view.sandbox_state == "denied"
    assert view.rollback_state == "ready"
    assert view.cost_budget == 0.50
    assert view.cost_used == 0.55
    assert view.risk_level in {"high", "critical"}
    assert view.recent_events_summary[-1] == "RunSucceeded:all target tests passed"
    assert len(view.recent_events_summary) <= 8


def test_status_reducer_append_and_run_scoping() -> None:
    reducer = RunStatusReducer()

    reducer.append(RunStarted(run_id="r1", task_id="task1", model="m", mode="vibe"))
    reducer.append(TurnStarted(turn_id="t1", run_id="r1"))
    reducer.append(ToolFinished(turn_id="t1", tool_name="view", success=False, output_hash="x", duration_ms=2))

    reducer.append(RunStarted(run_id="r2", task_id="task2", model="m", mode="agentic"))
    reducer.append(GoalUpdated(run_id="r2", goal="other goal", phase="planning"))

    view_r1 = reducer.reduce(run_id="r1")
    view_r2 = reducer.reduce(run_id="r2")

    assert view_r1.mode == "vibe"
    assert view_r1.next_action == "investigate_tool_failure:view"
    assert view_r1.risk_level == "medium"
    assert view_r2.mode == "agentic"
    assert view_r2.goal == "other goal"


def test_status_reducer_handles_unknown_events() -> None:
    events = [
        {"type": "RunStarted", "run_id": "r1", "task_id": "task1", "model": "m", "mode": "vibe"},
        {"event_type": "TotallyNewEvent", "payload": {"run_id": "r1", "note": "forward compatible"}},
        {"event_type": "CostUpdated", "payload": {"run_id": "r1", "cost_used": 0.1, "cost_budget": 1.0}},
        {"event_type": "MalformedPayload", "payload": "not_a_mapping"},
    ]

    view = reduce_run_status_view(events)
    assert view.mode == "vibe"
    assert view.cost_used == 0.1
    assert "TotallyNewEvent" in view.recent_events_summary


def test_status_reducer_blocked_terminal_reason() -> None:
    view = reduce_run_status_view(
        [
            RunStarted(run_id="r1", task_id="task1", model="m", mode="agentic"),
            RunBlocked(run_id="r1", reason="human checkpoint required", blocked_on="await design decision"),
        ]
    )
    assert view.phase == "blocked"
    assert view.terminal_reason == "human checkpoint required"
    assert view.next_action == "await design decision"
