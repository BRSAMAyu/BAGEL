#!/usr/bin/env python3
"""
BAGEL SWE-agent Batch Pipeline Runner.
Orchestrates standard, real-world evaluation runs on SWE-bench using official
Docker sandboxes, minisweagent environment loaders, and real LLM queries.
"""

import os
import sys
import json
import argparse
import logging
import subprocess
from pathlib import Path

# Add workspace directories to path
sys.path.append(str(Path(__file__).resolve().parents[3]))
sys.path.append(str(Path(__file__).resolve().parents[3] / "baselines" / "swebench_scaffold" / "mini-swe-agent-repo" / "src"))

from minisweagent.environments import get_environment
from minisweagent.models import get_model
from minisweagent.run.benchmarks.swebench import get_swebench_docker_image_name
from baselines.swebench_scaffold.bagel_agent import BAGELAgent

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("bagel.swebench.run_sweagent_pipeline")

def run_evaluation(instances_path: str, model_name: str, config_path: str, output_path: str) -> None:
    """
    Executes actual evaluations on SWE-bench Verified/Lite instances.
    """
    logger.info(f"Loading task instances from: {instances_path}")
    if not os.path.exists(instances_path):
        logger.error(f"Instances path {instances_path} does not exist!")
        sys.exit(1)
        
    with open(instances_path, "r") as f:
        instances = json.load(f)
        
    logger.info(f"Found {len(instances)} tasks to evaluate.")
    
    # Ensure outputs directory exists
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    
    # Standard minisweagent configuration
    agent_config = {
        "system_template": "You are a software engineer resolver.",
        "instance_template": "Task problem statement:\n{{ task }}",
        "step_limit": 15,
        "cost_limit": 5.0
    }
    
    model_config = {
        "model_class": "litellm",
        "model_name": model_name
    }
    
    for idx, inst in enumerate(instances):
        inst_id = inst.get("instance_id")
        logger.info(f"[{idx+1}/{len(instances)}] Launching SUT sandbox for task: {inst_id}")

        # Use official Docker image resolver for correct per-instance images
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
        tokens = 0

        try:
            # 1. Initialize real model and sandboxed environment
            model = get_model(config=model_config)
            env = get_environment(env_config)

            # 2. Run real BAGEL Agent
            agent = BAGELAgent(model, env, **agent_config)
            result = agent.run(task=inst.get("problem_statement", ""))
            exit_status = result.get("exit_status", "completed")

            # 3. Extract standard unified git diff patch
            diff_res = env.execute({"command": "git diff"})
            patch_text = diff_res.get("output", "")

            # Collect cost/token stats from model
            cost = getattr(model, "_cost", 0.0)
            tokens = getattr(model, "_n_calls", 0)

            # Cleanup sandbox
            try:
                env.cleanup()
            except Exception:
                pass

        except Exception as e:
            exit_status = type(e).__name__
            error_msg = str(e)
            logger.error(f"Failed task evaluation on {inst_id}: {e}")

        # 4. Append standard JSONL output — always write, even on failure
        pred_line = {
            "instance_id": inst_id,
            "model_patch": patch_text,
            "model_name_or_path": f"bagel-{model_name}",
            "exit_status": exit_status,
            "cost": cost,
            "tokens": tokens,
        }
        if error_msg:
            pred_line["error"] = error_msg[:500]

        with open(output_path, "a") as out_f:
            out_f.write(json.dumps(pred_line) + "\n")

        logger.info(f"Task {inst_id}: status={exit_status}, cost=${cost:.4f}")
            
    # 5. Programmatically trigger the official Docker harness evaluation
    logger.info("Batch execution completed. Spawning official Docker evaluation harness.")
    harness_cmd = [
        sys.executable, "-m", "swebench.harness.run_evaluation",
        "--predictions_path", output_path,
        "--swe_bench_tasks_path", "princeton-nlp/SWE-bench_Verified",
        "--log_level", "1",
        "--num_workers", "4"
    ]
    try:
        subprocess.run(harness_cmd, check=True)
        logger.info("Official SWE-bench evaluation harness successfully processed.")
    except Exception as harness_err:
        logger.error(f"Failed to spawn evaluation harness: {harness_err}")

def main():
    parser = argparse.ArgumentParser(description="BAGEL Official Pipeline Runner")
    parser.add_argument("--instances", type=str, required=True)
    parser.add_argument("--model", type=str, default="claude-3-5-sonnet")
    parser.add_argument("--config", type=str, default="configs/profiles/profile_research.yaml")
    parser.add_argument("--output", type=str, default="experiments/swebench/predictions/bagel_predictions.jsonl")
    
    args = parser.parse_args()
    run_evaluation(args.instances, args.model, args.config, args.output)

if __name__ == "__main__":
    main()
