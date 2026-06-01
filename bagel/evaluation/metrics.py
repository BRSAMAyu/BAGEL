from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from bagel.schemas.task import TaskResult


# ---------------------------------------------------------------------------
# Metric computation: single run
# ---------------------------------------------------------------------------

def compute_single_run_metrics(run_dir: Path) -> dict[str, Any]:
    """Compute metrics for a single run from its artifacts on disk.

    Reads ``metrics.json`` and ``final.patch`` from the run directory and
    derives the full set of evaluation metrics.

    Parameters
    ----------
    run_dir:
        Path to the run directory (e.g. ``runs/run_xxx/``).

    Returns
    -------
    dict with all 16+ metric keys.
    """
    metrics_path = run_dir / "metrics.json"
    if metrics_path.exists():
        with open(metrics_path, encoding="utf-8") as f:
            stored = json.load(f)
    else:
        stored = {}

    patch_path = run_dir / "final.patch"
    patch_text = ""
    if patch_path.exists():
        patch_text = patch_path.read_text(encoding="utf-8")

    # Build the complete metric set from stored values and derived values.
    result: dict[str, Any] = {
        "final_success_rate": stored.get("final_success_rate", 0.0),
        "first_pass_success_rate": stored.get("first_pass_success_rate", 0.0),
        "recovery_after_first_failure": stored.get("recovery_after_first_failure", False),
        "cost_to_success": stored.get("cost_to_success"),
        "wasted_retry_ratio": stored.get("wasted_retry_ratio", 0.0),
        "token_cost": stored.get("token_cost", 0),
        "token_in": stored.get("token_in", 0),
        "token_out": stored.get("token_out", 0),
        "tool_call_count": stored.get("tool_call_count", 0),
        "wall_clock_time": stored.get("wall_clock_time", 0.0),
        "valid_probe_rate": stored.get("valid_probe_rate", 0.0),
        "noisy_probe_rate": stored.get("noisy_probe_rate", 0.0),
        "probe_proposed_count": stored.get("probe_proposed_count", 0),
        "probe_sanity_accepted_count": stored.get("probe_sanity_accepted_count", 0),
        "probe_rejected_count": stored.get("probe_rejected_count", 0),
        "probe_executed_count": stored.get("probe_executed_count", 0),
        "probe_valid_count": stored.get("probe_valid_count", 0),
        "probe_noisy_count": stored.get("probe_noisy_count", 0),
        "entropy_reduction": stored.get("entropy_reduction", 0.0),
        "omitted_belief_precision": stored.get("omitted_belief_precision"),
        "omitted_belief_recall": stored.get("omitted_belief_recall"),
        "cascade_failure_rate": stored.get("cascade_failure_rate", 0.0),
        "regression_breakage_rate": stored.get("regression_breakage_rate", 0.0),
        "patch_correctness": stored.get("patch_correctness", False),
        "baseline_kind": stored.get("baseline_kind"),
        "iterations": stored.get("iterations", 0),
        "model_cost_usd": stored.get("model_cost_usd", 0.0),
        "patch_size_bytes": len(patch_text.encode("utf-8")),
        "had_first_failure": stored.get("had_first_failure", False),
        "interventional_feedback_shift": stored.get("interventional_feedback_shift", 0.0),
        "feedback_tvd": stored.get("feedback_tvd", 0.0),
        "improve_score": stored.get("improve_score", 0.0),
        "attribution_top1_hit": stored.get("attribution_top1_hit"),
        "precision_at_1": stored.get("precision_at_1"),
        "recall_at_1": stored.get("recall_at_1"),
        "mean_faulty_rank": stored.get("mean_faulty_rank"),
        "valid_revision_rate": stored.get("valid_revision_rate", 0.0),
        "fidelity_pass_rate": stored.get("fidelity_pass_rate", 0.0),
        "improve_positive_rate": stored.get("improve_positive_rate", 0.0),
        "unsafe_revision_rate": stored.get("unsafe_revision_rate", 0.0),
        "fig_overhead_ratio": stored.get("fig_overhead_ratio", 0.0),
        "active_node_count": stored.get("active_node_count", 0),
        "frontier_size": stored.get("frontier_size", 0),
        "graph_query_latency": stored.get("graph_query_latency", 0.0),
        "condensed_nodes": stored.get("condensed_nodes", 0),
        "model_capability_suspected": stored.get("model_capability_suspected", False),
        "exit_reason": stored.get("exit_reason"),
        "patch_applies_cleanly": stored.get("patch_applies_cleanly", False),
        "patch_target_tests_pass": stored.get("patch_target_tests_pass", False),
        "patch_no_forbidden_files": stored.get("patch_no_forbidden_files", True),
        "patch_syntax_only": stored.get("patch_syntax_only", False),
        "patch_import_only": stored.get("patch_import_only", False),
        "patch_doc_or_comment_only": stored.get("patch_doc_or_comment_only", False),
        "patch_minimality_score": stored.get("patch_minimality_score", 1.0),
        "patch_semantic_guard_pass": stored.get("patch_semantic_guard_pass", True),
        "attribution_success": stored.get("attribution_top1_hit"),
        "revision_success": stored.get("valid_revision_rate", 0.0),
        "repair_success": 1.0 if stored.get("patch_correctness", False) else 0.0,
    }

    # Derive patch complexity from diff hunks.
    if patch_text:
        hunk_count = patch_text.count("@@") // 2
        result["patch_hunk_count"] = hunk_count
        files_changed = set()
        for line in patch_text.splitlines():
            if line.startswith("--- a/") or line.startswith("+++ b/"):
                files_changed.add(line.split("/", 1)[-1] if "/" in line else line)
        result["patch_files_changed"] = len(files_changed)
    else:
        result["patch_hunk_count"] = 0
        result["patch_files_changed"] = 0

    return result


