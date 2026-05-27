# Reproducibility

Every BAGEL run writes a self-contained run directory:

```text
runs/{run_id}/
├── events.sqlite
├── events.jsonl
├── final.patch
├── final_report.md
├── graph_snapshots/
├── logs/
├── metrics.json
├── report.md
├── config.yaml
├── repo_snapshot.txt
├── prompts/
├── model_outputs/
└── workspace/
```

Replay event counts:

```bash
.venv/bin/python -m bagel.cli replay runs/{run_id}/events.sqlite
```

Export JSONL:

```bash
.venv/bin/python -m bagel.cli export-jsonl runs/{run_id}/events.sqlite --run-id {run_id} --output runs/{run_id}/events.jsonl
```

Inspect run diagnostics:

```bash
.venv/bin/python -m bagel.cli inspect-run runs/{run_id}
```

Inspect graph snapshots:

```bash
.venv/bin/python -m bagel.cli inspect-graph runs/{run_id}/graph_snapshots/{snapshot_id}.json
```

The trace report includes task identity, final diff, event timeline, metrics,
and hashes needed to reproduce the local run context.
