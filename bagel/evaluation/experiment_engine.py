"""Experiment Engine — manifest, ablation matrix, cost curves.

Extends the evaluation runner with structured experiment management.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import yaml

from bagel.evaluation.metrics import compute_metrics
from bagel.evaluation.runner import ExperimentRunner
from bagel.evaluation.statistics import bootstrap_ci, cohens_d, mcnemar_test, paired_win_loss_tie
from bagel.schemas.task import AgentConfig, CodingTask, TaskResult


# ---------------------------------------------------------------------------
# 5.1: Experiment Manifest
# ---------------------------------------------------------------------------

def generate_manifest(
    *,
    git_commit: str,
    bagel_version: str,
    model_provider: str,
    model_name: str,
    benchmark: str,
    agent_kind: str,
    budget: dict[str, Any],
    permission_profile: str = "safe_mode",
    sandbox: str = "local",
    docker_image: str = "",
    seed: int = 42,
    temperature: float = 1.0,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Generate an experiment manifest for reproducibility."""
    manifest = {
        "manifest_version": 1,
        "generated_at": time.time(),
        "git_commit": git_commit,
        "bagel_version": bagel_version,
        "model_provider": model_provider,
        "model_name": model_name,
        "model_temperature": temperature,
        "seed": seed,
        "benchmark": benchmark,
        "agent_kind": agent_kind,
        "budget": budget,
        "permission_profile": permission_profile,
        "sandbox": sandbox,
        "docker_image": docker_image,
    }
    if extra:
        manifest.update(extra)
    return manifest