# ---------------------------------------------------------------------------
# Metric computation: aggregate across runs
# ---------------------------------------------------------------------------

def compute_metrics(results: list[TaskResult]) -> dict[str, float]:
    """Compute all required aggregate metrics from a list of task results.

    Returns a flat dictionary with the following keys (all floats 0-1 where
    applicable):

    1. final_success_rate
    2. first_pass_success_rate
    3. recovery_after_first_failure
    4. cost_to_success (mean tool_call_count among successes)
    5. wasted_retry_ratio
    6. token_cost (mean total tokens)
    7. tool_call_count (mean)
    8. wall_clock_time (mean seconds)
    9. valid_probe_rate
    10. noisy_probe_rate
    11. entropy_reduction
    12. omitted_belief_precision (if data available)
    13. omitted_belief_recall (if data available)
    14. cascade_failure_rate
    15. regression_breakage_rate
    16. patch_correctness
    """
    total = len(results)
    if total == 0:
        return _empty_aggregate_metrics()

    # Count successes
    successes = sum(1 for r in results if r.success)

    # First-pass success: succeeded on the very first attempt (no iteration)
    first_pass = sum(
        1 for r in results
        if r.metrics.get("first_pass_success_rate", 0.0) == 1.0
    )

    # Recovery: tasks that had a failure but eventually succeeded
    had_failure = [
        r for r in results
        if r.metrics.get("had_first_failure", False)
        or (not r.metrics.get("first_pass_success_rate") and r.success)
    ]
    recovered = sum(1 for r in had_failure if r.success)

    # Cost to success: mean tool_call_count among successes
    success_costs = [
        r.metrics.get("tool_call_count", 0)
        for r in results
        if r.success
    ]
    cost_to_success = (
        sum(success_costs) / len(success_costs) if success_costs else 0.0
    )

    # Wasted retry ratio: (total_attempts - successes) / total_attempts
    total_iterations = sum(r.metrics.get("iterations", 1) for r in results)
    wasted_retry_ratio = (
        max(0, total_iterations - successes) / max(1, total_iterations)
    )

    # Token cost
    token_costs = [r.metrics.get("token_cost", 0) for r in results]
    mean_token_cost = sum(token_costs) / total

    # Token in/out
    token_in_list = [r.metrics.get("token_in", 0) for r in results]
    token_out_list = [r.metrics.get("token_out", 0) for r in results]

    # Tool call count
    tool_calls = [r.metrics.get("tool_call_count", 0) for r in results]
    mean_tool_calls = sum(tool_calls) / total

    # Wall clock time
    wall_times = [r.metrics.get("wall_clock_time", 0.0) for r in results]
    mean_wall_time = sum(wall_times) / total

    # Probe rates (only meaningful for BAGEL and ablation runs)
    probe_rates = [
        r.metrics.get("valid_probe_rate", 0.0)
        for r in results
        if r.metrics.get("valid_probe_rate") is not None
    ]
    mean_valid_probe_rate = sum(probe_rates) / len(probe_rates) if probe_rates else 0.0

    noisy_rates = [
        r.metrics.get("noisy_probe_rate", 0.0)
        for r in results
        if r.metrics.get("noisy_probe_rate") is not None
    ]
    mean_noisy_probe_rate = sum(noisy_rates) / len(noisy_rates) if noisy_rates else 0.0
    probe_count_keys = [
        "probe_proposed_count",
        "probe_sanity_accepted_count",
        "probe_rejected_count",
        "probe_executed_count",
        "probe_valid_count",
        "probe_noisy_count",
    ]
    probe_count_means = {
        f"{key}_mean": sum(float(r.metrics.get(key, 0) or 0) for r in results) / total
        for key in probe_count_keys
    }

    # Entropy reduction
    entropy_vals = [
        r.metrics.get("entropy_reduction", 0.0)
        for r in results
        if r.metrics.get("entropy_reduction") is not None
    ]
    mean_entropy_reduction = sum(entropy_vals) / len(entropy_vals) if entropy_vals else 0.0
    ifs_vals = [r.metrics.get("interventional_feedback_shift", 0.0) for r in results]
    tvd_vals = [r.metrics.get("feedback_tvd", 0.0) for r in results]
    condensed_vals = [r.metrics.get("condensed_nodes", 0) for r in results]
    improve_vals = [r.metrics.get("improve_score", 0.0) for r in results]
    top1_vals = [r.metrics.get("attribution_top1_hit") for r in results if r.metrics.get("attribution_top1_hit") is not None]
    p1_vals = [r.metrics.get("precision_at_1") for r in results if r.metrics.get("precision_at_1") is not None]
    r1_vals = [r.metrics.get("recall_at_1") for r in results if r.metrics.get("recall_at_1") is not None]
    rank_vals = [r.metrics.get("mean_faulty_rank") for r in results if r.metrics.get("mean_faulty_rank") is not None]
    revision_vals = [r.metrics.get("valid_revision_rate", 0.0) for r in results]
    fidelity_vals = [r.metrics.get("fidelity_pass_rate", 0.0) for r in results]
    improve_positive_vals = [r.metrics.get("improve_positive_rate", 0.0) for r in results]
    unsafe_revision_vals = [r.metrics.get("unsafe_revision_rate", 0.0) for r in results]
    fig_overhead_vals = [r.metrics.get("fig_overhead_ratio", 0.0) for r in results]
    active_node_vals = [r.metrics.get("active_node_count", 0) for r in results]
    frontier_vals = [r.metrics.get("frontier_size", 0) for r in results]
    graph_latency_vals = [r.metrics.get("graph_query_latency", 0.0) for r in results]

    # Omitted belief precision/recall (if data available)
    omitted_prec = [
        r.metrics.get("omitted_belief_precision")
        for r in results
        if r.metrics.get("omitted_belief_precision") is not None
    ]
    omitted_rec = [
        r.metrics.get("omitted_belief_recall")
        for r in results
        if r.metrics.get("omitted_belief_recall") is not None
    ]
    mean_omitted_precision = sum(omitted_prec) / len(omitted_prec) if omitted_prec else None
    mean_omitted_recall = sum(omitted_rec) / len(omitted_rec) if omitted_rec else None

    # Cascade failure rate
    cascade_vals = [r.metrics.get("cascade_failure_rate", 0.0) for r in results]
    mean_cascade = sum(cascade_vals) / total

    # Regression breakage rate: among successes, how many introduced regressions
    regression_vals = [r.metrics.get("regression_breakage_rate", 0.0) for r in results]
    mean_regression = sum(regression_vals) / total

    # Patch correctness
    patch_correct = sum(1 for r in results if r.metrics.get("patch_correctness", r.success))
    patch_correctness_rate = patch_correct / total
    attribution_success_vals = [
        r.metrics.get("attribution_top1_hit")
        for r in results
        if r.metrics.get("attribution_top1_hit") is not None
    ]
    revision_success_vals = [r.metrics.get("valid_revision_rate", 0.0) for r in results]
    repair_success_vals = [1.0 if r.metrics.get("patch_correctness", r.success) else 0.0 for r in results]

    return {
        "final_success_rate": successes / total,
        "first_pass_success_rate": first_pass / total,
        "recovery_after_first_failure": recovered / max(1, len(had_failure)),
        "cost_to_success": cost_to_success,
        "wasted_retry_ratio": wasted_retry_ratio,
        "token_cost_mean": mean_token_cost,
        "token_in_mean": sum(token_in_list) / total,
        "token_out_mean": sum(token_out_list) / total,
        "tool_call_count_mean": mean_tool_calls,
        "wall_clock_time_mean": mean_wall_time,
        "valid_probe_rate_mean": mean_valid_probe_rate,
        "noisy_probe_rate_mean": mean_noisy_probe_rate,
        **probe_count_means,
        "entropy_reduction_mean": mean_entropy_reduction,
        "interventional_feedback_shift_mean": sum(ifs_vals) / total,
        "feedback_tvd_mean": sum(tvd_vals) / total,
        "improve_score_mean": sum(improve_vals) / total,
        "attribution_top1_hit": sum(top1_vals) / len(top1_vals) if top1_vals else None,
        "precision_at_1": sum(p1_vals) / len(p1_vals) if p1_vals else None,
        "recall_at_1": sum(r1_vals) / len(r1_vals) if r1_vals else None,
        "mean_faulty_rank": sum(rank_vals) / len(rank_vals) if rank_vals else None,
        "valid_revision_rate_mean": sum(revision_vals) / total,
        "fidelity_pass_rate_mean": sum(fidelity_vals) / total,
        "improve_positive_rate_mean": sum(improve_positive_vals) / total,
        "unsafe_revision_rate_mean": sum(unsafe_revision_vals) / total,
        "fig_overhead_ratio_mean": sum(fig_overhead_vals) / total,
        "active_node_count_mean": sum(active_node_vals) / total,
        "frontier_size_mean": sum(frontier_vals) / total,
        "graph_query_latency_mean": sum(graph_latency_vals) / total,
        "condensed_nodes_mean": sum(condensed_vals) / total,
        "omitted_belief_precision": mean_omitted_precision,
        "omitted_belief_recall": mean_omitted_recall,
        "cascade_failure_rate_mean": mean_cascade,
        "regression_breakage_rate_mean": mean_regression,
        "patch_correctness": patch_correctness_rate,
        "attribution_success_rate": sum(attribution_success_vals) / len(attribution_success_vals) if attribution_success_vals else None,
        "revision_success_rate": sum(revision_success_vals) / total,
        "repair_success_rate": sum(repair_success_vals) / total,
        "layered_success": {
            "attribution": sum(attribution_success_vals) / len(attribution_success_vals) if attribution_success_vals else None,
            "revision": sum(revision_success_vals) / total,
            "repair": sum(repair_success_vals) / total,
        },
        "total_runs": total,
        "total_successes": successes,
        "total_first_pass": first_pass,
        "total_recovered": recovered,
        "total_had_failure": len(had_failure),
    }


