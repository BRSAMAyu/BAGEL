#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from bagel.benchmarks.manifest import load_benchmark_suite
from bagel.evaluation.external_cli import ExternalCLIRunner, load_external_cli_agents


def main() -> None:
    parser = argparse.ArgumentParser(description="Run real external CLI black-box benchmark baselines.")
    parser.add_argument("--suite", type=Path, required=True)
    parser.add_argument("--agents", type=Path, default=Path("configs/external_cli_agents.yaml"))
    parser.add_argument("--output", type=Path, default=Path("runs/external_cli_report.json"))
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--disk-limit-mb", type=int, default=20_000)
    args = parser.parse_args()

    tasks, _, _ = load_benchmark_suite(args.suite)
    agents = load_external_cli_agents(args.agents)
    report = ExternalCLIRunner(disk_limit_mb=args.disk_limit_mb).run_suite(
        suite_id=args.suite.stem,
        tasks=tasks,
        agents=agents,
        output_path=args.output,
        limit=args.limit,
    )
    print(json.dumps({"output": str(args.output), "results": len(report.results), "agents": list(report.agent_versions)}, indent=2))


if __name__ == "__main__":
    main()
