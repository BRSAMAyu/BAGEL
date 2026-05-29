from __future__ import annotations

from pathlib import Path
from typing import Any

from bagel.schemas.task import ExperimentReport


# ---------------------------------------------------------------------------
# Headers for all 16 required metrics
# ---------------------------------------------------------------------------

_METRIC_HEADERS = [
    # Identity
    "run_id",
    "task_id",
    "success",
    "baseline_kind",
    # 1-2: Success rates
    "final_success_rate",
    "first_pass_success_rate",
    # 3: Recovery
    "recovery_after_first_failure",
    # 4-5: Efficiency
    "cost_to_success",
    "wasted_retry_ratio",
    # 6: Token cost
    "token_cost",
    "token_in",
    "token_out",
    # 7-8: Counts and time
    "tool_call_count",
    "wall_clock_time",
    # 9-10: Probe rates
    "valid_probe_rate",
    "noisy_probe_rate",
    # 11: Entropy
    "entropy_reduction",
    # 12-13: Omitted belief
    "omitted_belief_precision",
    "omitted_belief_recall",
    # 14-15: Failure rates
    "cascade_failure_rate",
    "regression_breakage_rate",
    # 16: Patch correctness
    "patch_correctness",
    # Supplementary
    "model_cost_usd",
    "iterations",
    "had_first_failure",
    "interventional_feedback_shift",
    "feedback_tvd",
    "improve_score",
    "attribution_top1_hit",
    "precision_at_1",
    "recall_at_1",
    "mean_faulty_rank",
    "valid_revision_rate",
    "fidelity_pass_rate",
    "improve_positive_rate",
    "unsafe_revision_rate",
    "fig_overhead_ratio",
    "active_node_count",
    "frontier_size",
    "graph_query_latency",
    "condensed_nodes",
]


