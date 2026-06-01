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
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

# Add workspace directories to path
sys.path.append(str(Path(__file__).resolve().parents[3]))
sys.path.append(str(Path(__file__).resolve().parents[3] / "baselines" / "swebench_scaffold" / "mini-swe-agent-repo" / "src"))

from minisweagent.models import get_model
from minisweagent.config import get_config_from_spec
from minisweagent.run.benchmarks.swebench import get_sb_environment, get_swebench_docker_image_name
from minisweagent.agents.default import DefaultAgent
from minisweagent.utils.serialize import recursive_merge
from baselines.swebench_scaffold.bagel_agent import BAGELAgent
from experiments.swebench.scripts.storage_guard import check_docker_ready, check_storage_budget

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("bagel.swebench.run_sweagent_pipeline")


def _load_dotenv_if_present() -> None:
    """Load local .env values without echoing secrets into logs."""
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


def _load_instances(instances_path: str) -> list[dict[str, Any]]:
    """Load SWE-bench instances from JSON array, JSONL, or BAGEL suite."""
    path = Path(instances_path)
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    if text.startswith("["):
        data = json.loads(text)
        if not isinstance(data, list):
            raise ValueError(f"Expected JSON list in {instances_path}")
        return [_normalize_instance(item) for item in data]
    lines = [l for l in text.splitlines() if l.strip()]
    if len(lines) == 1:
        data = json.loads(lines[0])
        if isinstance(data, list):
            return [_normalize_instance(item) for item in data]
        items = data.get("instances") or data.get("tasks")
        if isinstance(items, list):
            return [_normalize_instance(item) for item in items]
        return [_normalize_instance(data)]
    return [_normalize_instance(json.loads(line)) for line in lines]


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


def _load_completed_instance_ids(path: Path) -> set[str]:
    if not path.exists():
        return set()
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return set()
    completed: set[str] = set()
    try:
        if text.startswith("{"):
            data = json.loads(text)
            if isinstance(data, dict) and data.get("instance_id"):
                return {str(data["instance_id"])}
            for key, value in data.items():
                if isinstance(value, dict):
                    completed.add(str(value.get("instance_id") or key))
                else:
                    completed.add(str(key))
            return completed
        for line in text.splitlines():
            if line.strip():
                row = json.loads(line)
                if row.get("instance_id"):
                    completed.add(str(row["instance_id"]))
    except Exception:
        logger.warning("Could not parse existing predictions for resume: %s", path)
    return completed


def _parse_agent_override(value: str) -> Any:
    lowered = value.strip().lower()
    if lowered == "true":
        return True
    if lowered == "false":
        return False
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        return value


def _prepare_output_files(output_path: str, append: bool) -> tuple[Path, Path, Path]:
    predictions_path = Path(output_path)
    predictions_path.parent.mkdir(parents=True, exist_ok=True)
    task_records_path = predictions_path.with_name(predictions_path.stem + "_task_records.jsonl")
    failures_path = predictions_path.with_name(predictions_path.stem + "_failures.jsonl")
    if not append:
        for path in (predictions_path, task_records_path, failures_path):
            path.write_text("", encoding="utf-8")
    return predictions_path, task_records_path, failures_path


