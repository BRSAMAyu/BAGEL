"""Tests for §6.1 runtime modules: turn, recovery, checkpoints, reducers, observability."""
import json
import time
from pathlib import Path

import pytest

from bagel.runtime.turn import TurnContext, TurnManager, TurnState, ToolCallRecord
from bagel.runtime.recovery import RecoveryAction, RecoveryDecision, RecoveryEngine, RecoveryPolicy
from bagel.runtime.checkpoints import Checkpoint, CheckpointManager, compute_fig_digest
from bagel.runtime.reducers import (
    reduce_run_summary,
    reduce_cost_breakdown,
    reduce_tool_stats,
    reduce_fig_snapshot,
    RunSummary,
)
from bagel.runtime.observability import MetricsCollector, LatencyTracker


# =========================================================================
# Turn lifecycle
# =========================================================================

class TestTurnContext:
    def test_creation(self):
        ctx = TurnContext(run_id="r1", turn_number=1)
        assert ctx.state == TurnState.QUEUED
        assert ctx.turn_number == 1

    def test_start(self):
        ctx = TurnContext()
        ctx.start()
        assert ctx.state == TurnState.EXECUTING
        assert ctx.started_at > 0

    def test_enter_tool_execution(self):
        ctx = TurnContext()
        ctx.start()
        ctx.enter_tool_execution()
        assert ctx.state == TurnState.TOOL_CALLS

    def test_complete(self):
        ctx = TurnContext()
        ctx.start()
        ctx.complete()
        assert ctx.state == TurnState.COMPLETED
        assert ctx.finished_at > 0
        assert ctx.is_terminal

    def test_fail(self):
        ctx = TurnContext()
        ctx.start()
        ctx.fail("context_overflow", "too many tokens")
        assert ctx.state == TurnState.FAILED
        assert ctx.error_type == "context_overflow"
        assert ctx.is_terminal

    def test_cancel(self):
        ctx = TurnContext()
        ctx.start()
        ctx.cancel("user_cancelled")
        assert ctx.state == TurnState.CANCELLED
        assert ctx.cancellation_reason == "user_cancelled"

    def test_model_stats(self):
        ctx = TurnContext()
        ctx.set_model_stats("gpt-4o", "openai", 1000, 500, 0.05)
        assert ctx.model_id == "gpt-4o"
        assert ctx.tokens_in == 1000
        assert ctx.cost_usd == 0.05

    def test_tool_calls(self):
        ctx = TurnContext()
        record = ToolCallRecord(
            tool_name="view", tool_input={"path": "foo.py"},
            started_at=time.time(), success=True,
        )
        ctx.add_tool_call(record)
        assert len(ctx.tool_calls) == 1

    def test_to_dict(self):
        ctx = TurnContext(run_id="r1", turn_number=3)
        d = ctx.to_dict()
        assert d["turn_number"] == 3
        assert d["state"] == "queued"

    def test_duration_ms(self):
        ctx = TurnContext()
        ctx.started_at = time.time() - 1.0
        assert ctx.duration_ms >= 900


class TestTurnManager:
    def test_begin_and_end_turn(self):
        mgr = TurnManager(run_id="r1")
        turn = mgr.begin_turn()
        assert turn.state == TurnState.EXECUTING
        assert turn.turn_number == 1

        finished = mgr.end_turn(TurnState.COMPLETED)
        assert finished.state == TurnState.COMPLETED
        assert mgr.current is None

    def test_sequential_turns(self):
        mgr = TurnManager()
        mgr.begin_turn()
        mgr.end_turn(TurnState.COMPLETED)
        mgr.begin_turn()
        mgr.end_turn(TurnState.COMPLETED)
        assert len(mgr.all_turns) == 2
        assert mgr.all_turns[1].turn_number == 2

    def test_cannot_start_while_active(self):
        mgr = TurnManager()
        mgr.begin_turn()
        with pytest.raises(RuntimeError, match="still"):
            mgr.begin_turn()

    def test_cannot_end_without_active(self):
        mgr = TurnManager()
        with pytest.raises(RuntimeError, match="No active"):
            mgr.end_turn(TurnState.COMPLETED)

    def test_cancel_active(self):
        mgr = TurnManager()
        mgr.begin_turn()
        cancelled = mgr.cancel_active("user_cancelled")
        assert cancelled is not None
        assert cancelled.state == TurnState.CANCELLED
        assert mgr.current is None

    def test_cancel_no_active(self):
        mgr = TurnManager()
        assert mgr.cancel_active() is None

    def test_summary(self):
        mgr = TurnManager(run_id="r1")
        mgr.begin_turn()
        mgr.current.set_model_stats("gpt-4o", "openai", 100, 50, 0.01)
        mgr.end_turn(TurnState.COMPLETED)
        s = mgr.summary()
        assert s["total_turns"] == 1
        assert s["completed"] == 1
        assert s["total_tokens"] == 150
        assert s["total_cost_usd"] == pytest.approx(0.01)


