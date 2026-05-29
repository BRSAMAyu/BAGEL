# P0-P7 Production Polish — Execution Tracking Document

**Branch:** `feat/benchmarks-v2`
**Plan Reference:** `docs/genesis_production_polish_p0_p7_final.md`
**Started:** 2026-05-28
**Test Baseline:** 446 tests, 14.91s (pre-P0)
**Test Count Gate:** Every phase must not decrease from previous phase count.

---

## Phase Completion Log

| Phase | Status | Commit | Tests | Wall Time | Notes |
|-------|--------|--------|-------|-----------|-------|
| P0 | DONE | `511152c` | 446→446 | 14.91s | TokenCounter, gitignore, meta budget 0.10 |
| P1a | DONE | `024a67c`+`0259db3` | 446→460 | 14.66s | Permission wiring, runtime context, python -c blocking |
| P1b | DONE | `d5e55c0` | 460→500 | — | ToolPolicyEngine, secret redaction, postcondition checks (34 tests) |
| P2 | DONE | `4ae319c` | 460→500+6 | — | Shadow .git exclusion, Darwin alarm, sandbox tests |
| P3/P4 | PENDING | — | — | — | Prompt + Context compiler |
| P5 | PENDING | — | — | — | Model gateway hardening |
| P6 | PENDING | — | — | — | Genesis runtime closure |
| P7 | PENDING | — | — | — | CLI/REPL state |

---

## Architecture Decisions

1. **Async policy:** Remain synchronous at model gateway level. Use threading/ThreadPoolExecutor for parallel agent calls. No asyncio or httpx in this cycle.
2. **Streaming:** Step-level streaming required for P7 (each tool-use result shown immediately). Full token streaming optional.
3. **Native tool calling:** Implement ToolCallAdapter that translates native provider output into StepDecision IR. Fallback to existing JSON loop.
4. **Heartbeat:** append-only JSONL (consistent with event store pattern).
5. **REPL history:** Inject into PromptCompiler volatile layer, not CodingTask schema.

---

## Review Log

| Phase | Reviewer | Status | Report |
|-------|----------|--------|--------|
| P0 | — | — | — |
| P1a | pending | — | — |

---

## Expert Feedback Integrated

From expert reviews on the plan document:
- P1b postcondition: only after write-class tools (str_replace, insert, run_command)
- P3/P4 meta budget: v1 default 0.10, adaptive optional
- P5 cost guard thresholds: per_call_max=$2, per_phase=$20, per_run=$200, spike_ratio=3x
- P7 heartbeat: append-only JSONL recommended
- P7 REPL history: inject into PromptCompiler volatile layer
- P7 streaming: step-level required (tool results as they complete)

---

## Key File Mappings

### Files Modified Per Phase
- **P0:** `.gitignore`, `bagel/utils/token_counter.py`, `bagel/models/gateway.py`, `bagel/aci/context_budget.py`, `bagel/runtime_budget.py`, `bagel/config/loader.py`
- **P1a:** `bagel/aci/execution_context.py` (new), `bagel/aci/tool_augmented_executor.py`, `bagel/sandbox/command_runner.py`

### Key Import Dependencies (No Circular)
- `execution_context` uses Protocol — does NOT import from `cli/`
- `tool_augmented_executor` imports `execution_context` (safe)
- `runtime.py` imports `tool_augmented_executor` (existing chain, safe)

### Entry Points for Permission Wiring
- `ToolAugmentedExecutor.__init__()`: accepts `execution_context`
- `ToolAugmentedExecutor.propose_repair_with_tools()`: checks `ctx.check_permission()` before `tool.run()`
- `LocalSandbox._validate_command()`: blocks `python -c`, enforces blocklist/whitelist

---

## Parallel Agent Boundaries

When dispatching parallel agents:
1. Each agent works in a separate worktree (`git worktree`)
2. Each agent commits to its own branch
3. Main agent merges after verification
4. Files must not overlap between agents

### Safe Parallelization Groups
- **Group A** (P1b + P2): Policy engine + Sandbox hardening — touch different files
- **Group B** (P3/P4 + P5): Prompt compiler + Gateway hardening — touch different files
- **Group C** (P6 + P7): Genesis runtime + CLI — touch different files
