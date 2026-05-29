"""Tests for Stage 5: Experiment Engine."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from bagel.evaluation.experiment_engine import (
    ABLATION_VARIANTS,
    ablation_agent_configs,
    compute_cost_curves,
    export_statistical_report,
    generate_manifest,
    run_ablation_matrix,
    write_manifest,
)
from bagel.schemas.task import AgentConfig, TaskResult


# ---------------------------------------------------------------------------
# Manifest tests
# ---------------------------------------------------------------------------

class TestGenerateManifest:
    def test_basic_manifest_fields(self):
        m = generate_manifest(
            git_commit="abc123",
            bagel_version="0.5.0",
            model_provider="minimax",
            model_name="MiniMax-M2.7",
            benchmark="swebench-lite",
            agent_kind="bagel_full",
            budget={"max_iterations": 3},
        )
        assert m["manifest_version"] == 1
        assert m["git_commit"] == "abc123"
        assert m["bagel_version"] == "0.5.0"
        assert m["model_provider"] == "minimax"
        assert m["model_name"] == "MiniMax-M2.7"
        assert m["benchmark"] == "swebench-lite"
        assert m["agent_kind"] == "bagel_full"
        assert m["budget"] == {"max_iterations": 3}
        assert m["seed"] == 42
        assert m["model_temperature"] == 1.0

    def test_extra_fields_merged(self):
        m = generate_manifest(
            git_commit="abc",
            bagel_version="0.1",
            model_provider="openai",
            model_name="gpt-4",
            benchmark="test",
            agent_kind="react",
            budget={},
            extra={"custom_field": "value"},
        )
        assert m["custom_field"] == "value"

    def test_sandbox_docker_image(self):
        m = generate_manifest(
            git_commit="abc",
            bagel_version="0.1",
            model_provider="minimax",
            model_name="MiniMax-M2.7",
            benchmark="swebench",
            agent_kind="bagel_full",
            budget={},
            docker_image="swebench:latest",
            sandbox="docker",
        )
        assert m["docker_image"] == "swebench:latest"
        assert m["sandbox"] == "docker"


class TestWriteManifest:
    def test_writes_yaml(self, tmp_path):
        m = generate_manifest(
            git_commit="abc",
            bagel_version="0.1",
            model_provider="minimax",
            model_name="MiniMax-M2.7",
            benchmark="test",
            agent_kind="bagel_full",
            budget={},
        )
        path = tmp_path / "subdir" / "manifest.yaml"
        result = write_manifest(m, path)
        assert result == path
        assert path.exists()
        content = path.read_text()
        assert "bagel_version" in content
        assert "0.1" in content

    def test_creates_parent_dirs(self, tmp_path):
        m = {"key": "value"}
        path = tmp_path / "a" / "b" / "c" / "manifest.yaml"
        write_manifest(m, path)
        assert path.exists()


# ---------------------------------------------------------------------------
# Ablation matrix tests
# ---------------------------------------------------------------------------

class TestAblationConfigs:
    def test_generates_configs_for_all_variants(self):
        configs = ablation_agent_configs()
        assert len(configs) == len(ABLATION_VARIANTS)
        kinds = [c.kind for c in configs]
        assert "bagel_full" in kinds
        assert "bagel_no_fig" in kinds

    def test_all_kinds_are_valid_literals(self):
        import typing
        configs = ablation_agent_configs()
        ann = AgentConfig.model_fields["kind"].annotation
        valid_kinds = typing.get_args(ann)
        for c in configs:
            assert c.kind in valid_kinds

    def test_bagit_full_has_no_options(self):
        configs = ablation_agent_configs()
        full = [c for c in configs if c.kind == "bagel_full"][0]
        assert full.options == {}

    def test_disabled_variant_has_options(self):
        configs = ablation_agent_configs()
        no_fig = [c for c in configs if c.kind == "bagel_no_fig"][0]
        assert "disable_fig" in no_fig.options


class TestRunAblationMatrix:
    def test_ablation_with_mock_runner(self, tmp_path):
        # Build mock TaskResults for bagel_full and one ablation variant
        full_results = [
            TaskResult(
                run_id="r1", task_id=f"t{i}", success=(i % 2 == 0),
                final_patch="", metrics={"baseline_kind": "bagel_full", "tool_call_count": 10 + i},
            )
            for i in range(10)
        ]
        nofig_results = [
            TaskResult(
                run_id="r2", task_id=f"t{i}", success=(i % 3 == 0),
                final_patch="", metrics={"baseline_kind": "bagel_no_fig", "tool_call_count": 15 + i},
            )
            for i in range(10)
        ]
        all_results = full_results + nofig_results

        mock_report = MagicMock()
        mock_report.results = all_results

        with patch("bagel.evaluation.experiment_engine.ExperimentRunner") as MockRunner:
            MockRunner.return_value.run_suite.return_value = mock_report
            output = run_ablation_matrix([], tmp_path)

        assert "variant_metrics" in output
        assert "pairwise_mcnemar" in output
        assert "effect_sizes" in output
        assert "cost_comparison" in output
        assert "bagel_full" in output["variant_metrics"]
        assert "bagel_no_fig" in output["variant_metrics"]
        assert "bagel_no_fig" in output["pairwise_mcnemar"]

    def test_ablation_summary_json_written(self, tmp_path):
        all_results = [
            TaskResult(
                run_id="r1", task_id=f"t{i}", success=True,
                final_patch="", metrics={"baseline_kind": "bagel_full", "tool_call_count": 5},
            )
            for i in range(6)
        ]
        mock_report = MagicMock()
        mock_report.results = all_results

        with patch("bagel.evaluation.experiment_engine.ExperimentRunner") as MockRunner:
            MockRunner.return_value.run_suite.return_value = mock_report
            run_ablation_matrix([], tmp_path)

        summary_path = tmp_path / "ablation_summary.json"
        assert summary_path.exists()
        data = json.loads(summary_path.read_text())
        assert "ablation_variants" in data


# ---------------------------------------------------------------------------
# Cost curves tests
# ---------------------------------------------------------------------------

class TestCostCurves:
    def test_single_agent_curve(self):
        results = [
            TaskResult(
                run_id="r", task_id=f"t{i}", success=(i < 5),
                final_patch="",
                metrics={"baseline_kind": "bagel_full", "tool_call_count": i * 10},
            )
            for i in range(10)
        ]
        curves = compute_cost_curves(results)
        assert "bagel_full" in curves
        curve = curves["bagel_full"]
        assert curve["total_runs"] == 10
        assert curve["total_success"] == 5
        assert curve["success_rate"] == 0.5
        assert len(curve["points"]) == 10
        assert curve["points"][0]["n_runs"] == 1

    def test_auc_positive(self):
        results = [
            TaskResult(
                run_id="r", task_id=f"t{i}", success=True,
                final_patch="",
                metrics={"baseline_kind": "bagel_full", "tool_call_count": 5},
            )
            for i in range(5)
        ]
        curves = compute_cost_curves(results)
        assert curves["bagel_full"]["auc"] >= 0

    def test_empty_results(self):
        curves = compute_cost_curves([])
        assert curves == {}

    def test_multi_agent_curves(self):
        results = [
            TaskResult(
                run_id="r1", task_id="t1", success=True,
                final_patch="",
                metrics={"baseline_kind": "bagel_full", "tool_call_count": 5},
            ),
            TaskResult(
                run_id="r2", task_id="t2", success=False,
                final_patch="",
                metrics={"baseline_kind": "bagel_no_fig", "tool_call_count": 10},
            ),
        ]
        curves = compute_cost_curves(results)
        assert "bagel_full" in curves
        assert "bagel_no_fig" in curves


# ---------------------------------------------------------------------------
# Statistical report tests
# ---------------------------------------------------------------------------

class TestExportStatisticalReport:
    def _make_results(self, n: int = 10, kind: str = "bagel_full", success_rate: float = 0.8):
        results = []
        for i in range(n):
            success = i < int(n * success_rate)
            results.append(TaskResult(
                run_id=f"r_{kind}_{i}",
                task_id=f"task_{i}",
                success=success,
                final_patch="",
                metrics={
                    "baseline_kind": kind,
                    "tool_call_count": 10 + i,
                },
            ))
        return results

    def test_report_created(self, tmp_path):
        results = self._make_results(10)
        path = export_statistical_report(results, tmp_path)
        assert path.exists()
        assert path.name == "statistical_report.json"

    def test_report_has_agents(self, tmp_path):
        results = self._make_results(10)
        path = export_statistical_report(results, tmp_path)
        data = json.loads(path.read_text())
        assert "agents" in data
        assert "bagel_full" in data["agents"]

    def test_bootstrap_ci_in_report(self, tmp_path):
        results = self._make_results(20)
        path = export_statistical_report(results, tmp_path)
        data = json.loads(path.read_text())
        agent_data = data["agents"]["bagel_full"]
        assert "success_rate_ci" in agent_data
        ci = agent_data["success_rate_ci"]
        assert "lower" in ci
        assert "upper" in ci
        assert ci["lower"] <= ci["upper"]

    def test_pairwise_comparison(self, tmp_path):
        full_results = self._make_results(10, "bagel_full", 0.8)
        nofig_results = self._make_results(10, "bagel_no_fig", 0.4)
        all_results = full_results + nofig_results

        path = export_statistical_report(all_results, tmp_path)
        data = json.loads(path.read_text())
        assert "pairwise_comparisons" in data
        assert "bagel_no_fig" in data["pairwise_comparisons"]
        comp = data["pairwise_comparisons"]["bagel_no_fig"]
        assert "mcnemar_chi2" in comp
        assert "mcnemar_p_value" in comp
        assert "cohens_d" in comp

    def test_holm_bonferroni_correction(self, tmp_path):
        full = self._make_results(10, "bagel_full", 0.8)
        v1 = self._make_results(10, "bagel_no_fig", 0.3)
        v2 = self._make_results(10, "bagel_no_probe", 0.4)
        v3 = self._make_results(10, "bagel_linear_evidence", 0.5)
        all_results = full + v1 + v2 + v3

        path = export_statistical_report(all_results, tmp_path)
        data = json.loads(path.read_text())
        for _kind, comp in data["pairwise_comparisons"].items():
            assert "holm_bonferroni_adjusted" in comp
            if comp["holm_bonferroni_adjusted"] is not None:
                assert comp["holm_bonferroni_adjusted"] <= 1.0

    def test_cost_curves_in_report(self, tmp_path):
        results = self._make_results(5)
        path = export_statistical_report(results, tmp_path)
        data = json.loads(path.read_text())
        assert "cost_curves" in data
        assert "bagel_full" in data["cost_curves"]
