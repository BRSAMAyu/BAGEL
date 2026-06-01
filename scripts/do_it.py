#!/usr/bin/env python3
"""Run react on 12 non-Django/SymPy tasks. Writes progress and results to JSON."""
import sys, os, time, json, signal, atexit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

# Reset all signals
for s in range(1, 64):
    try: signal.signal(s, signal.SIG_DFL)
    except: pass

from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))

from pathlib import Path
from bagel.config.loader import load_config
from bagel.benchmarks.manifest import load_benchmark_suite
from bagel.evaluation.baselines import BaselineRunner
from bagel.schemas.task import AgentConfig, TaskResult

cfg = load_config(Path("configs/swebench_verified_executor.yaml"))
tasks, _, _ = load_benchmark_suite(Path("configs/swebench_verified_pilot.yaml"))
skip_ids = {t.task_id for t in tasks if "django" in t.task_id or "sympy" in t.task_id}
tasks_filtered = [t for t in tasks if t.task_id not in skip_ids]

output_dir = Path("runs/minimax_swebench_verified_pilot")
output_dir.mkdir(parents=True, exist_ok=True)
results_file = output_dir / "react_results.json"

print(f"React on {len(tasks_filtered)} tasks", flush=True)

runner = BaselineRunner(cfg)
agent = AgentConfig(name="react", kind="react", budget_iterations=5, options={"max_iterations": 5})
results = []
start_all = time.time()

for i, task in enumerate(tasks_filtered):
    result = runner.run(task, agent)
    results.append(result)
    elapsed = time.time() - start_all
    print(f"[{i+1}/{len(tasks_filtered)}] {task.task_id}: {result.success} elapsed={elapsed:.0f}s", flush=True)
    # Write partial results after each task
    partial = {
        "suite_id": "swebench_verified_pilot_react",
        "results": [r.model_dump(mode="json") for r in results],
        "summary": {"completed": i+1, "total": len(tasks_filtered), "elapsed_seconds": elapsed}
    }
    results_file.write_text(json.dumps(partial, indent=2, default=str), encoding="utf-8")

elapsed = time.time() - start_all
success = sum(1 for r in results if r.success)
cost = sum(r.metrics.get("model_cost_usd",0) for r in results)
total_tokens = sum(r.metrics.get("token_cost",0) for r in results)
mins, secs = divmod(int(elapsed), 60)
print(f"Done: {success}/{len(tasks_filtered)} ({100*success/len(tasks_filtered):.0f}%), {mins}m {secs}s", flush=True)

final_report = {
    "suite_id": "swebench_verified_pilot_react",
    "results": [r.model_dump(mode="json") for r in results],
    "summary": {"total": len(tasks_filtered), "success": success, "rate": success/len(tasks_filtered),
                "elapsed_seconds": elapsed, "total_cost_usd": cost, "total_tokens": total_tokens}
}
results_file.write_text(json.dumps(final_report, indent=2, default=str), encoding="utf-8")
print(f"Saved to {results_file}", flush=True)