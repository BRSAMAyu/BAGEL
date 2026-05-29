# BAGEL Codebase Current State — Convergence Baseline

Generated: 2026-05-29
Branch: `hardening/final-convergence`
Tests: 603 passed, 0 failed

## Architecture Overview

### Runtime Core (`bagel/runtime.py`)
- Main loop: `_run_task_inner()` with phase-based iteration (Phase 0: beliefs, Phase 1: tests, Phase 2+: iteration)
- Attribution cycle: `attribution_cycle()` collects evidence → arbiter decides → probes execute
- Budget: `TokenBudgetPartition` in `bagel/runtime_budget.py` with meta/executor split
- `wasted_retry_ratio`: Computed in `_finalize()` line 939 — simple `(iterations - successes) / iterations`
- `patch_correctness`: Line 934 — just `success` boolean, NOT real patch validation
- `noise_disturbance`: Handled at runtime.py lines 680-688, triggered by inconclusive probes
- `model_capability_suspected`: Referenced in optimizer/failure_clusterer.py but NEVER SET in runtime
- KeyboardInterrupt: Graceful shutdown with event recording

### Counterfactual Priming
- Template in `gateway.py` lines 144-154: surgical belief revision prompt
- Used in `model_executor.py` line 73 via `counterfactual_priming_prompt()`
- **NOT wired into `propose_repair_action` prompt** — only in model executor context

### FIGStore (`bagel/graph/fig_store.py`)
- Operations: add/update/delete for beliefs, actions, feedback, probes, causal bridges
- `selective_slice` (lines 171-216): **EXISTS and carries edges** via neighbor expansion
- `condense_stable_frontier`: Condenses survived/attributed/retired/noise nodes
- **Missing**: expand/uncondense API, no conservative condensation with artifact index
- `affected_subgraph`: Exists at lines 233-237, uses `nx.descendants()`

### EventStore (`bagel/event_store/sqlite_store.py`)
- Tables: events, nodes, edges, artifacts, snapshots
- **NO indexes** beyond PRIMARY KEY
- `persist_node`: Uses **INSERT not UPSERT** — duplicate node_id will crash
- **NO migration system**
- Integrity: `validate_run_completeness()` + `rebuild_from_events()` but no standalone checker
- WAL mode with `_safe_execute()` error handling

### Model Gateway & Router
- Gateway: Schema-first with structured output, cost tracking, HTTP retry
- **ModelRouter EXISTS** in `router.py`: risk-based routing (fast/medium/strong tiers)
- **NOT wired into runtime** — runtime uses fixed `ModelRoleConfig`
- CostGuard: 3-level budget (per_call/phase/run) with spike detection
- Providers: minimax, glm, claude, openai, ollama, mock

### Statistics (`bagel/evaluation/statistics.py`)
- Implemented: bootstrap_ci, mcnemar_test, cohens_d, paired_win_loss_tie, power_analysis
- Used in evaluation/runner.py for validation reports

### Sandbox (`bagel/sandbox/`)
- LocalSandbox: Full-featured with resource limits, network blocking, socket interception
- DockerSandbox: **REAL docker implementation** in `docker_runner.py` — not just wrapper
- patch_utils.py: Extracts/applies patches from multiple LLM output formats

### Security (`bagel/security/tool_policy.py`)
- Unified ToolPolicyEngine: consolidates CLI, autopilot, project overrides
- Blocklist/allowed-list for shell commands
- Pattern matching for tool-specific overrides

### CLI (`bagel/cli/`)
- Commands: chat, run-task, run-suite, bench, optimize-dev, create, history, doctor
- REPL: 30+ slash commands, session management, genesis integration
- runtime_factory.py: `build_cli_runtime()` for CLI surfaces

### TUI (`bagel/cli/tui/`)
- 3 screens: ChatScreen, SessionScreen, HelpScreen
- 7 widgets: MessageList, MessageBubble, BeliefCard, EvidenceTable, DiffView, ToolCall, StatusBar
- **Assessment: Functional but NOT mission control level** — missing Plan/Graph/Diff/Test/Evidence/Cost/Review screens

### Adapters (`bagel/adapters/`)
- SWE-bench, Terminal-Bench, DevBench, RealBench, WebArena — all implemented
- TerminalBenchAdapter: Multi-turn terminal tasks (lines 12-68)

### Genesis (`bagel/genesis/`)
- 18 modules: mission, mpd, runtime, phases, skeleton, constitution, horizon, coherence, slice, coordinator, exploration, review, ledger, git_discipline, simulation_l1/l2, redteam, benchmarks, stubs
- **Very mature** — full outer-loop with phase execution

### Optimizer (`bagel/optimizer/`)
- PatchExecutor: **Only writes plans, doesn't execute** (lines 9-30)
- RegressionGuard: Exists in regression_guard.py
- ImprovementPlanner: Exists in improvement_planner.py
- FailureClusterer: Exists with model_capability_suspected classification

### Key Gaps (from 方案 document, verified by exploration)
1. ✅ wasted_retry_ratio — EXISTS (simplistic formula)
2. ❌ patch_correctness — just `success` boolean
3. ❌ Counterfactual Priming — NOT in repair prompt
4. ✅ noise_disturbance — wired into runtime
5. ❌ model_capability_suspected — never set
6. ❌ FIG expand/uncondense — missing
7. ❌ EventStore indexes — missing
8. ❌ EventStore UPSERT — INSERT only
9. ❌ EventStore migration — missing
10. ❌ ModelRouter wired into runtime — missing
11. ❌ PatchExecutor real execution — only plans
12. ❌ TUI 5 missing screens — Plan, Graph, Diff, Test, Evidence, Cost, Review
