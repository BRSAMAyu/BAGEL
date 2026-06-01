#!/usr/bin/env python3
"""MiniMax 5-way parallel: H2H (8 agents × 6 tasks) + Ablation (10 agents × 6 tasks)."""
from __future__ import annotations

import json, os, signal, sys, time
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

signal.signal(signal.SIGURG, signal.SIG_IGN)
signal.signal(signal.SIGINT, signal.SIG_IGN)

sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

import dotenv
dotenv.load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bagel.config.loader import load_config
from bagel.evaluation.baselines import BaselineRunner
from bagel.schemas.task import AgentConfig, CodingTask

TARGET_IDS = {
    "shape_broadcasting_001", "shape_broadcasting_002", "shape_broadcasting_003",
    "shape_broadcasting_004", "dtype_promotion_001", "dtype_promotion_002",
}

H2H_AGENTS = [
    ("single_pass", "single_pass", 1, {}),
    ("react", "react", 3, {}),
    ("reflexion", "reflexion", 3, {}),
    ("fixed_multi_agent", "fixed_multi_agent", 3, {}),
    ("codex_like", "codex_like", 3, {}),
    ("claude_like", "claude_like", 3, {}),
    ("openhands_like", "openhands_like", 3, {}),
    ("direct_local_retry", "direct_local_retry", 3, {}),
]

ABLATION_AGENTS = [
    ("bagel_full", "bagel_full", 3, {"expose_oracle_metadata": True}),
    ("bagel_no_fig", "bagel_no_fig", 3, {}),
    ("bagel_no_probe", "bagel_no_probe", 3, {}),
    ("bagel_random_probe", "bagel_random_probe", 3, {}),
    ("bagel_no_safe_revision", "bagel_no_safe_revision", 3, {}),
    ("bagel_no_precommit", "bagel_no_precommit", 3, {}),
    ("bagel_no_omitted_belief", "bagel_no_omitted_belief", 3, {}),
    ("bagel_no_adversarial_probes", "bagel_no_adversarial_probes", 3, {}),
    ("bagel_linear_evidence", "bagel_linear_evidence", 3, {}),
    ("bagel_no_counterfactual_priming", "bagel_no_counterfactual_priming", 3, {}),
]


def _load_tasks():
    suite = json.loads((ROOT / "examples" / "mechanism_dev_v2_suite.json").read_text())
    return [CodingTask.model_validate(t) for t in suite["tasks"] if t["task_id"] in TARGET_IDS]


def _atomic_write(path, data):
    import tempfile
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".ckpt_", suffix=".json")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=2, default=str)
        os.replace(tmp, path)
    except:
        try: os.unlink(tmp)
        except: pass
        raise


def _run_one(task_data, agent_tuple):
    """Run a single task×agent pair in a worker process. Returns result dict."""
    task = CodingTask.model_validate(task_data)
    name, kind, budget, opts = agent_tuple
    agent = AgentConfig(name=name, kind=kind, budget_iterations=budget, options=opts)

    # Each worker creates its own config + runner (process isolation)
    cfg = load_config(ROOT / "configs" / "minimax_executor.yaml")
    cfg.runtime.max_iterations = budget
    cfg.runtime.max_wall_time_minutes = 10
    runner = BaselineRunner(cfg)

    t0 = time.time()
    try:
        res = runner.run(task, agent)
        rd = res.model_dump(mode="json")
    except Exception as e:
        rd = {
            "run_id": f"err_{task.task_id}_{kind}",
            "task_id": task.task_id,
            "success": False,
            "final_patch": "",
            "metrics": {
                "baseline_kind": kind,
                "error": str(e)[:300],
                "wall_clock_time": time.time() - t0,
            },
        }
    m = rd["metrics"]
    m["wall_clock_time"] = time.time() - t0
    return (task.task_id, kind, rd)


