#!/usr/bin/env python3
"""
Full SWE-agent Official Baseline Runner.

Uses the official mini-swe-agent SWE-bench runner directly,
providing the strongest vanilla baseline for comparison.
This delegates entirely to mini-swe-agent's own process_instance
for maximum fairness and reproducibility.
"""

import os
import sys
import json
import argparse
import logging
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[3]))
sys.path.append(
    str(
        Path(__file__).resolve().parents[3]
        / "baselines"
        / "swebench_scaffold"
        / "mini-swe-agent-repo"
        / "src"
    )
)

from minisweagent.run.benchmarks.swebench import (
    get_swebench_docker_image_name,
    get_sb_environment,
    filter_instances,
    update_preds_file,
)
from minisweagent.models import get_model
from minisweagent.agents.default import DefaultAgent

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("bagel.swebench.run_sweagent_official_baseline")

# Use the same limits as all other baselines for fairness
AGENT_KWARGS = {
    "system_template": "You are a software engineer resolver.",
    "instance_template": "Task problem statement:\n{{ task }}",
    "step_limit": 15,
    "cost_limit": 5.0,
}


def process_one_instance(instance: dict, config: dict, output_dir: Path) -> None:
    """Process a single SWE-bench instance using official mini-swe-agent DefaultAgent."""
    instance_id = instance["instance_id"]
    instance_dir = output_dir / instance_id
    instance_dir.mkdir(parents=True, exist_ok=True)

    exit_status = "unknown"
    result = ""
    error_msg = ""
    cost = 0.0

    try:
        model = get_model(config=config.get("model", {}))
        env = get_sb_environment(config, instance)
        agent = DefaultAgent(model, env, **config.get("agent", {}))
        info = agent.run(task=instance["problem_statement"])
        exit_status = info.get("exit_status", "completed")
        result = info.get("submission", "")
        cost = getattr(model, "_cost", 0.0)
        try:
            env.cleanup()
        except Exception:
            pass
    except Exception as e:
        exit_status = type(e).__name__
        error_msg = str(e)
        logger.error(f"Instance {instance_id} failed: {e}")

    # Write standard prediction
    pred = {
        "instance_id": instance_id,
        "model_name_or_path": config.get("model", {}).get("model_name", "unknown"),
        "model_patch": result,
        "exit_status": exit_status,
        "cost": cost,
    }
    if error_msg:
        pred["error"] = error_msg[:500]

    preds_path = output_dir / "preds.json"
    update_preds_file(preds_path, instance_id, pred.get("model_name_or_path", ""), result)

    # Also write our enriched JSONL for consistency
    enriched_path = output_dir / "predictions.jsonl"
    with open(enriched_path, "a") as f:
        f.write(json.dumps(pred) + "\n")

    logger.info(f"  {instance_id}: status={exit_status}, cost=${cost:.4f}")


def main():
    parser = argparse.ArgumentParser(description="Full SWE-agent Official Baseline Runner")
    parser.add_argument("--instances", type=str, required=True, help="Path to instances JSON file")
    parser.add_argument(
        "--model", type=str, default="claude-3-5-sonnet", help="Model name for litellm"
    )
    parser.add_argument(
        "--output",
        type=str,
        default="experiments/swebench/predictions/sweagent_official",
        help="Output directory",
    )
    parser.add_argument("--filter", type=str, default="", help="Regex filter for instance IDs")
    parser.add_argument("--slice", type=str, default="", help="Slice spec (e.g., 0:20)")
    args = parser.parse_args()

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)

    with open(args.instances, "r") as f:
        instances = json.load(f)

    if args.filter or args.slice:
        instances = filter_instances(
            instances, filter_spec=args.filter or ".*", slice_spec=args.slice
        )

    logger.info(f"Running official SWE-agent baseline on {len(instances)} instances.")

    config = {
        "model": {"model_class": "litellm", "model_name": args.model},
        "agent": AGENT_KWARGS,
        "environment": {"environment_class": "docker"},
    }

    for idx, inst in enumerate(instances):
        logger.info(f"[{idx + 1}/{len(instances)}] {inst['instance_id']}")
        process_one_instance(inst, config, output_dir)

    logger.info(f"Official baseline complete. Results in {output_dir}/")


if __name__ == "__main__":
    main()
