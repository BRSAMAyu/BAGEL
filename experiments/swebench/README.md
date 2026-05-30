# SWE-bench Evaluation Pipeline

This sub-package manages standard evaluations on `SWE-bench Verified` and `SWE-bench Lite`.

## How to Execute the Pipelines

### 1. Running the Standard SWE-agent / BAGEL Batch Run
Execute the pipeline runner specifying task instances and target models:
```bash
python experiments/swebench/scripts/run_sweagent_pipeline.py \
    --instances benchmarks/swebench_verified/tasks.json \
    --model claude-3-5-sonnet \
    --ablation configs/profiles/bagel_full.yaml
```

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
