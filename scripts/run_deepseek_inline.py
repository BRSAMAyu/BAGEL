#!/usr/bin/env python3
"""Run DeepSeek theory experiments using inline runner (no subprocess isolation)."""
from __future__ import annotations
import json, os, signal, sys, time, traceback
from pathlib import Path

# Claude Code sends SIGURG to subprocesses; ignore it to avoid death.
signal.signal(signal.SIGURG, signal.SIG_IGN)
signal.signal(signal.SIGINT, signal.SIG_IGN)

import dotenv
dotenv.load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bagel.config.loader import load_config
from bagel.evaluation.baselines import BaselineRunner
from bagel.schemas.task import AgentConfig, CodingTask

sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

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

TARGET_TASK_IDS = {
    "shape_broadcasting_001", "shape_broadcasting_002", "shape_broadcasting_003",
    "shape_broadcasting_004", "dtype_promotion_001", "dtype_promotion_002",
}

def load_tasks():
    suite = json.loads((ROOT / "examples" / "mechanism_dev_v2_suite.json").read_text())
    return [CodingTask.model_validate(t) for t in suite["tasks"] if t["task_id"] in TARGET_TASK_IDS]

def atomic_write(path, data):
    import tempfile, os
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".ckpt_", suffix=".json")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2, default=str)
        os.replace(tmp, path)
    except:
        try: os.unlink(tmp)
        except: pass
        raise

def run_suite(tasks, agents, name, output_path):
    cfg = load_config(ROOT / "configs" / "deepseek_executor.yaml")
    runner = BaselineRunner(cfg)
    total = len(tasks) * len(agents)
    print(f"\n{name}: {len(tasks)} x {len(agents)} = {total}", flush=True)

    cp_path = output_path.parent / f"{output_path.stem}_checkpoint.json"
    completed = set()
    results = []
    if cp_path.exists():
        try:
            ckpt = json.loads(cp_path.read_text())
            results = ckpt["results"]
            for r in results:
                completed.add((r["task_id"], r["metrics"].get("baseline_kind", "bagel_full")))
            print(f"Resumed {len(results)} completed", flush=True)
        except: pass

    run_idx = len(results)
    start_all = time.time()
    for task in tasks:
        for agent in agents:
            key = (task.task_id, agent.kind)
            if key in completed:
                continue
            run_idx += 1
            t0 = time.time()
            try:
                res = runner.run(task, agent)
                rd = res.model_dump(mode="json")
            except Exception as e:
                rd = {"run_id": f"err_{task.task_id}_{agent.kind}", "task_id": task.task_id,
                      "success": False, "final_patch": "",
                      "metrics": {"baseline_kind": agent.kind, "error": str(e)[:300],
                                "wall_clock_time": time.time()-t0}}
            results.append(rd)
            m = rd["metrics"]
            elapsed = time.time() - t0
            print(f"[{run_idx}/{total}] {task.task_id}/{agent.kind}: success={rd['success']} time={elapsed:.1f}s cost=${m.get('model_cost_usd',0):.4f}", flush=True)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(cp_path, {"results": results})

    if cp_path.exists():
        try: cp_path.unlink()
        except: pass
    output_path.write_text(json.dumps({"suite_id": name, "results": results}, indent=2, default=str))
    print(f"Saved to {output_path}", flush=True)

    by_agent = {}
    for r in results:
        k = r["metrics"].get("baseline_kind", "?")
        b = by_agent.setdefault(k, {"runs": 0, "success": 0, "cost": 0.0})
        b["runs"] += 1
        b["success"] += int(r["success"])
        b["cost"] += r["metrics"].get("model_cost_usd", 0)
    print(f"\n{'Agent':<35} {'Pass':>5} {'Tot':>5} {'Rate':>7} {'Cost$':>8}")
    print("-" * 60)
    for k, v in sorted(by_agent.items()):
        rate = v["success"] / v["runs"] if v["runs"] else 0
        print(f"{k:<35} {v['success']:>5} {v['runs']:>5} {rate:>6.1%} ${v['cost']:>7.4f}")
    return results

def main():
    started = time.time()
    tasks = load_tasks()
    print(f"Loaded {len(tasks)} tasks", flush=True)

    # Ablation
    abl_dir = ROOT / "runs" / "deepseek_ablation_mechanism_v21"
    abl_out = abl_dir / "experiment_report.json"
    abl_results = run_suite(tasks, ABLATION_AGENTS, "DeepSeek Ablation", abl_out)

    # Head-to-head
    h2h_dir = ROOT / "runs" / "deepseek_head_to_head_mechanism_v21"
    h2h_out = h2h_dir / "experiment_report.json"
    h2h_results = run_suite(tasks, HEAD_TO_HEAD_AGENTS, "DeepSeek H2H", h2h_out)

    total_time = time.time() - started
    print(f"\nAll done in {total_time:.0f}s ({total_time/60:.1f}min)", flush=True)

if __name__ == "__main__":
    main()