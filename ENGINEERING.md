# Engineering

The local engineering source is `bagel工程实践定稿_v_1 (1).md`.

This repository implements the first BAGEL-Coder runtime with the following
module boundaries:

- `bagel.schemas`: Pydantic contracts for beliefs, actions, feedback, probes,
  evidence, decisions, tasks, and results.
- `bagel.event_store`: SQLite WAL event stream and replay summary.
- `bagel.graph`: NetworkX FIG graph, snapshots, and shadow projection.
- `bagel.sandbox`: local command sandbox with blocked destructive commands,
  timeout handling, stdout/stderr logs, and feedback labeling.
- `bagel.repo`: workspace preparation, git snapshots, shadow worktree support,
  and lexical/AST anchoring.
- `bagel.agents`: deterministic executor/auditor fallbacks.
- `bagel.probe`: probe proposal execution and sanity/type checks.
- `bagel.arbiter`: Evidence Matrix builder, asymmetric arbiter, safe revision.
- `bagel.evaluation`: baseline wiring, suite runner, metrics table.
- `bagel.runtime`: orchestration loop and trace report generation.

All core state changes are appended as events. Final reports are derived from
the event stream and run artifacts.

## Compliance Notes

The runtime now enforces a central event registry for the 26 required BAGEL
events, labels signal quality explicitly, supports replaying events back into a
FIG state, and runs iterative failure-attribution-repair cycles up to
`runtime.max_iterations`.

Heterogeneous audit is represented by a primary auditor plus adversarial auditor
path. High-entropy or conflicting attribution can add adversarial evidence cells
and tie-breaker probes before the programmatic arbiter decides.

Safe Revision emits cascade-risk breakdowns, marks downstream nodes stale when
local revision is unsafe, and materializes shadow worktrees for stale action
reactivation. The local sandbox records command logs, environment hashes, and
artifact snapshots; Docker-level isolation remains the stronger deployment mode
for untrusted benchmark repositories.

The implementation also includes the v1.1 hardening rules from the supplemental
execution manual:

- MiniMax token-plan runs are pinned to `MiniMax-M2.7`.
- Shadow worktrees run with isolated Python, pytest, XDG, and pip cache paths.
- Attribution entropy is computed from raw auditor/probe attribution votes, not
  from the already-activated asymmetric score vector.
- Feedback volatility is estimated through micro re-execution and dampens
  Evidence Matrix weights through `1 - volatility_index`.
- Meta-cognitive model budget is partitioned from executor budget; exhausted
  meta budget forces lighter local attribution.
- Prompt template hashes are snapshotted per run and replay warns on drift.
- Final reports degrade gracefully into causal diagnostics even on failure.
