from __future__ import annotations

from pathlib import Path
from typing import Literal

from bagel.config.loader import BagelConfig
from bagel.optimizer.benchmark_runner import OptimizerBenchmarkRunner
from bagel.optimizer.failure_clusterer import FailureClusterer
from bagel.optimizer.improvement_planner import ImprovementPlanner
from bagel.optimizer.metrics_analyzer import MetricsAnalyzer
from bagel.optimizer.module_attributor import ModuleAttributor
from bagel.optimizer.optimization_report import OptimizationReportWriter
from bagel.optimizer.patch_executor import PatchExecutor


def run_optimization_iteration(
    *,
    benchmark: Path,
    config_path: Path,
    config: BagelConfig,
    output_dir: Path,
    split: Literal["dev", "validation", "test"] = "dev",
    auto_optimize: bool = True,
) -> dict[str, str]:
    if split == "test" and auto_optimize:
        raise ValueError("auto optimization is forbidden on the test split")
    output_dir.mkdir(parents=True, exist_ok=True)
    report_json = output_dir / "experiment_report.json"

    runner = OptimizerBenchmarkRunner(config)
    report = runner.run_benchmark_suite(
        benchmark,
        output=report_json,
        split=split,
        auto_optimize=auto_optimize,
    )

    analyzer = MetricsAnalyzer()
    aggregate = analyzer.aggregate_by_agent(report.results)
    ci_by_agent = {
        agent: analyzer.confidence_intervals([r for r in report.results if (r.metrics.get("baseline_kind") or "bagel_full") == agent])
        for agent in aggregate
    }
    paired = analyzer.paired_win_loss_tie(report.results)
    clusterer = FailureClusterer()
    clusters = clusterer.cluster_results(report.results)
    failure_rows = analyzer.rank_failure_modes(clusters)
    attributor = ModuleAttributor()
    module_rows = [{"cluster": row["cluster"], "module": attributor.attribute(row["cluster"])} for row in failure_rows]
    plans = ImprovementPlanner().plan(
        aggregate.get("bagel_full") or next(iter(aggregate.values()), {}),
        failure_rows,
    )

    patch_executor = PatchExecutor()
    patch_executor.write_plan(plans, output_dir / "optimization_plan.json")
    patch_execution_path = output_dir / "optimization_execution.json"
    if auto_optimize:
        patch_executor.execute(
            plans,
            Path.cwd(),
            logs_dir=output_dir / "patch_logs",
            results_path=patch_execution_path,
        )
    else:
        patch_execution_path.write_text("[]\n", encoding="utf-8")
    writer = OptimizationReportWriter()
    setup = writer.setup_snapshot(
        config_path=config_path,
        benchmark_path=benchmark,
        split=split,
        auto_optimize=auto_optimize,
    )
    writer.write(
        report=report,
        aggregate_by_agent=aggregate,
        ci_by_agent=ci_by_agent,
        paired=paired,
        failure_rows=failure_rows,
        module_rows=module_rows,
        plans=plans,
        output=output_dir / "experiment_report.md",
        setup=setup,
    )
    return {
        "experiment_report_json": str(report_json),
        "experiment_report_md": str(output_dir / "experiment_report.md"),
        "optimization_plan": str(output_dir / "optimization_plan.json"),
        "optimization_execution": str(patch_execution_path),
    }
