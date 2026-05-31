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
from typing import Any

# Add workspace directories to path
sys.path.append(str(Path(__file__).resolve().parents[3]))
sys.path.append(str(Path(__file__).resolve().parents[3] / "baselines" / "swebench_scaffold" / "mini-swe-agent-repo" / "src"))

from minisweagent.environments import get_environment
from minisweagent.models import get_model
from minisweagent.run.benchmarks.swebench import get_swebench_docker_image_name
from baselines.swebench_scaffold.bagel_agent import BAGELAgent

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("bagel.swebench.run_sweagent_pipeline")


def _load_instances(instances_path: str) -> list[dict[str, Any]]:
    """Load SWE-bench instances from JSON array or JSONL."""
    path = Path(instances_path)
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    if text.startswith("["):
        data = json.loads(text)
        if not isinstance(data, list):
            raise ValueError(f"Expected JSON list in {instances_path}")
        return data
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def _append_jsonl(path: Path, record: dict[str, Any]) -> None:
    with path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record, sort_keys=True) + "\n")


def _prepare_output_files(output_path: str, append: bool) -> tuple[Path, Path, Path]:
    predictions_path = Path(output_path)
    predictions_path.parent.mkdir(parents=True, exist_ok=True)
    task_records_path = predictions_path.with_name(predictions_path.stem + "_task_records.jsonl")
    failures_path = predictions_path.with_name(predictions_path.stem + "_failures.jsonl")
    if not append:
        for path in (predictions_path, task_records_path, failures_path):
            path.write_text("", encoding="utf-8")
    return predictions_path, task_records_path, failures_path


def run_evaluation(
    instances_path: str,
    model_name: str,
    config_path: str,
    output_path: str,
    *,
    append: bool = False,
    skip_harness: bool = False,
    tasks_path: str = "princeton-nlp/SWE-bench_Verified",
    num_workers: int = 4,
) -> None:
    """
    Executes actual evaluations on SWE-bench Verified/Lite instances.
    """
    logger.info(f"Loading task instances from: {instances_path}")
    if not os.path.exists(instances_path):
        logger.error(f"Instances path {instances_path} does not exist!")
        sys.exit(1)
        
    instances = _load_instances(instances_path)
        
    logger.info(f"Found {len(instances)} tasks to evaluate.")
    
    predictions_path, task_records_path, failures_path = _prepare_output_files(output_path, append)
    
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

        env = None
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

            # Collect cost/token stats from agent
            cost = agent.cost
            tokens = agent.n_calls

        except Exception as e:
            exit_status = type(e).__name__
            error_msg = str(e)
            logger.error(f"Failed task evaluation on {inst_id}: {e}")
        finally:
            if env is not None:
                try:
                    env.cleanup()
                except Exception:
                    pass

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

        task_record = {
            **pred_line,
            "agent": "bagel-mini-sweagent",
            "image": image_name,
            "task_index": idx,
            "config_path": config_path,
            "problem_statement_chars": len(inst.get("problem_statement", "")),
            "patch_chars": len(patch_text),
        }

        _append_jsonl(predictions_path, pred_line)
        _append_jsonl(task_records_path, task_record)
        if error_msg:
            _append_jsonl(
                failures_path,
                {
                    "instance_id": inst_id,
                    "stage": "generation",
                    "exit_status": exit_status,
                    "error": error_msg[:2000],
                    "image": image_name,
                },
            )

        logger.info(f"Task {inst_id}: status={exit_status}, cost=${cost:.4f}")
            
    # 5. Programmatically trigger the official Docker harness evaluation
    if skip_harness:
        logger.info("Skipping official SWE-bench evaluation harness as requested.")
        return
    logger.info("Batch execution completed. Spawning official Docker evaluation harness.")
    harness_cmd = [
        sys.executable, "-m", "swebench.harness.run_evaluation",
        "--predictions_path", str(predictions_path),
        "--swe_bench_tasks_path", tasks_path,
        "--log_level", "1",
        "--num_workers", str(num_workers),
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
    parser.add_argument("--append", action="store_true", help="Append to existing JSONL outputs instead of overwriting them")
    parser.add_argument("--skip-harness", action="store_true", help="Only generate predictions; do not invoke SWE-bench harness")
    parser.add_argument("--tasks-path", type=str, default="princeton-nlp/SWE-bench_Verified", help="Dataset/path passed to the official harness")
    parser.add_argument("--num-workers", type=int, default=4, help="Official harness worker count")
    
    args = parser.parse_args()
    run_evaluation(
        args.instances,
        args.model,
        args.config,
        args.output,
        append=args.append,
        skip_harness=args.skip_harness,
        tasks_path=args.tasks_path,
        num_workers=args.num_workers,
    )

if __name__ == "__main__":
    main()
