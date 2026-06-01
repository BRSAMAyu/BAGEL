#!/usr/bin/env python3
"""Run DeepSeek theory experiments - head-to-head (fast agents) then ablation."""
from __future__ import annotations
import sys
import os
import json
import time
import dotenv
from pathlib import Path

dotenv.load_dotenv('.env', override=True)
sys.path.insert(0, '.')

from bagel.config.loader import load_config
from bagel.evaluation.runner import _TimeoutError, run_agent_with_process_timeout
from bagel.schemas.task import CodingTask, AgentConfig

key = os.environ.get('DEEPSEEK_API_KEY', '')
print(f"Key: {key[:8]}...{key[-4:]}" if key else "NO KEY", flush=True)

TARGET_IDS = {
    "shape_broadcasting_001", "shape_broadcasting_002", "shape_broadcasting_003",
    "shape_broadcasting_004", "dtype_promotion_001", "dtype_promotion_002",
}
tasks = [CodingTask.model_validate(t) for t in
    json.loads(Path('examples/mechanism_dev_v2_suite.json').read_text())['tasks']
    if t['task_id'] in TARGET_IDS]
print(f"Loaded {len(tasks)} tasks", flush=True)

cfg = load_config(Path('configs/deepseek_executor.yaml'))
cfg.runtime.max_iterations = 3
SLOW_AGENT_KINDS = {"reflexion", "fixed_multi_agent", "claude_like"}
SLOW_AGENT_TIMEOUT = int(os.environ.get("BAGEL_SLOW_AGENT_TIMEOUT", "120"))
H2H_AGENT_TIMEOUT = int(os.environ.get("BAGEL_H2H_AGENT_TIMEOUT", "300"))
ABLATION_AGENT_TIMEOUT = int(os.environ.get("BAGEL_ABLATION_AGENT_TIMEOUT", "600"))

# Quick API test
from bagel.models.gateway import ModelGateway, ChatMessage
gw = ModelGateway()
ec = cfg.models.get('executor')
parsed, resp = gw.complete_structured('executor', ec, [ChatMessage(role='user', content='Reply: OK')], str)
print(f"API OK: {resp.raw_text}", flush=True)

def timeout_for(kind, default_timeout):
    return SLOW_AGENT_TIMEOUT if kind in SLOW_AGENT_KINDS else default_timeout

# === HEAD-TO-HEAD ===
h2h_dir = Path('runs/deepseek_head_to_head_mechanism_v21')
h2h_cp = h2h_dir / 'experiment_report_checkpoint.json'
h2h_out = h2h_dir / 'experiment_report.json'

results = []
completed = set()
if h2h_cp.exists():
    try:
        ckpt = json.loads(h2h_cp.read_text())
        results = ckpt.get('results', [])
        for r in results: completed.add((r['task_id'], r['metrics'].get('baseline_kind','bagel_full')))
        print(f"H2H: Resumed {len(results)} completed", flush=True)
    except: pass

agents = [
    ('single_pass','single_pass',1,{}),
    ('react','react',3,{}),
    ('reflexion','reflexion',3,{}),
    ('fixed_multi_agent','fixed_multi_agent',3,{}),
    ('codex_like','codex_like',3,{}),
    ('claude_like','claude_like',3,{}),
    ('openhands_like','openhands_like',3,{}),
    ('direct_local_retry','direct_local_retry',3,{}),
]

total = len(tasks)*len(agents)
print(f"\nH2H: {len(results)}/{total} done, starting...", flush=True)
h2h_start = time.time()