def _write_manifest(
    predictions_path: Path,
    *,
    instances_path: str,
    instances: list[dict[str, Any]],
    model_name: str,
    model_api_base: str,
    model_api_key_env: str,
    cost_tracking: str,
    config_path: str,
    agent_config: dict[str, Any],
    tasks_path: str,
    append: bool,
    workers: int,
    harness_workers: int,
    save_trajectories: bool,
    agent_mode: str,
) -> None:
    try:
        import platform
        import minisweagent

        git_sha = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=Path(__file__).resolve().parents[3],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.strip()
        dirty = subprocess.run(
            ["git", "status", "--short"],
            cwd=Path(__file__).resolve().parents[3],
            capture_output=True,
            text=True,
            timeout=10,
        ).stdout.splitlines()
        manifest = {
            "phase": "phase_b_bagel_on_mini_swe_agent" if agent_mode == "bagel" else "phase_a_vanilla_mini_swe_agent",
            "created_at_unix": time.time(),
            "instances_path": instances_path,
            "prediction_path": str(predictions_path),
            "dataset_name": tasks_path,
            "model_name": model_name,
            "model_api_base": model_api_base,
            "model_api_key_env": model_api_key_env,
            "cost_tracking": cost_tracking,
            "config_path": config_path,
            "agent_mode": agent_mode,
            "agent_class": (
                "baselines.swebench_scaffold.bagel_agent.BAGELAgent"
                if agent_mode == "bagel"
                else "minisweagent.agents.default.DefaultAgent"
            ),
            "agent_config": agent_config,
            "generation_workers": workers,
            "harness_workers": harness_workers,
            "save_trajectories": save_trajectories,
            "task_count": len(instances),
            "task_ids": [inst.get("instance_id") for inst in instances],
            "python": sys.version,
            "platform": platform.platform(),
            "mini_swe_agent_version": getattr(minisweagent, "__version__", "unknown"),
            "git_sha": git_sha,
            "dirty_worktree_entries": dirty[:200],
            "append_mode": append,
            "oracle_policy": "problem_statement_only; no gold_patch, test_patch, or target-file oracle is passed to the agent prompt",
        }
        predictions_path.with_name(predictions_path.stem + "_manifest.json").write_text(
            json.dumps(manifest, indent=2, default=str),
            encoding="utf-8",
        )
    except Exception as exc:
        logger.warning("Could not write manifest: %s", exc)


def _build_miniswe_config(
    *,
    config_spec: str,
    model_name: str,
    model_class: str,
    model_api_base: str = "",
    model_api_key_env: str = "",
    cost_tracking: str = "ignore_errors",
    environment_class: str,
    step_limit: int,
    cost_limit: float,
    wall_time_limit_seconds: int,
) -> dict[str, Any]:
    """Load official mini-SWE-agent SWE-bench config and apply fair overrides."""
    base = get_config_from_spec(config_spec)
    model_overrides: dict[str, Any] = {
        "model_name": model_name,
        "model_class": model_class,
        "cost_tracking": cost_tracking,
    }
    model_kwargs: dict[str, Any] = {}
    if model_api_base:
        model_kwargs["api_base"] = model_api_base
    if model_api_key_env:
        _load_dotenv_if_present()
        api_key = os.environ.get(model_api_key_env)
        if not api_key:
            raise RuntimeError(f"Missing API key environment variable: {model_api_key_env}")
        model_kwargs["api_key"] = api_key
    if model_kwargs:
        model_overrides["model_kwargs"] = model_kwargs

    overrides = {
        "model": model_overrides,
        "environment": {
            "environment_class": environment_class,
        },
        "agent": {
            "step_limit": step_limit,
            "cost_limit": cost_limit,
            "wall_time_limit_seconds": wall_time_limit_seconds,
        },
    }
    return recursive_merge(base, overrides)


