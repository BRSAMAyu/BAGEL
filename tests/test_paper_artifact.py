"""Tests for Stage 11: Paper Artifact Generator."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from bagel.evaluation.paper_artifact import (
    export_paper_artifacts,
    generate_ablation_table,
    generate_case_study,
    generate_cost_curve_data,
    generate_latex_table,
    generate_summary_table,
)


def _make_results(n: int = 10, agent: str = "bagel_full", rate: float = 0.8) -> list[dict]:
    return [
        {
            "run_id": f"r{i}",
            "task_id": f"task_{i}",
            "success": i < int(n * rate),
            "baseline_kind": agent,
            "final_patch": f"patch_{i}",
            "metrics": {"tool_call_count": 10 + i},
        }
        for i in range(n)
    ]


class TestSummaryTable:
    def test_generates_markdown(self):
        results = _make_results(10, "bagel_full", 0.8)
        table = generate_summary_table(results)
        assert "| Agent |" in table
        assert "bagel_full" in table
        assert "80.0%" in table

    def test_multiple_agents(self):
        r1 = _make_results(10, "bagel_full", 0.8)
        r2 = _make_results(10, "react", 0.5)
        table = generate_summary_table(r1 + r2)
        assert "bagel_full" in table
        assert "react" in table

    def test_uses_metrics_baseline_kind_from_task_result_payloads(self):
        results = [
            {
                "run_id": "r1",
                "task_id": "t1",
                "success": True,
                "metrics": {"baseline_kind": "", "tool_call_count": 4},
            },
            {
                "run_id": "r2",
                "task_id": "t1",
                "success": False,
                "metrics": {"baseline_kind": "single_pass", "tool_call_count": 2},
            },
        ]
        table = generate_summary_table(results)
        assert "bagel_full" in table
        assert "single_pass" in table
        assert "unknown" not in table

    def test_ci_bands(self):
        results = _make_results(20, "bagel_full", 0.8)
        table = generate_summary_table(results)
        assert "[" in table
        assert "]" in table


class TestLatexTable:
    def test_generates_latex(self):
        results = _make_results(10, "bagel_full", 0.8)
        latex = generate_latex_table(results)
        assert r"\begin{table}" in latex
        assert r"\end{table}" in latex
        assert "bagel_full" in latex

    def test_multiple_agents_latex(self):
        r1 = _make_results(5, "bagel_full", 0.8)
        r2 = _make_results(5, "react", 0.4)
        latex = generate_latex_table(r1 + r2)
        assert "react" in latex


class TestAblationTable:
    def test_generates_ablation(self):
        baseline = _make_results(10, "bagel_full", 0.8)
        ablation = {
            "no_fig": _make_results(10, "no_fig", 0.5),
            "no_probe": _make_results(10, "no_probe", 0.6),
        }
        table = generate_ablation_table(baseline, ablation)
        assert "| Variant |" in table
        assert "no_fig" in table
        assert "no_probe" in table

    def test_delta_calculation(self):
        baseline = _make_results(10, "bagel_full", 0.8)
        ablation = {"worse": _make_results(10, "worse", 0.4)}
        table = generate_ablation_table(baseline, ablation)
        assert "-40.0%" in table

    def test_uses_holm_adjusted_p_values(self):
        baseline = _make_results(10, "bagel_full", 0.8)
        ablation = {"worse": _make_results(10, "worse", 0.4)}
        table = generate_ablation_table(
            baseline,
            ablation,
            {"worse": {"holm_bonferroni_adjusted": 0.012}},
        )
        assert "0.012*" in table


class TestCaseStudy:
    def test_generates_case_study(self):
        result = {"success": True, "metrics": {"tool_call_count": 15, "wall_clock_time": 3.5}}
        report = generate_case_study(
            task_id="task_001",
            task_description="Fix the off-by-one error",
            agent_kind="bagel_full",
            result=result,
        )
        assert "# Case Study: task_001" in report
        assert "bagel_full" in report
        assert "True" in report

    def test_with_events(self):
        result = {"success": True, "metrics": {}}
        events = [{"event_type": "TaskStarted"}, {"event_type": "BeliefCommitted"}]
        report = generate_case_study("t1", "desc", "agent", result, events)
        assert "Event Timeline" in report
        assert "TaskStarted" in report


class TestCostCurveData:
    def test_generates_curve_data(self):
        results = _make_results(10, "bagel_full", 0.6)
        data = generate_cost_curve_data(results)
        assert "bagel_full" in data
        assert "points" in data["bagel_full"]

    def test_empty_results(self):
        data = generate_cost_curve_data([])
        assert data == {}


class TestExportArtifacts:
    def test_exports_all(self, tmp_path):
        results = _make_results(10, "bagel_full", 0.8)
        artifacts = export_paper_artifacts(results, tmp_path, "test_exp")
        assert len(artifacts) == 5
        assert "summary_table" in artifacts
        assert "latex_table" in artifacts
        assert "cost_curves" in artifacts
        assert "results" in artifacts
        assert "metadata" in artifacts

    def test_files_exist(self, tmp_path):
        results = _make_results(5, "bagel_full", 0.8)
        artifacts = export_paper_artifacts(results, tmp_path)
        for name, path in artifacts.items():
            assert path.exists(), f"{name} not found"

    def test_metadata_content(self, tmp_path):
        results = _make_results(5, "bagel_full", 0.8)
        export_paper_artifacts(results, tmp_path)
        meta_path = tmp_path / "bagel_convergence_metadata.json"
        meta = json.loads(meta_path.read_text())
        assert meta["total_results"] == 5
        assert "bagel_full" in meta["agents"]

    def test_metadata_uses_metrics_agent_kind(self, tmp_path):
        results = [
            {
                "run_id": "r1",
                "task_id": "t1",
                "success": True,
                "metrics": {"baseline_kind": "bagel_no_probe", "tool_call_count": 8},
            }
        ]
        export_paper_artifacts(results, tmp_path)
        meta = json.loads((tmp_path / "bagel_convergence_metadata.json").read_text())
        assert meta["agents"] == ["bagel_no_probe"]

    def test_creates_output_dir(self, tmp_path):
        results = _make_results(5, "bagel_full", 0.8)
        out = tmp_path / "nested" / "dir"
        artifacts = export_paper_artifacts(results, out)
        assert out.exists()

    def test_export_adds_ablation_table_when_multiple_agents_and_stat_report(self, tmp_path):
        results = _make_results(10, "bagel_full", 0.8) + _make_results(10, "react", 0.5)
        (tmp_path / "statistical_report.json").write_text(
            json.dumps({"pairwise_comparisons": {"react": {"holm_bonferroni_adjusted": 0.03}}}),
            encoding="utf-8",
        )
        artifacts = export_paper_artifacts(results, tmp_path)
        assert "ablation_table" in artifacts
        assert "0.030*" in artifacts["ablation_table"].read_text(encoding="utf-8")