def write_manifest(manifest: dict[str, Any], path: Path) -> Path:
    """Write manifest as YAML for human readability."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.dump(manifest, default_flow_style=False, sort_keys=True), encoding="utf-8")
    return path


# ---------------------------------------------------------------------------
# 5.4: Ablation Matrix Generator
# ---------------------------------------------------------------------------

ABLATION_VARIANTS: dict[str, dict[str, Any]] = {
    "bagel_full": {},
    "bagel_no_precommit": {"disable_belief_precommit": True},
    "bagel_no_fig": {"disable_fig": True},
    "bagel_no_probe": {"disable_probes": True},
    "bagel_no_safe_revision": {"disable_safe_revision": True},
    "bagel_no_shadow_audit": {"disable_shadow_audit": True},
    "bagel_no_omitted_audit": {"disable_omitted_audit": True},
    "bagel_no_omitted_belief": {"disable_omitted_belief": True},
    "bagel_no_heterogeneous_audit": {"disable_heterogeneous_audit": True},
    "bagel_no_counterfactual_priming": {"disable_counterfactual_priming": True},
    "bagel_no_adversarial_probes": {"disable_adversarial_probes": True},
    "bagel_linear_evidence": {"evidence_mode": "linear"},
    "bagel_random_probe": {"probe_mode": "random"},
}


def ablation_agent_configs() -> list[AgentConfig]:
    """Generate agent configs for all ablation variants."""
    configs = []
    for kind, options in ABLATION_VARIANTS.items():
        configs.append(AgentConfig(
            name=kind,
            kind=kind,
            options=options,
        ))
    return configs


def run_ablation_matrix(
    tasks: list[CodingTask],
    output_dir: Path,
    budget_enforcer: Any | None = None,
) -> dict[str, Any]:
    """Run the full ablation matrix and produce a comparison table.

    Returns a dict with:
    - variant_metrics: per-variant aggregate metrics
    - pairwise_mcnemar: pairwise McNemar tests against bagel_full
    - effect_sizes: Cohen's d against bagel_full
    - cost_comparison: cost-to-success for each variant
    """
    runner = ExperimentRunner()
    agents = ablation_agent_configs()

    report = runner.run_suite(
        tasks, agents,
        output_path=output_dir / "ablation_full.json",
        budget_enforcer=budget_enforcer,
    )

    # Split results by variant
    variant_results: dict[str, list[TaskResult]] = {}
    for r in report.results:
        kind = r.metrics.get("baseline_kind") or "bagel_full"
        variant_results.setdefault(kind, []).append(r)

    # Compute per-variant metrics
    variant_metrics: dict[str, dict[str, Any]] = {}
    for kind, results in variant_results.items():
        variant_metrics[kind] = compute_metrics(results)

    # Pairwise McNemar against bagel_full
    bagel_full = variant_results.get("bagel_full", [])
    bagel_by_task = {r.task_id: r.success for r in bagel_full}

    pairwise: dict[str, dict[str, Any]] = {}
    for kind, results in variant_results.items():
        if kind == "bagel_full":
            continue
        pairs = []
        for r in results:
            if r.task_id in bagel_by_task:
                pairs.append((bagel_by_task[r.task_id], r.success))
        if len(pairs) >= 5:
            chi2, p_val = mcnemar_test(pairs)
            full_items = [{"task_id": f"t{i}", "success": p[0]} for i, p in enumerate(pairs)]
            variant_items = [{"task_id": f"t{i}", "success": p[1]} for i, p in enumerate(pairs)]
            wlt = paired_win_loss_tie(full_items, variant_items)
            pairwise[kind] = {
                "mcnemar_chi2": chi2,
                "mcnemar_p_value": p_val,
                "paired_win_loss_tie": wlt,
                "significant_at_005": p_val < 0.05,
                "n_pairs": len(pairs),
            }

    # Effect sizes
    effect_sizes: dict[str, float | None] = {}
    full_costs = [r.metrics.get("tool_call_count", 0) for r in bagel_full if r.success]
    for kind, results in variant_results.items():
        if kind == "bagel_full":
            continue
        variant_costs = [r.metrics.get("tool_call_count", 0) for r in results if r.success]
        if full_costs and variant_costs:
            effect_sizes[kind] = cohens_d(full_costs, variant_costs)
        else:
            effect_sizes[kind] = None

    # Cost comparison
    cost_comparison: dict[str, dict[str, float]] = {}
    for kind, metrics in variant_metrics.items():
        cost_comparison[kind] = {
            "cost_to_success": metrics.get("cost_to_success", 0.0),
            "token_cost_mean": metrics.get("token_cost_mean", 0.0),
            "wall_clock_time_mean": metrics.get("wall_clock_time_mean", 0.0),
        }

    output = {
        "variant_metrics": variant_metrics,
        "pairwise_mcnemar": pairwise,
        "effect_sizes": effect_sizes,
        "cost_comparison": cost_comparison,
        "ablation_variants": list(ABLATION_VARIANTS.keys()),
    }

    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "ablation_summary.json").write_text(
        json.dumps(output, indent=2, default=str), encoding="utf-8",
    )

    return output


# ---------------------------------------------------------------------------
# 5.6: Cost-to-Success Curves
# ---------------------------------------------------------------------------

def compute_cost_curves(results: list[TaskResult], n_buckets: int = 10) -> dict[str, Any]:
    """Compute cost-to-success curves: cumulative success rate as budget increases.

    For each agent kind, sort runs by cost and compute cumulative success rate.
    """
    by_agent: dict[str, list[TaskResult]] = {}
    for r in results:
        kind = r.metrics.get("baseline_kind") or "bagel_full"
        by_agent.setdefault(kind, []).append(r)

    curves: dict[str, dict[str, Any]] = {}
    for kind, agent_results in by_agent.items():
        sorted_results = sorted(agent_results, key=lambda r: r.metrics.get("tool_call_count", 0))
        n = len(sorted_results)
        if n == 0:
            continue

        points = []
        cumulative_success = 0
        cumulative_cost = 0
        for i, r in enumerate(sorted_results):
            if r.success:
                cumulative_success += 1
            cumulative_cost += r.metrics.get("tool_call_count", 0)
            points.append({
                "cumulative_cost": cumulative_cost,
                "cumulative_success_rate": cumulative_success / (i + 1),
                "cumulative_success": cumulative_success,
                "n_runs": i + 1,
            })

        # Compute AUC (area under cost-success curve)
        auc = 0.0
        for i in range(1, len(points)):
            dx = points[i]["cumulative_cost"] - points[i - 1]["cumulative_cost"]
            dy = (points[i]["cumulative_success_rate"] + points[i - 1]["cumulative_success_rate"]) / 2
            auc += dx * dy

        curves[kind] = {
            "points": points,
            "auc": auc,
            "total_success": cumulative_success,
            "total_runs": n,
            "success_rate": cumulative_success / n,
        }

    return curves


# ---------------------------------------------------------------------------
# 5.5: Statistical Report Export
# ---------------------------------------------------------------------------

def export_statistical_report(
    results: list[TaskResult],
    output_dir: Path,
    baseline_kind: str = "bagel_full",
    seed: int = 42,
) -> Path:
    """Export a comprehensive statistical report with CIs, tests, and effect sizes."""
    output_dir.mkdir(parents=True, exist_ok=True)

    by_agent: dict[str, list[TaskResult]] = {}
    for r in results:
        kind = r.metrics.get("baseline_kind") or baseline_kind
        by_agent.setdefault(kind, []).append(r)

    report: dict[str, Any] = {"agents": {}}

    for kind, agent_results in by_agent.items():
        success_values = [1.0 if r.success else 0.0 for r in agent_results]
        metrics = compute_metrics(agent_results)

        low, high = bootstrap_ci(success_values, n_bootstrap=1000, seed=seed)
        metrics["success_rate_ci"] = {"lower": low, "upper": high}

        # Cost CI
        costs = [r.metrics.get("tool_call_count", 0) for r in agent_results if r.success]
        if costs:
            cost_low, cost_high = bootstrap_ci(costs, n_bootstrap=1000, seed=seed)
            metrics["cost_ci"] = {"lower": cost_low, "upper": cost_high}

        report["agents"][kind] = metrics

    # Pairwise comparisons against baseline
    baseline_results = by_agent.get(baseline_kind, [])
    baseline_by_task = {r.task_id: r.success for r in baseline_results}
    report["pairwise_comparisons"] = {}

    for kind, agent_results in by_agent.items():
        if kind == baseline_kind:
            continue
        pairs = [(baseline_by_task.get(r.task_id, False), r.success) for r in agent_results if r.task_id in baseline_by_task]
        if len(pairs) < 5:
            continue
        chi2, p_val = mcnemar_test(pairs)
        b_success = [1.0 if p[0] else 0.0 for p in pairs]
        a_success = [1.0 if p[1] else 0.0 for p in pairs]
        d = cohens_d(b_success, a_success)
        report["pairwise_comparisons"][kind] = {
            "vs": baseline_kind,
            "mcnemar_chi2": chi2,
            "mcnemar_p_value": p_val,
            "cohens_d": d,
            "significant_005": p_val < 0.05,
            "holm_bonferroni_adjusted": None,  # Computed below
        }

    # Holm-Bonferroni correction
    comparisons = report["pairwise_comparisons"]
    if comparisons:
        sorted_pairs = sorted(comparisons.items(), key=lambda x: x[1]["mcnemar_p_value"])
        n_tests = len(sorted_pairs)
        for rank, (kind, data) in enumerate(sorted_pairs, 1):
            adjusted = min(data["mcnemar_p_value"] * (n_tests - rank + 1), 1.0)
            comparisons[kind]["holm_bonferroni_adjusted"] = adjusted

    # Cost curves
    report["cost_curves"] = compute_cost_curves(results)

    report_path = output_dir / "statistical_report.json"
    report_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    return report_path
