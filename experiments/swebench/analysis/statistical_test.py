#!/usr/bin/env python3
"""BAGEL Statistical Analysis & Significance Testing.

Loads prediction results and computes:
- Bootstrap 95% Confidence Intervals
- McNemar exact paired significance test (manual implementation)
- Paired Win/Loss/Tie matrix
- Cohen's d effect size
"""
import json
import os
import argparse
import random
import math
import logging
from collections import Counter

import numpy as np

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("bagel.swebench.analysis.statistical_test")


def load_resolved_map(results_path: str) -> dict:
    """Load instance_id -> resolved (1/0) mapping from JSONL or JSON."""
    if not os.path.exists(results_path):
        logger.error(f"Results file not found: {results_path}")
        return {}
    solved = {}
    with open(results_path, "r") as f:
        if results_path.endswith(".jsonl"):
            for line in f:
                line = line.strip()
                if not line:
                    continue
                data = json.loads(line)
                solved[data["instance_id"]] = 1 if data.get("resolved", False) else 0
        else:
            data = json.load(f)
            if isinstance(data, dict):
                for k, v in data.items():
                    solved[k] = 1 if v.get("resolved", False) else 0
            elif isinstance(data, list):
                for item in data:
                    solved[item["instance_id"]] = 1 if item.get("resolved", False) else 0
    return solved


def bootstrap_ci(data: list, n_bootstrap: int = 1000, ci: float = 95.0, seed: int = 42) -> tuple:
    """Compute Bootstrap confidence interval for the mean."""
    rng = random.Random(seed)
    samples = []
    n = len(data)
    for _ in range(n_bootstrap):
        resample = rng.choices(data, k=n)
        samples.append(np.mean(resample))
    lower = np.percentile(samples, (100.0 - ci) / 2.0)
    upper = np.percentile(samples, 100.0 - (100.0 - ci) / 2.0)
    return float(np.mean(data)), float(lower), float(upper)


def mcnemar_exact(b: int, c: int) -> float:
    """McNemar exact test (binomial).

    b = BAGEL resolved, baseline not resolved
    c = baseline resolved, BAGEL not resolved

    Returns two-sided p-value.
    """
    from math import comb

    n = b + c
    if n == 0:
        return 1.0
    # Two-sided exact binomial test with p=0.5
    p_value = 0.0
    for k in range(n + 1):
        prob = comb(n, k) * (0.5 ** n)
        if prob <= comb(n, min(b, c)) * (0.5 ** n):
            p_value += prob
    return min(p_value, 1.0)


def cohens_d(group1: list, group2: list) -> float:
    """Compute Cohen's d effect size."""
    n1, n2 = len(group1), len(group2)
    if n1 == 0 or n2 == 0:
        return 0.0
    mean1, mean2 = np.mean(group1), np.mean(group2)
    var1, var2 = np.var(group1, ddof=1), np.var(group2, ddof=1)
    pooled_std = math.sqrt(((n1 - 1) * var1 + (n2 - 1) * var2) / (n1 + n2 - 2))
    if pooled_std == 0:
        return 0.0
    return float((mean1 - mean2) / pooled_std)


def run_significance_tests(bagel_path: str, baseline_path: str) -> dict:
    """Run all statistical tests and return results dict."""
    bagel = load_resolved_map(bagel_path)
    baseline = load_resolved_map(baseline_path)

    common = sorted(set(bagel.keys()) & set(baseline.keys()))
    if not common:
        logger.error("No overlapping instance_ids between BAGEL and baseline!")
        return {}

    logger.info(f"Analyzing {len(common)} paired results.")

    bagel_vals = [bagel[k] for k in common]
    base_vals = [baseline[k] for k in common]

    # Bootstrap CI
    b_mean, b_lo, b_hi = bootstrap_ci(bagel_vals)
    r_mean, r_lo, r_hi = bootstrap_ci(base_vals)
    logger.info(f"BAGEL:     {b_mean:.1%} (95% CI: [{b_lo:.1%}, {b_hi:.1%}])")
    logger.info(f"Baseline:  {r_mean:.1%} (95% CI: [{r_lo:.1%}, {r_hi:.1%}])")

    # Paired contingency table
    both = sum(1 for k in common if bagel[k] == 1 and baseline[k] == 1)
    b_only = sum(1 for k in common if bagel[k] == 1 and baseline[k] == 0)
    r_only = sum(1 for k in common if bagel[k] == 0 and baseline[k] == 1)
    neither = sum(1 for k in common if bagel[k] == 0 and baseline[k] == 0)
    logger.info(f"Both: {both} | BAGEL-only: {b_only} | Baseline-only: {r_only} | Neither: {neither}")

    # McNemar exact test
    p_val = mcnemar_exact(b_only, r_only)
    sig = p_val < 0.05
    logger.info(f"McNemar exact p={p_val:.4f} {'*SIGNIFICANT*' if sig else '(not significant)'}")

    # Cohen's d
    d = cohens_d(bagel_vals, base_vals)
    logger.info(f"Cohen's d = {d:.4f}")

    return {
        "n_tasks": len(common),
        "bagel_mean": b_mean,
        "bagel_ci": [b_lo, b_hi],
        "baseline_mean": r_mean,
        "baseline_ci": [r_lo, r_hi],
        "paired": {"both": both, "bagel_only": b_only, "baseline_only": r_only, "neither": neither},
        "mcnemar_p": p_val,
        "significant_005": sig,
        "cohens_d": d,
    }


def main():
    parser = argparse.ArgumentParser(description="BAGEL Statistical Analysis")
    parser.add_argument("--bagel", required=True, help="BAGEL resolved results (JSONL)")
    parser.add_argument("--baseline", required=True, help="Baseline resolved results (JSONL)")
    args = parser.parse_args()

    results = run_significance_tests(args.bagel, args.baseline)
    if results:
        print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
