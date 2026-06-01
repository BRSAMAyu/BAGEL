#!/usr/bin/env python3
"""Run SWE-bench Verified pilot experiment using MiniMax API.

20 tasks x 6 agents = 120 runs total.
Uses checkpointing so we can resume if interrupted.
"""
import sys
import os
import json
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
os.environ["PYTHONUNBUFFERED"] = "1"

from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from pathlib import Path
from bagel.config.loader import load_config
from bagel.benchmarks.manifest import load_benchmark_suite
from bagel.evaluation.runner import ExperimentRunner


def main():
    config_path = Path("configs/swebench_verified_executor.yaml")
    suite_path = Path("configs/swebench_verified_pilot.yaml")
    output_dir = Path("runs/minimax_swebench_verified_pilot")
    output_path = output_dir / "experiment_report.json"

    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"=== SWE-bench Verified Pilot Experiment ===")
    print(f"Config: {config_path}")
    print(f"Suite:  {suite_path}")
    print(f"Output: {output_path}")
    print()

    # Load config
    cfg = load_config(config_path)
    ec = cfg.models.get("executor")
    print(f"Model: {ec.model} via {ec.provider}")
    print(f"  base_url: {ec.base_url}")
    print(f"  enabled:  {ec.enabled}")
    print()

    # Load suite
    tasks, agents, _ = load_benchmark_suite(suite_path)
    total = len(tasks) * len(agents)
    print(f"Tasks:  {len(tasks)}")
    print(f"Agents: {len(agents)} ({[a.kind for a in agents]})")
    print(f"Total runs: {total}")
    print()

    # Check repo commits
    import subprocess
    missing = []
    for t in tasks:
        if t.base_commit:
            r = subprocess.run(
                ["git", "-C", str(ROOT / t.repo_path), "cat-file", "-t", t.base_commit],
                capture_output=True, text=True,
            )
            if r.returncode != 0:
                missing.append(t.task_id)
    if missing:
        print(f"WARNING: {len(missing)} tasks with missing commits (skipping):")
        for m in missing:
            print(f"  {m}")
        tasks = [t for t in tasks if t.task_id not in set(missing)]
        print(f"Running {len(tasks)} tasks with available commits")
        total = len(tasks) * len(agents)
        print(f"Adjusted total runs: {total}")
    print()

    # Run experiment
    runner = ExperimentRunner(cfg)
    start = time.time()

    try:
        report = runner.run_suite(tasks, agents, output_path)
    except KeyboardInterrupt:
        print("\nInterrupted! Check checkpoint for partial results.")
        sys.exit(1)

    elapsed = time.time() - start
    mins, secs = divmod(int(elapsed), 60)

    print(f"\n{'='*80}")
    print(f"Experiment completed in {mins}m {secs}s")
    print(f"Total results: {len(report.results)}")
    print()

    # Summary table
    from collections import defaultdict
    by_agent = {}
    for r in report.results:
        kind = r.metrics.get("baseline_kind") or "bagel_full"
        bucket = by_agent.setdefault(kind, {"runs": 0, "success": 0, "tokens": 0, "cost": 0.0})
        bucket["runs"] += 1
        bucket["success"] += int(r.success)
        bucket["tokens"] += r.metrics.get("token_cost", 0)
        bucket["cost"] += r.metrics.get("model_cost_usd", 0.0)

    print(f"{'Agent':<30} {'Runs':>5} {'Pass':>5} {'Rate':>7} {'Tokens':>10} {'Cost':>10}")
    print("-" * 75)
    total_success = 0
    total_runs = 0
    for kind, b in sorted(by_agent.items()):
        rate = b["success"] / b["runs"] if b["runs"] else 0
        total_success += b["success"]
        total_runs += b["runs"]
        print(f"{kind:<30} {b['runs']:>5} {b['success']:>5} {rate:>6.1%} {b['tokens']:>10,} {b['cost']:>9.4f}")
    print("-" * 75)
    overall_rate = total_success / total_runs if total_runs else 0
    print(f"{'OVERALL':<30} {total_runs:>5} {total_success:>5} {overall_rate:>6.1%}")
    print()
    print(f"Report saved to {output_path}")
    print(f"{'='*80}")


if __name__ == "__main__":
    main()
