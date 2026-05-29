#!/usr/bin/env python3
"""Post-experiment statistical analysis for paper-ready results.

Reads an experiment_report.json and produces:
1. Per-agent summary table with bootstrap CIs
2. Pairwise ablation analysis (each ablation vs bagel_full)
3. McNemar tests with Bonferroni correction
4. Cohen's d effect sizes
5. Paper-ready LaTeX/Markdown tables
"""
import json
import sys
from pathlib import Path
from collections import defaultdict

# Add project root to path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bagel.evaluation.statistics import bootstrap_ci, mcnemar_test, cohens_d


def load_report(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def analyze(report_path: Path) -> None:
    report = load_report(report_path)
    results = report.get("results", [])
    if not results:
        print("No results found in report.")
        return

    print(f"Loaded {len(results)} results from {report_path}")

    # Group by agent
    by_agent: dict[str, list] = defaultdict(list)
    for r in results:
        kind = r.get("metrics", {}).get("baseline_kind", "bagel_full")
        by_agent[kind].append(r)

    # ── Table 1: Per-agent summary ──
    print("\n## Table 1: Per-Agent Resolution Rate\n")
    print(f"| {'Agent':<25} | {'Runs':>5} | {'Pass':>5} | {'Rate':>7} | {'95% CI':>20} | {'Mean Tokens':>12} | {'Mean Cost':>10} | {'Mean Time':>10} |")
    print("| " + " | ".join(["---"] * 8) + " |")

    for kind in sorted(by_agent.keys()):
        runs = by_agent[kind]
        n = len(runs)
        successes = sum(1 for r in runs if r.get("success"))
        rate = successes / n if n else 0
        values = [1.0 if r.get("success") else 0.0 for r in runs]
        low, high = bootstrap_ci(values, n_bootstrap=10000)
        tokens = [r.get("metrics", {}).get("token_cost", 0) for r in runs]
        cost = [r.get("metrics", {}).get("model_cost_usd", 0.0) for r in runs]
        time_s = [r.get("metrics", {}).get("wall_clock_time", 0.0) for r in runs]
        mean_tokens = sum(tokens) / n if n else 0
        mean_cost = sum(cost) / n if n else 0
        mean_time = sum(time_s) / n if n else 0
        print(f"| {kind:<25} | {n:>5} | {successes:>5} | {rate:>6.1%} | [{low:.1%}, {high:.1%}] | {mean_tokens:>12,.0f} | ${mean_cost:>9.4f} | {mean_time:>9.1f}s |")

    # ── Table 2: Ablation analysis ──
    print("\n## Table 2: Ablation Analysis (vs bagel_full)\n")
    bagel_runs = by_agent.get("bagel_full", [])
    if not bagel_runs:
        print("No bagel_full results found. Skipping ablation analysis.")
        return

    bagel_by_task = {r["task_id"]: r.get("success", False) for r in bagel_runs}
    n_comparisons = len([k for k in by_agent if k != "bagel_full"])
    bonferroni_alpha = 0.05 / max(1, n_comparisons)

    print(f"Bonferroni-corrected alpha: {bonferroni_alpha:.4f} ({n_comparisons} comparisons)")
    print()
    print(f"| {'Ablation':<25} | {'Rate':>7} | {'Δ Rate':>8} | {'Cohen d':>8} | {'McNemar χ²':>10} | {'p-value':>10} | {'Sig':>5} | {'W/L/T':>8} |")
    print("| " + " | ".join(["---"] * 8) + " |")

    bagel_rate = sum(1 for r in bagel_runs if r.get("success")) / len(bagel_runs)

    for kind in sorted(by_agent.keys()):
        if kind == "bagel_full":
            continue
        runs = by_agent[kind]
        n = len(runs)
        rate = sum(1 for r in runs if r.get("success")) / n if n else 0
        delta = rate - bagel_rate

        # Paired McNemar test
        pairs = []
        wins = losses = ties = 0
        for r in runs:
            tid = r["task_id"]
            if tid in bagel_by_task:
                b_suc = bagel_by_task[tid]
                a_suc = r.get("success", False)
                pairs.append((b_suc, a_suc))
                if b_suc and not a_suc:
                    wins += 1
                elif not b_suc and a_suc:
                    losses += 1
                else:
                    ties += 1

        chi2, p_val = mcnemar_test(pairs) if pairs else (0.0, 1.0)

        # Cohen's d
        bagel_vals = [1.0 if bagel_by_task.get(r["task_id"], False) else 0.0 for r in runs]
        ablation_vals = [1.0 if r.get("success") else 0.0 for r in runs]
        d = cohens_d(bagel_vals, ablation_vals)

        sig = "*" if p_val < bonferroni_alpha else ""
        print(f"| {kind:<25} | {rate:>6.1%} | {delta:>+7.1%} | {d:>8.3f} | {chi2:>10.3f} | {p_val:>10.4f} | {sig:>5} | {wins}/{losses}/{ties:>2} |")

    # ── Table 3: Recovery analysis ──
    print("\n## Table 3: Recovery After First Failure\n")
    print(f"| {'Agent':<25} | {'Had Failure':>12} | {'Recovered':>10} | {'Recovery Rate':>14} |")
    print("| " + " | ".join(["---"] * 4) + " |")

    for kind in sorted(by_agent.keys()):
        runs = by_agent[kind]
        had_fail = [r for r in runs if r.get("metrics", {}).get("had_first_failure")]
        recovered = sum(1 for r in had_fail if r.get("success"))
        recovery_rate = recovered / len(had_fail) if had_fail else 0.0
        print(f"| {kind:<25} | {len(had_fail):>12} | {recovered:>10} | {recovery_rate:>13.1%} |")

    # ── Table 4: Efficiency ──
    print("\n## Table 4: Efficiency Metrics\n")
    print(f"| {'Agent':<25} | {'Mean Iter':>10} | {'Mean Tools':>11} | {'Mean Tokens':>12} | {'Mean Time':>10} | {'Cost/Success':>13} |")
    print("| " + " | ".join(["---"] * 6) + " |")

    for kind in sorted(by_agent.keys()):
        runs = by_agent[kind]
        n = len(runs)
        mean_iter = sum(r.get("metrics", {}).get("iterations", 0) for r in runs) / n
        mean_tools = sum(r.get("metrics", {}).get("tool_call_count", 0) for r in runs) / n
        mean_tokens = sum(r.get("metrics", {}).get("token_cost", 0) for r in runs) / n
        mean_time = sum(r.get("metrics", {}).get("wall_clock_time", 0.0) for r in runs) / n
        success_costs = [r.get("metrics", {}).get("tool_call_count", 0) for r in runs if r.get("success")]
        cost_per = sum(success_costs) / len(success_costs) if success_costs else float("nan")
        print(f"| {kind:<25} | {mean_iter:>10.1f} | {mean_tools:>11.1f} | {mean_tokens:>12,.0f} | {mean_time:>9.1f}s | {cost_per:>13.1f} |")

    print(f"\n---\nAnalysis complete. Results from {report_path}")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        path = Path(sys.argv[1])
    else:
        # Default: Phase 2 report
        path = ROOT / "runs" / "phase2_minimax_mechanism_dev_v2_core" / "experiment_report.json"
    analyze(path)
