#!/usr/bin/env python3
"""MiniMax full experiment: resume 8 missing ablation + run SWE-bench pilot.
Total concurrency = 8 workers across all work items."""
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

MAX_WORKERS = 8

# ── Ablation work items ──────────────────────────────────────────────
ABLATION_MISSING = [
    ("bagel_no_probe", "bagel_no_probe", 3, {}),
    ("bagel_random_probe", "bagel_random_probe", 3, {}),
    ("bagel_no_safe_revision", "bagel_no_safe_revision", 3, {}),
    ("bagel_no_precommit", "bagel_no_precommit", 3, {}),
    ("bagel_no_omitted_belief", "bagel_no_omitted_belief", 3, {}),
    ("bagel_no_adversarial_probes", "bagel_no_adversarial_probes", 3, {}),
    ("bagel_linear_evidence", "bagel_linear_evidence", 3, {}),
    ("bagel_no_counterfactual_priming", "bagel_no_counterfactual_priming", 3, {}),
]
ABLATION_TASK_ID = "dtype_promotion_002"

# ── SWE-bench work items ─────────────────────────────────────────────
SWEBENCH_AGENTS = [
    ("single_pass", "single_pass", 1, {}),
    ("react", "react", 3, {}),
    ("bagel_full", "bagel_full", 3, {"expose_oracle_metadata": True}),
    ("bagel_no_fig", "bagel_no_fig", 3, {}),
    ("bagel_no_probe", "bagel_no_probe", 3, {}),
]


def _load_mechanism_task(task_id: str) -> CodingTask:
    suite = json.loads((ROOT / "examples" / "mechanism_dev_v2_suite.json").read_text())
    for t in suite["tasks"]:
        if t["task_id"] == task_id:
            return CodingTask.model_validate(t)
    raise ValueError(f"Task {task_id} not found")


def _load_swebench_tasks() -> list[CodingTask]:
    suite = json.loads((ROOT / "benchmarks" / "swebench_verified" / "swebench_verified_pilot_suite.json").read_text())
    return [CodingTask.model_validate(t) for t in suite["tasks"]]


def _atomic_write(path: Path, data: dict):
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


def _run_one(task_data: dict, agent_tuple: tuple, phase: str) -> tuple:
    """Run a single task x agent pair. Returns (task_id, kind, result_dict, phase)."""
    task = CodingTask.model_validate(task_data)
    name, kind, budget, opts = agent_tuple
    agent = AgentConfig(name=name, kind=kind, budget_iterations=budget, options=opts)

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
    return (task.task_id, kind, rd, phase)


def _run_phase(
    work_items: list[tuple[dict, tuple, str]],
    output_path: Path,
    cp_path: Path,
    phase_name: str,
):
    """Run a list of work items with checkpointing."""
    results = []
    completed = set()
    if cp_path.exists():
        try:
            ckpt = json.loads(cp_path.read_text())
            results = ckpt.get("results", [])
            for r in results:
                key = (r["task_id"], r["metrics"].get("baseline_kind", "?"))
                completed.add(key)
            print(f"[{phase_name}] Resumed {len(results)} completed", flush=True)
        except: pass

    remaining = [
        (td, at, ph) for td, at, ph in work_items
        if (td["task_id"], at[1]) not in completed
    ]

    total = len(work_items)
    print(f"[{phase_name}] {len(results)}/{total} done, {len(remaining)} remaining", flush=True)

    if not remaining:
        print(f"[{phase_name}] All done from checkpoint!", flush=True)
        return results

    run_idx = len(results)
    with ProcessPoolExecutor(max_workers=MAX_WORKERS) as pool:
        futures = {
            pool.submit(_run_one, td, at, ph): (td["task_id"], at[1])
            for td, at, ph in remaining
        }
        for future in as_completed(futures, timeout=600 * len(remaining)):
            task_id, kind = futures[future]
            run_idx += 1
            try:
                _, _, rd, phase = future.result(timeout=300)
            except Exception as e:
                rd = {
                    "run_id": f"err_{task_id}_{kind}",
                    "task_id": task_id,
                    "success": False,
                    "final_patch": "",
                    "metrics": {"baseline_kind": kind, "error": str(e)[:300], "wall_clock_time": 300},
                }
                phase = "?"
            results.append(rd)
            m = rd["metrics"]
            elapsed = m.get("wall_clock_time", 0)
            patch_len = len(rd.get("final_patch", ""))
            print(
                f"[{run_idx}/{total}] [{phase}] {task_id}/{kind}: "
                f"success={rd['success']} time={elapsed:.1f}s "
                f"patch={patch_len}B cost=${m.get('model_cost_usd', 0):.4f}",
                flush=True,
            )
            _atomic_write(cp_path, {"results": results})

    if cp_path.exists():
        try: cp_path.unlink()
        except: pass
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps({"suite_id": phase_name, "results": results}, indent=2, default=str))
    print(f"[{phase_name}] Saved {len(results)} results to {output_path}", flush=True)
    return results


