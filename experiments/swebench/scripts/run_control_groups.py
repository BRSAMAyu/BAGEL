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
import subprocess
from pathlib import Path

# Add workspace directories to path
sys.path.append(str(Path(__file__).resolve().parents[3]))
sys.path.append(str(Path(__file__).resolve().parents[3] / "baselines" / "swebench_scaffold" / "mini-swe-agent-repo" / "src"))

from minisweagent import Environment, Model
from minisweagent.environments import get_environment
from minisweagent.models import get_model

# Import actual baseline adapters
from baselines.swebench_scaffold.agent import VanillaMiniSWEAgent
from baselines.react_baseline.agent import ReActAgent
from baselines.reflexion_baseline.agent import ReflexionAgent
from baselines.best_of_n_baseline.sampler import BestOfNSampler

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("bagel.swebench.run_control_groups")

def run_baseline_batch(
    instances_path: str,
    baseline_type: str,
    model_name: str,
    output_path: str
) -> None:
    """Loads tasks and executes the selected control baseline under standard parameters."""
    logger.info(f"Loading task instances from: {instances_path}")
    if not os.path.exists(instances_path):
        logger.error(f"Instances path {instances_path} does not exist!")
        sys.exit(1)
        
    with open(instances_path, "r") as f:
        instances = json.load(f)
        
    logger.info(f"Found {len(instances)} tasks to evaluate.")
    Path(output_path).parent.mkdir(parents=True, exist_ok=True)
    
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
        logger.info(f"[{idx+1}/{len(instances)}] Running Baseline: {baseline_type} on Task: {inst_id}")
        
        env_config = {
            "environment_class": "docker",
            "image": f"swebench/swebench-eval-{inst.get('repo')}:latest",
            "cwd": "/workspace"
        }
        
        try:
            model = get_model(model_config)
            env = get_environment(env_config, default_type="docker")
            
            patch_text = ""
            
            # Execute standard baselines dynamically
            if baseline_type == "vanilla":
                agent = VanillaMiniSWEAgent(model, env, **agent_config)
                agent.run(task=inst.get("problem_statement", ""))
                diff_res = env.execute({"command": "git diff"})
                patch_text = diff_res.get("output", "")
                
            elif baseline_type == "react":
                agent = ReActAgent(model, env, **agent_config)
                agent.run(task=inst.get("problem_statement", ""))
                diff_res = env.execute({"command": "git diff"})
                patch_text = diff_res.get("output", "")
                
            elif baseline_type == "reflexion":
                agent = ReflexionAgent(model, env, **agent_config)
                agent.run_reflexion_pipeline(task=inst.get("problem_statement", ""))
                diff_res = env.execute({"command": "git diff"})
                patch_text = diff_res.get("output", "")
                
            elif baseline_type == "best_of_n":
                sampler = BestOfNSampler(model, env, n=3)
                best_attempt = sampler.run_multi_attempts(
                    task=inst.get("problem_statement", ""),
                    base_config={"agent": agent_config}
                )
                patch_text = best_attempt.get("patch", "")
                
            # Write prediction line
            pred_line = {
                "instance_id": inst_id,
                "model_patch": patch_text,
                "model_name_or_path": f"{baseline_type}-{model_name}"
            }
            
            with open(output_path, "a") as out_f:
                out_f.write(json.dumps(pred_line) + "\n")
                
            logger.info(f"Task {inst_id} completed. Prediction appended to {output_path}")
            env.cleanup()
            
        except Exception as e:
            logger.error(f"Failed evaluation on {inst_id} using baseline {baseline_type}: {e}")
            
    # Trigger standard harness run
    logger.info("Control batch completed. Spawning official Docker evaluation harness.")
    harness_cmd = [
        sys.executable, "-m", "swebench.harness.run_evaluation",
        "--predictions_path", output_path,
        "--swe_bench_tasks_path", "princeton-nlp/SWE-bench_Verified",
        "--log_level", "1",
        "--num_workers", "4"
    ]
    try:
        subprocess.run(harness_cmd, check=True)
        logger.info("Official harness evaluation successfully completed.")
    except Exception as harness_err:
        logger.error(f"Harness run failed: {harness_err}")

def main():
    parser = argparse.ArgumentParser(description="BAGEL Baseline Controller Runner")
    parser.add_argument("--instances", type=str, required=True)
    parser.add_argument("--baseline", type=str, choices=["vanilla", "react", "reflexion", "best_of_n"], required=True)
    parser.add_argument("--model", type=str, default="claude-3-5-sonnet")
    parser.add_argument("--output", type=str, default="experiments/swebench/predictions/baseline_predictions.jsonl")
    
    args = parser.parse_args()
    
    # Enrich output path with baseline name to avoid collisions
    output_enriched = args.output.replace(".jsonl", f"_{args.baseline}.jsonl")
    run_baseline_batch(args.instances, args.baseline, args.model, output_enriched)

if __name__ == "__main__":
    main()
