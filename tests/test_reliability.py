"""Synthetic reliability tests — simulate failure scenarios for CI.

Tests that the runtime correctly handles:
- 429 rate limiting with retry
- 500 server errors with retry
- Context overflow with compaction
- Checkpoint crash recovery
- Circuit breaker open with fallback
- Recovery engine classification
"""
import json
import time
from pathlib import Path

import pytest

from bagel.runtime.recovery import RecoveryAction, RecoveryDecision, RecoveryEngine, RecoveryPolicy
from bagel.runtime.checkpoints import Checkpoint, CheckpointManager
from bagel.runtime.turn import TurnContext, TurnManager, TurnState
from bagel.runtime.observability import MetricsCollector, LatencyTracker


class Test429RetryReliability:
    """Simulate 429 rate limiting and verify retry behavior."""

    def test_429_triggers_retry(self):
        engine = RecoveryEngine()
        decision = engine.classify(status_code=429, attempt=0)
        assert decision.action == RecoveryAction.RETRY
        assert decision.should_retry

    def test_429_backoff_increases(self):
        policy = RecoveryPolicy(base_delay_seconds=0.01, jitter_factor=0.0)
        engine = RecoveryEngine(policy)
        d0 = engine._compute_backoff(0)
        d1 = engine._compute_backoff(1)
        d2 = engine._compute_backoff(2)
        assert d0 < d1 < d2

    def test_429_exhausts_to_fallback(self):
        policy = RecoveryPolicy(max_retries=1, fallback_models=["fallback-model"])
        engine = RecoveryEngine(policy)
        engine.classify(status_code=429, attempt=0)
        decision = engine.classify(status_code=429, attempt=1)
        assert decision.action == RecoveryAction.FALLBACK_MODEL
        assert decision.fallback_model == "fallback-model"

    def test_429_exhausts_no_fallback_fails(self):
        policy = RecoveryPolicy(max_retries=0, fallback_models=[])
        engine = RecoveryEngine(policy)
        decision = engine.classify(status_code=429, attempt=0)
        assert decision.action == RecoveryAction.FAIL
        assert decision.should_fail


class Test500RetryReliability:
    """Simulate 5xx server errors."""

    def test_500_triggers_retry(self):
        engine = RecoveryEngine()
        decision = engine.classify(status_code=500, attempt=0)
        assert decision.action == RecoveryAction.RETRY

    def test_502_triggers_retry(self):
        engine = RecoveryEngine()
        decision = engine.classify(status_code=502, attempt=0)
        assert decision.action == RecoveryAction.RETRY

    def test_503_triggers_retry(self):
        engine = RecoveryEngine()
        decision = engine.classify(status_code=503, attempt=0)
        assert decision.action == RecoveryAction.RETRY


class TestContextOverflowRecovery:
    """Simulate context overflow and verify compaction trigger."""

    def test_context_overflow_triggers_compact(self):
        engine = RecoveryEngine()
        decision = engine.classify(error_message="context_length_exceeded")
        assert decision.action == RecoveryAction.COMPACT_AND_RETRY

    def test_too_many_tokens_compact(self):
        engine = RecoveryEngine()
        decision = engine.classify(error_type="invalid_request_error", error_message="too many tokens")
        assert decision.action == RecoveryAction.COMPACT_AND_RETRY

    def test_max_output_tokens_compact(self):
        engine = RecoveryEngine()
        decision = engine.classify(error_message="maximum context length")
        assert decision.action == RecoveryAction.COMPACT_AND_RETRY


class TestAuthRefreshRecovery:
    """Simulate 401 auth errors."""

    def test_401_triggers_auth_refresh(self):
        engine = RecoveryEngine()
        decision = engine.classify(status_code=401, attempt=0)
        assert decision.action == RecoveryAction.AUTH_REFRESH_AND_RETRY

    def test_401_second_attempt_no_retry(self):
        engine = RecoveryEngine()
        decision = engine.classify(status_code=401, attempt=1)
        assert decision.action != RecoveryAction.AUTH_REFRESH_AND_RETRY


class TestCrashRecovery:
    """Simulate crash and verify checkpoint recovery."""

    def test_checkpoint_save_and_restore(self, tmp_path):
        mgr = CheckpointManager(tmp_path / "ckpt", run_id="r1")

        # Simulate 5 turns of work
        for i in range(1, 6):
            mgr.create(f"after_turn_{i}", turn_number=i, completed_turns=i, total_tokens=1000 * i)

        # Simulate crash: create a new manager and verify recovery
        mgr2 = CheckpointManager(tmp_path / "ckpt", run_id="r1")
        info = mgr2.recovery_info()
        assert info["has_checkpoint"] is True
        assert info["turn_number"] == 5

        latest = mgr2.latest()
        assert latest is not None
        assert latest.turn_number == 5
        assert latest.total_tokens == 5000

    def test_checkpoint_jsonl_integrity(self, tmp_path):
        mgr = CheckpointManager(tmp_path / "ckpt", run_id="r1")
        mgr.create("test1", turn_number=1)
        mgr.create("test2", turn_number=2)

        # Verify JSONL file is valid
        ckpt_file = tmp_path / "ckpt" / "checkpoints_r1.jsonl"
        assert ckpt_file.exists()
        lines = ckpt_file.read_text().strip().split("\n")
        assert len(lines) == 2
        for line in lines:
            data = json.loads(line)
            assert "checkpoint_id" in data
            assert "label" in data

    def test_empty_checkpoint_recovery(self, tmp_path):
        mgr = CheckpointManager(tmp_path / "ckpt", run_id="r1")
        assert mgr.latest() is None
        info = mgr.recovery_info()
        assert info["has_checkpoint"] is False


