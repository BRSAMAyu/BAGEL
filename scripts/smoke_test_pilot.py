#!/usr/bin/env python3
"""Smoke test: run a few agents on psf__requests-1142 to verify pipeline."""
import sys
import os
import json
import time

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
from bagel.schemas.task import AgentConfig

cfg = load_config(Path("configs/swebench_verified_executor.yaml"))
tasks, agents, _ = load_benchmark_suite(Path("configs/swebench_verified_pilot.yaml"))
target = [t for t in tasks if t.task_id == "psf__requests-1142"][0]

# Test with 2 lightweight agents: single_pass and react (limited iterations)
test_agents = [
    AgentConfig(name="test_single_pass", kind="single_pass", budget_iterations=1),
    AgentConfig(name="test_react", kind="react", budget_iterations=2),
]

runner = ExperimentRunner(cfg)
for agent in test_agents:
    print(f"\n--- Running {agent.kind} on {target.task_id} ---")
    sys.stdout.flush()
    start = time.time()
    try:
        result = runner.baselines.run(target, agent)
        elapsed = time.time() - start
        m = result.metrics
        print(f"  success={result.success}")
        print(f"  time={elapsed:.1f}s")
        print(f"  token_in={m.get('token_in', 0)} token_out={m.get('token_out', 0)}")
        print(f"  cost=${m.get('model_cost_usd', 0):.4f}")
        print(f"  iterations={m.get('iterations', 0)} tool_calls={m.get('tool_call_count', 0)}")
        print(f"  patch={'yes' if result.final_patch else 'none'} ({len(result.final_patch)} chars)")
        sys.stdout.flush()
    except Exception as e:
        elapsed = time.time() - start
        import traceback
        print(f"  ERROR after {elapsed:.1f}s: {e}")
        traceback.print_exc()
        sys.stdout.flush()

print("\nSmoke test complete.")
sys.stdout.flush()
