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
import threading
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
from minisweagent.config import get_config_from_spec
from minisweagent.utils.serialize import recursive_merge
from experiments.swebench.scripts.storage_guard import check_docker_ready, check_storage_budget

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("bagel.swebench.run_sweagent_official_baseline")

DEFAULT_CONFIG_SPEC = "swebench.yaml"
_ENRICHED_LOCK = threading.Lock()


def _load_dotenv_if_present() -> None:
    """Load local .env values without printing secret material."""
    env_path = Path(__file__).resolve().parents[3] / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def load_instances(path: Path) -> list[dict]:
    """Load JSON list, JSONL, or BAGEL suite objects with a tasks list."""
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    if text.startswith("["):
        data = json.loads(text)
        if not isinstance(data, list):
            raise ValueError(f"Expected JSON list in {path}")
        return [_normalize_instance(item) for item in data]
    lines = [l for l in text.splitlines() if l.strip()]
    # Single JSON object (suite or single instance)
    if len(lines) == 1:
        data = json.loads(lines[0])
        if isinstance(data, list):
            return [_normalize_instance(item) for item in data]
        items = data.get("instances") or data.get("tasks")
        if isinstance(items, list):
            return [_normalize_instance(item) for item in items]
        return [_normalize_instance(data)]
    # JSONL: one JSON object per line
    return [_normalize_instance(json.loads(line)) for line in lines]


def _normalize_instance(item: dict) -> dict:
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


def process_one_instance(instance: dict, config: dict, output_dir: Path, *, save_trajectories: bool, workers: int) -> None:
    """Process a single SWE-bench instance using official mini-swe-agent DefaultAgent."""
    instance_id = instance["instance_id"]
    instance_dir = output_dir / instance_id
    instance_dir.mkdir(parents=True, exist_ok=True)
    check_storage_budget(output_dir, workers=workers)

    exit_status = "unknown"
    result = ""
    error_msg = ""
    cost = 0.0

    try:
        instance_config = recursive_merge(config, {"agent": {"output_path": None}})
        if save_trajectories:
            instance_config = recursive_merge(
                instance_config,
                {"agent": {"output_path": str(instance_dir / f"{instance_id}.traj.json")}},
            )
        model = get_model(config=instance_config.get("model", {}))
        env = get_sb_environment(instance_config, instance)
        agent = DefaultAgent(model, env, **instance_config.get("agent", {}))
        info = agent.run(task=instance["problem_statement"])
        exit_status = info.get("exit_status", "completed")
        result = info.get("submission", "")
        cost = agent.cost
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
    with _ENRICHED_LOCK:
        with open(enriched_path, "a") as f:
            f.write(json.dumps(pred) + "\n")

    logger.info(f"  {instance_id}: status={exit_status}, cost=${cost:.4f}")


def build_config(
    *,
    config_spec: str,
    model_name: str,
    model_class: str,
    model_api_base: str,
    model_api_key_env: str,
    cost_tracking: str,
    environment_class: str,
    step_limit: int,
    cost_limit: float,
    wall_time_limit_seconds: int,
) -> dict:
    base = get_config_from_spec(config_spec)
    model_config = {
        "model_class": model_class,
        "model_name": model_name,
        "cost_tracking": cost_tracking,
    }
    model_kwargs = {}
    if model_api_base:
        model_kwargs["api_base"] = model_api_base
    if model_api_key_env:
        _load_dotenv_if_present()
        api_key = os.environ.get(model_api_key_env)
        if not api_key:
            raise RuntimeError(f"Missing API key environment variable: {model_api_key_env}")
        model_kwargs["api_key"] = api_key
    if model_kwargs:
        model_config["model_kwargs"] = model_kwargs

    return recursive_merge(
        base,
        {
            "model": model_config,
            "environment": {"environment_class": environment_class},
            "agent": {
                "step_limit": step_limit,
                "cost_limit": cost_limit,
                "wall_time_limit_seconds": wall_time_limit_seconds,
            },
        },
    )