class TestTurnLifecycleReliability:
    """Verify turn state machine handles all transitions correctly."""

    def test_happy_path(self):
        mgr = TurnManager(run_id="r1")
        turn = mgr.begin_turn()
        assert turn.state == TurnState.EXECUTING
        turn.enter_tool_execution()
        assert turn.state == TurnState.TOOL_CALLS
        mgr.end_turn(TurnState.COMPLETED)
        assert mgr.current is None

    def test_failure_path(self):
        mgr = TurnManager()
        turn = mgr.begin_turn()
        turn.fail("context_overflow", "too many tokens")
        assert turn.state == TurnState.FAILED
        assert turn.is_terminal

    def test_cancellation(self):
        mgr = TurnManager()
        mgr.begin_turn()
        cancelled = mgr.cancel_active("user_cancelled")
        assert cancelled.state == TurnState.CANCELLED
        assert mgr.current is None

    def test_concurrent_turn_blocked(self):
        mgr = TurnManager()
        mgr.begin_turn()
        with pytest.raises(RuntimeError, match="still"):
            mgr.begin_turn()


class TestMetricsReliability:
    """Verify metrics collection under failure scenarios."""

    def test_error_rate_tracking(self):
        collector = MetricsCollector()
        for _ in range(5):
            collector.record_model_latency("gpt-4o", 100.0)
        collector.record_model_error("openai")
        collector.record_model_error("openai")

        report = collector.get_error_rate()
        assert report["total_errors"] == 2
        assert report["total_calls"] == 7
        assert report["error_rate"] == pytest.approx(2 / 7, abs=0.01)

    def test_retry_tracking(self):
        collector = MetricsCollector()
        collector.record_retry("429")
        collector.record_retry("429")
        collector.record_retry("500")

        report = collector.get_retry_report()
        assert report["total_retries"] == 3
        assert report["by_reason"]["429"] == 2
        assert report["by_reason"]["500"] == 1

    def test_fallback_tracking(self):
        collector = MetricsCollector()
        collector.record_fallback("gpt-4o", "gpt-4o-mini")

        report = collector.get_fallback_report()
        assert report["total_fallbacks"] == 1
        assert "gpt-4o->gpt-4o-mini" in report["by_transition"]

    def test_recovery_success_rate(self):
        collector = MetricsCollector()
        collector.record_recovery("retry", True)
        collector.record_recovery("retry", True)
        collector.record_recovery("fallback", False)

        report = collector.get_recovery_report()
        assert report["total_attempts"] == 3
        assert report["successes"] == 2
        assert report["success_rate"] == pytest.approx(2 / 3, abs=0.01)

    def test_safety_actions_prevented(self):
        collector = MetricsCollector()
        collector.record_action_prevented("force_push")
        collector.record_action_prevented("reset_hard")
        collector.record_action_prevented("force_push")

        report = collector.get_safety_report()
        assert report["actions_prevented"] == 3
        assert report["by_type"]["force_push"] == 2
        assert report["by_type"]["reset_hard"] == 1

    def test_latency_percentiles(self):
        tracker = LatencyTracker("test")
        values = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
        for v in values:
            tracker.record(float(v))

        assert tracker.p50 > 0
        assert tracker.p95 >= tracker.p50
        assert tracker.p99 >= tracker.p95
        assert tracker.mean == pytest.approx(55.0)

    def test_full_report_completeness(self):
        collector = MetricsCollector()
        collector.record_model_latency("gpt-4o", 100.0)
        collector.record_model_error("openai")
        collector.record_retry("429")
        collector.record_fallback("gpt-4o", "gpt-4o-mini")
        collector.record_tool_result("view", True)
        collector.record_compaction("tool_output_trim")
        collector.record_action_prevented("force_push")
        collector.record_recovery("retry", True)
        collector.record_task_completion(1000, 0.05)

        report = collector.get_full_report()
        assert "model_latency" in report
        assert "error_rate" in report
        assert "retries" in report
        assert "fallbacks" in report
        assert "tools" in report
        assert "compaction" in report
        assert "cost" in report
        assert "safety" in report
        assert "recovery" in report
        assert "uptime_seconds" in report


class TestToolFailureRecovery:
    """Verify tool execution error handling."""

    def test_tool_failure_skips_and_continues(self):
        engine = RecoveryEngine()
        decision = engine.classify(error_type="ToolExecutionError")
        assert decision.action == RecoveryAction.SKIP_AND_CONTINUE

    def test_tool_failure_does_not_retry(self):
        engine = RecoveryEngine()
        decision = engine.classify(error_type="ToolExecutionError")
        assert not decision.should_retry


class TestRecoveryHistoryTracking:
    """Verify recovery attempt history is correctly recorded."""

    def test_history_records_attempts(self):
        from bagel.runtime.recovery import RecoveryAttempt
        engine = RecoveryEngine()
        engine.record(RecoveryAttempt(action=RecoveryAction.RETRY, reason="429", success=True))
        engine.record(RecoveryAttempt(action=RecoveryAction.RETRY, reason="500", success=False))
        engine.record(RecoveryAttempt(action=RecoveryAction.FALLBACK_MODEL, reason="max_retries", success=True, details="fallback to gpt-4o-mini"))

        assert len(engine.history) == 3
        assert engine.history[0].success is True
        assert engine.history[1].success is False
        assert "gpt-4o-mini" in engine.history[2].details
