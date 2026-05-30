#!/usr/bin/env python3
"""
BAGEL Baseline & Control Groups Batch Runner.
Executes actual baseline comparison runs (Vanilla, ReAct, Reflexion, Best-of-N)
under identical workspace, Docker environments, and sandbox parameters.
"""

import os
import sys
import json
import argparse
import logging
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[3]))
sys.path.append(str(Path(__file__).resolve().parents[3] / "baselines" / "swebench_scaffold" / "mini-swe-agent-repo" / "src"))

from minisweagent.environments import get_environment
from minisweagent.models import get_model
from minisweagent.run.benchmarks.swebench import get_swebench_docker_image_name

from baselines.swebench_scaffold.agent import VanillaMiniSWEAgent
from baselines.react_baseline.agent import ReActAgent
from baselines.reflexion_baseline.agent import ReflexionAgent
from baselines.best_of_n_baseline.sampler import BestOfNSampler

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("bagel.swebench.run_control_groups")

# Shared parameters — all baselines use the same limits
AGENT_CONFIG = {
    "system_template": "You are a software engineer resolver.",
    "instance_template": "Task problem statement:\n{{ task }}",
    "step_limit": 15,
    "cost_limit": 5.0,
}

MODEL_CONFIG_TEMPLATE = {
    "model_class": "litellm",
}


def _run_single_baseline(
    baseline_type: str,
    model,
    env,
    task: str,
    agent_config: dict,
) -> tuple[str, str, float]:
    """Run a single baseline and return (patch_text, exit_status, cost)."""
    try:
        if baseline_type == "vanilla":
            agent = VanillaMiniSWEAgent(model, env, **agent_config)
            agent.run(task=task)
            diff_res = env.execute({"command": "git diff"})
            return diff_res.get("output", ""), "completed", agent.cost

        elif baseline_type == "react":
            agent = ReActAgent(model, env, **agent_config)
            agent.run(task=task)
            diff_res = env.execute({"command": "git diff"})
            return diff_res.get("output", ""), "completed", agent.cost

        elif baseline_type == "reflexion":
            agent = ReflexionAgent(model, env, **agent_config)
            agent.run(task=task, max_attempts=3)
            diff_res = env.execute({"command": "git diff"})
            return diff_res.get("output", ""), "completed", agent.cost

        elif baseline_type == "best_of_n":
            sampler = BestOfNSampler(model, env, n=3)
            best_attempt = sampler.run_multi_attempts(
                task=task,
                agent_config=agent_config,
            )
            return best_attempt.get("patch", ""), "completed", best_attempt.get("cost", 0.0)

        else:
            return "", f"unknown_baseline:{baseline_type}", 0.0
    except Exception as e:
        return "", type(e).__name__, 0.0


def run_baseline_batch(
    instances_path: str,
    baseline_type: str,
    model_name: str,
    output_path: str,
) -> None:
    logger.info(f"Loading task instances from: {instances_path}")
    if not os.path.exists(instances_path):
        logger.error(f"Instances path {instances_path} does not exist!")
        sys.exit(1)

    with open(instances_path, "r") as f:
        instances = json.load(f)

    logger.info(f"Found {len(instances)} tasks to evaluate with baseline: {baseline_type}")
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)

    model_config = {**MODEL_CONFIG_TEMPLATE, "model_name": model_name}

    n_failures = 0

    for idx, inst in enumerate(instances):
        inst_id = inst.get("instance_id")
        logger.info(f"[{idx+1}/{len(instances)}] {baseline_type} on {inst_id}")

        image_name = get_swebench_docker_image_name(inst)
        env_config = {
            "environment_class": "docker",
            "image": image_name,
            "cwd": "/workspace",
        }

        exit_status = "unknown"
        patch_text = ""
        error_msg = ""
        cost = 0.0

        try:
            model = get_model(config=model_config)
            env = get_environment(env_config)

            patch_text, exit_status, cost = _run_single_baseline(
                baseline_type, model, env,
                inst.get("problem_statement", ""),
                AGENT_CONFIG,
            )

            try:
                env.cleanup()
            except Exception:
                pass

        except Exception as e:
            exit_status = type(e).__name__
            error_msg = str(e)
            n_failures += 1
            logger.error(f"Failed {inst_id} [{baseline_type}]: {e}")

        pred_line = {
            "instance_id": inst_id,
            "model_patch": patch_text,
            "model_name_or_path": f"{baseline_type}-{model_name}",
            "exit_status": exit_status,
            "cost": cost,
        }
        if error_msg:
            pred_line["error"] = error_msg[:500]

        with open(output_path, "a") as out_f:
            out_f.write(json.dumps(pred_line) + "\n")

        logger.info(f"  {inst_id}: status={exit_status}, cost=${cost:.4f}")

    logger.info(f"Batch complete: {len(instances)} tasks, {n_failures} failures.")


def main():
    parser = argparse.ArgumentParser(description="BAGEL Baseline Controller Runner")
    parser.add_argument("--instances", type=str, required=True)
    parser.add_argument("--baseline", type=str, choices=["vanilla", "react", "reflexion", "best_of_n"], required=True)
    parser.add_argument("--model", type=str, default="claude-3-5-sonnet")
    parser.add_argument("--output", type=str, default="experiments/swebench/predictions/baseline_predictions.jsonl")

    args = parser.parse_args()
    output_enriched = args.output.replace(".jsonl", f"_{args.baseline}.jsonl")
    run_baseline_batch(args.instances, args.baseline, args.model, output_enriched)


if __name__ == "__main__":
    main()