# ---------------------------------------------------------------------------
# summarize_results: per-row table for ExperimentReport
# ---------------------------------------------------------------------------

def summarize_results(results: list[TaskResult]) -> list[dict]:
    """Produce a comprehensive per-run metrics table for ExperimentReport.

    Each row contains all 16 metrics for a single run, plus identifying
    information (run_id, task_id, success).
    """
    rows: list[dict] = []
    for result in results:
        rows.append(
            {
                # Identity
                "run_id": result.run_id,
                "task_id": result.task_id,
                "success": result.success,
                "baseline_kind": result.metrics.get("baseline_kind", ""),
                # Core metrics (1-16)
                "final_success_rate": result.metrics.get("final_success_rate", 1.0 if result.success else 0.0),
                "first_pass_success_rate": result.metrics.get("first_pass_success_rate", 0.0),
                "recovery_after_first_failure": result.metrics.get("recovery_after_first_failure", False),
                "cost_to_success": result.metrics.get("cost_to_success"),
                "wasted_retry_ratio": result.metrics.get("wasted_retry_ratio", 0.0),
                "token_cost": result.metrics.get("token_cost", 0),
                "token_in": result.metrics.get("token_in", 0),
                "token_out": result.metrics.get("token_out", 0),
                "tool_call_count": result.metrics.get("tool_call_count", 0),
                "wall_clock_time": result.metrics.get("wall_clock_time", 0.0),
                "valid_probe_rate": result.metrics.get("valid_probe_rate", 0.0),
                "noisy_probe_rate": result.metrics.get("noisy_probe_rate", 0.0),
                "probe_proposed_count": result.metrics.get("probe_proposed_count", 0),
                "probe_sanity_accepted_count": result.metrics.get("probe_sanity_accepted_count", 0),
                "probe_rejected_count": result.metrics.get("probe_rejected_count", 0),
                "probe_executed_count": result.metrics.get("probe_executed_count", 0),
                "probe_valid_count": result.metrics.get("probe_valid_count", 0),
                "probe_noisy_count": result.metrics.get("probe_noisy_count", 0),
                "entropy_reduction": result.metrics.get("entropy_reduction", 0.0),
                "omitted_belief_precision": result.metrics.get("omitted_belief_precision"),
                "omitted_belief_recall": result.metrics.get("omitted_belief_recall"),
                "cascade_failure_rate": result.metrics.get("cascade_failure_rate", 0.0),
                "regression_breakage_rate": result.metrics.get("regression_breakage_rate", 0.0),
                "patch_correctness": result.metrics.get("patch_correctness", result.success),
                "attribution_success": result.metrics.get("attribution_top1_hit"),
                "revision_success": result.metrics.get("valid_revision_rate", 0.0),
                "repair_success": 1.0 if result.metrics.get("patch_correctness", result.success) else 0.0,
                # Supplementary
                "model_cost_usd": result.metrics.get("model_cost_usd", 0.0),
                "iterations": result.metrics.get("iterations", 0),
                "had_first_failure": result.metrics.get("had_first_failure", False),
                "interventional_feedback_shift": result.metrics.get("interventional_feedback_shift", 0.0),
                "feedback_tvd": result.metrics.get("feedback_tvd", 0.0),
                "improve_score": result.metrics.get("improve_score", 0.0),
                "attribution_top1_hit": result.metrics.get("attribution_top1_hit"),
                "precision_at_1": result.metrics.get("precision_at_1"),
                "recall_at_1": result.metrics.get("recall_at_1"),
                "mean_faulty_rank": result.metrics.get("mean_faulty_rank"),
                "valid_revision_rate": result.metrics.get("valid_revision_rate", 0.0),
                "fidelity_pass_rate": result.metrics.get("fidelity_pass_rate", 0.0),
                "improve_positive_rate": result.metrics.get("improve_positive_rate", 0.0),
                "unsafe_revision_rate": result.metrics.get("unsafe_revision_rate", 0.0),
                "fig_overhead_ratio": result.metrics.get("fig_overhead_ratio", 0.0),
                "active_node_count": result.metrics.get("active_node_count", 0),
                "frontier_size": result.metrics.get("frontier_size", 0),
                "graph_query_latency": result.metrics.get("graph_query_latency", 0.0),
                "condensed_nodes": result.metrics.get("condensed_nodes", 0),
            }
        )
    return rows


