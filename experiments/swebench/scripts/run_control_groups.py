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
from typing import Any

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
        return [_normalize_instance(item) for item in data]
    if text.startswith("{"):
        data = json.loads(text)
        items = data.get("instances") or data.get("tasks")
        if not isinstance(items, list):
            raise ValueError(f"Expected JSON suite with tasks/instances in {instances_path}")
        return [_normalize_instance(item) for item in items]
    return [_normalize_instance(json.loads(line)) for line in text.splitlines() if line.strip()]


def _normalize_instance(item: dict[str, Any]) -> dict[str, Any]:
    """Normalize BAGEL task-suite rows into mini-SWE-agent SWE-bench rows."""
    inst = dict(item)
    metadata = inst.get("metadata") if isinstance(inst.get("metadata"), dict) else {}
    raw = metadata.get("raw") if isinstance(metadata.get("raw"), dict) else {}
    inst["instance_id"] = inst.get("instance_id") or inst.get("task_id") or raw.get("instance_id")
    inst["problem_statement"] = inst.get("problem_statement") or inst.get("description") or raw.get("problem_statement", "")
    inst["repo"] = inst.get("repo") or metadata.get("repo") or raw.get("repo")
    if raw.get("image_name") and not inst.get("image_name"):
        inst["image_name"] = raw["image_name"]
    if raw.get("docker_image") and not inst.get("docker_image"):
        inst["docker_image"] = raw["docker_image"]
    if not inst.get("instance_id"):
        raise ValueError(f"Instance missing instance_id/task_id: {item}")
    return inst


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
    *,
    append: bool = False,
) -> None:
    logger.info(f"Loading task instances from: {instances_path}")
    if not os.path.exists(instances_path):
        logger.error(f"Instances path {instances_path} does not exist!")
        sys.exit(1)

    instances = _load_instances(instances_path)

    logger.info(f"Found {len(instances)} tasks to evaluate with baseline: {baseline_type}")
    predictions_path, task_records_path, failures_path = _prepare_output_files(output_path, append)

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

        env = None
        try:
            model = get_model(config=model_config)
            env = get_environment(env_config)

            patch_text, exit_status, cost = _run_single_baseline(
                baseline_type, model, env,
                inst.get("problem_statement", ""),
                AGENT_CONFIG,
            )

        except Exception as e:
            exit_status = type(e).__name__
            error_msg = str(e)
            n_failures += 1
            logger.error(f"Failed {inst_id} [{baseline_type}]: {e}")
        finally:
            if env is not None:
                try:
                    env.cleanup()
                except Exception:
                    pass

        pred_line = {
            "instance_id": inst_id,
            "model_patch": patch_text,
            "model_name_or_path": f"{baseline_type}-{model_name}",
            "exit_status": exit_status,
            "cost": cost,
        }
        if error_msg:
            pred_line["error"] = error_msg[:500]

        task_record = {
            **pred_line,
            "agent": baseline_type,
            "image": image_name,
            "task_index": idx,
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
                    "agent": baseline_type,
                    "stage": "generation",
                    "exit_status": exit_status,
                    "error": error_msg[:2000],
                    "image": image_name,
                },
            )

        logger.info(f"  {inst_id}: status={exit_status}, cost=${cost:.4f}")

    logger.info(f"Batch complete: {len(instances)} tasks, {n_failures} failures.")


def main():
    parser = argparse.ArgumentParser(description="BAGEL Baseline Controller Runner")
    parser.add_argument("--instances", type=str, required=True)
    parser.add_argument("--baseline", type=str, choices=["vanilla", "react", "reflexion", "best_of_n"], required=True)
    parser.add_argument("--model", type=str, default="claude-3-5-sonnet")
    parser.add_argument("--output", type=str, default="experiments/swebench/predictions/baseline_predictions.jsonl")
    parser.add_argument("--append", action="store_true", help="Append to existing JSONL outputs instead of overwriting them")

    args = parser.parse_args()
    output_enriched = args.output.replace(".jsonl", f"_{args.baseline}.jsonl")
    run_baseline_batch(args.instances, args.baseline, args.model, output_enriched, append=args.append)


if __name__ == "__main__":
    main()
