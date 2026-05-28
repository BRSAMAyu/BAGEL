from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from bagel.optimizer.improvement_planner import ImprovementPlan
from bagel.optimizer.metrics_analyzer import MetricCI
from bagel.schemas.task import ExperimentReport


class OptimizationReportWriter:
    """Writes the paper-style experiment and auto-optimization report."""

    def write(
        self,
        *,
        report: ExperimentReport,
        aggregate_by_agent: dict[str, dict[str, Any]],
        ci_by_agent: dict[str, dict[str, MetricCI]],
        paired: dict[str, dict[str, int]],
        failure_rows: list[dict[str, Any]],
        module_rows: list[dict[str, Any]],
        plans: list[ImprovementPlan],
        output: Path,
        setup: dict[str, Any],
    ) -> None:
        lines: list[str] = ["# Experiment Report\n"]
        lines.extend(self._setup(setup))
        lines.extend(self._main_results(aggregate_by_agent, ci_by_agent))
        lines.extend(self._ablation_results(aggregate_by_agent, paired))
        lines.extend(self._failure_clusters(failure_rows, module_rows))
        lines.extend(self._probe_analysis(aggregate_by_agent))
        lines.extend(self._safe_revision_analysis(aggregate_by_agent))
        lines.extend(self._recommendations(plans))
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text("\n".join(lines) + "\n", encoding="utf-8")

    def setup_snapshot(self, *, config_path: Path, benchmark_path: Path, split: str, auto_optimize: bool) -> dict[str, Any]:
        return {
            "commit_hash": self._git_commit(),
            "config_path": str(config_path),
            "config_hash": self._file_hash(config_path),
            "benchmark_path": str(benchmark_path),
            "benchmark_hash": self._file_hash(benchmark_path),
            "prompt_version_hash": self._prompt_hash(),
            "split": split,
            "auto_optimize": auto_optimize,
            "seed_policy": "deterministic local IDs where tests request it; benchmark bootstrap seed=17",
        }

    def _setup(self, setup: dict[str, Any]) -> list[str]:
        lines = ["## 1. Setup\n"]
        for key, value in setup.items():
            lines.append(f"- {key}: `{value}`")
        return lines + [""]

    def _main_results(self, aggregate: dict[str, dict[str, Any]], ci: dict[str, dict[str, MetricCI]]) -> list[str]:
        lines = ["## 2. Main Results\n"]
        lines.append("| agent | resolved (95% CI) | recovery (95% CI) | cost | tokens | time |")
        lines.append("| --- | --- | --- | ---: | ---: | ---: |")
        for agent, metrics in sorted(aggregate.items()):
            resolved = ci[agent]["resolved_rate"]
            recovery = ci[agent]["recovery_after_first_failure"]
            lines.append(
                f"| {agent} | {resolved.mean:.3f} ({resolved.low:.3f}, {resolved.high:.3f}) "
                f"| {recovery.mean:.3f} ({recovery.low:.3f}, {recovery.high:.3f}) "
                f"| {metrics.get('cost_to_success', 0.0):.3f} "
                f"| {metrics.get('token_cost_mean', 0.0):.1f} "
                f"| {metrics.get('wall_clock_time_mean', 0.0):.2f} |"
            )
        return lines + [""]

    def _ablation_results(self, aggregate: dict[str, dict[str, Any]], paired: dict[str, dict[str, int]]) -> list[str]:
        full = aggregate.get("bagel_full", {}).get("final_success_rate", 0.0)
        lines = ["## 3. Ablation Results\n"]
        lines.append("| variant | resolved | delta vs full | paired win/loss/tie |")
        lines.append("| --- | ---: | ---: | --- |")
        for agent, metrics in sorted(aggregate.items()):
            if agent == "bagel_full":
                continue
            resolved = metrics.get("final_success_rate", 0.0)
            p = paired.get(agent, {})
            lines.append(f"| {agent} | {resolved:.3f} | {resolved - full:+.3f} | {p.get('win', 0)}/{p.get('loss', 0)}/{p.get('tie', 0)} |")
        return lines + [""]

    def _failure_clusters(self, failures: list[dict[str, Any]], modules: list[dict[str, Any]]) -> list[str]:
        lines = ["## 4. Failure Clusters\n"]
        lines.append("| cluster | count | representative tasks | suspected module |")
        lines.append("| --- | ---: | --- | --- |")
        module_by_cluster = {row["cluster"]: row["module"] for row in modules}
        for row in failures:
            tasks = ", ".join(row.get("tasks", []))
            lines.append(f"| {row['cluster']} | {row['count']} | {tasks} | {module_by_cluster.get(row['cluster'], 'unknown')} |")
        if not failures:
            lines.append("| none | 0 |  |  |")
        return lines + [""]

    def _probe_analysis(self, aggregate: dict[str, dict[str, Any]]) -> list[str]:
        lines = ["## 5. Probe Analysis\n"]
        lines.append("| agent | valid rate | noisy rate | entropy reduction |")
        lines.append("| --- | ---: | ---: | ---: |")
        for agent, metrics in sorted(aggregate.items()):
            lines.append(
                f"| {agent} | {metrics.get('valid_probe_rate_mean', 0.0):.3f} | "
                f"{metrics.get('noisy_probe_rate_mean', 0.0):.3f} | "
                f"{metrics.get('entropy_reduction_mean', 0.0):.3f} |"
            )
        return lines + [""]

    def _safe_revision_analysis(self, aggregate: dict[str, dict[str, Any]]) -> list[str]:
        lines = ["## 6. Safe Revision Analysis\n"]
        lines.append("| agent | cascade failure | regression breakage |")
        lines.append("| --- | ---: | ---: |")
        for agent, metrics in sorted(aggregate.items()):
            lines.append(f"| {agent} | {metrics.get('cascade_failure_rate_mean', 0.0):.3f} | {metrics.get('regression_breakage_rate_mean', 0.0):.3f} |")
        return lines + [""]

    def _recommendations(self, plans: list[ImprovementPlan]) -> list[str]:
        lines = ["## 7. Recommendations\n"]
        for plan in plans:
            mode = "automatic" if plan.allowed_automatic else "human-review"
            lines.append(f"- **{plan.title}** ({mode}, {plan.suspected_module}): {plan.rationale}")
            for change in plan.proposed_changes:
                lines.append(f"  - {change}")
            lines.append(f"  - rollback: {plan.rollback_condition}")
        return lines + [""]

    def _file_hash(self, path: Path) -> str:
        return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "missing"

    def _prompt_hash(self) -> str:
        from bagel.models.prompts import prompt_registry_snapshot

        return hashlib.sha256(json.dumps(prompt_registry_snapshot(), sort_keys=True).encode("utf-8")).hexdigest()

    def _git_commit(self) -> str:
        proc = subprocess.run(["git", "rev-parse", "HEAD"], text=True, capture_output=True, timeout=5)
        return proc.stdout.strip() if proc.returncode == 0 else "not-a-git-repo"