# ---------------------------------------------------------------------------
# Same-budget enforcement
# ---------------------------------------------------------------------------

class SameBudgetEnforcer:
    """Enforces same-budget comparison between baselines and BAGEL.

    All agents must run under the same constraints:
    - same base model
    - same token budget
    - same time budget
    - same tool budget
    - same repo state
    - same tests

    Usage::

        enforcer = SameBudgetEnforcer(
            token_budget=200000,
            time_budget_seconds=3600,
            tool_budget=50,
        )
        compliance = enforcer.check_compliance(result)
        if not all(compliance.values()):
            ...  # flag the run
    """

    def __init__(
        self,
        token_budget: int = 200000,
        time_budget_seconds: int = 3600,
        tool_budget: int = 50,
    ) -> None:
        self.token_budget = token_budget
        self.time_budget_seconds = time_budget_seconds
        self.tool_budget = tool_budget

    def check_compliance(self, result: TaskResult) -> dict[str, bool]:
        """Check whether a single TaskResult stayed within budget.

        Returns a dict of compliance flags.
        """
        total_tokens = result.metrics.get("token_cost", 0)
        wall_time = result.metrics.get("wall_clock_time", 0.0)
        tool_calls = result.metrics.get("tool_call_count", 0)

        return {
            "within_token_budget": total_tokens <= self.token_budget,
            "within_time_budget": wall_time <= self.time_budget_seconds,
            "within_tool_budget": tool_calls <= self.tool_budget,
            "budget_compliant": (
                total_tokens <= self.token_budget
                and wall_time <= self.time_budget_seconds
                and tool_calls <= self.tool_budget
            ),
        }

    def check_compliance_all(
        self, results: list[TaskResult]
    ) -> list[dict[str, bool]]:
        """Check compliance for a batch of results."""
        return [self.check_compliance(r) for r in results]

    def filter_compliant(
        self, results: list[TaskResult]
    ) -> list[TaskResult]:
        """Return only results that are fully budget-compliant."""
        return [
            r for r in results
            if self.check_compliance(r).get("budget_compliant", False)
        ]

    def compliance_report(
        self, results: list[TaskResult]
    ) -> dict[str, Any]:
        """Produce a summary of budget compliance across all results.

        Returns aggregate statistics on how many runs were compliant and
        where violations occurred.
        """
        checks = self.check_compliance_all(results)
        total = len(checks)
        if total == 0:
            return {"total": 0, "compliant": 0, "compliance_rate": 0.0, "violations": {}}

        compliant = sum(1 for c in checks if c.get("budget_compliant", False))
        token_violations = sum(1 for c in checks if not c.get("within_token_budget", True))
        time_violations = sum(1 for c in checks if not c.get("within_time_budget", True))
        tool_violations = sum(1 for c in checks if not c.get("within_tool_budget", True))

        # Compute mean overruns for violations
        token_overruns = [
            r.metrics.get("token_cost", 0) - self.token_budget
            for r, c in zip(results, checks)
            if not c.get("within_token_budget", True)
        ]
        time_overruns = [
            r.metrics.get("wall_clock_time", 0.0) - self.time_budget_seconds
            for r, c in zip(results, checks)
            if not c.get("within_time_budget", True)
        ]
        tool_overruns = [
            r.metrics.get("tool_call_count", 0) - self.tool_budget
            for r, c in zip(results, checks)
            if not c.get("within_tool_budget", True)
        ]

        return {
            "total": total,
            "compliant": compliant,
            "compliance_rate": compliant / total,
            "violations": {
                "token": {
                    "count": token_violations,
                    "mean_overrun_tokens": (
                        sum(token_overruns) / len(token_overruns) if token_overruns else 0.0
                    ),
                },
                "time": {
                    "count": time_violations,
                    "mean_overrun_seconds": (
                        sum(time_overruns) / len(time_overruns) if time_overruns else 0.0
                    ),
                },
                "tool": {
                    "count": tool_violations,
                    "mean_overrun_calls": (
                        sum(tool_overruns) / len(tool_overruns) if tool_overruns else 0.0
                    ),
                },
            },
            "budgets": {
                "token_budget": self.token_budget,
                "time_budget_seconds": self.time_budget_seconds,
                "tool_budget": self.tool_budget,
            },
        }


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _empty_aggregate_metrics() -> dict[str, float]:
    """Return a zeroed-out aggregate metrics dict."""
    return {
        "final_success_rate": 0.0,
        "first_pass_success_rate": 0.0,
        "recovery_after_first_failure": 0.0,
        "cost_to_success": 0.0,
        "wasted_retry_ratio": 0.0,
        "token_cost_mean": 0.0,
        "token_in_mean": 0.0,
        "token_out_mean": 0.0,
        "tool_call_count_mean": 0.0,
        "wall_clock_time_mean": 0.0,
        "valid_probe_rate_mean": 0.0,
        "noisy_probe_rate_mean": 0.0,
        "probe_proposed_count_mean": 0.0,
        "probe_sanity_accepted_count_mean": 0.0,
        "probe_rejected_count_mean": 0.0,
        "probe_executed_count_mean": 0.0,
        "probe_valid_count_mean": 0.0,
        "probe_noisy_count_mean": 0.0,
        "entropy_reduction_mean": 0.0,
        "interventional_feedback_shift_mean": 0.0,
        "feedback_tvd_mean": 0.0,
        "improve_score_mean": 0.0,
        "attribution_top1_hit": None,
        "precision_at_1": None,
        "recall_at_1": None,
        "mean_faulty_rank": None,
        "valid_revision_rate_mean": 0.0,
        "fidelity_pass_rate_mean": 0.0,
        "improve_positive_rate_mean": 0.0,
        "unsafe_revision_rate_mean": 0.0,
        "fig_overhead_ratio_mean": 0.0,
        "active_node_count_mean": 0.0,
        "frontier_size_mean": 0.0,
        "graph_query_latency_mean": 0.0,
        "condensed_nodes_mean": 0.0,
        "omitted_belief_precision": None,
        "omitted_belief_recall": None,
        "cascade_failure_rate_mean": 0.0,
        "regression_breakage_rate_mean": 0.0,
        "patch_correctness": 0.0,
        "attribution_success_rate": None,
        "revision_success_rate": 0.0,
        "repair_success_rate": 0.0,
        "layered_success": {"attribution": None, "revision": 0.0, "repair": 0.0},
        "total_runs": 0,
        "total_successes": 0,
        "total_first_pass": 0,
        "total_recovered": 0,
        "total_had_failure": 0,
    }
