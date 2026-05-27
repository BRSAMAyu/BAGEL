# BAGEL-Coder Implementation Status

This file maps the engineering v1.1 Phase 0-6 requirements and the supplemental
execution manual to concrete implementation artifacts.

## Phase 0-6

| Phase | Requirement | Implementation |
| --- | --- | --- |
| 0 | Python package, schemas, SQLite, FIG, CLI, tests, config | `bagel/schemas`, `event_store`, `graph`, `cli.py`, `configs/*.yaml`, `tests/` |
| 1 | ModelGateway, Executor, Belief/Action validation, Workspace, Sandbox, Feedback, Arbiter | `models`, `agents`, `repo`, `sandbox`, `runtime.py`, `arbiter` |
| 2 | ShadowGraph, PrimaryAuditor, EvidenceMatrix, omitted belief anchors | `graph/shadow_projector.py`, `agents/auditor.py`, `schemas/audit.py`, `repo/static_analysis.py` |
| 3 | Probe schema, sanity, deterministic probes, execution, signal quality | `probe/engine.py`, `probe/sanity.py`, `runtime._execute_probe_with_volatility` |
| 4 | Safe revision, cascade risk, lazy stale, shadow worktree | `arbiter/safe_revision.py`, `repo/workspace.py`, `runtime._materialize_stale_shadow_worktrees` |
| 5 | Entropy trigger, adversarial auditor, credibility profile schema | `agents/adversarial_auditor.py`, `schemas/audit.py`, `arbiter/arbiter.py` |
| 6 | Task loader, baselines, metrics, suite runner, report generator | `benchmarks/manifest.py`, `evaluation`, `reporting`, `configs/suite_toy.json` |

## Supplemental Hardening

| Item | Implementation |
| --- | --- |
| Belief identity bootstrap | `BeliefIdentity.fingerprint_status`, `BeliefCommit.confirm_fingerprint`, `IdentityMismatchAlert` |
| Core contradiction definition | `EvidenceMatrixBuilder` rationales and `signal_role=core_contradiction` rules |
| NecessityCandidate | `schemas/audit.py`, AST extraction in `repo/static_analysis.py` |
| Flaky damping | `FeedbackNode.volatility_index`, micro re-execution in runtime |
| FIG projection | `FIGStore.selective_slice`, `ShadowFingerprintGraph.projection_notice` |
| JIT stale/shadow worktree | `SafeRevisionChecker`, `ShadowWorkspaceCreated`, cache-isolated sandbox env |
| Tie-breaker probe path | adversarial auditor + `TiebreakerProbeInconclusive` |
| Baseline harness | `configs/suite_toy.json`, `evaluation/baselines.py` |
| Prompt registry | `PromptRegistrySnapshot`, replay drift warning |
| Token budget partition | `runtime_budget.py`, `BudgetPartitionUpdated` |
| Graceful failure report | `final_report.md`, `reporting/diagnostics.py` |

Current test command:

```bash
.venv/bin/python -m pytest
```
