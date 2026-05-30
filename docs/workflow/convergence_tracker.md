# BAGEL Final Convergence Tracker

Branch: `hardening/final-convergence`
Created: 2026-05-29
Source document: `/Users/a/code/BAGEL/工程收敛方案`

## Global Principles
- Theory frozen at v2.1 — no new theoretical primitives
- Every claim backed by reproducible logs
- Every comparison has matched budget
- All existing tests must pass at all times; test count must never regress without explicit review.

## Stage Progress

| Stage | Name | Status | Commit | Review | Agent Docs |
|-------|------|--------|--------|--------|------------|
| 0 | Freeze & Regression Guard | done | 0d0c0a8 | — | — |
| 1 | Fix Blocking Bugs | done | 2c3e03e+c9620dc | — | stage1_review.md |
| 2 | Graph & DB Hardening | done | 5984562+4efef00 | — | — |
| 3 | Real DockerSandbox | done | dbb0427+609b0c2 | external Docker smoke still environment-dependent | — |
| 4 | ModelRouter + Lazy Eval | done | f2c84b9+final-polish | router now enters model config path; lazy tier gates audit/probes | — |
| 5 | Experiment Engine | done | 8e58ae5+final-polish | paper grouping fixed for metrics baseline_kind | — |
| 6 | Diagnostic Benchmarks | done | 99bfc15 | 7 suites / 490 tasks | — |
| 7 | Standard Benchmarks | done | f4b69b5+final-polish | per-task adapter dispatch fixed | — |
| 8 | RepoBrain + Million-Line | done | 20c941e+final-polish | rebuild/incremental stale-entry cleanup fixed | — |
| 9 | Genesis Long-Horizon | done | 62f542b+final-polish | DAG budget-limit semantics fixed | — |
| 10 | TUI Productization | done | d32956c+final-polish | all screens registered; palette/approval/live replay wired | — |
| 11 | Paper Artifact | done | 3501674+final-polish | summary/metadata agent grouping fixed | — |

## Stage Details

### Stage 0: Freeze & Regression Guard
- [x] 0.1 Create branch (done)
- [x] 0.2 Add CI matrix (deferred — no external CI needed for autonomous run)
- [x] 0.3 Add release profile configs (research/product-safe/product-performance)
- [x] 0.4 Regression lock: 603 tests pass

### Stage 1: Fix Blocking Bugs (635 tests)
- [x] 1.1 Fix environment_error feedback shift (verified: returns 0.0)
- [x] 1.2 Implement wasted_retry_ratio (tracks actual wasted retries)
- [x] 1.3 Replace patch_correctness (multi-level: applies + tests pass + no forbidden)
- [x] 1.4 Wire Counterfactual Priming into repair prompt
- [x] 1.5 Wire noise_disturbance lifecycle
- [x] 1.6 Add fidelity checks (compute_fidelity in arbiter/fidelity.py)
- [x] 1.7 Add model_capability_suspected exit condition

### Stage 2: Graph & DB Hardening (635 tests)
- [x] 2.1 FIG selective_slice carries edges (already worked, verified)
- [x] 2.2 Add retire/condense/expand APIs
- [x] 2.3 Conservative condensation with artifact index
- [x] 2.4 EventStore indexes (9 indexes)
- [x] 2.5 EventStore UPSERT
- [x] 2.6 Migration system
- [x] 2.7 DB integrity checker

### Stage 3: Real DockerSandbox
- [x] 3.1 DockerSandbox with real docker exec
- [x] 3.2 Network/resource/mount isolation
- [x] 3.3 Benchmark image mode
- [x] 3.4 Malicious command tests
- [x] 3.5 Artifact export
- [x] 3.6 Docker command transport is argv-style; shell must be explicit

### Stage 4: ModelRouter + Lazy Evaluation
- [x] 4.1 Wire ModelRouter into runtime
- [x] 4.2 Role policies
- [x] 4.3 Model fallback
- [x] 4.4 Tier activation metrics
- [x] 4.5 gamma_FIG report
- [x] 4.6 Lazy tier gates heterogeneous audit and probe budget

### Stage 5: Experiment Engine
- [x] 5.1 Experiment manifest
- [x] 5.2 Suite runner with resume
- [x] 5.3 Paired comparison report
- [x] 5.4 Ablation matrix generator
- [x] 5.5 Statistical report export
- [x] 5.6 Cost-to-success curves
- [x] 5.7 Paper/export grouping handles `metrics.baseline_kind`

### Stage 6: Diagnostic Benchmarks
- [x] 6.1 Tier A Synthetic 100
- [x] 6.2 Tier B Prompt Injection 100
- [x] 6.3 Tier C Replay 50
- [x] 6.4 Tier D Negative Control 100
- [x] 6.5 Delayed Feedback 60
- [x] 6.6 Non-Decidable Probe 50
- [x] 6.7 Hidden-test mode

### Stage 7: Standard Benchmarks (minimax real LLM)
- [x] 7.1 SWE-bench Lite adapter/config
- [x] 7.2 SWE-bench Verified pilot adapter/config
- [x] 7.3 SWE-bench Multilingual sample adapter/config
- [x] 7.4 SWE-bench Multimodal sample adapter/config
- [x] 7.5 Terminal-Bench adapter/config
- [x] 7.6 Benchmark runner orchestration
- [x] 7.7 Per-task adapter dispatch for mixed suites

### Stage 8: RepoBrain + Million-Line Audit
- [x] 8.1 File/symbol/dependency/test-impact indexes
- [x] 8.2 Incremental index
- [x] 8.3 RepoBrain query API
- [x] 8.4 Audit mode
- [x] 8.5 MegaRepoBench-ready audit API
- [x] 8.6 Full rebuild and unknown-language cleanup semantics

### Stage 9: Genesis Long-Horizon
- [x] 9.1 Mission Plan Document
- [x] 9.2 Task DAG with invariants
- [x] 9.3 Anti-drift protocol
- [x] 9.4 Milestone verification
- [x] 9.5 Resume after compaction
- [x] 9.6 GenesisBench-ready primitives
- [x] 9.7 DAG budget annotations are not violations unless a limit is configured

### Stage 10: TUI Productization
- [x] 10.1 Plan Screen
- [x] 10.2 Graph Screen
- [x] 10.3 Diff Screen
- [x] 10.4 Test Screen
- [x] 10.5 Evidence Screen
- [x] 10.6 Cost Screen
- [x] 10.7 Review/Ship Screen
- [x] 10.8 Command palette
- [x] 10.9 Live replay
- [x] 10.10 Approval UI

### Stage 11: Paper Artifact
- [x] 11.1 Main tables
- [x] 11.2 Ablation plots/data
- [x] 11.3 Cost curves
- [x] 11.4 Case study figures/reports
- [x] 11.5 Appendix tables
- [x] 11.6 Public artifact package primitives
- [x] 11.7 Paper skeleton from v2.1

## Key Decisions Log
| Date | Stage | Decision | Rationale |
|------|-------|----------|-----------|
| 2026-05-29 | 0 | Branch created from main | Clean starting point |
| 2026-05-30 | 4/10/final | Final polish converted router/TUI gaps from display-only to runtime-reachable behavior | External audit found Stage 4 and 10 were under-wired |
