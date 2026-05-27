# Experiments

The first bundled case study is:

```bash
.venv/bin/python -m bagel.cli run-task examples/tensor_broadcasting_mismatch/task.json
```

It exercises a persistent shape/broadcasting belief error:

1. Initial tests fail.
2. BAGEL freezes a FIG snapshot.
3. Shadow graph is audited.
4. Evidence Matrix ranks the candidate belief.
5. A singleton broadcasting probe is generated and executed.
6. Safe Revision computes cascade risk.
7. A local patch is applied.
8. Tests pass and `final.patch` is exported.

Suite comparison:

```bash
.venv/bin/python -m bagel.cli run-suite examples/tensor_broadcasting_mismatch/suite.json --output runs/suite_report.json
```

Benchmark manifests:

```bash
.venv/bin/python -m bagel.cli run-benchmark configs/benchmarks/template.yaml --config configs/minimax_executor.yaml
```

Supported task source formats:

- `bagel_json`: native BAGEL task list or suite JSON.
- `bagel_jsonl`: one `CodingTask` JSON object per line.
- `swebench_lite_jsonl`: minimal adapter for SWE-bench style rows with
  `instance_id`, `problem_statement`, local `repo_path`, `test_command`, and
  optional `target_files`.

The MVP includes baseline wiring for the required variants. Some baselines share
the deterministic repair path until provider-backed agents are configured.
