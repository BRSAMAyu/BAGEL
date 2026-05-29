#!/usr/bin/env python3
"""Run SWE-bench Verified pilot experiment (22 tasks x 5 agents = 110 runs).

Uses real SWE-bench Verified tasks with actual GitHub repos and commits.
"""
import sys
from dotenv import load_dotenv
load_dotenv()

import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bagel.config.loader import load_config
from bagel.evaluation.runner import ExperimentRunner
from bagel.benchmarks.manifest import load_benchmark_suite


def main():
    config_path = ROOT / "configs" / "swebench_verified_executor.yaml"
    suite_path = ROOT / "configs" / "swebench_verified_pilot.yaml"
    output_dir = ROOT / "runs" / "swebench_verified_pilot"
    output_path = output_dir / "experiment_report.json"

    output_dir.mkdir(parents=True, exist_ok=True)

    print(f"Loading config from {config_path}")
    cfg = load_config(config_path)
    ec = cfg.models.get("executor")
    print(f"  executor: enabled={ec.enabled}, model={ec.model}, provider={ec.provider}")

    print(f"Loading benchmark suite from {suite_path}")
    tasks, agents, _ = load_benchmark_suite(suite_path)
    print(f"  {len(tasks)} tasks, {len(agents)} agents = {len(tasks)*len(agents)} runs")

    # Verify repos have needed commits
    import subprocess
    missing = []
    for t in tasks:
        if t.base_commit:
            repo = t.repo_path
            r = subprocess.run(
                ["git", "-C", str(ROOT / repo), "cat-file", "-t", t.base_commit],
                capture_output=True, text=True,
            )
            if r.returncode != 0:
                missing.append(t.task_id)
    if missing:
        print(f"\nWARNING: {len(missing)} tasks have missing commits:")
        for m in missing:
            print(f"  {m}")
        print("Skipping tasks with missing commits...")
        tasks = [t for t in tasks if t.task_id not in set(missing)]
        print(f"  Running {len(tasks)} tasks with available commits")

    print(f"\nOutput: {output_path}")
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

    # Print summary
    from collections import defaultdict
    by_agent = {}
    for r in report.results:
        kind = r.metrics.get("baseline_kind") or "bagel_full"
        bucket = by_agent.setdefault(kind, {"runs": 0, "success": 0, "tokens": 0, "cost": 0.0})
        bucket["runs"] += 1
        bucket["success"] += int(r.success)
        bucket["tokens"] += r.metrics.get("token_cost", 0)
        bucket["cost"] += r.metrics.get("model_cost_usd", 0.0)

    print(f"\n{'Agent':<30} {'Runs':>5} {'Pass':>5} {'Rate':>7} {'Tokens':>10} {'Cost':>10}")
    print("-" * 75)
    for kind, b in sorted(by_agent.items()):
        rate = b["success"] / b["runs"] if b["runs"] else 0
        print(f"{kind:<30} {b['runs']:>5} {b['success']:>5} {rate:>6.1%} {b['tokens']:>10,} {b['cost']:>9.4f}")

    print(f"\nReport saved to {output_path}")


if __name__ == "__main__":
    main()