# =========================================================================
# Recovery engine
# =========================================================================

class TestRecoveryEngine:
    def test_429_retry(self):
        engine = RecoveryEngine()
        decision = engine.classify(status_code=429, attempt=0)
        assert decision.action == RecoveryAction.RETRY
        assert decision.should_retry

    def test_500_retry(self):
        engine = RecoveryEngine()
        decision = engine.classify(status_code=500, attempt=0)
        assert decision.action == RecoveryAction.RETRY

    def test_401_auth_retry(self):
        engine = RecoveryEngine()
        decision = engine.classify(status_code=401, attempt=0)
        assert decision.action == RecoveryAction.AUTH_REFRESH_AND_RETRY

    def test_401_no_retry_on_second_attempt(self):
        engine = RecoveryEngine()
        decision = engine.classify(status_code=401, attempt=1)
        assert decision.action != RecoveryAction.AUTH_REFRESH_AND_RETRY

    def test_context_overflow_compact(self):
        engine = RecoveryEngine()
        decision = engine.classify(error_message="context_length_exceeded")
        assert decision.action == RecoveryAction.COMPACT_AND_RETRY

    def test_too_many_tokens(self):
        engine = RecoveryEngine()
        decision = engine.classify(error_type="invalid_request_error", error_message="too many tokens")
        assert decision.action == RecoveryAction.COMPACT_AND_RETRY

    def test_max_retries_fallback(self):
        policy = RecoveryPolicy(max_retries=1, fallback_models=["fallback-model"])
        engine = RecoveryEngine(policy)
        engine.classify(status_code=429, attempt=0)  # first retry
        decision = engine.classify(status_code=429, attempt=1)  # max exceeded
        assert decision.action == RecoveryAction.FALLBACK_MODEL
        assert decision.fallback_model == "fallback-model"

    def test_no_fallback_fails(self):
        policy = RecoveryPolicy(max_retries=0, fallback_models=[])
        engine = RecoveryEngine(policy)
        decision = engine.classify(status_code=429, attempt=0)
        assert decision.action == RecoveryAction.FAIL
        assert decision.should_fail

    def test_tool_failure_skip(self):
        engine = RecoveryEngine()
        decision = engine.classify(error_type="ToolExecutionError")
        assert decision.action == RecoveryAction.SKIP_AND_CONTINUE

    def test_record_and_history(self):
        engine = RecoveryEngine()
        from bagel.runtime.recovery import RecoveryAttempt
        engine.record(RecoveryAttempt(action=RecoveryAction.RETRY, reason="test", success=True))
        assert len(engine.history) == 1

    def test_backoff_increases(self):
        policy = RecoveryPolicy(base_delay_seconds=0.01, jitter_factor=0.0)
        engine = RecoveryEngine(policy)
        d0 = engine._compute_backoff(0)
        d1 = engine._compute_backoff(1)
        d2 = engine._compute_backoff(2)
        assert d0 < d1 < d2


# =========================================================================
# Checkpoints
# =========================================================================

class TestCheckpointManager:
    def test_create_and_latest(self, tmp_path):
        mgr = CheckpointManager(tmp_path / "ckpt", run_id="r1")
        ckpt = mgr.create("after_turn_5", turn_number=5, completed_turns=5)
        assert ckpt.label == "after_turn_5"
        assert ckpt.turn_number == 5

        latest = mgr.latest()
        assert latest is not None
        assert latest.checkpoint_id == ckpt.checkpoint_id

    def test_list_all(self, tmp_path):
        mgr = CheckpointManager(tmp_path / "ckpt", run_id="r1")
        mgr.create("ckpt1", turn_number=1)
        mgr.create("ckpt2", turn_number=2)
        mgr.create("ckpt3", turn_number=3)
        all_ckpt = mgr.list_all()
        assert len(all_ckpt) == 3

    def test_find_by_label(self, tmp_path):
        mgr = CheckpointManager(tmp_path / "ckpt", run_id="r1")
        mgr.create("milestone_1", turn_number=10)
        found = mgr.find_by_label("milestone_1")
        assert found is not None
        assert found.turn_number == 10

    def test_find_missing_label(self, tmp_path):
        mgr = CheckpointManager(tmp_path / "ckpt", run_id="r1")
        assert mgr.find_by_label("nonexistent") is None

    def test_recovery_info(self, tmp_path):
        mgr = CheckpointManager(tmp_path / "ckpt", run_id="r1")
        info = mgr.recovery_info()
        assert info["has_checkpoint"] is False

        mgr.create("test", turn_number=3)
        info = mgr.recovery_info()
        assert info["has_checkpoint"] is True
        assert info["turn_number"] == 3

    def test_no_checkpoints(self, tmp_path):
        mgr = CheckpointManager(tmp_path / "ckpt", run_id="r1")
        assert mgr.latest() is None
        assert mgr.list_all() == []

    def test_to_dict_roundtrip(self):
        ckpt = Checkpoint(run_id="r1", label="test", turn_number=5, total_tokens=1000)
        d = ckpt.to_dict()
        assert d["label"] == "test"
        assert d["total_tokens"] == 1000


