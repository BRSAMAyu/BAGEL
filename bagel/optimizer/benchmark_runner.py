from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from bagel.benchmarks.manifest import load_benchmark_suite
from bagel.config.loader import BagelConfig
from bagel.evaluation.metrics import SameBudgetEnforcer
from bagel.evaluation.runner import ExperimentRunner
from bagel.schemas.task import ExperimentReport


SplitName = Literal["dev", "validation", "test"]


class OptimizerBenchmarkRunner:
    """Benchmark runner with Dev/Validation/Test optimization guardrails."""

    def __init__(self, config: BagelConfig) -> None:
        self.config = config

    def run_benchmark_suite(
        self,
        manifest: Path,
        *,
        output: Path,
        split: SplitName = "dev",
        auto_optimize: bool = False,
        token_budget: int = 200000,
        time_budget_seconds: int = 3600,
        tool_budget: int = 50,
    ) -> ExperimentReport:
        if split == "test" and auto_optimize:
            raise ValueError("auto optimization is forbidden on the test split")
        tasks, agents, manifest_output = load_benchmark_suite(manifest)
        output = output or manifest_output
        enforcer = SameBudgetEnforcer(
            token_budget=token_budget,
            time_budget_seconds=time_budget_seconds,
            tool_budget=tool_budget,
        )
        report = ExperimentRunner(self.config).run_suite(
            tasks,
            agents,
            output,
            budget_enforcer=enforcer,
        )
        self._write_status(output.with_suffix(".status.json"), report, split, auto_optimize)
        return report

    def run_ablation_matrix(
        self,
        manifest: Path,
        *,
        output: Path,
        split: SplitName = "dev",
    ) -> ExperimentReport:
        return self.run_benchmark_suite(manifest, output=output, split=split, auto_optimize=False)

    def resume_failed_runs(self, manifest: Path, *, output: Path, split: SplitName = "dev") -> ExperimentReport:
        # Current local runner is idempotent per task because every run has its
        # own workspace. Resume preserves completed artifacts by writing a new
        # explicit status ledger instead of selectively deleting old results.
        return self.run_benchmark_suite(manifest, output=output, split=split, auto_optimize=False)

    def _write_status(self, path: Path, report: ExperimentReport, split: str, auto_optimize: bool) -> None:
        status = {
            "split": split,
            "auto_optimize": auto_optimize,
            "suite_id": report.suite_id,
            "states": [
                {
                    "run_id": result.run_id,
                    "task_id": result.task_id,
                    "status": "completed" if result.success else "failed",
                    "success": result.success,
                }
                for result in report.results
            ],
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(status, indent=2), encoding="utf-8")
