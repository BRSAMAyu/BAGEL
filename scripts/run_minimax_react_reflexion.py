#!/usr/bin/env python3
"""Run react + reflexion on non-Django/SymPy tasks from the SWE-bench Verified pilot."""
import sys, os, time, json
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)
os.environ["PYTHONUNBUFFERED"] = "1"

from dotenv import load_dotenv
load_dotenv(os.path.join(ROOT, ".env"))
from pathlib import Path
from bagel.config.loader import load_config
from bagel.benchmarks.manifest import load_benchmark_suite
from bagel.evaluation.runner import ExperimentRunner
from bagel.schemas.task import AgentConfig, TaskResult

cfg = load_config(Path('configs/swebench_verified_executor.yaml'))
tasks, agents, _ = load_benchmark_suite(Path('configs/swebench_verified_pilot.yaml'))

# Skip Django/SymPy tasks (non-standard test commands that hang)
skip_ids = {t.task_id for t in tasks if 'django' in t.task_id or 'sympy' in t.task_id}
tasks_filtered = [t for t in tasks if t.task_id not in skip_ids]
print(f"Running on {len(tasks_filtered)} tasks (skipped Django/SymPy)", flush=True)

output_dir = Path('runs/minimax_swebench_verified_pilot')
output_dir.mkdir(parents=True, exist_ok=True)

test_agents = [
    AgentConfig(name='react', kind='react', budget_iterations=5, options={'max_iterations': 5}),
    AgentConfig(name='reflexion', kind='reflexion', budget_iterations=5, options={'max_iterations': 5}),
]

runner = ExperimentRunner(cfg)

for agent in test_agents:
    results = []
    total = len(tasks_filtered)
    start_all = time.time()
    print(f"\n--- Running {agent.kind} on {total} tasks ---", flush=True)

    for i, task in enumerate(tasks_filtered):
        s = time.time()
        try:
            result = runner.baselines.run(task, agent)
        except Exception as e:
            result = TaskResult(
                run_id=f"error_{task.task_id}_{agent.kind}",
                task_id=task.task_id, success=False, final_patch="",
                metrics={"baseline_kind": agent.kind, "error": str(e)[:200]},
            )
        elapsed = time.time() - s
        results.append(result)
        m = result.metrics
        print(f"  [{i+1}/{total}] {task.task_id}: success={result.success} time={elapsed:.1f}s iters={m.get('iterations',0)} cost=${m.get('model_cost_usd',0):.4f}", flush=True)

    elapsed_all = time.time() - start_all
    mins, secs = divmod(int(elapsed_all), 60)
    success = sum(1 for r in results if r.success)
    total_cost = sum(r.metrics.get('model_cost_usd', 0) for r in results)

    print(f"\n{agent.kind} complete: {total} tasks in {mins}m {secs}s", flush=True)
    print(f"Success: {success}/{total} ({success/total:.1%}), Cost: ${total_cost:.4f}", flush=True)

    report_data = {
        "suite_id": f"swebench_verified_pilot_{agent.kind}",
        "results": [r.model_dump(mode="json") for r in results],
        "summary": {"total": total, "success": success, "rate": success/total,
                    "elapsed_seconds": elapsed_all, "total_cost_usd": total_cost}
    }
    (output_dir / f"{agent.kind}_results.json").write_text(
        json.dumps(report_data, indent=2, default=str), encoding="utf-8")
    print(f"Saved to {output_dir / f'{agent.kind}_results.json'}", flush=True)

print(f"\n{'='*80}", flush=True)
print("All baseline agents complete!", flush=True)
