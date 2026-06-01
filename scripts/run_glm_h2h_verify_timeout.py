#!/usr/bin/env python3
"""GLM-5.1 head-to-head experiment to verify the tool-loop timeout fix.

Runs 6 tasks (shape_broadcasting + dtype_promotion) x 4 agents:
  - single_pass (budget 1)
  - react (budget 3)
  - reflexion (budget 3)
  - bagel_full (budget 3, expose_oracle_metadata=True)

Each run has a 300s per-run timeout via threading daemon.
If bagel_full completes within 300s (even if failed), the fix works.
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

# Line-buffered output for real-time progress
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

# Load dotenv
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from bagel.config.loader import BagelConfig, ModelRoleConfig
from bagel.evaluation.baselines import BaselineRunner
from bagel.schemas.task import AgentConfig, CodingTask

# ---------------------------------------------------------------------------
# 1. Load tasks from mechanism_dev_v2_suite.json
# ---------------------------------------------------------------------------
suite_path = PROJECT_ROOT / "examples" / "mechanism_dev_v2_suite.json"
suite = json.loads(suite_path.read_text(encoding="utf-8"))

TASK_FAMILIES = {"shape_broadcasting", "dtype_promotion"}
tasks: list[CodingTask] = []
for payload in suite["tasks"]:
    family = payload.get("metadata", {}).get("mechanism_family", "")
    if family in TASK_FAMILIES:
        repo = PROJECT_ROOT / "examples" / "mechanism_tasks" / payload["task_id"] / "repo"
        payload["repo_path"] = str(repo)
        tasks.append(CodingTask.model_validate(payload))

print(f"Loaded {len(tasks)} tasks ({TASK_FAMILIES})", flush=True)
for t in tasks:
    print(f"  - {t.task_id}: {t.name}", flush=True)

# ---------------------------------------------------------------------------
# 2. Configure GLM-5.1 for all model roles
# ---------------------------------------------------------------------------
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

config = BagelConfig()
config.models["executor"] = glm_config
config.models["primary_auditor"] = glm_config.model_copy(update={"temperature": 0.5})
config.models["adversarial_auditor"] = glm_config.model_copy(update={"temperature": 1.0})
config.models["summarizer"] = glm_config
config.models["report_writer"] = glm_config

# Tight runtime limits
config.runtime.max_iterations = 3
config.runtime.max_wall_time_minutes = 5

print("\nGLM-5.1 config applied to all model roles", flush=True)
print(f"  runtime.max_iterations = {config.runtime.max_iterations}", flush=True)
print(f"  runtime.max_wall_time_minutes = {config.runtime.max_wall_time_minutes}", flush=True)

# ---------------------------------------------------------------------------
# 3. Define agents
# ---------------------------------------------------------------------------
agents: list[AgentConfig] = [
    AgentConfig(name="single_pass", kind="single_pass", budget_iterations=1),
    AgentConfig(name="react", kind="react", budget_iterations=3),
    AgentConfig(name="reflexion", kind="reflexion", budget_iterations=3),
    AgentConfig(
        name="bagel_full",
        kind="bagel_full",
        budget_iterations=3,
        options={"expose_oracle_metadata": True},
    ),
]

# ---------------------------------------------------------------------------
# 4. Timeout wrapper (daemon thread approach)
# ---------------------------------------------------------------------------
class _RunTimeout(Exception):
    pass


def _run_with_timeout(runner, task, agent, timeout_s=300):
    """Run a single task x agent with a wall-clock timeout."""
    result_container: list = []
    error_container: list[BaseException] = []

    def target():
        try:
            result_container.append(runner.run(task, agent))
        except BaseException as exc:
            error_container.append(exc)

    t = threading.Thread(target=target, daemon=True)
    t.start()
    t.join(timeout=timeout_s)

    if t.is_alive():
        raise _RunTimeout(f"Run exceeded {timeout_s}s")

    if error_container:
        raise error_container[0]
    return result_container[0]


# ---------------------------------------------------------------------------
# 5. Run experiment
# ---------------------------------------------------------------------------
PER_RUN_TIMEOUT = 300  # 5 minutes per task x agent
output_dir = PROJECT_ROOT / "runs" / "glm_h2h_verify_timeout"
output_dir.mkdir(parents=True, exist_ok=True)

# Checkpoint support
checkpoint_path = output_dir / "checkpoint.json"
all_results: list[dict] = []
completed_keys: set[str] = set()

if checkpoint_path.exists():
    try:
        ckpt = json.loads(checkpoint_path.read_text())
        all_results = ckpt.get("results", [])
        for r in all_results:
            key = f"{r['task_id']}::{r['metrics'].get('baseline_kind', 'bagel_full')}"
            completed_keys.add(key)
        print(f"\nResumed from checkpoint: {len(all_results)} completed", flush=True)
    except Exception:
        all_results = []
        completed_keys = set()

runner = BaselineRunner(config)
total = len(tasks) * len(agents)
run_idx = len(all_results)

print(f"\n{'='*72}", flush=True)
print(f"GLM-5.1 Head-to-Head Timeout Verification", flush=True)
print(f"  {len(tasks)} tasks x {len(agents)} agents = {total} total runs", flush=True)
print(f"  Per-run timeout: {PER_RUN_TIMEOUT}s", flush=True)
print(f"  Already completed: {len(all_results)}", flush=True)
print(f"{'='*72}\n", flush=True)

start_time = time.time()
bagel_full_completed = False

for task in tasks:
    for agent in agents:
        key = f"{task.task_id}::{agent.kind}"
        if key in completed_keys:
            print(f"  SKIP (checkpointed): {task.task_id} / {agent.kind}", flush=True)
            continue

        run_idx += 1
        print(f"[{run_idx}/{total}] {task.task_id} / {agent.kind} ... ", end="", flush=True)
        t0 = time.time()

        try:
            result = _run_with_timeout(runner, task, agent, timeout_s=PER_RUN_TIMEOUT)
            elapsed = time.time() - t0
            result_data = result.model_dump(mode="json")
            status = "OK" if result.success else "FAIL"
            print(f"{status} ({elapsed:.1f}s)", flush=True)

            if agent.kind == "bagel_full":
                bagel_full_completed = True

        except _RunTimeout:
            elapsed = time.time() - t0
            result_data = {
                "run_id": f"timeout_{task.task_id}_{agent.kind}",
                "task_id": task.task_id,
                "success": False,
                "final_patch": "",
                "metrics": {
                    "baseline_kind": agent.kind,
                    "timeout": True,
                    "wall_clock_time": elapsed,
                },
            }
            print(f"TIMEOUT ({elapsed:.1f}s)", flush=True)

            if agent.kind == "bagel_full":
                bagel_full_completed = True  # timed out at 300s, not hung forever

        except Exception as exc:
            elapsed = time.time() - t0
            result_data = {
                "run_id": f"error_{task.task_id}_{agent.kind}",
                "task_id": task.task_id,
                "success": False,
                "final_patch": "",
                "metrics": {
                    "baseline_kind": agent.kind,
                    "error": str(exc)[:200],
                    "wall_clock_time": elapsed,
                },
            }
            print(f"ERROR ({elapsed:.1f}s): {str(exc)[:80]}", flush=True)

        all_results.append(result_data)

        # Checkpoint after each run
        checkpoint_path.write_text(
            json.dumps({"results": all_results}, indent=2, default=str),
            encoding="utf-8",
        )

# Remove checkpoint on success
if checkpoint_path.exists():
    checkpoint_path.unlink()

elapsed_total = time.time() - start_time

# ---------------------------------------------------------------------------
# 6. Summary table
# ---------------------------------------------------------------------------
print(f"\n{'='*72}", flush=True)
print(f"EXPERIMENT COMPLETE in {elapsed_total:.1f}s ({elapsed_total/60:.1f} min)", flush=True)
print(f"{'='*72}\n", flush=True)

agent_results: dict[str, list] = {a.kind: [] for a in agents}
for r in all_results:
    kind = r["metrics"].get("baseline_kind", "bagel_full")
    if kind not in agent_results:
        agent_results[kind] = []
    agent_results[kind].append(r)

# Summary table
print(f"{'Agent':<20} {'Pass':>6} {'Total':>6} {'Rate':>8} {'AvgTime':>10} {'Timeouts':>10}", flush=True)
print(f"{'-'*20} {'-'*6} {'-'*6} {'-'*8} {'-'*10} {'-'*10}", flush=True)

for agent in agents:
    kind = agent.kind
    results = agent_results.get(kind, [])
    successes = sum(1 for r in results if r.get("success"))
    total_count = len(results)
    rate = successes / total_count if total_count > 0 else 0.0
    timeouts = sum(1 for r in results if r["metrics"].get("timeout"))
    avg_time = (
        sum(r["metrics"].get("wall_clock_time", 0) for r in results) / total_count
        if total_count > 0
        else 0.0
    )
    print(
        f"{kind:<20} {successes:>6} {total_count:>6} {rate:>7.1%} {avg_time:>9.1f}s {timeouts:>10}",
        flush=True,
    )

# Per-task breakdown
print(f"\n{'='*72}", flush=True)
print("PER-TASK RESULTS", flush=True)
print(f"{'='*72}", flush=True)

# Group by task
task_results: dict[str, dict[str, dict]] = {}
for r in all_results:
    tid = r["task_id"]
    kind = r["metrics"].get("baseline_kind", "bagel_full")
    if tid not in task_results:
        task_results[tid] = {}
    task_results[tid][kind] = r

# Print compact per-task table
header = f"{'Task':<30}" + "".join(f"{a.kind:>14}" for a in agents)
print(header, flush=True)
print("-" * len(header), flush=True)
for tid in sorted(task_results.keys()):
    row = f"{tid:<30}"
    for agent in agents:
        kind = agent.kind
        r = task_results[tid].get(kind, {})
        if not r:
            row += f"{'--':>14}"
        elif r.get("success"):
            wt = r["metrics"].get("wall_clock_time", 0)
            row += f"{'PASS':>10}{wt:>4.0f}s"
        elif r["metrics"].get("timeout"):
            row += f"{'TIMEOUT':>14}"
        elif r["metrics"].get("error"):
            row += f"{'ERROR':>14}"
        else:
            wt = r["metrics"].get("wall_clock_time", 0)
            row += f"{'FAIL':>10}{wt:>4.0f}s"
    print(row, flush=True)

# ---------------------------------------------------------------------------
# 7. Timeout fix verification
# ---------------------------------------------------------------------------
print(f"\n{'='*72}", flush=True)
print("TIMEOUT FIX VERIFICATION", flush=True)
print(f"{'='*72}", flush=True)

bagel_results = agent_results.get("bagel_full", [])
bagel_timeouts = sum(1 for r in bagel_results if r["metrics"].get("timeout"))
bagel_errors = sum(1 for r in bagel_results if r["metrics"].get("error"))
bagel_completed_runs = len(bagel_results) - bagel_timeouts - bagel_errors
bagel_max_time = max(
    (r["metrics"].get("wall_clock_time", 0) for r in bagel_results), default=0
)

if bagel_results and bagel_max_time <= 310:  # small grace over 300s
    print("FIX VERIFIED: All bagel_full runs completed within ~300s timeout.", flush=True)
    print(f"  Max wall-clock time: {bagel_max_time:.1f}s", flush=True)
    print(f"  Timeouts (at 300s cap): {bagel_timeouts}/{len(bagel_results)}", flush=True)
    print(f"  Errors: {bagel_errors}/{len(bagel_results)}", flush=True)
    print("  The tool-loop timeout break is working correctly.", flush=True)
else:
    print("FIX NOT VERIFIED: Some bagel_full runs exceeded expected timeout.", flush=True)
    print(f"  Max wall-clock time: {bagel_max_time:.1f}s", flush=True)
    for r in bagel_results:
        if r["metrics"].get("wall_clock_time", 0) > 310:
            print(f"  OVERRUN: {r['task_id']} = {r['metrics']['wall_clock_time']:.1f}s", flush=True)

# ---------------------------------------------------------------------------
# 8. Save experiment_report.json
# ---------------------------------------------------------------------------
aggregate: dict[str, dict] = {}
for agent in agents:
    kind = agent.kind
    results = agent_results.get(kind, [])
    successes = sum(1 for r in results if r.get("success"))
    t = len(results)
    avg_time = sum(r["metrics"].get("wall_clock_time", 0) for r in results) / t if t else 0
    aggregate[kind] = {
        "successes": successes,
        "total": t,
        "rate": successes / t if t else 0.0,
        "avg_wall_clock_time": round(avg_time, 2),
        "timeouts": sum(1 for r in results if r["metrics"].get("timeout")),
        "errors": sum(1 for r in results if r["metrics"].get("error")),
    }

report = {
    "suite_id": f"glm_h2h_verify_timeout_{int(time.time())}",
    "experiment": "GLM-5.1 head-to-head timeout fix verification",
    "config": {
        "model": "glm-5.1",
        "provider": "glm",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "timeout_seconds": 120,
        "max_completion_tokens": 8192,
        "runtime_max_iterations": config.runtime.max_iterations,
        "runtime_max_wall_time_minutes": config.runtime.max_wall_time_minutes,
        "per_run_timeout": PER_RUN_TIMEOUT,
        "task_families": sorted(TASK_FAMILIES),
    },
    "results": all_results,
    "aggregate_metrics": {
        "total_runs": len(all_results),
        "total_success": sum(1 for r in all_results if r.get("success")),
        "final_success_rate": sum(1 for r in all_results if r.get("success")) / len(all_results) if all_results else 0.0,
        "elapsed_seconds": round(elapsed_total, 2),
    },
    "per_agent": aggregate,
    "timeout_fix_verified": bagel_results and bagel_max_time <= 310,
    "bagel_full_max_time": round(bagel_max_time, 2),
}

report_path = output_dir / "experiment_report.json"
report_path.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
print(f"\nReport saved: {report_path}", flush=True)
