# BAGEL Final Convergence Tracker

Branch: `hardening/final-convergence`
Created: 2026-05-29
Source document: `/Users/a/code/BAGEL/工程收敛方案`

## Global Principles
- Theory frozen at v2.1 — no new theoretical primitives
- Every claim backed by reproducible logs
- Every comparison has matched budget
- All 603+ existing tests must pass at all times

## Stage Progress

| Stage | Name | Status | Commit | Review | Agent Docs |
|-------|------|--------|--------|--------|------------|
| 0 | Freeze & Regression Guard | done | 0d0c0a8 | — | — |
| 1 | Fix Blocking Bugs | done | 2c3e03e+c9620dc | — | stage1_review.md |
| 2 | Graph & DB Hardening | done | 5984562+4efef00 | — | — |
| 3 | Real DockerSandbox | pending | — | — | — |
| 4 | ModelRouter + Lazy Eval | pending | — | — | — |
| 5 | Experiment Engine | pending | — | — | — |
| 6 | Diagnostic Benchmarks | pending | — | — | — |
| 7 | Standard Benchmarks | pending | — | — | — |
| 8 | RepoBrain + Million-Line | pending | — | — | — |
| 9 | Genesis Long-Horizon | pending | — | — | — |
| 10 | TUI Productization | pending | — | — | — |
| 11 | Paper Artifact | pending | — | — | — |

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
- [ ] 3.1 DockerSandbox with real docker exec
- [ ] 3.2 Network/resource/mount isolation
- [ ] 3.3 Benchmark image mode
- [ ] 3.4 Malicious command tests
- [ ] 3.5 Artifact export

### Stage 4: ModelRouter + Lazy Evaluation
- [ ] 4.1 Wire ModelRouter into runtime
- [ ] 4.2 Role policies
- [ ] 4.3 Model fallback
- [ ] 4.4 Tier activation metrics
- [ ] 4.5 gamma_FIG report

### Stage 5: Experiment Engine
- [ ] 5.1 Experiment manifest
- [ ] 5.2 Suite runner with resume
- [ ] 5.3 Paired comparison report
- [ ] 5.4 Ablation matrix generator
- [ ] 5.5 Statistical report export
- [ ] 5.6 Cost-to-success curves

### Stage 6: Diagnostic Benchmarks
- [ ] 6.1 Tier A Synthetic 100
- [ ] 6.2 Tier B Prompt Injection 100
- [ ] 6.3 Tier C Replay 50
- [ ] 6.4 Tier D Negative Control 100
- [ ] 6.5 Delayed Feedback 60
- [ ] 6.6 Non-Decidable Probe 50
- [ ] 6.7 Hidden-test mode

### Stage 7: Standard Benchmarks (minimax real LLM)
- [ ] 7.1 SWE-bench Lite
- [ ] 7.2 SWE-bench Verified pilot
- [ ] 7.3 SWE-bench Multilingual sample
- [ ] 7.4 SWE-bench Multimodal sample
- [ ] 7.5 Terminal-Bench adapter
- [ ] 7.6 Terminal-Bench 2.0 run
- [ ] 7.7 Product comparisons

### Stage 8: RepoBrain + Million-Line Audit
- [ ] 8.1 File/symbol/dependency/test-impact indexes
- [ ] 8.2 Incremental index
- [ ] 8.3 RepoBrain query API
- [ ] 8.4 Audit mode
- [ ] 8.5 MegaRepoBench
- [ ] 8.6 1M LOC stress tests

### Stage 9: Genesis Long-Horizon
- [ ] 9.1 Mission Plan Document
- [ ] 9.2 Task DAG with invariants
- [ ] 9.3 Anti-drift protocol
- [ ] 9.4 Milestone verification
- [ ] 9.5 Resume after compaction
- [ ] 9.6 GenesisBench

### Stage 10: TUI Productization
- [ ] 10.1 Plan Screen
- [ ] 10.2 Graph Screen
- [ ] 10.3 Diff Screen
- [ ] 10.4 Test Screen
- [ ] 10.5 Evidence Screen
- [ ] 10.6 Cost Screen
- [ ] 10.7 Review/Ship Screen
- [ ] 10.8 Command palette
- [ ] 10.9 Live replay
- [ ] 10.10 Approval UI

### Stage 11: Paper Artifact
- [ ] 11.1 Main tables
- [ ] 11.2 Ablation plots
- [ ] 11.3 Cost curves
- [ ] 11.4 Case study figures
- [ ] 11.5 Appendix tables
- [ ] 11.6 Public artifact package
- [ ] 11.7 Paper skeleton from v2.1

## Key Decisions Log
| Date | Stage | Decision | Rationale |
|------|-------|----------|-----------|
| 2026-05-29 | 0 | Branch created from main | Clean starting point |
