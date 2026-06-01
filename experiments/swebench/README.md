# SWE-bench Evaluation Pipeline

This sub-package manages standard evaluations on `SWE-bench Verified` and `SWE-bench Lite`.

## How to Execute the Pipelines

### 1. Running the Standard SWE-agent / BAGEL Batch Run
For the Phase A/B pilot, prefer the bounded wrapper. It runs four generation
workers, caps logs, disables full trajectory persistence by default, and refuses
to start when free disk is below the storage guard threshold:

```bash
python scripts/run_phase_ab_swebench.py \
    --provider deepseek \
    --phase all \
    --workers 4 \
    --skip-harness

python scripts/run_phase_ab_swebench.py \
    --provider glm \
    --phase all \
    --workers 4 \
    --skip-harness
```

Storage controls:

- `BAGEL_BENCH_MIN_FREE_GIB` defaults to `30 + 2 * (workers - 1)` GiB.
- `BAGEL_BENCH_MAX_OUTPUT_GIB` defaults to `8` GiB per run directory.
- `BAGEL_BENCH_MAX_LOG_MB` defaults to `50` MiB for wrapper logs.
- Full mini-SWE trajectories are opt-in via `--save-trajectories`; predictions,
  manifests, task records, and failures remain the authoritative artifacts.

Execute the pipeline runner specifying task instances and target models:
```bash
python experiments/swebench/scripts/run_sweagent_pipeline.py \
    --instances benchmarks/swebench_verified/swebench_verified_pilot_suite.json \
    --model openai/deepseek-chat \
    --model-api-base https://api.deepseek.com/v1 \
    --model-api-key-env DEEPSEEK_API_KEY \
    --output runs/swebench_bagel_mini/predictions.jsonl \
    --config swebench.yaml \
    --step-limit 250 \
    --cost-limit 5.0 \
    --workers 4 \
    --skip-harness
```

This is the Phase B runner: BAGEL belief-attribution on top of the standard
mini-SWE-agent SWE-bench scaffold. Use `--append` to resume a partially
completed prediction file.

### 2. Running the Control Group Trials
Execute the baseline script to get matching comparison data (ReAct, Reflexion, ACI-only, etc.):
```bash
python experiments/swebench/scripts/run_control_groups.py \
    --instances benchmarks/swebench_verified/tasks.json \
    --baseline all \
    --model claude-3-5-sonnet
```

### 3. Evaluating with the Official Harness
Run the official Docker-based test harness:
```bash
python -m swebench.harness.run_evaluation \
    --predictions_path experiments/swebench/predictions/bagel_predictions.jsonl \
    --swe_bench_tasks_path princeton-nlp/SWE-bench_Verified \
    --log_level 1 \
    --num_workers 8
```
