from __future__ import annotations

import random
from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Callable

from bagel.evaluation.metrics import compute_metrics
from bagel.schemas.task import TaskResult


MetricFn = Callable[[list[TaskResult]], float]


@dataclass(frozen=True)
class MetricCI:
    mean: float
    low: float
    high: float
    n: int


class MetricsAnalyzer:
    """Computes aggregate metrics, paired comparisons, and bootstrap CIs."""

    def aggregate_by_agent(self, results: list[TaskResult]) -> dict[str, dict[str, Any]]:
        grouped: dict[str, list[TaskResult]] = defaultdict(list)
        for result in results:
            agent = self._agent_key(result)
            grouped[agent].append(result)
        return {agent: compute_metrics(items) for agent, items in grouped.items()}

    def confidence_intervals(
        self,
        results: list[TaskResult],
        *,
        iterations: int = 1000,
        seed: int = 17,
    ) -> dict[str, MetricCI]:
        metrics: dict[str, MetricFn] = {
            "resolved_rate": lambda rows: sum(1 for item in rows if item.success) / max(1, len(rows)),
            "recovery_after_first_failure": lambda rows: compute_metrics(rows)["recovery_after_first_failure"],
            "patch_correctness": lambda rows: compute_metrics(rows)["patch_correctness"],
            "cost_to_success": lambda rows: compute_metrics(rows)["cost_to_success"],
            "tool_call_count": lambda rows: compute_metrics(rows)["tool_call_count_mean"],
            "token_cost": lambda rows: compute_metrics(rows)["token_cost_mean"],
            "wall_clock_time": lambda rows: compute_metrics(rows)["wall_clock_time_mean"],
        }
        return {
            name: self.bootstrap_ci(results, fn, iterations=iterations, seed=seed)
            for name, fn in metrics.items()
        }

    def bootstrap_ci(
        self,
        results: list[TaskResult],
        metric_fn: MetricFn,
        *,
        iterations: int = 1000,
        seed: int = 17,
    ) -> MetricCI:
        if not results:
            return MetricCI(mean=0.0, low=0.0, high=0.0, n=0)
        rng = random.Random(seed)
        observed = float(metric_fn(results))
        samples: list[float] = []
        for _ in range(iterations):
            sample = [results[rng.randrange(len(results))] for _ in results]
            samples.append(float(metric_fn(sample)))
        samples.sort()
        low_idx = max(0, int(0.025 * len(samples)) - 1)
        high_idx = min(len(samples) - 1, int(0.975 * len(samples)))
        return MetricCI(mean=observed, low=samples[low_idx], high=samples[high_idx], n=len(results))

    def paired_win_loss_tie(
        self,
        results: list[TaskResult],
        *,
        full_agent: str = "bagel_full",
    ) -> dict[str, dict[str, int]]:
        by_task_agent: dict[tuple[str, str, int], TaskResult] = {}
        for result in results:
            run_idx = result.metrics.get("run_idx", 0) if isinstance(result.metrics, dict) else 0
            by_task_agent[(result.task_id, self._agent_key(result), run_idx)] = result
        agents = sorted({agent for _, agent, _ in by_task_agent})
        tasks_runs = sorted({(task, run_idx) for task, _, run_idx in by_task_agent})
        table: dict[str, dict[str, int]] = {}
        for agent in agents:
            if agent == full_agent:
                continue
            counts = {"win": 0, "loss": 0, "tie": 0, "missing": 0}
            for task_id, run_idx in tasks_runs:
                full = by_task_agent.get((task_id, full_agent, run_idx))
                other = by_task_agent.get((task_id, agent, run_idx))
                if full is None or other is None:
                    counts["missing"] += 1
                    continue
                if full.success and not other.success:
                    counts["win"] += 1
                elif other.success and not full.success:
                    counts["loss"] += 1
                else:
                    counts["tie"] += 1
            table[agent] = counts
        return table

    def detect_regressions(
        self,
        before: list[TaskResult],
        after: list[TaskResult],
        *,
        max_cost_increase_fraction: float = 0.20,
    ) -> list[str]:
        before_metrics = compute_metrics(before)
        after_metrics = compute_metrics(after)
        regressions: list[str] = []
        if after_metrics["final_success_rate"] < before_metrics["final_success_rate"]:
            regressions.append("final_success_rate_decreased")
        if after_metrics["patch_correctness"] < before_metrics["patch_correctness"]:
            regressions.append("patch_correctness_decreased")
        before_cost = before_metrics["cost_to_success"]
        after_cost = after_metrics["cost_to_success"]
        if before_cost and after_cost > before_cost * (1 + max_cost_increase_fraction):
            regressions.append("cost_to_success_increased")
        if after_metrics["regression_breakage_rate_mean"] > before_metrics["regression_breakage_rate_mean"]:
            regressions.append("regression_breakage_increased")
        return regressions

    def rank_failure_modes(self, clusters: dict[str, list[TaskResult]]) -> list[dict[str, Any]]:
        rows = [
            {"cluster": name, "count": len(items), "tasks": [item.task_id for item in items[:5]]}
            for name, items in clusters.items()
        ]
        return sorted(rows, key=lambda item: item["count"], reverse=True)

    def _agent_key(self, result: TaskResult) -> str:
        return str(result.metrics.get("baseline_kind") or "bagel_full")
