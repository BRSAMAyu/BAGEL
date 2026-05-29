#!/usr/bin/env python3
"""Phase 2: Real LLM mechanism_dev_v2_core experiments (168 runs).

Runs 24 tasks x 7 agents with MiniMax-M2.7.
Output: runs/phase2_minimax_mechanism_dev_v2_core/experiment_report.json
"""
import sys
import os

# Load .env before anything else
from dotenv import load_dotenv
load_dotenv()

import time
import json
from pathlib import Path

# Ensure project root is on path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bagel.config.loader import load_config
from bagel.evaluation.runner import ExperimentRunner
from bagel.benchmarks.manifest import load_benchmark_suite


def main():
    config_path = ROOT / "configs" / "minimax_executor.yaml"
    suite_path = ROOT / "configs" / "mechanism_dev_v2_core.yaml"
    output_dir = ROOT / "runs" / "phase2_minimax_mechanism_dev_v2_core"
    output_path = output_dir / "experiment_report.json"

    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading config from {config_path}")
    cfg = load_config(config_path)
    ec = cfg.models.get("executor")
    print(f"  executor: enabled={ec.enabled}, model={ec.model}, provider={ec.provider}")

    print(f"Loading benchmark suite from {suite_path}")
    tasks, agents, _ = load_benchmark_suite(suite_path)
    print(f"  {len(tasks)} tasks, {len(agents)} agents = {len(tasks)*len(agents)} runs")

    print(f"Output: {output_path}")
    print()

    runner = ExperimentRunner(cfg)

    start = time.time()
    try:
        report = runner.run_suite(tasks, agents, output_path)
    except KeyboardInterrupt:
        print("\nInterrupted! Check checkpoint file for partial results.")
        sys.exit(1)

    elapsed = time.time() - start
    mins, secs = divmod(int(elapsed), 60)

    print(f"\nExperiment completed in {mins}m {secs}s")
    print(f"Total results: {len(report.results)}")

    # Print summary table
    by_agent = {}
    for r in report.results:
        kind = r.metrics.get("baseline_kind") or "bagel_full"
        bucket = by_agent.setdefault(kind, {"runs": 0, "success": 0, "tokens": 0, "cost": 0.0, "time": 0.0})
        bucket["runs"] += 1
        bucket["success"] += int(r.success)
        bucket["tokens"] += r.metrics.get("token_cost", 0)
        bucket["cost"] += r.metrics.get("model_cost_usd", 0.0)
        bucket["time"] += r.metrics.get("wall_clock_time", 0.0)

    print(f"\n{'Agent':<25} {'Runs':>5} {'Pass':>5} {'Rate':>7} {'Tokens':>10} {'Cost':>10} {'Time':>8}")
    print("-" * 75)
    for kind, b in sorted(by_agent.items()):
        rate = b["success"] / b["runs"] if b["runs"] else 0
        print(f"{kind:<25} {b['runs']:>5} {b['success']:>5} {rate:>6.1%} {b['tokens']:>10,} {b['cost']:>9.4f} {b['time']:>7.0f}s")

    print(f"\nReport saved to {output_path}")


if __name__ == "__main__":
    main()