class TestFigDigest:
    def test_stable_digest(self):
        d1 = compute_fig_digest({"nodes": [1, 2, 3]})
        d2 = compute_fig_digest({"nodes": [1, 2, 3]})
        assert d1 == d2

    def test_different_data_different_digest(self):
        d1 = compute_fig_digest("aaa")
        d2 = compute_fig_digest("bbb")
        assert d1 != d2

    def test_string_input(self):
        d = compute_fig_digest("test data")
        assert len(d) == 16


# =========================================================================
# Reducers
# =========================================================================

class TestReducers:
    def _event(self, event_type: str, **payload: dict) -> dict:
        return {"event_type": event_type, "payload": payload}

    def test_run_summary_basic(self):
        events = [
            self._event("RunStarted", run_id="r1"),
            self._event("TurnStarted"),
            self._event("TurnFinished"),
            self._event("RunFinished", run_id="r1"),
        ]
        summary = reduce_run_summary(events)
        assert summary.run_id == "r1"
        assert summary.status == "completed"
        assert summary.total_turns == 1
        assert summary.completed_turns == 1

    def test_run_summary_with_model_usage(self):
        events = [
            self._event("RunStarted", run_id="r1"),
            self._event("ModelResponseReceived", model_id="gpt-4o", tokens_in=100, tokens_out=50, cost_usd=0.01),
            self._event("ModelResponseReceived", model_id="gpt-4o", tokens_in=200, tokens_out=100, cost_usd=0.02),
            self._event("RunFinished"),
        ]
        summary = reduce_run_summary(events)
        assert summary.total_tokens_in == 300
        assert summary.total_tokens_out == 150
        assert summary.total_cost_usd == pytest.approx(0.03)
        assert summary.model_usage["gpt-4o"] == 2

    def test_run_summary_with_tools(self):
        events = [
            self._event("RunStarted"),
            self._event("ToolFinished", tool_name="view", success=True),
            self._event("ToolFinished", tool_name="str_replace", success=True),
            self._event("ToolFinished", tool_name="run_command", success=False),
            self._event("RunFinished"),
        ]
        summary = reduce_run_summary(events)
        assert summary.total_tool_calls == 3
        assert summary.tool_successes == 2
        assert summary.tool_failures == 1

    def test_run_summary_with_recovery(self):
        events = [
            self._event("RunStarted"),
            self._event("RecoveryAttempted", success=True),
            self._event("RecoveryAttempted", success=False),
            self._event("FallbackModelUsed"),
            self._event("ContextCompacted"),
            self._event("RunFinished"),
        ]
        summary = reduce_run_summary(events)
        assert summary.recovery_attempts == 2
        assert summary.recovery_successes == 1
        assert summary.fallback_count == 1
        assert summary.compaction_count == 1

    def test_run_summary_failed(self):
        events = [
            self._event("RunStarted", run_id="r1"),
            self._event("RunFailed", error="budget_exhausted"),
        ]
        summary = reduce_run_summary(events)
        assert summary.status == "failed"
        assert "budget_exhausted" in summary.errors

    def test_cost_breakdown(self):
        events = [
            self._event("ModelResponseReceived", model_id="gpt-4o", role="executor", cost_usd=0.01, tokens_in=100, tokens_out=50, turn_number=1),
            self._event("ModelResponseReceived", model_id="gpt-4o", role="executor", cost_usd=0.02, tokens_in=200, tokens_out=100, turn_number=2),
            self._event("ModelResponseReceived", model_id="fallback", role="planner", cost_usd=0.005, tokens_in=50, tokens_out=25, turn_number=2),
        ]
        breakdown = reduce_cost_breakdown(events)
        assert breakdown.total_usd == pytest.approx(0.035)
        assert breakdown.by_model["gpt-4o"] == pytest.approx(0.03)
        assert breakdown.by_role["executor"] == pytest.approx(0.03)
        assert len(breakdown.by_turn) == 2

    def test_tool_stats(self):
        events = [
            self._event("ToolFinished", tool_name="view", success=True, duration_ms=100),
            self._event("ToolFinished", tool_name="view", success=True, duration_ms=150),
            self._event("ToolFinished", tool_name="view", success=False, duration_ms=200),
        ]
        stats = reduce_tool_stats(events)
        assert stats["view"]["calls"] == 3
        assert stats["view"]["successes"] == 2
        assert stats["view"]["failures"] == 1
        assert stats["view"]["total_duration_ms"] == 450

    def test_fig_snapshot(self):
        events = [
            self._event("BeliefCommitted", belief_id="b1", hypothesis="bug in auth"),
            self._event("BeliefCommitted", belief_id="b2", hypothesis="fix needed in parser"),
            self._event("SafeRevisionTriggered", belief_id="b1", reason="evidence contradicted"),
            self._event("BeliefInvalidated", belief_id="b2"),
        ]
        snapshot = reduce_fig_snapshot(events)
        assert snapshot["total_beliefs"] == 2
        assert snapshot["active_beliefs"] == 1  # b2 invalidated
        assert len(snapshot["revisions"]) == 1

    def test_empty_events(self):
        summary = reduce_run_summary([])
        assert summary.status == "unknown"
        assert summary.total_turns == 0


