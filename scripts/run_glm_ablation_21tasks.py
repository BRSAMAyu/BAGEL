#!/usr/bin/env python3
"""GLM-5.1 ablation experiment: 21 diagnostic tasks x 13 agents.

Each task/agent run is isolated behind a killable process timeout. The script
keeps all executable work inside main() so Windows multiprocessing spawn can
import this module safely without recursively launching the suite.
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

try:
    from dotenv import load_dotenv

    load_dotenv(PROJECT_ROOT / ".env")
except Exception:
    pass

from bagel.config.loader import BagelConfig, ModelRoleConfig
from bagel.evaluation.runner import _TimeoutError, run_agent_with_process_timeout
from bagel.schemas.task import AgentConfig, CodingTask


ABLATION_KINDS = [
    "bagel_full",
    "bagel_no_fig",
    "bagel_no_probe",
    "bagel_random_probe",
    "bagel_no_safe_revision",
    "bagel_no_precommit",
    "bagel_no_shadow_audit",
    "bagel_no_omitted_audit",
    "bagel_no_omitted_belief",
    "bagel_no_heterogeneous_audit",
    "bagel_no_counterfactual_priming",
    "bagel_linear_evidence",
    "bagel_no_adversarial_probes",
]


def load_tasks() -> list[CodingTask]:
    tasks_dir = PROJECT_ROOT / "examples" / "diagnostic_21_tasks"
    suite_json = tasks_dir / "diagnostic_21_suite.json"
    suite = json.loads(suite_json.read_text(encoding="utf-8"))
    tasks = []
    for payload in suite["tasks"]:
        item = dict(payload)
        item["repo_path"] = str(tasks_dir / item["task_id"] / "repo")
        tasks.append(CodingTask.model_validate(item))
    return tasks


def build_glm_config() -> BagelConfig:
    config = BagelConfig()
    glm_config = ModelRoleConfig(
        model="glm-5.1",
        provider="glm",
        api_key_env="GLM_API_KEY",
        base_url="https://open.bigmodel.cn/api/paas/v4",
        enabled=True,
        temperature=0.7,
        max_completion_tokens=8192,
        timeout_seconds=120,
    )
    config.models["executor"] = glm_config
    config.models["primary_auditor"] = glm_config.model_copy(update={"temperature": 0.5})
    config.models["adversarial_auditor"] = glm_config.model_copy(update={"temperature": 1.0})
    config.models["summarizer"] = glm_config
    config.models["report_writer"] = glm_config

    config.runtime.max_iterations = 1
    config.runtime.max_wall_time_minutes = 15
    config.runtime.max_repair_tool_calls = 3
    config.runtime.tool_loop_timeout_seconds = 90
    config.runtime.enable_no_progress_early_stop = True
    config.runtime.max_consecutive_no_improve_iterations = 2
    config.probe.timeout_seconds = 30
    config.probe.max_probes_per_failure = 1
    config.probe.volatility_reexecutions = 1
    return config


def write_checkpoint(path: Path, results: list[dict]) -> None:
    path.write_text(
        json.dumps({"results": results}, indent=2, default=str),
        encoding="utf-8",
    )


def main() -> None:
    if not os.environ.get("GLM_API_KEY"):
        raise SystemExit("ERROR: GLM_API_KEY must be set in the environment or .env")

    tasks = load_tasks()
    print(f"Loaded {len(tasks)} diagnostic tasks", flush=True)
    config = build_glm_config()

    output_dir = PROJECT_ROOT / "runs" / "glm_ablation_21tasks"
    output_dir.mkdir(parents=True, exist_ok=True)

    all_results: list[dict] = []
    completed_keys: set[str] = set()
    checkpoint_path = output_dir / "checkpoint.json"
    if checkpoint_path.exists():
        try:
            checkpoint = json.loads(checkpoint_path.read_text(encoding="utf-8"))
            all_results = checkpoint.get("results", [])
            for result in all_results:
                key = f"{result['task_id']}::{result['metrics'].get('baseline_kind', 'bagel_full')}"
                completed_keys.add(key)
            print(f"Resumed from checkpoint: {len(all_results)} completed", flush=True)
        except Exception:
            all_results = []
            completed_keys = set()

    total = len(tasks) * len(ABLATION_KINDS)
    run_idx = len(all_results)
    per_run_timeout = int(os.environ.get("BAGEL_GLM_PER_RUN_TIMEOUT", "900"))

    print(f"\n{'=' * 70}", flush=True)
    print(f"Starting: {len(tasks)} tasks x {len(ABLATION_KINDS)} agents = {total} runs", flush=True)
    print(f"Already completed: {len(all_results)}", flush=True)
    print(f"Per-run timeout: {per_run_timeout}s", flush=True)
    print(f"{'=' * 70}\n", flush=True)

    start_time = time.time()

    for task in tasks:
        for kind in ABLATION_KINDS:
            key = f"{task.task_id}::{kind}"
            if key in completed_keys:
                continue

            run_idx += 1
            opts = {"expose_oracle_metadata": True} if kind == "bagel_full" else {}
            agent = AgentConfig(name=kind, kind=kind, budget_iterations=2, options=opts)

            print(f"[{run_idx}/{total}] {task.task_id} / {kind} ... ", end="", flush=True)
            t0 = time.time()
            try:
                result = run_agent_with_process_timeout(
                    config,
                    task,
                    agent,
                    timeout_seconds=per_run_timeout,
                )
                elapsed = time.time() - t0
                result_data = result.model_dump(mode="json")
                print(f"{'OK' if result.success else 'FAIL'} ({elapsed:.1f}s)", flush=True)
            except _TimeoutError:
                elapsed = time.time() - t0
                result_data = {
                    "run_id": f"timeout_{task.task_id}_{kind}",
                    "task_id": task.task_id,
                    "success": False,
                    "final_patch": "",
                    "metrics": {
                        "baseline_kind": kind,
                        "timeout": True,
                        "wall_clock_time": elapsed,
                    },
                }
                print(f"TIMEOUT ({elapsed:.1f}s)", flush=True)
            except Exception as exc:
                elapsed = time.time() - t0
                result_data = {
                    "run_id": f"error_{task.task_id}_{kind}",
                    "task_id": task.task_id,
                    "success": False,
                    "final_patch": "",
                    "metrics": {
                        "baseline_kind": kind,
                        "error": str(exc)[:200],
                        "wall_clock_time": elapsed,
                    },
                }
                print(f"ERROR ({elapsed:.1f}s): {str(exc)[:80]}", flush=True)

            all_results.append(result_data)
            write_checkpoint(checkpoint_path, all_results)

    if checkpoint_path.exists():
        checkpoint_path.unlink()

    elapsed_total = time.time() - start_time
    print(f"\n{'=' * 70}", flush=True)
    print(f"EXPERIMENT COMPLETE in {elapsed_total:.1f}s ({elapsed_total / 60:.1f} min)", flush=True)
    print(f"{'=' * 70}\n", flush=True)

    agent_results: dict[str, list[dict]] = {kind: [] for kind in ABLATION_KINDS}
    for result in all_results:
        kind = result["metrics"].get("baseline_kind", "bagel_full")
        agent_results.setdefault(kind, []).append(result)

    print(f"{'Agent':<40} {'Success':>8} {'Total':>8} {'Rate':>8}", flush=True)
    print(f"{'-' * 40} {'-' * 8} {'-' * 8} {'-' * 8}", flush=True)
    for kind in ABLATION_KINDS:
        results = agent_results.get(kind, [])
        successes = sum(1 for result in results if result.get("success"))
        total_count = len(results)
        rate = successes / total_count if total_count else 0.0
        print(f"{kind:<40} {successes:>8} {total_count:>8} {rate:>8.1%}", flush=True)

    total_success = sum(1 for result in all_results if result.get("success"))
    total_count = len(all_results)
    overall_rate = total_success / total_count if total_count else 0.0
    print(f"\n{'OVERALL':<40} {total_success:>8} {total_count:>8} {overall_rate:>8.1%}", flush=True)

    tier_map = {task.task_id: task.metadata.get("tier", "?") for task in tasks}
    tier_results: dict[str, dict[str, int]] = {}
    for result in all_results:
        tier = tier_map.get(result["task_id"], "?")
        tier_results.setdefault(tier, {"successes": 0, "total": 0})
        tier_results[tier]["total"] += 1
        if result.get("success"):
            tier_results[tier]["successes"] += 1

    print(f"\n{'=' * 70}", flush=True)
    print("RESULTS BY TIER", flush=True)
    print(f"{'=' * 70}", flush=True)
    for tier in sorted(tier_results):
        info = tier_results[tier]
        rate = info["successes"] / info["total"] if info["total"] else 0.0
        print(f"  Tier {tier}: {info['successes']}/{info['total']} = {rate:.1%}", flush=True)

    report = {
        "suite_id": f"glm_ablation_21tasks_{int(time.time())}",
        "results": all_results,
        "aggregate_metrics": {
            "total_runs": total_count,
            "total_success": total_success,
            "final_success_rate": overall_rate,
            "elapsed_seconds": elapsed_total,
        },
        "per_agent": {},
        "per_tier": {},
    }
    for kind in ABLATION_KINDS:
        results = agent_results.get(kind, [])
        successes = sum(1 for result in results if result.get("success"))
        total_for_agent = len(results)
        report["per_agent"][kind] = {
            "successes": successes,
            "total": total_for_agent,
            "rate": successes / total_for_agent if total_for_agent else 0.0,
        }
    for tier in sorted(tier_results):
        info = tier_results[tier]
        report["per_tier"][tier] = {
            **info,
            "rate": info["successes"] / info["total"] if info["total"] else 0.0,
        }

    report_path = output_dir / "combined_report.json"
    report_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print(f"\nReport: {report_path}", flush=True)

    summary = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "model": "glm-5.1",
        "provider": "glm",
        "total_tasks": len(tasks),
        "total_agents": len(ABLATION_KINDS),
        "total_runs": total_count,
        "total_success": total_success,
        "overall_rate": overall_rate,
        "elapsed_seconds": elapsed_total,
        "per_agent": report["per_agent"],
        "per_tier": report["per_tier"],
    }
    summary_path = output_dir / "summary.json"
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Summary: {summary_path}", flush=True)


if __name__ == "__main__":
    main()