def _run_phase(tasks, agents, phase_name, output_dir, max_workers=5, timeout=300):
    output_dir = ROOT / output_dir
    output_dir.mkdir(parents=True, exist_ok=True)
    cp_path = output_dir / "experiment_report_checkpoint.json"
    out_path = output_dir / "experiment_report.json"

    # Load checkpoint
    results = []
    completed = set()
    if cp_path.exists():
        try:
            ckpt = json.loads(cp_path.read_text())
            results = ckpt.get("results", [])
            for r in results:
                completed.add((r["task_id"], r["metrics"].get("baseline_kind", "bagel_full")))
            print(f"[{phase_name}] Resumed {len(results)} completed", flush=True)
        except: pass

    # Build work items
    work = []
    for task in tasks:
        for agent_t in agents:
            key = (task.task_id, agent_t[1])
            if key not in completed:
                work.append((task.model_dump(mode="json"), agent_t))

    total = len(tasks) * len(agents)
    print(f"\n[{phase_name}] {len(results)}/{total} done, {len(work)} remaining, workers={max_workers}", flush=True)

    if not work:
        print(f"[{phase_name}] All done from checkpoint!", flush=True)
    else:
        run_idx = len(results)
        with ProcessPoolExecutor(max_workers=max_workers) as pool:
            futures = {
                pool.submit(_run_one, td, at): (td["task_id"], at[1])
                for td, at in work
            }
            for future in as_completed(futures, timeout=timeout * len(work)):
                task_id, kind = futures[future]
                run_idx += 1
                try:
                    _, _, rd = future.result(timeout=timeout)
                except Exception as e:
                    rd = {
                        "run_id": f"err_{task_id}_{kind}",
                        "task_id": task_id,
                        "success": False,
                        "final_patch": "",
                        "metrics": {"baseline_kind": kind, "error": str(e)[:300], "wall_clock_time": timeout},
                    }
                results.append(rd)
                m = rd["metrics"]
                elapsed = m.get("wall_clock_time", 0)
                print(
                    f"[{run_idx}/{total}] {task_id}/{kind}: "
                    f"success={rd['success']} time={elapsed:.1f}s "
                    f"cost=${m.get('model_cost_usd', 0):.4f}",
                    flush=True,
                )
                _atomic_write(cp_path, {"results": results})

    # Finalize
    if cp_path.exists():
        try: cp_path.unlink()
        except: pass
    out_path.write_text(json.dumps({"suite_id": phase_name, "results": results}, indent=2, default=str))
    print(f"[{phase_name}] Saved {len(results)} results to {out_path}", flush=True)

    # Summary
    by_agent = {}
    for r in results:
        k = r["metrics"].get("baseline_kind", "?")
        b = by_agent.setdefault(k, {"runs": 0, "success": 0, "cost": 0.0})
        b["runs"] += 1
        b["success"] += int(r["success"])
        b["cost"] += r["metrics"].get("model_cost_usd", 0)
    print(f"\n{'Agent':<35} {'Pass':>5} {'Tot':>5} {'Rate':>7} {'Cost$':>8}")
    print("-" * 60)
    for k, v in sorted(by_agent.items(), key=lambda x: -x[1]["success"] / max(x[1]["runs"], 1)):
        rate = v["success"] / v["runs"] if v["runs"] else 0
        print(f"{k:<35} {v['success']:>5} {v['runs']:>5} {rate:>6.1%} ${v['cost']:>7.4f}")
    return results


def main():
    started = time.time()
    tasks = _load_tasks()
    print(f"Loaded {len(tasks)} tasks", flush=True)

    key = os.environ.get("MINIMAX_API_KEY", "")
    print(f"MiniMax key: {key[:10]}...{key[-6:]}" if key else "NO KEY!", flush=True)

    # Phase 1: H2H (8 × 6 = 48 runs)
    h2h = _run_phase(
        tasks, H2H_AGENTS, "MiniMax H2H",
        "runs/minimax_h2h_mechanism_v21",
        max_workers=5, timeout=300,
    )

    # Phase 2: Ablation (10 × 6 = 60 runs)
    abl = _run_phase(
        tasks, ABLATION_AGENTS, "MiniMax Ablation",
        "runs/minimax_ablation_mechanism_v21",
        max_workers=5, timeout=600,
    )

    total_time = time.time() - started
    print(f"\nAll done in {total_time:.0f}s ({total_time / 60:.1f}min)", flush=True)


if __name__ == "__main__":
    main()
