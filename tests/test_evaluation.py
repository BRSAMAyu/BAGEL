"""Tests for evaluation: metrics computation, SameBudgetEnforcer, summarize_results."""
from __future__ import annotations

import pytest

from bagel.evaluation.metrics import (
    SameBudgetEnforcer,
    compute_metrics,
    summarize_results,
)
from bagel.schemas.task import ExperimentReport, TaskResult


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_result(
    run_id="r1",
    task_id="t1",
    success=True,
    **metric_overrides,
):
    defaults = {
        "final_success_rate": 1.0 if success else 0.0,
        "first_pass_success_rate": 1.0 if success else 0.0,
        "had_first_failure": False,
        "recovery_after_first_failure": False,
        "tool_call_count": 3,
        "token_cost": 500,
        "token_in": 300,
        "token_out": 200,
        "wall_clock_time": 10.0,
        "iterations": 1,
        "valid_probe_rate": 0.8,
        "noisy_probe_rate": 0.2,
        "entropy_reduction": 0.5,
        "cascade_failure_rate": 0.0,
        "regression_breakage_rate": 0.0,
        "patch_correctness": success,
        "wasted_retry_ratio": 0.0,
        "baseline_kind": "bagel_full",
    }
    defaults.update(metric_overrides)
    return TaskResult(
        run_id=run_id,
        task_id=task_id,
        success=success,
        final_patch="diff --git a/f b/f\n",
        metrics=defaults,
    )


# ---------------------------------------------------------------------------
# compute_metrics
# ---------------------------------------------------------------------------

class TestComputeMetrics:
    def test_computes_all_required_metrics(self):
        results = [_make_result(success=True)]
        metrics = compute_metrics(results)
        required_keys = [
            "final_success_rate",
            "first_pass_success_rate",
            "recovery_after_first_failure",
            "cost_to_success",
            "wasted_retry_ratio",
            "token_cost_mean",
            "tool_call_count_mean",
            "wall_clock_time_mean",
            "valid_probe_rate_mean",
            "noisy_probe_rate_mean",
            "entropy_reduction_mean",
            "cascade_failure_rate_mean",
            "regression_breakage_rate_mean",
            "patch_correctness",
            "attribution_success_rate",
            "revision_success_rate",
            "repair_success_rate",
            "layered_success",
            "total_runs",
            "total_successes",
        ]
        for key in required_keys:
            assert key in metrics, f"Missing metric: {key}"

    def test_all_success(self):
        results = [
            _make_result(run_id=f"r{i}", success=True)
            for i in range(5)
        ]
        metrics = compute_metrics(results)
        assert metrics["final_success_rate"] == 1.0
        assert metrics["total_successes"] == 5
        assert metrics["total_runs"] == 5

    def test_mixed_success_failure(self):
        results = [
            _make_result(run_id="r1", success=True),
            _make_result(run_id="r2", success=False),
        ]
        metrics = compute_metrics(results)
        assert metrics["final_success_rate"] == 0.5
        assert metrics["total_successes"] == 1

    def test_recovery_after_failure(self):
        results = [
            _make_result(
                run_id="r1",
                success=True,
                had_first_failure=True,
                recovery_after_first_failure=True,
                first_pass_success_rate=0.0,
            ),
        ]
        metrics = compute_metrics(results)
        assert metrics["recovery_after_first_failure"] == 1.0
        assert metrics["total_recovered"] == 1

    def test_empty_results_returns_zeros(self):
        metrics = compute_metrics([])
        assert metrics["final_success_rate"] == 0.0
        assert metrics["total_runs"] == 0

    def test_cost_to_success_computed_from_successes(self):
        results = [
            _make_result(run_id="r1", success=True, tool_call_count=4),
            _make_result(run_id="r2", success=True, tool_call_count=6),
            _make_result(run_id="r3", success=False, tool_call_count=10),
        ]
        metrics = compute_metrics(results)
        # cost_to_success = mean of tool_call_count among successes = (4+6)/2 = 5
        assert metrics["cost_to_success"] == 5.0

    def test_wasted_retry_ratio(self):
        results = [
            _make_result(run_id="r1", success=True, iterations=1),
            _make_result(run_id="r2", success=False, iterations=5),
        ]
        metrics = compute_metrics(results)
        # total_iterations = 6, successes = 1
        # wasted = max(0, 6 - 1) / 6 = 5/6
        assert abs(metrics["wasted_retry_ratio"] - 5.0 / 6.0) < 1e-9

    def test_mean_wall_clock_time(self):
        results = [
            _make_result(run_id="r1", wall_clock_time=10.0),
            _make_result(run_id="r2", wall_clock_time=20.0),
        ]
        metrics = compute_metrics(results)
        assert metrics["wall_clock_time_mean"] == 15.0

    def test_layered_success_metrics_are_separate(self):
        results = [
            _make_result(run_id="r1", success=True, attribution_top1_hit=1.0, valid_revision_rate=1.0, patch_correctness=True),
            _make_result(run_id="r2", success=False, attribution_top1_hit=0.0, valid_revision_rate=1.0, patch_correctness=False),
        ]
        metrics = compute_metrics(results)
        assert metrics["attribution_success_rate"] == 0.5
        assert metrics["revision_success_rate"] == 1.0
        assert metrics["repair_success_rate"] == 0.5
        assert metrics["layered_success"]["repair"] == 0.5


