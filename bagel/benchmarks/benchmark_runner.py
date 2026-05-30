"""Benchmark Runner — orchestrates benchmark execution with adapters.

Provides a high-level interface for running benchmark suites end-to-end:
1. Load suite spec from YAML
2. Create adapter for each task source
3. Run tasks through BagelRuntime
4. Collect results with proper adapter-based evaluation
5. Export statistical reports
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from bagel.adapters.base_adapter import BaseAdapter
from bagel.adapters.diagnostic_adapter import DiagnosticAdapter
from bagel.adapters.devbench_adapter import DevBenchAdapter
from bagel.adapters.realbench_adapter import RealBenchAdapter
from bagel.adapters.swebench_adapter import SWEBenchAdapter
from bagel.adapters.swebench_live_adapter import SWEBenchLiveAdapter
from bagel.adapters.swebench_multimodal_adapter import SWEBenchMultimodalAdapter
from bagel.adapters.terminal_bench_adapter import TerminalBenchAdapter
from bagel.adapters.webarena_adapter import WebArenaAdapter
from bagel.benchmarks.manifest import load_benchmark_suite
from bagel.evaluation.experiment_engine import export_statistical_report, generate_manifest
from bagel.evaluation.metrics import compute_metrics
from bagel.schemas.task import AgentConfig, CodingTask, TaskResult


ADAPTER_MAP: dict[str, type[BaseAdapter]] = {
    "swebench_lite_jsonl": SWEBenchAdapter,
    "swebench_live_jsonl": SWEBenchLiveAdapter,
    "swebench_multimodal_jsonl": SWEBenchMultimodalAdapter,
    "swebench_multimodal": SWEBenchMultimodalAdapter,
    "bagel_json": SWEBenchAdapter,
    "bagel_jsonl": SWEBenchAdapter,
    "realbench_jsonl": RealBenchAdapter,
    "devbench_json": DevBenchAdapter,
    "terminal_bench": TerminalBenchAdapter,
    "webarena_json": WebArenaAdapter,
    "diagnostic_jsonl": DiagnosticAdapter,
}

TASK_SOURCE_ADAPTER_MAP: dict[str, type[BaseAdapter]] = {
    "realbench": RealBenchAdapter,
    "devbench": DevBenchAdapter,
    "swebench_multimodal": SWEBenchMultimodalAdapter,
    "swebench_live": SWEBenchLiveAdapter,
    "webarena": WebArenaAdapter,
    "terminal_bench": TerminalBenchAdapter,
    "swebench_lite_jsonl": SWEBenchAdapter,
    "diagnostic_jsonl": DiagnosticAdapter,
    "diagnostic_synthetic": DiagnosticAdapter,
    "diagnostic_negative_control": DiagnosticAdapter,
    "diagnostic_replay": DiagnosticAdapter,
    "diagnostic_injection": DiagnosticAdapter,
    "diagnostic_delayed_feedback": DiagnosticAdapter,
    "diagnostic_non_decidable": DiagnosticAdapter,
    "diagnostic_hidden_test": DiagnosticAdapter,
}


class BenchmarkRunner:
    """Orchestrate benchmark execution with adapter-based evaluation."""

    def __init__(self, output_dir: Path | None = None) -> None:
        self.output_dir = output_dir or Path("runs")
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def run_suite(
        self,
        suite_path: Path,
        *,
        runtime_factory: Any | None = None,
        max_tasks: int | None = None,
    ) -> dict[str, Any]:
        """Run a complete benchmark suite from YAML spec.

        Parameters
        ----------
        suite_path : Path
            Path to the YAML benchmark suite specification.
        runtime_factory : callable, optional
            Factory that creates a BagelRuntime. If None, uses default.
        max_tasks : int, optional
            Limit total tasks across all sources.

        Returns
        -------
        dict with suite_id, results, metrics_table, statistical_report_path.
        """
        # Parse suite spec once
        import yaml
        from bagel.benchmarks.manifest import BenchmarkSuiteSpec
        spec_data = yaml.safe_load(suite_path.read_text(encoding="utf-8"))
        spec = BenchmarkSuiteSpec.model_validate(spec_data)

        # Determine adapter from first source format
        adapter_type = ADAPTER_MAP.get(spec.sources[0].format, SWEBenchAdapter) if spec.sources else SWEBenchAdapter
        adapter = adapter_type()

        # Load tasks via the standard loader
        tasks, agents, output_path = load_benchmark_suite(suite_path)
        if max_tasks:
            tasks = tasks[:max_tasks]

        suite_id = suite_path.stem
        suite_dir = self.output_dir / suite_id
        suite_dir.mkdir(parents=True, exist_ok=True)

        # Generate manifest
        manifest = generate_manifest(
            git_commit=_git_commit(),
            bagel_version="0.5.0",
            model_provider="minimax",
            model_name="MiniMax-M2.7",
            benchmark=suite_id,
            agent_kind=",".join(a.kind for a in agents),
            budget={"max_iterations": max((a.budget_iterations for a in agents), default=3)},
        )
        from bagel.evaluation.experiment_engine import write_manifest
        write_manifest(manifest, suite_dir / "manifest.yaml")

        # Run tasks
        all_results: list[TaskResult] = []
        for agent_config in agents:
            agent_results = self._run_agent_tasks(
                agent_config, tasks, adapter, suite_dir, runtime_factory,
            )
            all_results.extend(agent_results)

        # Compute aggregate metrics
        metrics_table = compute_metrics(all_results)

        # Export statistical report
        report_path = export_statistical_report(all_results, suite_dir)

        # Write full results
        output_data = {
            "suite_id": suite_id,
            "results": [r.model_dump(mode="json") for r in all_results],
            "metrics_table": metrics_table,
            "statistical_report_path": str(report_path),
        }
        output_file = self.output_dir / output_path
        output_file.parent.mkdir(parents=True, exist_ok=True)
        output_file.write_text(json.dumps(output_data, indent=2, default=str), encoding="utf-8")

        return output_data

    def _adapter_for_task(
        self,
        task: CodingTask,
        default_adapter: BaseAdapter,
        adapter_cache: dict[type[BaseAdapter], BaseAdapter],
    ) -> BaseAdapter:
        source = task.benchmark_source or ""
        metadata = task.metadata if isinstance(task.metadata, dict) else {}
        source = source or str(metadata.get("source", ""))
        adapter_cls = TASK_SOURCE_ADAPTER_MAP.get(source)
        if adapter_cls is None:
            return default_adapter
        if adapter_cls not in adapter_cache:
            adapter_cache[adapter_cls] = adapter_cls()
        return adapter_cache[adapter_cls]

    def _run_agent_tasks(
        self,
        agent_config: AgentConfig,
        tasks: list[CodingTask],
        adapter: BaseAdapter,
        suite_dir: Path,
        runtime_factory: Any | None,
    ) -> list[TaskResult]:
        """Run all tasks for a single agent configuration."""
        results: list[TaskResult] = []
        adapter_cache: dict[type[BaseAdapter], BaseAdapter] = {type(adapter): adapter}

        for task in tasks:
            run_dir = suite_dir / "runs" / f"{agent_config.kind}" / task.task_id
            run_dir.mkdir(parents=True, exist_ok=True)
            task_adapter = self._adapter_for_task(task, adapter, adapter_cache)

            started = time.time()
            try:
                workspace = task_adapter.setup_workspace(task, run_dir)
                # If runtime_factory provided, use it for actual execution
                if runtime_factory:
                    runtime = runtime_factory()
                    result = runtime.run_task(task)
                    success = result.success
                    patch = result.final_patch
                    metrics = result.metrics
                else:
                    # Dry-run mode: just test extraction without actual agent execution
                    extract = task_adapter.extract_result(workspace, task)
                    success = extract.get("resolved", False)
                    patch = extract.get("patch", "")
                    metrics = extract.get("metrics", {})

                metrics["wall_clock_time"] = time.time() - started
                metrics["baseline_kind"] = agent_config.kind

                # Invert success for negative control tasks so that correctly-failing
                # (i.e. reporting failure when the task is impossible) counts as success.
                metadata = task.metadata if isinstance(task.metadata, dict) else {}
                if metadata.get("should_fail") is True:
                    success = not success
                    metrics["baseline_kind"] = "negative_control"
                    metrics["should_fail"] = True
            except Exception as exc:
                success = False
                patch = ""
                metrics = {
                    "wall_clock_time": time.time() - started,
                    "baseline_kind": agent_config.kind,
                    "error": str(exc),
                }

            results.append(TaskResult(
                run_id=f"{agent_config.kind}_{task.task_id}",
                task_id=task.task_id,
                success=success,
                final_patch=patch,
                metrics=metrics,
            ))

        return results


def _git_commit() -> str:
    import subprocess
    try:
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True, text=True, timeout=5,
        )
        return result.stdout.strip()[:12] if result.returncode == 0 else "unknown"
    except Exception:
        return "unknown"
