# BAGEL-Coder

BAGEL-Coder is a research-grade Python runtime for engineering BAGEL
(*Belief Attribution Graphs for Executable-feedback Learning*) into a reproducible
coding-agent loop.

The MVP implements the core loop from the engineering spec:

- pre-commit `BeliefCommit` before high-impact actions
- immutable SQLite event stream
- NetworkX FIG graph and frozen graph snapshots
- Shadow Fingerprint Graph projection for independent audit
- Evidence Matrix with asymmetric aggregation
- deterministic Programmatic Arbiter
- falsification probe generation with pre-flight type profiling
- Safe Revision with cascade-risk breakdown
- isolated local workspace execution and final trace reports
- same-budget benchmark harness wiring for BAGEL variants and Best-of-N

## Quick Start

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m pytest
.venv/bin/python -m bagel.cli run-task examples/tensor_broadcasting_mismatch/task.json
.venv/bin/python -m bagel.cli inspect-run runs/{run_id}
.venv/bin/python -m bagel.cli export-jsonl runs/{run_id}/events.sqlite --run-id {run_id} --output runs/{run_id}/events.jsonl
```

## MiniMax API

MiniMax is configured through environment variables, never through committed
files:

```bash
export OPENAI_BASE_URL=https://api.minimaxi.com/v1
export OPENAI_API_KEY='...'
.venv/bin/python -m bagel.cli check-model --config configs/minimax_executor.yaml
.venv/bin/python -m bagel.cli run-task examples/tensor_broadcasting_mismatch/task.json --config configs/minimax_executor.yaml
```

`configs/minimax_executor.yaml` enables MiniMax for the Executor role and keeps
deterministic fallback enabled. Disable `allow_deterministic_fallback` when you
want benchmark failures to reflect model/API failures instead of local fallback.
Token-plan runs are pinned to `MiniMax-M2.7`; the provider rejects other MiniMax
model ids to keep benchmark comparisons clean.

The run writes reproducibility artifacts under `runs/{run_id}/`:

- `events.sqlite`
- `final.patch`
- `metrics.json`
- `graph_snapshots/`
- `logs/`
- `report.md`

## Example Benchmark

```bash
.venv/bin/python -m bagel.cli run-suite examples/tensor_broadcasting_mismatch/suite.json --output runs/suite_report.json
.venv/bin/python -m bagel.cli run-benchmark configs/benchmarks/template.yaml --config configs/minimax_executor.yaml
```

## Current Scope

This is the BAGEL-Coder v1 MVP. It prioritizes architecture purity and a
reproducible local loop over broad model-provider coverage. The included
executor/auditor are deterministic fallbacks so the runtime can be tested without
API credentials; `bagel.models.ModelGateway` is the schema-first integration
point for real model adapters.