# =========================================================================
# Observability
# =========================================================================

class TestLatencyTracker:
    def test_empty(self):
        tracker = LatencyTracker("test")
        assert tracker.count == 0
        assert tracker.p50 == 0.0

    def test_single_value(self):
        tracker = LatencyTracker("test")
        tracker.record(100.0)
        assert tracker.count == 1
        assert tracker.mean == 100.0
        assert tracker.p50 == 100.0

    def test_percentiles(self):
        tracker = LatencyTracker("test")
        for v in [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]:
            tracker.record(float(v))
        assert tracker.p50 > 0
        assert tracker.p95 >= tracker.p50
        assert tracker.p99 >= tracker.p95


class TestMetricsCollector:
    def test_model_latency(self):
        collector = MetricsCollector()
        collector.record_model_latency("gpt-4o", 100.0)
        collector.record_model_latency("gpt-4o", 200.0)
        report = collector.get_model_latency_report()
        assert "gpt-4o" in report
        assert report["gpt-4o"]["count"] == 2

    def test_error_rate(self):
        collector = MetricsCollector()
        collector.record_model_error("openai")
        collector.record_model_error("openai")
        report = collector.get_error_rate()
        assert report["total_errors"] == 2

    def test_retries(self):
        collector = MetricsCollector()
        collector.record_retry("429")
        collector.record_retry("429")
        collector.record_retry("500")
        report = collector.get_retry_report()
        assert report["total_retries"] == 3
        assert report["by_reason"]["429"] == 2

    def test_fallbacks(self):
        collector = MetricsCollector()
        collector.record_fallback("gpt-4o", "gpt-4o-mini")
        report = collector.get_fallback_report()
        assert report["total_fallbacks"] == 1

    def test_tool_results(self):
        collector = MetricsCollector()
        collector.record_tool_result("view", True)
        collector.record_tool_result("view", True)
        collector.record_tool_result("run_command", False)
        report = collector.get_tool_report()
        assert report["total_calls"] == 3

    def test_compaction(self):
        collector = MetricsCollector()
        collector.record_compaction("tool_output_trim")
        collector.record_compaction("llm_summarize")
        report = collector.get_compaction_report()
        assert report["total_compactions"] == 2

    def test_actions_prevented(self):
        collector = MetricsCollector()
        collector.record_action_prevented("force_push")
        collector.record_action_prevented("reset_hard")
        report = collector.get_safety_report()
        assert report["actions_prevented"] == 2

    def test_recovery(self):
        collector = MetricsCollector()
        collector.record_recovery("retry", True)
        collector.record_recovery("retry", True)
        collector.record_recovery("fallback", False)
        report = collector.get_recovery_report()
        assert report["total_attempts"] == 3
        assert report["successes"] == 2

    def test_task_cost(self):
        collector = MetricsCollector()
        collector.record_task_completion(1000, 0.05)
        collector.record_task_completion(2000, 0.10)
        report = collector.get_cost_report()
        assert report["total_cost_usd"] == pytest.approx(0.15)
        assert report["tasks"] == 2

    def test_full_report(self):
        collector = MetricsCollector()
        collector.record_model_latency("gpt-4o", 100.0)
        collector.record_tool_result("view", True)
        report = collector.get_full_report()
        assert "model_latency" in report
        assert "tools" in report
        assert "uptime_seconds" in report

    def test_format_report(self):
        collector = MetricsCollector()
        collector.record_model_latency("gpt-4o", 100.0)
        collector.record_model_error("openai")
        text = collector.format_report()
        assert "gpt-4o" in text
        assert "Error Rate" in text