def write_metrics_markdown(report: ExperimentReport, path: Path) -> None:
    """Write a full metrics table as markdown with all 16 required metrics.

    Parameters
    ----------
    report:
        The experiment report containing metrics_table rows.
    path:
        Output path for the markdown file.
    """
    lines: list[str] = []

    # Header row
    lines.append("| " + " | ".join(_METRIC_HEADERS) + " |")
    lines.append("| " + " | ".join(["---"] * len(_METRIC_HEADERS)) + " |")

    # Data rows
    for row in report.metrics_table:
        cells = []
        for header in _METRIC_HEADERS:
            val = row.get(header, "")
            if isinstance(val, float):
                val = f"{val:.4f}"
            elif isinstance(val, bool):
                val = str(val)
            cells.append(str(val))
        lines.append("| " + " | ".join(cells) + " |")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def write_aggregate_report(
    aggregate_metrics: dict[str, Any],
    path: Path,
) -> None:
    """Write aggregate metrics as a markdown summary.

    Parameters
    ----------
    aggregate_metrics:
        Output of :func:`compute_metrics`.
    path:
        Output path for the markdown file.
    """
    lines: list[str] = []
    lines.append("# Aggregate Experiment Metrics\n")

    lines.append("## Summary Counts\n")
    lines.append(f"- Total runs: {aggregate_metrics.get('total_runs', 0)}")
    lines.append(f"- Total successes: {aggregate_metrics.get('total_successes', 0)}")
    lines.append(f"- Total first-pass: {aggregate_metrics.get('total_first_pass', 0)}")
    lines.append(f"- Total recovered: {aggregate_metrics.get('total_recovered', 0)}")
    lines.append(f"- Total had failure: {aggregate_metrics.get('total_had_failure', 0)}")

    lines.append("\n## Core Metrics\n")
    _add_metric_line(lines, "1. Final success rate", aggregate_metrics, "final_success_rate")
    _add_metric_line(lines, "2. First-pass success rate", aggregate_metrics, "first_pass_success_rate")
    _add_metric_line(lines, "3. Recovery after first failure", aggregate_metrics, "recovery_after_first_failure")
    _add_metric_line(lines, "4. Cost to success (mean tool calls)", aggregate_metrics, "cost_to_success")
    _add_metric_line(lines, "5. Wasted retry ratio", aggregate_metrics, "wasted_retry_ratio")
    _add_metric_line(lines, "6a. Token cost (mean)", aggregate_metrics, "token_cost_mean")
    _add_metric_line(lines, "6b. Token in (mean)", aggregate_metrics, "token_in_mean")
    _add_metric_line(lines, "6c. Token out (mean)", aggregate_metrics, "token_out_mean")
    _add_metric_line(lines, "7. Tool call count (mean)", aggregate_metrics, "tool_call_count_mean")
    _add_metric_line(lines, "8. Wall clock time (mean seconds)", aggregate_metrics, "wall_clock_time_mean")
    _add_metric_line(lines, "9. Valid probe rate (mean)", aggregate_metrics, "valid_probe_rate_mean")
    _add_metric_line(lines, "10. Noisy probe rate (mean)", aggregate_metrics, "noisy_probe_rate_mean")
    _add_metric_line(lines, "11. Entropy reduction (mean)", aggregate_metrics, "entropy_reduction_mean")
    _add_metric_line(lines, "12. Omitted belief precision (mean)", aggregate_metrics, "omitted_belief_precision")
    _add_metric_line(lines, "13. Omitted belief recall (mean)", aggregate_metrics, "omitted_belief_recall")
    _add_metric_line(lines, "14. Cascade failure rate (mean)", aggregate_metrics, "cascade_failure_rate_mean")
    _add_metric_line(lines, "15. Regression breakage rate (mean)", aggregate_metrics, "regression_breakage_rate_mean")
    _add_metric_line(lines, "16. Patch correctness", aggregate_metrics, "patch_correctness")

    lines.append("\n## BAGEL v2.1 Metrics\n")
    _add_metric_line(lines, "Topology-aware Interventional Feedback Shift (mean)", aggregate_metrics, "interventional_feedback_shift_mean")
    _add_metric_line(lines, "Feedback TVD (mean)", aggregate_metrics, "feedback_tvd_mean")
    _add_metric_line(lines, "Improve score (mean)", aggregate_metrics, "improve_score_mean")
    _add_metric_line(lines, "Attribution top-1 hit", aggregate_metrics, "attribution_top1_hit")
    _add_metric_line(lines, "Precision@1", aggregate_metrics, "precision_at_1")
    _add_metric_line(lines, "Recall@1", aggregate_metrics, "recall_at_1")
    _add_metric_line(lines, "Mean faulty rank", aggregate_metrics, "mean_faulty_rank")
    _add_metric_line(lines, "Valid revision rate (mean)", aggregate_metrics, "valid_revision_rate_mean")
    _add_metric_line(lines, "Fidelity pass rate (mean)", aggregate_metrics, "fidelity_pass_rate_mean")
    _add_metric_line(lines, "Improve positive rate (mean)", aggregate_metrics, "improve_positive_rate_mean")
    _add_metric_line(lines, "Unsafe revision rate (mean)", aggregate_metrics, "unsafe_revision_rate_mean")
    _add_metric_line(lines, "FIG overhead ratio (mean)", aggregate_metrics, "fig_overhead_ratio_mean")
    _add_metric_line(lines, "Active node count (mean)", aggregate_metrics, "active_node_count_mean")
    _add_metric_line(lines, "Frontier size (mean)", aggregate_metrics, "frontier_size_mean")
    _add_metric_line(lines, "Graph query latency (mean)", aggregate_metrics, "graph_query_latency_mean")
    _add_metric_line(lines, "Condensed active-graph nodes (mean)", aggregate_metrics, "condensed_nodes_mean")

    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _add_metric_line(
    lines: list[str], label: str, metrics: dict[str, Any], key: str
) -> None:
    val = metrics.get(key)
    if val is None:
        lines.append(f"- {label}: N/A")
    elif isinstance(val, float):
        lines.append(f"- {label}: {val:.4f}")
    else:
        lines.append(f"- {label}: {val}")
