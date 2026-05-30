#!/usr/bin/env python3
"""
BAGEL Statistical Analysis & Significance Testing.
Loads predictions and verification results to compute rigorous academic statistics:
- Bootstrap 95% Confidence Intervals (CI)
- McNemar's Paired Exact Significance Test
- Paired Win/Loss/Tie Matrix
- Cohen's d Effect Size
"""

import json
import os
import argparse
import random
import numpy as np
import logging
from scipy.stats import mcnemar

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("bagel.swebench.analysis.statistical_test")

def load_resolved_map(results_path: str) -> dict:
    """Loads prediction results and maps instance_id to binary solved (1 or 0) state."""
    if not os.path.exists(results_path):
        logger.error(f"Results file {results_path} does not exist!")
        return {}
    solved_map = {}
    with open(results_path, 'r') as f:
        # Check if JSONL or regular JSON
        if results_path.endswith('.jsonl'):
            for line in f:
                data = json.loads(line)
                solved_map[data["instance_id"]] = 1 if data.get("resolved", False) else 0
        else:
            data = json.load(f)
            # Assume dict of inst_id -> info
            for k, v in data.items():
                solved_map[k] = 1 if v.get("resolved", False) else 0
    return solved_map

def compute_bootstrap_ci(data: list, iterations: int = 1000, ci: float = 95.0) -> tuple:
    """Computes Bootstrap Confidence Intervals using empirical percentile method."""
    samples = []
    n = len(data)
    for _ in range(iterations):
        resample = [random.choice(data) for _ in range(n)]
        samples.append(np.mean(resample))
    lower = np.percentile(samples, (100.0 - ci) / 2.0)
    upper = np.percentile(samples, 100.0 - (100.0 - ci) / 2.0)
    return np.mean(data), lower, upper

def run_significance_tests(bagel_path: str, baseline_path: str) -> None:
    """Performs paired comparisons and significance tests between BAGEL and control baseline."""
    bagel_results = load_resolved_map(bagel_path)
    baseline_results = load_resolved_map(baseline_path)
    
    common_keys = set(bagel_results.keys()) & set(baseline_results.keys())
    if not common_keys:
        logger.error("No overlapping instance_ids found between BAGEL and baseline results!")
        return
        
    logger.info(f"Analyzing {len(common_keys)} paired evaluation results...")
    
    bagel_list = [bagel_results[k] for k in common_keys]
    baseline_list = [baseline_results[k] for k in common_keys]
    
    # 1. Bootstrap CI
    bagel_mean, bagel_l, bagel_u = compute_bootstrap_ci(bagel_list)
    base_mean, base_l, base_u = compute_bootstrap_ci(baseline_list)
    
    logger.info(f"BAGEL Solve Rate: {bagel_mean:.2%} (95% CI: [{bagel_l:.2%}, {bagel_u:.2%}])")
    logger.info(f"Baseline Solve Rate: {base_mean:.2%} (95% CI: [{base_l:.2%}, {base_u:.2%}])")
    
    # 2. Contingency Table for McNemar's Test
    # a: Solved by both, b: Solved by BAGEL only, c: Solved by baseline only, d: Solved by neither
    a = sum(1 for k in common_keys if bagel_results[k] == 1 and baseline_results[k] == 1)
    b = sum(1 for k in common_keys if bagel_results[k] == 1 and baseline_results[k] == 0)
    c = sum(1 for k in common_keys if bagel_results[k] == 0 and baseline_results[k] == 1)
    d = sum(1 for k in common_keys if bagel_results[k] == 0 and baseline_results[k] == 0)
    
    logger.info(f"Paired Matrix - Both: {a}, BAGEL-only: {b}, Baseline-only: {c}, Neither: {d}")
    
    contingency = [[a, b], [c, d]]
    # McNemar's exact significance check
    m_res = mcnemar(contingency, exact=True)
    logger.info(f"McNemar's test exact p-value: {m_res.pvalue:.4f}")
    if m_res.pvalue < 0.05:
        logger.info("RESULT: Statistically Significant improvement (p < 0.05)!")
    else:
        logger.info("RESULT: Difference is not statistically significant at alpha = 0.05 level.")
        
    # 3. Cohen's d Effect Size
    diff_scores = [bagel_results[k] - baseline_results[k] for k in common_keys]
    mean_diff = np.mean(diff_scores)
    std_diff = np.std(diff_scores, ddof=1)
    cohens_d = mean_diff / std_diff if std_diff > 0 else 0.0
    logger.info(f"Cohen's d effect size: {cohens_d:.4f}")

def main():
    parser = argparse.ArgumentParser(description="BAGEL Statistical Analysis Suite")
    parser.add_argument("--bagel", type=str, required=True, help="Path to BAGEL evaluation resolved JSON")
    parser.add_argument("--baseline", type=str, required=True, help="Path to Baseline evaluation resolved JSON")
    
    args = parser.parse_args()
    run_significance_tests(args.bagel, args.baseline)

if __name__ == "__main__":
    main()