for task in tasks:
    for name,kind,budget,opts in agents:
        key = (task.task_id, kind)
        if key in completed: continue
        agent = AgentConfig(name=name, kind=kind, budget_iterations=budget, options=opts)
        start = time.time()
        timeout_s = timeout_for(kind, H2H_AGENT_TIMEOUT)
        try:
            res = run_agent_with_process_timeout(cfg, task, agent, timeout_seconds=timeout_s)
            rd = res.model_dump(mode='json')
        except _TimeoutError:
            rd = {'run_id':f'to_{task.task_id}_{kind}','task_id':task.task_id,'success':False,'final_patch':'',
                  'metrics':{'baseline_kind':kind,'timeout':True,'timeout_seconds':timeout_s,'wall_clock_time':time.time()-start}}
        except Exception as e:
            rd = {'run_id':f'err_{task.task_id}_{kind}','task_id':task.task_id,'success':False,'final_patch':'',
                  'metrics':{'baseline_kind':kind,'error':str(e)[:300],'wall_clock_time':time.time()-start}}
        results.append(rd)
        m = rd.get('metrics',{})
        elapsed = time.time()-start
        print(f"[{len(results)}/{total}] {task.task_id}/{kind}: success={rd['success']} time={elapsed:.1f}s tok={m.get('token_in',0)}/{m.get('token_out',0)} cost=${m.get('model_cost_usd',0):.4f}", flush=True)
        h2h_dir.mkdir(parents=True, exist_ok=True)
        h2h_cp.write_text(json.dumps({'results':results}, indent=2, default=str))

h2h_elapsed = time.time() - h2h_start
if h2h_cp.exists():
    try: h2h_cp.unlink()
    except: pass
h2h_out.write_text(json.dumps({'suite_id':'deepseek_h2h','results':results}, indent=2, default=str))
print(f"\nH2H DONE: {len(results)} results in {h2h_elapsed:.0f}s ({h2h_elapsed/60:.1f}min)", flush=True)

by_agent = {}
for r in results:
    k = r['metrics'].get('baseline_kind','?')
    b = by_agent.setdefault(k, {'runs':0,'success':0,'cost':0.0})
    b['runs'] += 1; b['success'] += int(r['success']); b['cost'] += r['metrics'].get('model_cost_usd',0)
print(f"\n{'Agent':<30} {'Pass':>5} {'Tot':>5} {'Rate':>7} {'Cost$':>8}")
print('-'*60)
for k,v in sorted(by_agent.items()):
    rate = v['success']/v['runs'] if v['runs'] else 0
    print(f"{k:<30} {v['success']:>5} {v['runs']:>5} {rate:>6.1%} ${v['cost']:>7.4f}")

# === ABLATION ===
abl_dir = Path('runs/deepseek_ablation_mechanism_v21')
abl_cp = abl_dir / 'experiment_report_checkpoint.json'
abl_out = abl_dir / 'experiment_report.json'

results_a = []
completed_a = set()
if abl_cp.exists():
    try:
        ckpt = json.loads(abl_cp.read_text())
        results_a = ckpt.get('results', [])
        for r in results_a: completed_a.add((r['task_id'], r['metrics'].get('baseline_kind','bagel_full')))
        print(f"\nAblation: Resumed {len(results_a)} completed", flush=True)
    except: pass

agents_a = [
    ('bagel_full','bagel_full',3,{'expose_oracle_metadata':True}),
    ('bagel_no_fig','bagel_no_fig',3,{}),
    ('bagel_no_probe','bagel_no_probe',3,{}),
    ('bagel_random_probe','bagel_random_probe',3,{}),
    ('bagel_no_safe_revision','bagel_no_safe_revision',3,{}),
    ('bagel_no_precommit','bagel_no_precommit',3,{}),
    ('bagel_no_omitted_belief','bagel_no_omitted_belief',3,{}),
    ('bagel_no_adversarial_probes','bagel_no_adversarial_probes',3,{}),
    ('bagel_linear_evidence','bagel_linear_evidence',3,{}),
    ('bagel_no_counterfactual_priming','bagel_no_counterfactual_priming',3,{}),
]

total_a = len(tasks)*len(agents_a)
print(f"\nAblation: {len(results_a)}/{total_a} done, starting...", flush=True)
abl_start = time.time()