# ---------------------------------------------------------------------------
# SameBudgetEnforcer
# ---------------------------------------------------------------------------

class TestSameBudgetEnforcer:
    def test_check_compliance_within_budget(self):
        enforcer = SameBudgetEnforcer(
            token_budget=200000,
            time_budget_seconds=3600,
            tool_budget=50,
        )
        result = _make_result(token_cost=100000, wall_clock_time=100.0, tool_call_count=10)
        compliance = enforcer.check_compliance(result)
        assert compliance["within_token_budget"] is True
        assert compliance["within_time_budget"] is True
        assert compliance["within_tool_budget"] is True
        assert compliance["budget_compliant"] is True

    def test_check_compliance_token_over(self):
        enforcer = SameBudgetEnforcer(token_budget=100)
        result = _make_result(token_cost=200)
        compliance = enforcer.check_compliance(result)
        assert compliance["within_token_budget"] is False
        assert compliance["budget_compliant"] is False

    def test_check_compliance_time_over(self):
        enforcer = SameBudgetEnforcer(time_budget_seconds=5)
        result = _make_result(wall_clock_time=100.0)
        compliance = enforcer.check_compliance(result)
        assert compliance["within_time_budget"] is False
        assert compliance["budget_compliant"] is False

    def test_check_compliance_tool_over(self):
        enforcer = SameBudgetEnforcer(tool_budget=2)
        result = _make_result(tool_call_count=10)
        compliance = enforcer.check_compliance(result)
        assert compliance["within_tool_budget"] is False
        assert compliance["budget_compliant"] is False

    def test_filter_compliant_keeps_only_compliant(self):
        enforcer = SameBudgetEnforcer(token_budget=1000)
        results = [
            _make_result(run_id="r1", token_cost=500),
            _make_result(run_id="r2", token_cost=2000),
            _make_result(run_id="r3", token_cost=800),
        ]
        compliant = enforcer.filter_compliant(results)
        assert len(compliant) == 2
        assert all(r.run_id in ("r1", "r3") for r in compliant)

    def test_filter_compliant_all_noncompliant(self):
        enforcer = SameBudgetEnforcer(token_budget=1)
        results = [
            _make_result(run_id="r1", token_cost=500),
            _make_result(run_id="r2", token_cost=2000),
        ]
        compliant = enforcer.filter_compliant(results)
        assert len(compliant) == 0


# ---------------------------------------------------------------------------
# summarize_results
# ---------------------------------------------------------------------------

class TestSummarizeResults:
    def test_produces_rows(self):
        results = [
            _make_result(run_id="r1", task_id="t1", success=True),
            _make_result(run_id="r2", task_id="t2", success=False),
        ]
        rows = summarize_results(results)
        assert len(rows) == 2
        assert rows[0]["run_id"] == "r1"
        assert rows[0]["success"] is True
        assert rows[1]["run_id"] == "r2"
        assert rows[1]["success"] is False

    def test_row_contains_required_fields(self):
        results = [_make_result()]
        rows = summarize_results(results)
        row = rows[0]
        required_fields = [
            "run_id", "task_id", "success",
            "final_success_rate", "first_pass_success_rate",
            "tool_call_count", "wall_clock_time",
            "valid_probe_rate", "noisy_probe_rate",
            "entropy_reduction", "patch_correctness",
            "baseline_kind",
            "attribution_success", "revision_success", "repair_success",
        ]
        for field in required_fields:
            assert field in row, f"Missing field: {field}"

    def test_empty_results_produces_empty_rows(self):
        rows = summarize_results([])
        assert rows == []

    def test_rows_match_experiment_report_schema(self):
        results = [_make_result()]
        rows = summarize_results(results)
        # ExperimentReport should accept the rows as metrics_table
        report = ExperimentReport(results=results, metrics_table=rows)
        assert report.suite_id.startswith("suite_")
        assert len(report.results) == 1


class TestExperimentRunnerErrorHandling:
    def test_error_result_creation_not_shadowed_by_checkpoint_import(self, tmp_path):
        from bagel.config.loader import BagelConfig
        from bagel.evaluation.runner import ExperimentRunner
        from bagel.schemas.task import AgentConfig, CodingTask

        task = CodingTask(
            task_id="bad_agent",
            name="bad",
            repo_path=tmp_path / "missing_repo",
            test_command="python -m pytest -q",
            description="bad",
            target_files=[],
        )

        report = ExperimentRunner(BagelConfig()).run_suite(
            [task],
            [AgentConfig(name="single", kind="single_pass")],
            tmp_path / "report.json",
        )

        assert report.results[0].success is False
        assert report.results[0].metrics["baseline_kind"] == "single_pass"
        assert "error" in report.results[0].metrics
