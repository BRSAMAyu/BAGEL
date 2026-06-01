#!/usr/bin/env python3
"""Run DeepSeek theory experiments (ablation + head-to-head mechanism validation).

Uses deepseek-chat model via the DeepSeek API.
Ablation: 13 agent variants x 6 tasks = 78 runs
Head-to-head: 6 agents x 6 tasks = 36 runs
"""
from __future__ import annotations

import json
import os
import sys
import time
import traceback
from copy import deepcopy
from pathlib import Path
from typing import Any

# Load env first
import dotenv
dotenv.load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bagel.config.loader import BagelConfig, ModelRoleConfig, load_config
from bagel.evaluation.runner import _TimeoutError, run_agent_with_process_timeout
from bagel.schemas.task import AgentConfig, CodingTask, TaskResult
from bagel.schemas.base import new_id

SLOW_AGENT_KINDS = {"reflexion", "fixed_multi_agent", "claude_like"}
SLOW_AGENT_TIMEOUT = int(os.environ.get("BAGEL_SLOW_AGENT_TIMEOUT", "120"))
DEFAULT_PER_RUN_TIMEOUT = int(os.environ.get("BAGEL_THEORY_PER_RUN_TIMEOUT", "900"))


# --- Agent definitions ---

ABLATION_AGENTS = [
    AgentConfig(name="bagel_full", kind="bagel_full", budget_iterations=3, n=1, options={"expose_oracle_metadata": True}),
    AgentConfig(name="bagel_no_fig", kind="bagel_no_fig", budget_iterations=3),
    AgentConfig(name="bagel_no_probe", kind="bagel_no_probe", budget_iterations=3),
    AgentConfig(name="bagel_random_probe", kind="bagel_random_probe", budget_iterations=3),
    AgentConfig(name="bagel_no_safe_revision", kind="bagel_no_safe_revision", budget_iterations=3),
    AgentConfig(name="bagel_no_precommit", kind="bagel_no_precommit", budget_iterations=3),
    AgentConfig(name="bagel_no_shadow_audit", kind="bagel_no_shadow_audit", budget_iterations=3),
    AgentConfig(name="bagel_no_omitted_audit", kind="bagel_no_omitted_audit", budget_iterations=3),
    AgentConfig(name="bagel_no_omitted_belief", kind="bagel_no_omitted_belief", budget_iterations=3),
    AgentConfig(name="bagel_no_heterogeneous_audit", kind="bagel_no_heterogeneous_audit", budget_iterations=3),
    AgentConfig(name="bagel_no_adversarial_probes", kind="bagel_no_adversarial_probes", budget_iterations=3),
    AgentConfig(name="bagel_linear_evidence", kind="bagel_linear_evidence", budget_iterations=3),
    AgentConfig(name="bagel_no_counterfactual_priming", kind="bagel_no_counterfactual_priming", budget_iterations=3),
]

HEAD_TO_HEAD_AGENTS = [
    AgentConfig(name="bagel_full", kind="bagel_full", budget_iterations=3, n=1, options={"expose_oracle_metadata": True}),
    AgentConfig(name="single_pass", kind="single_pass", budget_iterations=1),
    AgentConfig(name="react", kind="react", budget_iterations=3),
    AgentConfig(name="reflexion", kind="reflexion", budget_iterations=3),
    AgentConfig(name="fixed_multi_agent", kind="fixed_multi_agent", budget_iterations=3),
    AgentConfig(name="codex_like", kind="codex_like", budget_iterations=3),
]

# Target task IDs (same as GLM experiments)
TARGET_TASK_IDS = {
    "shape_broadcasting_001", "shape_broadcasting_002", "shape_broadcasting_003",
    "shape_broadcasting_004", "dtype_promotion_001", "dtype_promotion_002",
}


def load_tasks() -> list[CodingTask]:
    suite_path = ROOT / "examples" / "mechanism_dev_v2_suite.json"
    data = json.loads(suite_path.read_text(encoding="utf-8"))
    all_tasks = [CodingTask.model_validate(t) for t in data.get("tasks", [])]
    return [t for t in all_tasks if t.task_id in TARGET_TASK_IDS]