def _run_one_instance(
    *,
    idx: int,
    total: int,
    inst: dict[str, Any],
    config: dict[str, Any],
    agent_config: dict[str, Any],
    model_config: dict[str, Any],
    predictions_dir: Path,
    model_name: str,
    config_path: str,
    save_trajectories: bool,
    workers: int,
    agent_mode: str,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any] | None]:
    inst_id = inst.get("instance_id")
    logger.info(f"[{idx+1}/{total}] Launching SUT sandbox for task: {inst_id}")
    check_storage_budget(predictions_dir, workers=workers)

    image_name = get_swebench_docker_image_name(inst)
    exit_status = "unknown"
    patch_text = ""
    error_msg = ""
    cost = 0.0
    tokens = 0
    bagel_stats: dict[str, Any] = {}

    env = None
    try:
        bagel_agent_config = {**agent_config}
        if save_trajectories:
            bagel_agent_config["output_path"] = str(predictions_dir / f"{inst_id}.traj.json")
        else:
            bagel_agent_config["output_path"] = None
        # Inject ablation flags from environment (set by run_swebench_ablation.py)
        ablation_flags_raw = os.environ.get("BAGEL_ABLATION_FLAGS", "")
        if ablation_flags_raw:
            for flag_pair in ablation_flags_raw.split(","):
                if "=" in flag_pair:
                    k, v = flag_pair.split("=", 1)
                    bagel_agent_config[k] = _parse_agent_override(v)
        instance_config = recursive_merge(config, {"agent": bagel_agent_config})
        model = get_model(config=model_config)
        env = get_sb_environment(instance_config, inst)

        agent_cls = BAGELAgent if agent_mode == "bagel" else DefaultAgent
        agent = agent_cls(model, env, **bagel_agent_config)
        result = agent.run(task=inst.get("problem_statement", ""))
        exit_status = result.get("exit_status", "completed")
        patch_text = result.get("submission", "") or ""
        cost = agent.cost
        tokens = agent.n_calls
        if agent_mode == "bagel":
            stats = dict(agent.belief_extraction_stats)
            activated = int(stats.get("ok", 0) or 0) + int(stats.get("action_derived", 0) or 0)
            attempted = sum(int(v or 0) for v in stats.values())
            bagel_stats = {
                "belief_extraction_stats": stats,
                "belief_activation_rate": activated / attempted if attempted else 0.0,
                "belief_activation_policy": "explicit_yaml_or_harness_action_precommit",
                "fig_nodes": agent.fig.graph.number_of_nodes(),
                "fig_edges": agent.fig.graph.number_of_edges(),
                "fig_version": agent.fig.version,
                "correction_feedback_count": getattr(agent, "correction_feedback_count", 0),
                "correction_feedback_suppressed_count": getattr(agent, "correction_feedback_suppressed_count", 0),
                "revision_decision_count": getattr(agent, "revision_decision_count", 0),
                "controlled_rollback_count": getattr(agent, "controlled_rollback_count", 0),
                "controlled_rollback_failures": getattr(agent, "controlled_rollback_failures", 0),
                "recovery_active": getattr(agent, "_recovery_active", False),
                "recovery_validation_required": getattr(agent, "_recovery_validation_required", False),
                "validation_gate_block_count": getattr(agent, "validation_gate_block_count", 0),
                "recovery_validation_success_count": getattr(agent, "recovery_validation_success_count", 0),
                "recovery_validation_failure_count": getattr(agent, "recovery_validation_failure_count", 0),
                "max_correction_feedback_count": getattr(agent, "_max_correction_feedback_count", None),
                "max_correction_feedback_per_target": getattr(agent, "_max_correction_feedback_per_target", None),
                "max_validation_gate_blocks": getattr(agent, "_max_validation_gate_blocks", None),
            }
            if attempted > 0 and activated == 0 and not error_msg:
                error_msg = "bagel_activation_failed: no explicit or harness-action belief was admitted"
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

    pred_line = {
        "instance_id": inst_id,
        "model_patch": patch_text,
        "model_name_or_path": f"bagel-{model_name}" if agent_mode == "bagel" else model_name,
        "exit_status": exit_status,
        "cost": cost,
        "tokens": tokens,
    }
    if error_msg:
        pred_line["error"] = error_msg[:500]

    task_record = {
        **pred_line,
        "agent": "bagel-mini-sweagent" if agent_mode == "bagel" else "vanilla-mini-sweagent",
        "image": image_name,
        "task_index": idx,
        "config_path": config_path,
        "problem_statement_chars": len(inst.get("problem_statement", "")),
        "patch_chars": len(patch_text),
        "bagel": bagel_stats,
    }

    failure_record = None
    if error_msg:
        failure_record = {
            "instance_id": inst_id,
            "stage": "generation",
            "exit_status": exit_status,
            "error": error_msg[:2000],
            "image": image_name,
        }

    return pred_line, task_record, failure_record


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
    redo_existing: bool = False,
    model_class: str = "litellm",
    model_api_base: str = "",
    model_api_key_env: str = "",
    cost_tracking: str = "ignore_errors",
    environment_class: str = "docker",
    step_limit: int = 250,
    cost_limit: float = 5.0,
    wall_time_limit_seconds: int = 0,
    workers: int = 1,
    save_trajectories: bool = False,
    skip_docker_check: bool = False,
    agent_mode: str = "bagel",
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
    
    storage_report = check_storage_budget(output_path, workers=workers)
    logger.info(
        "Storage guard passed: %.1f GiB free (threshold %.1f GiB), output dir %.2f GiB (limit %.1f GiB).",
        storage_report.free_gib,
        storage_report.min_free_gib,
        storage_report.output_gib,
        storage_report.max_output_gib,
    )
    if not skip_docker_check:
        check_docker_ready()

    predictions_path, task_records_path, failures_path = _prepare_output_files(output_path, append)
    
    config = _build_miniswe_config(
        config_spec=config_path,
        model_name=model_name,
        model_class=model_class,
        model_api_base=model_api_base,
        model_api_key_env=model_api_key_env,
        cost_tracking=cost_tracking,
        environment_class=environment_class,
        step_limit=step_limit,
        cost_limit=cost_limit,
        wall_time_limit_seconds=wall_time_limit_seconds,
    )
    agent_config = dict(config.get("agent", {}))
    model_config = dict(config.get("model", {}))

    _write_manifest(
        predictions_path,
        instances_path=instances_path,
        instances=instances,
        model_name=model_name,
        model_api_base=model_api_base,
        model_api_key_env=model_api_key_env,
        cost_tracking=cost_tracking,
        config_path=config_path,
        agent_config=agent_config,
        tasks_path=tasks_path,
        append=append,
        workers=workers,
        harness_workers=num_workers,
        save_trajectories=save_trajectories,
        agent_mode=agent_mode,
    )

    completed = _load_completed_instance_ids(predictions_path) if append and not redo_existing else set()
    work_items = [
        (idx, inst)
        for idx, inst in enumerate(instances)
        if inst.get("instance_id") not in completed
    ]
    skipped = len(instances) - len(work_items)
    if skipped:
        logger.info("Skipping %s completed tasks from existing predictions.", skipped)
    logger.info("Running %s remaining tasks with %s generation workers.", len(work_items), workers)

    def record_result(pred_line: dict[str, Any], task_record: dict[str, Any], failure_record: dict[str, Any] | None) -> None:
        _append_jsonl(predictions_path, pred_line)
        _append_jsonl(task_records_path, task_record)
        if failure_record:
            _append_jsonl(failures_path, failure_record)
        logger.info(
            "Task %s: status=%s, patch=%sB, cost=$%.4f",
            pred_line.get("instance_id"),
            pred_line.get("exit_status"),
            len(pred_line.get("model_patch") or ""),
            float(pred_line.get("cost") or 0.0),
        )

    if workers <= 1:
        for idx, inst in work_items:
            record_result(
                *_run_one_instance(
                    idx=idx,
                    total=len(instances),
                    inst=inst,
                    config=config,
                    agent_config=agent_config,
                    model_config=model_config,
                    predictions_dir=predictions_path.parent,
                    model_name=model_name,
                    config_path=config_path,
                    save_trajectories=save_trajectories,
                    workers=workers,
                    agent_mode=agent_mode,
                )
            )
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = [
                pool.submit(
                    _run_one_instance,
                    idx=idx,
                    total=len(instances),
                    inst=inst,
                    config=config,
                    agent_config=agent_config,
                    model_config=model_config,
                    predictions_dir=predictions_path.parent,
                    model_name=model_name,
                    config_path=config_path,
                    save_trajectories=save_trajectories,
                    workers=workers,
                    agent_mode=agent_mode,
                )
                for idx, inst in work_items
            ]
            for future in as_completed(futures):
                record_result(*future.result())
            
    # 5. Programmatically trigger the official Docker harness evaluation
    if skip_harness:
        logger.info("Skipping official SWE-bench evaluation harness as requested.")
        return
    logger.info("Batch execution completed. Spawning official Docker evaluation harness.")
    import datetime
    run_id = f"{model_name.replace('/', '_')}-{datetime.datetime.now().strftime('%Y%m%d%H%M%S')}"
    harness_cmd = [
        sys.executable, "-m", "swebench.harness.run_evaluation",
        "--dataset_name", tasks_path,
        "--predictions_path", str(predictions_path),
        "--max_workers", str(num_workers),
        "--run_id", run_id,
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
    parser.add_argument("--config", type=str, default="swebench.yaml", help="mini-SWE-agent config spec; defaults to official swebench.yaml")
    parser.add_argument("--output", type=str, default="experiments/swebench/predictions/bagel_predictions.jsonl")
    parser.add_argument("--append", action="store_true", help="Append to existing JSONL outputs instead of overwriting them")
    parser.add_argument("--skip-harness", action="store_true", help="Only generate predictions; do not invoke SWE-bench harness")
    parser.add_argument("--tasks-path", type=str, default="princeton-nlp/SWE-bench_Verified", help="Dataset/path passed to the official harness")
    parser.add_argument("--num-workers", type=int, default=4, help="Official harness worker count")
    parser.add_argument("--workers", type=int, default=1, help="Concurrent Phase B generation workers")
    parser.add_argument("--save-trajectories", action="store_true", help="Persist full per-step mini-SWE trajectories; disabled by default to avoid disk blowups")
    parser.add_argument("--skip-docker-check", action="store_true", help="Only for non-Docker tests/dry-runs")
    parser.add_argument("--redo-existing", action="store_true", help="With --append, rerun rows already present in the prediction file")
    parser.add_argument("--model-class", type=str, default="litellm", help="mini-SWE-agent model class")
    parser.add_argument("--model-api-base", type=str, default="", help="OpenAI-compatible API base URL passed to LiteLLM as api_base")
    parser.add_argument("--model-api-key-env", type=str, default="", help="Environment variable containing the API key; value is never logged")
    parser.add_argument("--cost-tracking", type=str, default="ignore_errors", choices=["default", "ignore_errors"], help="mini-SWE-agent LiteLLM cost tracking mode")
    parser.add_argument("--environment-class", type=str, default="docker", help="mini-SWE-agent environment class")
    parser.add_argument("--step-limit", type=int, default=250, help="mini-SWE-agent step limit")
    parser.add_argument("--cost-limit", type=float, default=5.0, help="mini-SWE-agent per-instance cost limit")
    parser.add_argument("--wall-time-limit-seconds", type=int, default=0, help="mini-SWE-agent per-instance wall-time limit; 0 disables")
    parser.add_argument("--agent-mode", choices=["bagel", "vanilla"], default="bagel", help="Agent runtime: BAGEL wrapper or vanilla mini-SWE-agent DefaultAgent")
    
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
        redo_existing=args.redo_existing,
        model_class=args.model_class,
        model_api_base=args.model_api_base,
        model_api_key_env=args.model_api_key_env,
        cost_tracking=args.cost_tracking,
        environment_class=args.environment_class,
        step_limit=args.step_limit,
        cost_limit=args.cost_limit,
        wall_time_limit_seconds=args.wall_time_limit_seconds,
        workers=args.workers,
        save_trajectories=args.save_trajectories,
        skip_docker_check=args.skip_docker_check,
        agent_mode=args.agent_mode,
    )

if __name__ == "__main__":
    main()
