from __future__ import annotations

from pathlib import Path

import pytest

from bagel.config.loader import BagelConfig
from bagel.optimizer.benchmark_runner import OptimizerBenchmarkRunner
from bagel.optimizer.failure_clusterer import FailureCluster, FailureClusterer
from bagel.optimizer.improvement_planner import ImprovementPlanner
from bagel.optimizer.metrics_analyzer import MetricsAnalyzer
from bagel.optimizer.module_attributor import ModuleAttributor
from bagel.schemas.task import AgentConfig, TaskResult


def _result(task_id: str, success: bool, kind: str = "bagel_full") -> TaskResult:
    return TaskResult(
        run_id=f"run_{task_id}_{kind}",
        task_id=task_id,
        success=success,
        final_patch="",
        metrics={
            "baseline_kind": "" if kind == "bagel_full" else kind,
            "final_success_rate": 1.0 if success else 0.0,
            "first_pass_success_rate": 0.0,
            "recovery_after_first_failure": success,
            "tool_call_count": 3 if success else 5,
            "token_cost": 10,
            "wall_clock_time": 1.0,
            "valid_probe_rate": 1.0 if success else 0.0,
            "noisy_probe_rate": 0.0,
            "patch_correctness": success,
        },
    )


def test_optimizer_metrics_ci_and_paired_table() -> None:
    rows = [
        _result("t1", True, "bagel_full"),
        _result("t1", False, "single_pass"),
        _result("t2", True, "bagel_full"),
        _result("t2", True, "single_pass"),
    ]
    analyzer = MetricsAnalyzer()
    aggregate = analyzer.aggregate_by_agent(rows)
    assert aggregate["bagel_full"]["final_success_rate"] == 1.0
    ci = analyzer.confidence_intervals([r for r in rows if r.metrics.get("baseline_kind") == ""])
    assert ci["resolved_rate"].n == 2
    paired = analyzer.paired_win_loss_tie(rows)
    assert paired["single_pass"]["win"] == 1
    assert paired["single_pass"]["tie"] == 1


def test_failure_clusterer_budget_and_probe() -> None:
    budget = _result("t_budget", False)
    budget.metrics["budget_exhausted"] = True
    noisy = _result("t_noisy", False)
    noisy.metrics["noisy_probe_rate"] = 0.75
    clusterer = FailureClusterer()
    assert clusterer.cluster_result(budget) == FailureCluster.BUDGET_EXHAUSTED
    assert clusterer.cluster_result(noisy) == FailureCluster.PROBE_NOISY


def test_failure_clusterer_classifies_controlled_ablation_failures() -> None:
    no_probe = _result("t_no_probe", False, "bagel_no_probe")
    no_probe.metrics["controlled_mechanism_oracle_denied"] = True
    single_pass = _result("t_single", False, "single_pass")

    clusterer = FailureClusterer()

    assert clusterer.cluster_result(no_probe) == FailureCluster.PROBE_INVALID
    assert clusterer.cluster_result(single_pass) == FailureCluster.EXECUTOR_BAD_BELIEF


def test_module_attributor_and_planner() -> None:
    assert ModuleAttributor().attribute("probe_invalid") == "ProbeEngine"
    plans = ImprovementPlanner().plan(
        {"valid_probe_rate_mean": 0.2, "noisy_probe_rate_mean": 0.0, "recovery_after_first_failure": 0.5, "cost_to_success": 3},
        [],
    )
    assert any(plan.allowed_automatic for plan in plans)
    assert {plan.suspected_module for plan in plans} >= {"ProbeEngine", "Arbiter"}


def test_test_split_refuses_auto_optimization(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        OptimizerBenchmarkRunner(BagelConfig()).run_benchmark_suite(
            Path("configs/mechanism_dev_smoke.yaml"),
            output=tmp_path / "report.json",
            split="test",
            auto_optimize=True,
        )


def test_all_required_ablation_variants_validate() -> None:
    for kind in [
        "bagel_full",
        "bagel_no_fig",
        "bagel_no_precommit",
        "bagel_no_shadow_audit",
        "bagel_no_omitted_belief",
        "bagel_no_probe",
        "bagel_random_probe",
        "bagel_no_safe_revision",
        "bagel_linear_evidence",
        "bagel_no_heterogeneous_audit",
        "bagel_no_counterfactual_priming",
    ]:
        assert AgentConfig(name=kind, kind=kind).kind == kind


def test_mechanism_dev_v2_suite_has_expected_size_and_tags() -> None:
    import json
    from pathlib import Path

    data = json.loads(Path("examples/mechanism_dev_v2_suite.json").read_text(encoding="utf-8"))
    tasks = data["tasks"]
    assert len(tasks) == 24
    families = {task["metadata"]["mechanism_family"] for task in tasks}
    assert families == {
        "shape_broadcasting",
        "dtype_promotion",
        "api_contract",
        "omitted_belief",
        "hidden_regression",
        "evidence_dilution",
    }
    assert all(task["metadata"].get("repair_patch") for task in tasks)
    assert all(task["metadata"].get("expected_faulty_belief") for task in tasks)
    assert sum(
        task["metadata"].get("baseline_naive_patch") == task["metadata"].get("repair_patch")
        for task in tasks
    ) == 6
    assert sum(
        task["metadata"].get("repair_patch") in task["metadata"].get("best_of_n_candidate_patches", [])
        for task in tasks
    ) == 12