def build_deepseek_config() -> BagelConfig:
    """Build a BagelConfig with DeepSeek as the executor provider."""
    config_path = ROOT / "configs" / "deepseek_executor.yaml"
    cfg = load_config(config_path)
    # Reduce max_iterations to prevent bagel_full timeout
    cfg.runtime.max_iterations = 5
    cfg.runtime.max_wall_time_minutes = 5
    return cfg


def atomic_write_json(path: Path, data: Any) -> None:
    import tempfile
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".ckpt_", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, default=str)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def print_results_table(results: list[dict], experiment_name: str) -> None:
    """Print a results summary table."""
    print(f"\n{'='*70}", flush=True)
    print(f"  {experiment_name} Results Summary", flush=True)
    print(f"{'='*70}", flush=True)
    by_agent: dict[str, dict[str, Any]] = {}
    for r in results:
        kind = r.get("metrics", {}).get("baseline_kind", "unknown")
        bucket = by_agent.setdefault(kind, {"runs": 0, "success": 0, "tokens_in": 0, "tokens_out": 0, "cost": 0.0})
        bucket["runs"] += 1
        bucket["success"] += int(r.get("success", False))
        bucket["tokens_in"] += r.get("metrics", {}).get("token_in", 0)
        bucket["tokens_out"] += r.get("metrics", {}).get("token_out", 0)
        bucket["cost"] += r.get("metrics", {}).get("model_cost_usd", 0.0)

    print(f"{'Agent':<35} {'Pass':>5} {'Total':>6} {'Rate':>7} {'TokIn':>8} {'TokOut':>8} {'Cost$':>8}", flush=True)
    print("-" * 70, flush=True)
    for kind, values in sorted(by_agent.items()):
        runs = values["runs"]
        success = values["success"]
        rate = success / runs if runs else 0.0
        print(f"{kind:<35} {success:>5} {runs:>6} {rate:>6.1%} {values['tokens_in']:>8} {values['tokens_out']:>8} {values['cost']:>8.4f}", flush=True)
    total_runs = sum(v["runs"] for v in by_agent.values())
    total_success = sum(v["success"] for v in by_agent.values())
    if total_runs > 0:
        print(f"\nTotal: {total_success}/{total_runs} ({total_success/total_runs:.1%})", flush=True)


