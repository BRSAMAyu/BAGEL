"""Tests for Stage 7: Benchmark Runner and Suite Configurations."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from bagel.benchmarks.benchmark_runner import BenchmarkRunner, ADAPTER_MAP
from bagel.benchmarks.diagnostic.generator import generate_diagnostic_suite
from bagel.adapters.swebench_adapter import SWEBenchAdapter
from bagel.adapters.terminal_bench_adapter import TerminalBenchAdapter
from bagel.adapters.devbench_adapter import DevBenchAdapter
from bagel.adapters.realbench_adapter import RealBenchAdapter
from bagel.adapters.webarena_adapter import WebArenaAdapter
from bagel.schemas.task import AgentConfig, CodingTask, TaskResult


# ---------------------------------------------------------------------------
# Adapter Map
# ---------------------------------------------------------------------------

class TestAdapterMap:
    def test_swebench_mapped(self):
        assert ADAPTER_MAP["swebench_lite_jsonl"] == SWEBenchAdapter

    def test_terminal_bench_mapped(self):
        assert ADAPTER_MAP["terminal_bench"] == TerminalBenchAdapter

    def test_realbench_mapped(self):
        assert ADAPTER_MAP["realbench_jsonl"] == RealBenchAdapter

    def test_devbench_mapped(self):
        assert ADAPTER_MAP["devbench_json"] == DevBenchAdapter

    def test_webarena_mapped(self):
        assert ADAPTER_MAP["webarena_json"] == WebArenaAdapter

    def test_diagnostic_mapped(self):
        assert ADAPTER_MAP["diagnostic_jsonl"] == SWEBenchAdapter


# ---------------------------------------------------------------------------
# Benchmark Runner
# ---------------------------------------------------------------------------

class TestBenchmarkRunner:
    def _make_suite_yaml(self, tmp_path: Path) -> Path:
        suite = {
            "suite_id": "test_suite",
            "description": "Test suite",
            "sources": [
                {
                    "name": "test_source",
                    "format": "diagnostic_jsonl",
                    "path": "synthetic_100",
                    "defaults": {"test_command": "python -m pytest", "repo_path": ".", "seed": 42},
                    "limit": 5,
                },
            ],
            "agents": [
                {"name": "bagel_full", "kind": "bagel_full", "budget_iterations": 3},
            ],
            "output": "runs/test_report.json",
        }
        import yaml
        suite_path = tmp_path / "test_suite.yaml"
        suite_path.write_text(yaml.dump(suite), encoding="utf-8")
        return suite_path

    def test_run_suite_creates_output(self, tmp_path):
        suite_path = self._make_suite_yaml(tmp_path)
        runner = BenchmarkRunner(output_dir=tmp_path / "runs")
        result = runner.run_suite(suite_path, max_tasks=3)
        assert "suite_id" in result
        assert "results" in result
        assert len(result["results"]) > 0

    def test_manifest_written(self, tmp_path):
        suite_path = self._make_suite_yaml(tmp_path)
        runner = BenchmarkRunner(output_dir=tmp_path / "runs")
        runner.run_suite(suite_path, max_tasks=2)
        manifest = tmp_path / "runs" / "test_suite" / "manifest.yaml"
        assert manifest.exists()

    def test_statistical_report_created(self, tmp_path):
        suite_path = self._make_suite_yaml(tmp_path)
        runner = BenchmarkRunner(output_dir=tmp_path / "runs")
        result = runner.run_suite(suite_path, max_tasks=3)
        assert result.get("statistical_report_path")

    def test_results_have_baseline_kind(self, tmp_path):
        suite_path = self._make_suite_yaml(tmp_path)
        runner = BenchmarkRunner(output_dir=tmp_path / "runs")
        result = runner.run_suite(suite_path, max_tasks=3)
        for r in result["results"]:
            assert "baseline_kind" in r.get("metrics", {})

    def test_task_source_selects_specific_adapter(self, tmp_path):
        runner = BenchmarkRunner(output_dir=tmp_path / "runs")
        task = CodingTask(
            task_id="w1",
            name="web",
            repo_path=tmp_path,
            test_command="echo ok",
            description="navigate",
            benchmark_source="webarena",
        )
        default = SWEBenchAdapter()
        cache = {SWEBenchAdapter: default}

        selected = runner._adapter_for_task(task, default, cache)

        assert isinstance(selected, WebArenaAdapter)


# ---------------------------------------------------------------------------
# Suite Configurations
# ---------------------------------------------------------------------------

class TestSuiteConfigs:
    def test_swebench_lite_yaml_valid(self):
        import yaml
        path = Path("configs/benchmarks/swebench_lite.yaml")
        if not path.exists():
            pytest.skip("swebench_lite.yaml not present")
        data = yaml.safe_load(path.read_text())
        assert data["suite_id"] == "swebench_lite"
        assert len(data["agents"]) >= 2
        assert data["sources"][0]["format"] == "swebench_lite_jsonl"

    def test_terminal_bench_yaml_valid(self):
        import yaml
        path = Path("configs/benchmarks/terminal_bench.yaml")
        if not path.exists():
            pytest.skip("terminal_bench.yaml not present")
        data = yaml.safe_load(path.read_text())
        assert data["suite_id"] == "terminal_bench"

    def test_diagnostic_yaml_valid(self):
        import yaml
        path = Path("configs/benchmarks/diagnostic.yaml")
        if not path.exists():
            pytest.skip("diagnostic.yaml not present")
        data = yaml.safe_load(path.read_text())
        assert data["suite_id"] == "diagnostic_all"
        assert len(data["sources"]) == 7


# ---------------------------------------------------------------------------
# Diagnostic format registration
# ---------------------------------------------------------------------------

class TestDiagnosticFormatRegistration:
    def test_diagnostic_jsonl_in_manifest_literal(self):
        from bagel.benchmarks.manifest import BenchmarkTaskSource
        ann = BenchmarkTaskSource.model_fields["format"].annotation
        import typing
        valid = typing.get_args(ann)
        assert "diagnostic_jsonl" in valid

    def test_generate_diagnostic_from_path_name(self, tmp_path):
        """Verify we can generate diagnostic tasks by suite name."""
        tasks = generate_diagnostic_suite(suite_names=["synthetic_100"])
        assert len(tasks) == 100
        assert all(isinstance(t, CodingTask) for t in tasks)