def main():
    parser = argparse.ArgumentParser(description="Full SWE-agent Official Baseline Runner")
    parser.add_argument("--instances", type=str, required=True, help="Path to instances JSON file")
    parser.add_argument(
        "--model", type=str, default="claude-3-5-sonnet", help="Model name for litellm"
    )
    parser.add_argument("--config", type=str, default=DEFAULT_CONFIG_SPEC, help="mini-SWE-agent config spec")
    parser.add_argument("--model-class", type=str, default="litellm", help="mini-SWE-agent model class")
    parser.add_argument("--model-api-base", type=str, default="", help="OpenAI-compatible API base URL passed to LiteLLM as api_base")
    parser.add_argument("--model-api-key-env", type=str, default="", help="Environment variable containing the API key; value is never logged")
    parser.add_argument("--cost-tracking", type=str, default="ignore_errors", choices=["default", "ignore_errors"], help="mini-SWE-agent LiteLLM cost tracking mode")
    parser.add_argument("--environment-class", type=str, default="docker", help="mini-SWE-agent environment class")
    parser.add_argument("--step-limit", type=int, default=250, help="mini-SWE-agent step limit")
    parser.add_argument("--cost-limit", type=float, default=5.0, help="mini-SWE-agent per-instance cost limit")
    parser.add_argument("--wall-time-limit-seconds", type=int, default=0, help="mini-SWE-agent per-instance wall-time limit; 0 disables")
    parser.add_argument(
        "--output",
        type=str,
        default="experiments/swebench/predictions/sweagent_official",
        help="Output directory",
    )
    parser.add_argument("--filter", type=str, default="", help="Regex filter for instance IDs")
    parser.add_argument("--slice", type=str, default="", help="Slice spec (e.g., 0:20)")
    parser.add_argument("--workers", type=int, default=1, help="Number of concurrent workers")
    parser.add_argument("--save-trajectories", action="store_true", help="Persist full per-step mini-SWE trajectories; disabled by default to avoid disk blowups")
    parser.add_argument("--skip-docker-check", action="store_true", help="Only for non-Docker tests/dry-runs")
    args = parser.parse_args()

    output_dir = Path(args.output)
    output_dir.mkdir(parents=True, exist_ok=True)
    storage_report = check_storage_budget(output_dir, workers=args.workers)
    logger.info(
        "Storage guard passed: %.1f GiB free (threshold %.1f GiB), output dir %.2f GiB (limit %.1f GiB).",
        storage_report.free_gib,
        storage_report.min_free_gib,
        storage_report.output_gib,
        storage_report.max_output_gib,
    )
    if not args.skip_docker_check:
        check_docker_ready()

    instances = load_instances(Path(args.instances))

    if args.filter or args.slice:
        instances = filter_instances(
            instances, filter_spec=args.filter or ".*", slice_spec=args.slice
        )

    logger.info(f"Running official SWE-agent baseline on {len(instances)} instances with {args.workers} workers.")

    config = build_config(
        config_spec=args.config,
        model_name=args.model,
        model_class=args.model_class,
        model_api_base=args.model_api_base,
        model_api_key_env=args.model_api_key_env,
        cost_tracking=args.cost_tracking,
        environment_class=args.environment_class,
        step_limit=args.step_limit,
        cost_limit=args.cost_limit,
        wall_time_limit_seconds=args.wall_time_limit_seconds,
    )

    if args.workers > 1:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            futures = {
                pool.submit(
                    process_one_instance,
                    inst,
                    config,
                    output_dir,
                    save_trajectories=args.save_trajectories,
                    workers=args.workers,
                ): inst
                for inst in instances
            }
            for future in as_completed(futures):
                inst = futures[future]
                try:
                    future.result()
                except Exception as e:
                    logger.error(f"Instance {inst['instance_id']} failed: {e}")
    else:
        for idx, inst in enumerate(instances):
            logger.info(f"[{idx + 1}/{len(instances)}] {inst['instance_id']}")
            process_one_instance(
                inst,
                config,
                output_dir,
                save_trajectories=args.save_trajectories,
                workers=args.workers,
            )

    logger.info(f"Official baseline complete. Results in {output_dir}/")


if __name__ == "__main__":
    main()