def run_experiment(
    tasks: list[CodingTask],
    agents: list[AgentConfig],
    output_path: Path,
    experiment_name: str,
) -> list[dict]:
    """Run a single experiment suite with checkpointing and per-run timeouts."""
    cfg = build_deepseek_config()
    total = len(tasks) * len(agents)
    print(f"\nStarting {experiment_name}: {len(tasks)} tasks x {len(agents)} agents = {total} runs", flush=True)

    # Checkpoint handling
    checkpoint_path = output_path.parent / f"{output_path.stem}_checkpoint.json"
    completed_keys: set[tuple[str, str]] = set()
    results: list[dict] = []

    if checkpoint_path.exists():
        try:
            checkpoint_data = json.loads(checkpoint_path.read_text(encoding="utf-8"))
            results = checkpoint_data.get("results", [])
            for r in results:
                key = (r["task_id"], r["metrics"].get("baseline_kind", "bagel_full"))
                completed_keys.add(key)
            print(f"Resumed from checkpoint: {len(results)} completed, {total - len(results)} remaining", flush=True)
        except Exception:
            results = []

    run_idx = len(results)

    for task in tasks:
        for agent in agents:
            key = (task.task_id, agent.kind)
            if key in completed_keys:
                continue
            run_idx += 1
            run_id = new_id("run")
            per_run_timeout = SLOW_AGENT_TIMEOUT if agent.kind in SLOW_AGENT_KINDS else DEFAULT_PER_RUN_TIMEOUT
            try:
                res = run_agent_with_process_timeout(cfg, task, agent, timeout_seconds=per_run_timeout)
                result_dict = res.model_dump(mode="json")
            except _TimeoutError:
                print(f"[{run_idx}/{total}] {task.task_id} / {agent.kind}: TIMEOUT after {per_run_timeout}s", flush=True)
                result_dict = {
                    "run_id": f"timeout_{task.task_id}_{agent.kind}",
                    "task_id": task.task_id,
                    "success": False,
                    "final_patch": "",
                    "metrics": {"baseline_kind": agent.kind, "timeout": True},
                }
            except Exception as exc:
                print(f"[{run_idx}/{total}] {task.task_id} / {agent.kind}: ERROR: {exc}", flush=True)
                result_dict = {
                    "run_id": f"error_{task.task_id}_{agent.kind}",
                    "task_id": task.task_id,
                    "success": False,
                    "final_patch": "",
                    "metrics": {"baseline_kind": agent.kind, "error": str(exc)[:200]},
                }

            results.append(result_dict)
            elapsed = result_dict.get("metrics", {}).get("wall_clock_time", 0)
            tokens = result_dict.get("metrics", {}).get("token_in", 0) + result_dict.get("metrics", {}).get("token_out", 0)
            cost = result_dict.get("metrics", {}).get("model_cost_usd", 0)
            print(f"[{run_idx}/{total}] {task.task_id} / {agent.kind}: success={result_dict['success']} time={elapsed:.1f}s tokens={tokens} cost=${cost:.4f}", flush=True)

            # Save checkpoint
            if checkpoint_path:
                checkpoint_path.parent.mkdir(parents=True, exist_ok=True)
                atomic_write_json(checkpoint_path, {"results": results})

            # Clean up workspace
            from bagel.repo.workspace import WorkspaceManager
            wm = WorkspaceManager(cfg.runtime.runs_dir)
            try:
                if result_dict.get("report_path"):
                    report_p = Path(result_dict["report_path"])
                    run_dir = report_p.parent if report_p.is_file() else report_p
                    if run_dir and run_dir.exists() and run_dir.name.startswith("run_"):
                        for sub in ["workspace", "shadow_worktrees"]:
                            target = run_dir / sub
                            if target.exists():
                                import shutil
                                shutil.rmtree(target, ignore_errors=True)
            except Exception:
                pass

    # Delete checkpoint on completion
    if checkpoint_path.exists():
        try:
            checkpoint_path.unlink()
        except Exception:
            pass

    # Save final report
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps({
            "suite_id": experiment_name,
            "results": results,
        }, indent=2, default=str),
        encoding="utf-8",
    )
    print(f"Results saved to {output_path}", flush=True)

    print_results_table(results, experiment_name)
    return results


def main() -> None:
    started_at = time.time()

    # Verify API key
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        print("ERROR: DEEPSEEK_API_KEY not found in environment")
        sys.exit(1)
    print(f"DeepSeek API key loaded: {api_key[:8]}...{api_key[-4:]}", flush=True)

    tasks = load_tasks()
    print(f"Loaded {len(tasks)} tasks:", flush=True)
    for t in tasks:
        print(f"  {t.task_id}: {t.description[:60]}", flush=True)

    # --- Ablation experiment ---
    ablation_dir = ROOT / "runs" / "deepseek_ablation_mechanism_v21"
    ablation_output = ablation_dir / "experiment_report.json"
    ablation_results = run_experiment(
        tasks, ABLATION_AGENTS, ablation_output,
        "DeepSeek Ablation (13 agents x 6 tasks)",
    )

    # --- Head-to-head experiment ---
    h2h_dir = ROOT / "runs" / "deepseek_head_to_head_mechanism_v21"
    h2h_output = h2h_dir / "experiment_report.json"
    h2h_results = run_experiment(
        tasks, HEAD_TO_HEAD_AGENTS, h2h_output,
        "DeepSeek Head-to-Head (6 agents x 6 tasks)",
    )

    # --- Final combined summary ---
    print("\n" + "=" * 70, flush=True)
    print("  COMBINED FINAL SUMMARY", flush=True)
    print("=" * 70, flush=True)
    print_results_table(ablation_results, "Ablation")
    print_results_table(h2h_results, "Head-to-Head")

    total_time = time.time() - started_at
    print(f"\nTotal experiment time: {total_time:.0f}s ({total_time/60:.1f}min)", flush=True)


if __name__ == "__main__":
    main()
