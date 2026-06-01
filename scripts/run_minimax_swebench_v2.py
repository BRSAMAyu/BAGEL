#!/usr/bin/env python3
"""Resume MiniMax SWE-bench experiment with fixed SWE-bench pipeline.
Tasks: 5 Django SWE-bench + 1 Synthetic (6 total), single_pass agent only.
Concurrency = 2 (reduced from 8 to avoid 429 rate limits)."""
from __future__ import annotations

import json, os, signal, sys, time, dotenv
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

signal.signal(signal.SIGURG, signal.SIG_IGN)
signal.signal(signal.SIGINT, signal.SIG_IGN)

sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

dotenv.load_dotenv(Path(__file__).resolve().parent.parent / ".env", override=True)

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from bagel.config.loader import load_config
from bagel.evaluation.baselines import BaselineRunner
from bagel.schemas.task import AgentConfig, CodingTask

MAX_WORKERS = 2  # Reduced to avoid 429 rate limits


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


def _run_one(task_data: dict, agent_name: str, agent_kind: str) -> dict:
    task = CodingTask.model_validate(task_data)
    agent = AgentConfig(name=agent_name, kind=agent_kind, budget_iterations=1, options={})

    cfg = load_config(ROOT / "configs" / "minimax_executor.yaml")
    cfg.runtime.max_iterations = 1
    cfg.runtime.max_wall_time_minutes = 10
    runner = BaselineRunner(cfg)

    t0 = time.time()
    try:
        res = runner.run(task, agent)
        rd = res.model_dump(mode="json")
    except Exception as e:
        rd = {
            "run_id": f"err_{task.task_id}_{agent_kind}",
            "task_id": task.task_id,
            "success": False,
            "final_patch": "",
            "metrics": {
                "baseline_kind": agent_kind,
                "error": str(e)[:300],
                "wall_clock_time": time.time() - t0,
            },
        }
    m = rd["metrics"]
    m["wall_clock_time"] = time.time() - t0
    return rd


def main():
    started = time.time()
    key = os.environ.get("MINIMAX_API_KEY", "")
    print(f"MiniMax key: {key[:10]}...{key[-6:]}" if key else "NO KEY!", flush=True)

    # Load new pilot suite (5 Django SWE-bench + 1 Synthetic)
    suite = json.loads((ROOT / "benchmarks" / "swebench_verified" / "swebench_verified_pilot_suite.json").read_text())
    tasks = suite["tasks"]
    print(f"Loaded {len(tasks)} tasks from {suite.get('suite_id', 'unknown')}")
    for t in tasks:
        is_swebench = bool(t.get("metadata", {}).get("fail_to_pass"))
        print(f"  {t['task_id']}: is_swebench={is_swebench}")

    # Build work items
    work_items = []
    for task in tasks:
        td = task.model_dump(mode="json") if hasattr(task, 'model_dump') else task
        # Use single_pass for all tasks
        work_items.append((td, "single_pass", "single_pass"))

    print(f"\nWork plan: {len(work_items)} tasks, concurrency={MAX_WORKERS}", flush=True)

    # Output paths
    output_dir = ROOT / "runs" / "minimax_swebench_v2"
    output_dir.mkdir(parents=True, exist_ok=True)
    cp_path = output_dir / "checkpoint.json"
    out_path = output_dir / "experiment_report.json"

    # Load checkpoint if exists
    results = []
    completed = set()
    if cp_path.exists():
        try:
            ckpt = json.loads(cp_path.read_text())
            results = ckpt.get("results", [])
            for r in results:
                completed.add((r["task_id"], r["metrics"].get("baseline_kind", "?")))
            print(f"Resumed {len(results)} completed", flush=True)
        except: pass

    remaining = [(td, name, kind) for td, name, kind in work_items if (td["task_id"], kind) not in completed]
    total = len(work_items)
    print(f"{len(results)}/{total} done, {len(remaining)} remaining", flush=True)

    if not remaining:
        print("All done from checkpoint!", flush=True)
    else:
        run_idx = len(results)
        with ProcessPoolExecutor(max_workers=MAX_WORKERS) as pool:
            futures = {
                pool.submit(_run_one, td, name, kind): (td["task_id"], kind)
                for td, name, kind in remaining
            }
            for future in as_completed(futures, timeout=600 * len(remaining)):
                task_id, kind = futures[future]
                run_idx += 1
                try:
                    rd = future.result(timeout=300)
                    results.append(rd)
                except Exception as e:
                    rd = {
                        "run_id": f"err_{task_id}_{kind}",
                        "task_id": task_id,
                        "success": False,
                        "final_patch": "",
                        "metrics": {"baseline_kind": kind, "error": str(e)[:300], "wall_clock_time": 300},
                    }
                    results.append(rd)

                m = rd["metrics"]
                elapsed = m.get("wall_clock_time", 0)
                patch_len = len(rd.get("final_patch", ""))
                swebench_eval = m.get("swebench_eval_detail", "")
                print(
                    f"[{run_idx}/{total}] {task_id}/{kind}: "
                    f"success={rd['success']} time={elapsed:.1f}s "
                    f"patch={patch_len}B cost=${m.get('model_cost_usd', 0):.6f}"
                    f"{' eval=' + swebench_eval[:80] if swebench_eval else ''}",
                    flush=True,
                )
                _atomic_write(cp_path, {"results": results})

        # Clean up checkpoint
        if cp_path.exists():
            try: cp_path.unlink()
            except: pass

    # Save final report
    out_path.write_text(json.dumps({"suite_id": suite.get("suite_id", "unknown"), "results": results}, indent=2, default=str))
    print(f"\nSaved {len(results)} results to {out_path}", flush=True)

    # Summary
    by_agent = {}
    for r in results:
        k = r["metrics"].get("baseline_kind", "?")
        b = by_agent.setdefault(k, {"runs": 0, "success": 0, "cost": 0.0})
        b["runs"] += 1
        b["success"] += int(r["success"])
        b["cost"] += r["metrics"].get("model_cost_usd", 0)
    print(f"\n{'='*70}")
    print(f"  SWE-bench v2 Results")
    print(f"{'='*70}")
    print(f"{'Agent':<35} {'Pass':>5} {'Tot':>5} {'Rate':>7} {'Cost$':>8}")
    print("-" * 60)
    for k, v in sorted(by_agent.items(), key=lambda x: -x[1]["success"] / max(x[1]["runs"], 1)):
        rate = v["success"] / v["runs"] if v["runs"] else 0
        print(f"{k:<35} {v['success']:>5} {v['runs']:>5} {rate:>6.1%} ${v['cost']:>7.6f}")
    total_success = sum(v["success"] for v in by_agent.values())
    total_runs = sum(v["runs"] for v in by_agent.values())
    print(f"{'TOTAL':<35} {total_success:>5} {total_runs:>5} {total_success/total_runs:>6.1%}")

    elapsed_total = time.time() - started
    print(f"\nAll done in {elapsed_total:.0f}s ({elapsed_total / 60:.1f}min)", flush=True)


if __name__ == "__main__":
    main()