def _print_summary(results: list[dict], label: str):
    by_agent = {}
    for r in results:
        k = r["metrics"].get("baseline_kind", "?")
        b = by_agent.setdefault(k, {"runs": 0, "success": 0, "cost": 0.0})
        b["runs"] += 1
        b["success"] += int(r["success"])
        b["cost"] += r["metrics"].get("model_cost_usd", 0)
    print(f"\n{'='*70}")
    print(f"  {label}")
    print(f"{'='*70}")
    print(f"{'Agent':<35} {'Pass':>5} {'Tot':>5} {'Rate':>7} {'Cost$':>8}")
    print("-" * 60)
    for k, v in sorted(by_agent.items(), key=lambda x: -x[1]["success"] / max(x[1]["runs"], 1)):
        rate = v["success"] / v["runs"] if v["runs"] else 0
        print(f"{k:<35} {v['success']:>5} {v['runs']:>5} {rate:>6.1%} ${v['cost']:>7.4f}")
    total_success = sum(v["success"] for v in by_agent.values())
    total_runs = sum(v["runs"] for v in by_agent.values())
    total_cost = sum(v["cost"] for v in by_agent.values())
    print(f"{'TOTAL':<35} {total_success:>5} {total_runs:>5} {total_success/total_runs:>6.1%} ${total_cost:>7.4f}")


def main():
    started = time.time()
    key = os.environ.get("MINIMAX_API_KEY", "")
    print(f"MiniMax key: {key[:10]}...{key[-6:]}" if key else "NO KEY!", flush=True)

    # ── Build all work items ──────────────────────────────────────
    all_work: list[tuple[dict, tuple, str]] = []

    # Phase 1: Resume 8 missing ablation runs
    ablation_task = _load_mechanism_task(ABLATION_TASK_ID)
    ablation_td = ablation_task.model_dump(mode="json")
    for agent_t in ABLATION_MISSING:
        all_work.append((ablation_td, agent_t, "ablation_resume"))

    # Phase 2: SWE-bench pilot (20 tasks x 5 agents = 100 runs)
    swebench_tasks = _load_swebench_tasks()
    for task in swebench_tasks:
        td = task.model_dump(mode="json")
        for agent_t in SWEBENCH_AGENTS:
            all_work.append((td, agent_t, "swebench"))

    print(f"\nWork plan: {len(ABLATION_MISSING)} ablation + "
          f"{len(swebench_tasks)}x{len(SWEBENCH_AGENTS)}={len(swebench_tasks)*len(SWEBENCH_AGENTS)} swebench "
          f"= {len(all_work)} total, concurrency={MAX_WORKERS}", flush=True)

    # ── Run with unified checkpoint ───────────────────────────────
    output_dir = ROOT / "runs" / "minimax_full_experiment"
    output_dir.mkdir(parents=True, exist_ok=True)
    cp_path = output_dir / "checkpoint.json"
    out_path = output_dir / "experiment_report.json"

    results = _run_phase(all_work, out_path, cp_path, "MiniMax Full")

    # ── Summaries ─────────────────────────────────────────────────
    ablation_results = [r for r in results if r["metrics"].get("baseline_kind", "").startswith("bagel_")
                        and r["task_id"] == ABLATION_TASK_ID]
    swebench_results = [r for r in results if r["task_id"] != ABLATION_TASK_ID or
                        not r["metrics"].get("baseline_kind", "").startswith("bagel_")]

    # More precise split
    ablation_results = [r for r in results if r["task_id"] == ABLATION_TASK_ID]
    swebench_results = [r for r in results if r["task_id"] != ABLATION_TASK_ID]

    if ablation_results:
        _print_summary(ablation_results, "Ablation Resume (dtype_promotion_002)")

    if swebench_results:
        _print_summary(swebench_results, "SWE-bench Verified Pilot")

    _print_summary(results, "OVERALL")

    total_time = time.time() - started
    print(f"\nAll done in {total_time:.0f}s ({total_time / 60:.1f}min)", flush=True)


if __name__ == "__main__":
    main()