for task in tasks:
    for name,kind,budget,opts in agents_a:
        key = (task.task_id, kind)
        if key in completed_a: continue
        agent = AgentConfig(name=name, kind=kind, budget_iterations=budget, options=opts)
        start = time.time()
        timeout_s = timeout_for(kind, ABLATION_AGENT_TIMEOUT)
        try:
            res = run_agent_with_process_timeout(cfg, task, agent, timeout_seconds=timeout_s)
            rd = res.model_dump(mode='json')
        except _TimeoutError:
            rd = {'run_id':f'to_{task.task_id}_{kind}','task_id':task.task_id,'success':False,'final_patch':'',
                  'metrics':{'baseline_kind':kind,'timeout':True,'timeout_seconds':timeout_s,'wall_clock_time':time.time()-start}}
        except Exception as e:
            rd = {'run_id':f'err_{task.task_id}_{kind}','task_id':task.task_id,'success':False,'final_patch':'',
                  'metrics':{'baseline_kind':kind,'error':str(e)[:300],'wall_clock_time':time.time()-start}}
        results_a.append(rd)
        m = rd.get('metrics',{})
        elapsed = time.time()-start
        print(f"[{len(results_a)}/{total_a}] {task.task_id}/{kind}: success={rd['success']} time={elapsed:.1f}s tok={m.get('token_in',0)}/{m.get('token_out',0)} cost=${m.get('model_cost_usd',0):.4f}", flush=True)
        abl_dir.mkdir(parents=True, exist_ok=True)
        abl_cp.write_text(json.dumps({'results':results_a}, indent=2, default=str))

abl_elapsed = time.time() - abl_start
if abl_cp.exists():
    try: abl_cp.unlink()
    except: pass
abl_out.write_text(json.dumps({'suite_id':'deepseek_ablation','results':results_a}, indent=2, default=str))
print(f"\nAblation DONE: {len(results_a)} results in {abl_elapsed:.0f}s ({abl_elapsed/60:.1f}min)", flush=True)

by_agent_a = {}
for r in results_a:
    k = r['metrics'].get('baseline_kind','?')
    b = by_agent_a.setdefault(k, {'runs':0,'success':0,'cost':0.0})
    b['runs'] += 1; b['success'] += int(r['success']); b['cost'] += r['metrics'].get('model_cost_usd',0)
print(f"\n{'Agent':<35} {'Pass':>5} {'Tot':>5} {'Rate':>7} {'Cost$':>8}")
print('-'*65)
for k,v in sorted(by_agent_a.items()):
    rate = v['success']/v['runs'] if v['runs'] else 0
    print(f"{k:<35} {v['success']:>5} {v['runs']:>5} {rate:>6.1%} ${v['cost']:>7.4f}")

# Combined
all_r = results + results_a
by_all = {}
for r in all_r:
    k = r['metrics'].get('baseline_kind','?')
    b = by_all.setdefault(k, {'runs':0,'success':0,'cost':0.0})
    b['runs'] += 1; b['success'] += int(r['success'])
    b['cost'] += r['metrics'].get('model_cost_usd',0)

print(f"\n{'='*75}")
print(f"  COMBINED RESULTS SUMMARY (DeepSeek)")
print(f"{'='*75}")
print(f"{'Agent':<35} {'Pass':>5} {'Tot':>5} {'Rate':>7} {'Cost$':>8}")
print('-'*65)
for k,v in sorted(by_all.items()):
    rate = v['success']/v['runs'] if v['runs'] else 0
    print(f"{k:<35} {v['success']:>5} {v['runs']:>5} {rate:>6.1%} ${v['cost']:>7.4f}")
total_runs = sum(v['runs'] for v in by_all.values())
total_success = sum(v['success'] for v in by_all.values())
total_cost = sum(v['cost'] for v in by_all.values())
print(f"\nTotal: {total_success}/{total_runs} ({total_success/total_runs:.1%}), Cost: ${total_cost:.4f}")
print("\nDone!", flush=True)
