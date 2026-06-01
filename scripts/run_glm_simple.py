#!/usr/bin/env python3
"""GLM-5.1 Ablation Experiment: 21 diagnostic tasks x 10 agents."""
from __future__ import annotations

import json, os, sys, time
from pathlib import Path

import dotenv

sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
dotenv.load_dotenv(PROJECT_ROOT / ".env", override=False)
sys.path.insert(0, str(PROJECT_ROOT))

from bagel.config.loader import BagelConfig, ModelRoleConfig
from bagel.evaluation.runner import _TimeoutError, run_agent_with_process_timeout
from bagel.schemas.task import AgentConfig, CodingTask

TASKS_DIR = PROJECT_ROOT / "examples" / "diagnostic_21_tasks"
suite = json.loads((TASKS_DIR / "diagnostic_21_suite.json").read_text(encoding="utf-8"))
tasks = []
for payload in suite["tasks"]:
    payload = dict(payload)
    payload["repo_path"] = str(TASKS_DIR / payload["task_id"] / "repo")
    tasks.append(CodingTask.model_validate(payload))

print(f"Loaded {len(tasks)} tasks", flush=True)

ABLATION_KINDS = [
    "bagel_full", "bagel_no_fig", "bagel_no_probe", "bagel_random_probe",
    "bagel_no_safe_revision", "bagel_no_precommit", "bagel_no_omitted_belief",
    "bagel_no_counterfactual_priming", "bagel_linear_evidence",
    "bagel_no_adversarial_probes",
]

config = BagelConfig()
glm_config = ModelRoleConfig(
    model="glm-5.1", provider="glm", api_key_env="GLM_API_KEY",
    base_url="https://open.bigmodel.cn/api/paas/v4", enabled=True,
    temperature=0.7, max_completion_tokens=8192, timeout_seconds=120,
)
config.models["executor"] = glm_config
config.models["primary_auditor"] = glm_config.model_copy(update={"temperature": 0.5})
config.models["adversarial_auditor"] = glm_config.model_copy(update={"temperature": 1.0})
config.models["summarizer"] = glm_config
config.models["report_writer"] = glm_config
config.runtime.max_iterations = 1
config.runtime.max_wall_time_minutes = 15
config.probe.timeout_seconds = 30

output_dir = PROJECT_ROOT / "runs" / "glm_ablation_21tasks"
output_dir.mkdir(parents=True, exist_ok=True)

all_results = []
completed_keys = set()
checkpoint_path = output_dir / "checkpoint.json"
if checkpoint_path.exists():
    try:
        ckpt = json.loads(checkpoint_path.read_text())
        all_results = ckpt.get("results", [])
        for r in all_results:
            key = f"{r['task_id']}::{r['metrics'].get('baseline_kind', 'bagel_full')}"
            completed_keys.add(key)
        print(f"Resumed: {len(all_results)} completed", flush=True)
    except Exception:
        all_results = []
        completed_keys = set()

if not os.environ.get("GLM_API_KEY"):
    print("GLM_API_KEY is not set; export it or place it in .env", flush=True)
    sys.exit(1)

total = len(tasks) * len(ABLATION_KINDS)
run_idx = len(all_results)
PER_RUN_TIMEOUT = int(os.environ.get("BAGEL_GLM_PER_RUN_TIMEOUT", "300"))

print(f"Total: {len(tasks)} tasks x {len(ABLATION_KINDS)} agents = {total} runs", flush=True)
print(f"Per-run timeout: {PER_RUN_TIMEOUT}s", flush=True)

start_time = time.time()

for task in tasks:
    for kind in ABLATION_KINDS:
        key = f"{task.task_id}::{kind}"
        if key in completed_keys:
            continue

        run_idx += 1
        opts = {"expose_oracle_metadata": True} if kind == "bagel_full" else {}
        agent = AgentConfig(name=kind, kind=kind, budget_iterations=1, options=opts)

        t0 = time.time()
        try:
            result = run_agent_with_process_timeout(config, task, agent, timeout_seconds=PER_RUN_TIMEOUT)
            elapsed = time.time() - t0
            result_data = result.model_dump(mode="json")
            status = "OK" if result.success else "FAIL"
        except _TimeoutError:
            elapsed = time.time() - t0
            result_data = {
                "run_id": f"timeout_{task.task_id}_{kind}",
                "task_id": task.task_id, "success": False, "final_patch": "",
                "metrics": {"baseline_kind": kind, "timeout": True, "timeout_seconds": PER_RUN_TIMEOUT, "wall_clock_time": elapsed},
            }
            status = "TIMEOUT"
        except Exception as exc:
            elapsed = time.time() - t0
            result_data = {
                "run_id": f"error_{task.task_id}_{kind}",
                "task_id": task.task_id, "success": False, "final_patch": "",
                "metrics": {"baseline_kind": kind, "error": str(exc)[:200], "wall_clock_time": elapsed},
            }
            status = "ERROR"

        all_results.append(result_data)
        print(f"[{run_idx}/{total}] {task.task_id} / {kind} ... {status} ({elapsed:.1f}s)", flush=True)

        # Checkpoint every run
        checkpoint_path.write_text(json.dumps({"results": all_results}, indent=2, default=str), encoding="utf-8")

elapsed_total = time.time() - start_time
print(f"\nTotal time: {elapsed_total:.1f}s ({elapsed_total/60:.1f} min)", flush=True)

# Summary
agent_results = {k: [] for k in ABLATION_KINDS}
for r in all_results:
    k = r["metrics"].get("baseline_kind", "bagel_full")
    agent_results.setdefault(k, []).append(r)

print(f"{'Agent':<40} {'Success':>8} {'Total':>8} {'Rate':>8}", flush=True)
for kind in ABLATION_KINDS:
    results = agent_results.get(kind, [])
    successes = sum(1 for r in results if r.get("success"))
    total_count = len(results)
    rate = successes / total_count if total_count > 0 else 0.0
    print(f"{kind:<40} {successes:>8} {total_count:>8} {rate:>8.1%}", flush=True)

total_success = sum(1 for r in all_results if r.get("success"))
print(f"\n{'OVERALL':<40} {total_success:>8} {len(all_results):>8} {total_success/len(all_results) if all_results else 0:>8.1%}", flush=True)

# Save report
report = {
    "suite_id": f"glm_ablation_21tasks_{int(time.time())}",
    "results": all_results,
    "aggregate_metrics": {
        "total_runs": len(all_results),
        "total_success": total_success,
        "final_success_rate": total_success / len(all_results) if all_results else 0.0,
        "elapsed_seconds": elapsed_total,
    },
    "per_agent": {},
}
for kind in ABLATION_KINDS:
    results = agent_results.get(kind, [])
    successes = sum(1 for r in results if r.get("success"))
    t = len(results)
    report["per_agent"][kind] = {"successes": successes, "total": t, "rate": successes / t if t else 0.0}

(output_dir / "combined_report.json").write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
(output_dir / "summary.json").write_text(json.dumps({
    "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
    "model": "glm-5.1", "total_runs": len(all_results),
    "total_success": total_success, "overall_rate": total_success / len(all_results) if all_results else 0.0,
    "elapsed_seconds": elapsed_total,
    "per_agent": report["per_agent"],
}, indent=2), encoding="utf-8")
print(f"Report: {output_dir / 'combined_report.json'}", flush=True)

# Remove checkpoint
if checkpoint_path.exists():
    checkpoint_path.unlink()
