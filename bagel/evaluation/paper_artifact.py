"""Paper Artifact Generator — tables, plots, case studies for publication.

Generates publication-ready artifacts from benchmark results:
1. Summary tables (LaTeX + Markdown)
2. Cost-success curves (JSON for plotting)
3. Ablation comparison tables
4. Case study reports
5. Statistical test results tables
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from bagel.evaluation.metrics import compute_metrics
from bagel.evaluation.statistics import bootstrap_ci, cohens_d, mcnemar_test


def _agent_kind(result: dict[str, Any], default: str = "bagel_full") -> str:
    metrics = result.get("metrics") if isinstance(result.get("metrics"), dict) else {}
    value = result.get("baseline_kind") or result.get("agent_kind") or metrics.get("baseline_kind")
    return str(value or default)


def _is_success(result: dict[str, Any]) -> bool:
    return bool(result.get("success", result.get("resolved", False)))


# ---------------------------------------------------------------------------
# 1. Summary Tables
# ---------------------------------------------------------------------------

def generate_summary_table(
    results: list[dict[str, Any]],
    agents: list[str] | None = None,
) -> str:
    """Generate a Markdown summary table of agent results.

    Columns: Agent | Tasks | Solved | Rate | 95% CI | Avg Cost
    """
    if agents is None:
        agents = sorted({_agent_kind(r) for r in results})

    rows: list[dict[str, Any]] = []
    for agent in agents:
        agent_results = [r for r in results if _agent_kind(r) == agent]
        if not agent_results:
            continue
        total = len(agent_results)
        solved = sum(1 for r in agent_results if _is_success(r))
        rate = solved / total if total > 0 else 0.0
        success_values = [1.0 if _is_success(r) else 0.0 for r in agent_results]
        low, high = bootstrap_ci(success_values, n_bootstrap=1000)
        costs = [r.get("metrics", {}).get("tool_call_count", r.get("tool_call_count", 0)) for r in agent_results]
        avg_cost = sum(costs) / len(costs) if costs else 0.0

        rows.append({
            "agent": agent,
            "total": total,
            "solved": solved,
            "rate": rate,
            "ci_low": low,
            "ci_high": high,
            "avg_cost": avg_cost,
        })

    # Format as Markdown table
    lines = ["| Agent | Tasks | Solved | Rate | 95% CI | Avg Tool Calls |",
             "|-------|-------|--------|------|--------|----------------|"]
    for row in rows:
        lines.append(
            f"| {row['agent']} | {row['total']} | {row['solved']} | "
            f"{row['rate']:.1%} | [{row['ci_low']:.1%}, {row['ci_high']:.1%}] | "
            f"{row['avg_cost']:.1f} |"
        )
    return "\n".join(lines)


def generate_latex_table(
    results: list[dict[str, Any]],
    agents: list[str] | None = None,
) -> str:
    """Generate a LaTeX table of agent results."""
    if agents is None:
        agents = sorted({_agent_kind(r) for r in results})

    lines = [
        r"\begin{table}[ht]",
        r"\centering",
        r"\caption{BAGEL Ablation Study Results}",
        r"\label{tab:ablation}",
        r"\begin{tabular}{lcccc}",
        r"\toprule",
        r"Agent & Tasks & Solved & Rate & Avg Cost \\",
        r"\midrule",
    ]

    for agent in agents:
        agent_results = [r for r in results if _agent_kind(r) == agent]
        if not agent_results:
            continue
        total = len(agent_results)
        solved = sum(1 for r in agent_results if _is_success(r))
        rate = solved / total if total > 0 else 0.0
        costs = [r.get("metrics", {}).get("tool_call_count", r.get("tool_call_count", 0)) for r in agent_results]
        avg_cost = sum(costs) / len(costs) if costs else 0.0
        lines.append(f"{agent} & {total} & {solved} & {rate:.1%} & {avg_cost:.1f} \\\\")

    lines.extend([
        r"\bottomrule",
        r"\end{tabular}",
        r"\end{table}",
    ])
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 2. Ablation Comparison Table
# ---------------------------------------------------------------------------

def generate_ablation_table(
    baseline_results: list[dict[str, Any]],
    ablation_results: dict[str, list[dict[str, Any]]],
    pairwise_comparisons: dict[str, dict[str, Any]] | None = None,
) -> str:
    """Generate Markdown ablation comparison table.

    Columns: Variant | Rate | Δ Rate | McNemar p | Holm-adj p | Cohen's d

    pairwise_comparisons: if provided, Holm-Bonferroni adjusted p-values are used.
    """
    baseline_solved = sum(1 for r in baseline_results if _is_success(r))
    baseline_total = len(baseline_results)
    baseline_rate = baseline_solved / baseline_total if baseline_total > 0 else 0.0
    baseline_by_task = {r.get("task_id"): _is_success(r) for r in baseline_results}

    lines = ["| Variant | Rate | Δ Rate | McNemar p | Holm-adj p | Cohen's d |",
             "|---------|------|--------|-----------|------------|-----------|"]

    for variant, results in sorted(ablation_results.items()):
        solved = sum(1 for r in results if _is_success(r))
        total = len(results)
        rate = solved / total if total > 0 else 0.0
        delta = rate - baseline_rate

        # McNemar test
        pairs = []
        for r in results:
            tid = r.get("task_id")
            if tid in baseline_by_task:
                pairs.append((baseline_by_task[tid], _is_success(r)))
        _, p_val = mcnemar_test(pairs) if len(pairs) >= 5 else (0.0, 1.0)

        # Cohen's d
        b_success = [1.0 if p[0] else 0.0 for p in pairs]
        v_success = [1.0 if p[1] else 0.0 for p in pairs]
        d = cohens_d(b_success, v_success) if len(b_success) >= 2 else 0.0

        # Holm-Bonferroni adjusted p (from pre-computed pairwise comparisons)
        holm_adj = None
        if pairwise_comparisons and variant in pairwise_comparisons:
            holm_adj = pairwise_comparisons[variant].get("holm_bonferroni_adjusted", p_val)

        sig = "*" if p_val < 0.05 else ""
        holm_str = f"{holm_adj:.3f}*" if holm_adj is not None and holm_adj < 0.05 else (f"{holm_adj:.3f}" if holm_adj is not None else "—")
        lines.append(f"| {variant} | {rate:.1%} | {delta:+.1%} | {p_val:.3f}{sig} | {holm_str} | {d:.2f} |")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 3. Case Study Report
# ---------------------------------------------------------------------------

def generate_case_study(
    task_id: str,
    task_description: str,
    agent_kind: str,
    result: dict[str, Any],
    events: list[dict[str, Any]] | None = None,
) -> str:
    """Generate a case study report for a single task."""
    lines = [
        f"# Case Study: {task_id}",
        "",
        f"**Agent:** {agent_kind}",
        f"**Success:** {result.get('success', result.get('resolved', False))}",
        "",
        "## Task Description",
        task_description,
        "",
        "## Metrics",
    ]

    metrics = result.get("metrics", {})
    for key, value in sorted(metrics.items()):
        if isinstance(value, float):
            lines.append(f"- **{key}:** {value:.4f}")
        else:
            lines.append(f"- **{key}:** {value}")

    if events:
        lines.extend([
            "",
            "## Event Timeline",
        ])
        event_types = [e.get("event_type", "unknown") for e in events]
        for etype in event_types:
            lines.append(f"1. {etype}")

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 4. Cost-Success Curve Data
# ---------------------------------------------------------------------------

def generate_cost_curve_data(
    results: list[dict[str, Any]],
) -> dict[str, Any]:
    """Generate cost-success curve data for plotting (JSON)."""
    from bagel.evaluation.experiment_engine import compute_cost_curves
    from bagel.schemas.task import TaskResult

    # Convert dicts to TaskResult if needed
    task_results: list[TaskResult] = []
    for r in results:
        if isinstance(r, TaskResult):
            task_results.append(r)
        else:
            task_results.append(TaskResult(
                run_id=r.get("run_id", ""),
                task_id=r.get("task_id", ""),
                success=r.get("success", r.get("resolved", False)),
                final_patch=r.get("final_patch", r.get("patch", "")),
                metrics=r.get("metrics", {}),
            ))

    return compute_cost_curves(task_results)


# ---------------------------------------------------------------------------
# 5. Export All Artifacts
# ---------------------------------------------------------------------------

def export_paper_artifacts(
    results: list[dict[str, Any]],
    output_dir: Path,
    experiment_name: str = "bagel_convergence",
    statistical_report_path: Path | None = None,
) -> dict[str, Path]:
    """Export all paper artifacts to the output directory.

    Returns a dict mapping artifact type to file path.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    artifacts: dict[str, Path] = {}

    # Summary table
    summary = generate_summary_table(results)
    path = output_dir / f"{experiment_name}_summary.md"
    path.write_text(summary, encoding="utf-8")
    artifacts["summary_table"] = path

    # LaTeX table
    latex = generate_latex_table(results)
    path = output_dir / f"{experiment_name}_table.tex"
    path.write_text(latex, encoding="utf-8")
    artifacts["latex_table"] = path

    # Cost curve data
    curve_data = generate_cost_curve_data(results)
    path = output_dir / f"{experiment_name}_cost_curves.json"
    path.write_text(json.dumps(curve_data, indent=2, default=str), encoding="utf-8")
    artifacts["cost_curves"] = path

    # Full results
    path = output_dir / f"{experiment_name}_results.json"
    path.write_text(json.dumps(results, indent=2, default=str), encoding="utf-8")
    artifacts["results"] = path

    # Ablation table with Holm-Bonferroni adjusted p-values when available.
    by_agent: dict[str, list[dict[str, Any]]] = {}
    for result in results:
        by_agent.setdefault(_agent_kind(result), []).append(result)
    if len(by_agent) > 1 and "bagel_full" in by_agent:
        comparisons = _load_pairwise_comparisons(statistical_report_path or output_dir / "statistical_report.json")
        ablations = {agent: rows for agent, rows in by_agent.items() if agent != "bagel_full"}
        ablation = generate_ablation_table(by_agent["bagel_full"], ablations, comparisons)
        path = output_dir / f"{experiment_name}_ablation.md"
        path.write_text(ablation, encoding="utf-8")
        artifacts["ablation_table"] = path

    # Metadata
    metadata = {
        "experiment_name": experiment_name,
        "generated_at": time.time(),
        "total_results": len(results),
        "agents": sorted({_agent_kind(r) for r in results}),
    }
    path = output_dir / f"{experiment_name}_metadata.json"
    path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    artifacts["metadata"] = path

    return artifacts


def _load_pairwise_comparisons(path: Path) -> dict[str, dict[str, Any]] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    comparisons = data.get("pairwise_comparisons")
    return comparisons if isinstance(comparisons, dict) else None
