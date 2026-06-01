#!/usr/bin/env python3
"""Run react agent on all 12 non-Django/SymPy SWE-bench Verified pilot tasks."""
import sys, os, time, json, traceback, threading
sys.path.insert(0, '.')
os.environ["PYTHONUNBUFFERED"] = "1"

from dotenv import load_dotenv
load_dotenv('.env')
from pathlib import Path
from bagel.config.loader import load_config
from bagel.benchmarks.manifest import load_benchmark_suite
from bagel.evaluation.baselines import BaselineRunner
from bagel.schemas.task import AgentConfig, TaskResult

cfg = load_config(Path('configs/swebench_verified_executor.yaml'))
tasks, agents, _ = load_benchmark_suite(Path('configs/swebench_verified_pilot.yaml'))

skip_ids = {t.task_id for t in tasks if 'django' in t.task_id or 'sympy' in t.task_id}
tasks_filtered = [t for t in tasks if t.task_id not in skip_ids]
print(f"Running react on {len(tasks_filtered)} tasks (skip Django/SymPy)", flush=True)

output_dir = Path('runs/minimax_swebench_verified_pilot')
output_dir.mkdir(parents=True, exist_ok=True)

react_agent = AgentConfig(name='react', kind='react', budget_iterations=5, options={'max_iterations': 5})
runner = BaselineRunner(cfg)
results = []
start_all = time.time()

for i, task in enumerate(tasks_filtered):
    s = time.time()
    try:
        result = runner.run(task, react_agent)
    except Exception as e:
        result = TaskResult(
            run_id=f"error_{task.task_id}_react",
            task_id=task.task_id, success=False, final_patch="",
            metrics={"baseline_kind": "react", "error": str(e)[:200]},
        )
    elapsed = time.time() - s
    results.append(result)
    m = result.metrics
    print(f"[{i+1}/{len(tasks_filtered)}] {task.task_id}: success={result.success} time={elapsed:.1f}s iters={m.get('iterations',0)} cost=${m.get('model_cost_usd',0):.4f}", flush=True)

elapsed_all = time.time() - start_all
mins, secs = divmod(int(elapsed_all), 60)
success = sum(1 for r in results if r.success)
total_cost = sum(r.metrics.get('model_cost_usd', 0) for r in results)
print(f"\nreact complete: {len(tasks_filtered)} tasks in {mins}m {secs}s", flush=True)
print(f"Success: {success}/{len(tasks_filtered)} ({success/len(tasks_filtered):.1%}), Cost: ${total_cost:.4f}", flush=True)

report_data = {
    "suite_id": "swebench_verified_pilot_react",
    "results": [r.model_dump(mode="json") for r in results],
    "summary": {"total": len(tasks_filtered), "success": success, "rate": success/len(tasks_filtered),
                "elapsed_seconds": elapsed_all, "total_cost_usd": total_cost}
}
(output_dir / "react_results.json").write_text(json.dumps(report_data, indent=2, default=str), encoding="utf-8")
print(f"Saved to {output_dir / 'react_results.json'}", flush=True)
print("Done!", flush=True)