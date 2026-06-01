#!/usr/bin/env python3
"""Run BAGEL-on-mini-SWE-agent on SWE-bench-Live tasks.

This entrypoint intentionally uses mini-SWE-agent's official SWE-bench prompt,
Docker environment, and patch submission protocol. It avoids the older BAGEL
single-pass baseline path so Live runs do not receive target-file hints derived
from gold patches.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from experiments.swebench.scripts.run_sweagent_pipeline import run_evaluation


def main() -> None:
    parser = argparse.ArgumentParser(description="BAGEL mini-SWE SWE-bench-Live runner")
    parser.add_argument(
        "--instances",
        type=str,
        default=str(ROOT / "benchmarks" / "swebench_live" / "official_tasks.jsonl"),
        help="SWE-bench-Live JSONL instances with docker_image fields",
    )
    parser.add_argument(
        "--output",
        type=str,
        default=str(ROOT / "runs" / "swebench_live_glm" / "predictions.jsonl"),
    )
    parser.add_argument("--model", type=str, default="openai/glm-5.1")
    parser.add_argument(
        "--model-api-base",
        type=str,
        default="https://open.bigmodel.cn/api/coding/paas/v4",
    )
    parser.add_argument("--model-api-key-env", type=str, default="GLM_API_KEY")
    parser.add_argument("--workers", type=int, default=4, help="Concurrent generation workers")
    parser.add_argument("--step-limit", type=int, default=250)
    parser.add_argument("--cost-limit", type=float, default=5.0)
    parser.add_argument("--wall-time-limit-seconds", type=int, default=0)
    parser.add_argument("--skip-harness", action="store_true", help="Only generate patches")
    parser.add_argument("--append", action="store_true", help="Resume from existing prediction JSONL")
    parser.add_argument("--redo-existing", action="store_true")
    parser.add_argument("--save-trajectories", action="store_true", help="Persist full per-step trajectories")
    parser.add_argument("--skip-docker-check", action="store_true", help="Only for non-Docker dry-runs")
    parser.add_argument(
        "--tasks-path",
        type=str,
        default="SWE-bench/SWE-bench_Live",
        help="Dataset/path passed to the official SWE-bench harness",
    )
    parser.add_argument("--num-workers", type=int, default=4, help="Harness worker count")
    args = parser.parse_args()

    run_evaluation(
        args.instances,
        args.model,
        "swebench.yaml",
        args.output,
        append=args.append,
        skip_harness=args.skip_harness,
        tasks_path=args.tasks_path,
        num_workers=args.num_workers,
        redo_existing=args.redo_existing,
        model_class="litellm",
        model_api_base=args.model_api_base,
        model_api_key_env=args.model_api_key_env,
        cost_tracking="ignore_errors",
        environment_class="docker",
        step_limit=args.step_limit,
        cost_limit=args.cost_limit,
        wall_time_limit_seconds=args.wall_time_limit_seconds,
        workers=args.workers,
        save_trajectories=args.save_trajectories,
        skip_docker_check=args.skip_docker_check,
    )


if __name__ == "__main__":
    main()
