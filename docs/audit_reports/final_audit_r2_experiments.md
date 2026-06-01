# Final Re-Audit R2: Experiment Pipeline Cost Tracking

**Date:** 2026-05-31
**Auditor:** Independent ICLR-reviewer-grade auditor
**Scope:** Verify fix from commit `e9e111f` — cost tracking in all 3 experiment runners
**Previous finding:** All runners read `getattr(model, "_cost", 0.0)` but `LitellmModel` has no `_cost` attribute, so cost was always `$0.0000`.

---

## 1. Cost Tracking Verification

### 1a. `run_sweagent_pipeline.py` (BAGEL pipeline runner)

| Check | Status | Evidence |
|-------|--------|----------|
| Reads `agent.cost` | **PASS** | Line 92: `cost = agent.cost` |
| Reads `agent.n_calls` | **PASS** | Line 93: `tokens = agent.n_calls` |
| Agent is `BAGELAgent(DefaultAgent)` | **PASS** | Line 83, inherits `DefaultAgent` which sets `self.cost = 0.0` and `self.n_calls = 0` at `default.py:45-46` |
| Cost accumulates per query | **PASS** | `DefaultAgent.query()` at `default.py:131`: `self.cost += message.get("extra", {}).get("cost", 0.0)` |
| Result written to JSONL | **PASS** | Lines 107-113: `"cost": cost` and `"tokens": tokens` in `pred_line` |

### 1b. `run_control_groups.py` (4 baseline runners)

| Check | Status | Evidence |
|-------|--------|----------|
| `_run_single_baseline` returns 3-tuple | **PASS** | Signature at line 49: `-> tuple[str, str, float]`, returns `(patch_text, exit_status, cost)` |
| Vanilla reads `agent.cost` | **PASS** | Line 56: `return diff_res.get("output", ""), "completed", agent.cost` |
| ReAct reads `agent.cost` | **PASS** | Line 61: `return diff_res.get("output", ""), "completed", agent.cost` |
| Reflexion reads `agent.cost` | **PASS** | Line 68: `return diff_res.get("output", ""), "completed", agent.cost` |
| Best-of-N reads from `best_attempt` | **PASS** | Line 76: `return best_attempt.get("patch", ""), "completed", best_attempt.get("cost", 0.0)` |
| All 3 agent subclasses inherit `DefaultAgent` | **PASS** | `VanillaMiniSWEAgent(DefaultAgent)`, `ReActAgent(DefaultAgent)`, `ReflexionAgent(DefaultAgent)` — all get `self.cost = 0.0` from `DefaultAgent.__init__` |
| Caller unpacks 3-tuple correctly | **PASS** | Line 125: `patch_text, exit_status, cost = _run_single_baseline(...)` |
| Result written to JSONL | **PASS** | Line 147: `"cost": cost` in `pred_line` |

### 1c. `run_sweagent_official_baseline.py` (official SWE-agent baseline)

| Check | Status | Evidence |
|-------|--------|----------|
| Reads `agent.cost` | **PASS** | Line 68: `cost = agent.cost` |
| Agent is `DefaultAgent` directly | **PASS** | Line 64: `agent = DefaultAgent(model, env, ...)` |
| Defaulted to `0.0` before try block | **PASS** | Line 59: `cost = 0.0` initialization before the try block |
| Result written to JSONL | **PASS** | Line 84: `"cost": cost` in `pred` dict |

### 1d. `DefaultAgent` has `.cost` and `.n_calls` attributes

| Check | Status | Evidence |
|-------|--------|----------|
| `self.cost = 0.0` initialized | **PASS** | `default.py:45` |
| `self.n_calls = 0` initialized | **PASS** | `default.py:46` |
| `self.cost` accumulates per model query | **PASS** | `default.py:131`: `self.cost += message.get("extra", {}).get("cost", 0.0)` |
| `self.n_calls` increments per model query | **PASS** | `default.py:129`: `self.n_calls += 1` |

---

## 2. BestOfNSampler Cost

| Check | Status | Evidence |
|-------|--------|----------|
| `sampler.py` stores `agent.cost` | **PASS** | Line 58: `"cost": agent.cost` in the per-attempt dict |
| `best_attempt.get("cost", 0.0)` returns winner's cost | **PASS** | Line 62 selects best by `(score, -cost)`, line 76 in `run_control_groups.py` reads `best_attempt.get("cost", 0.0)` — this is the winning attempt's cost |
| Cost selection favors lower cost on tie | **PASS** | Line 62: `max(attempts, key=lambda a: (a["score"], -a["cost"]))` — for equal scores, lower cost wins (maximizing `-cost` = minimizing `cost`) |

---

## 3. Edge Case: Agent Creation Failure

### 3a. `run_sweagent_pipeline.py`

**PASS.** Variables initialized to defaults *before* the try block (lines 73-75: `cost = 0.0`, `tokens = 0`). If `BAGELAgent()` or `agent.run()` throws, the except block at line 101 sets `exit_status` and `error_msg` but leaves `cost = 0.0` untouched. The JSONL output at line 112 correctly records `cost: 0.0`.

### 3b. `run_control_groups.py` — outer try/catch

**PASS.** Line 119: `cost = 0.0` initialized before the try block. If `get_model()` or `get_environment()` fails (lines 122-123), the outer except at line 136 catches it, `cost` remains `0.0`, and line 147 writes it correctly.

### 3c. `run_control_groups.py` — `_run_single_baseline` inner failure

**PASS.** If agent construction fails (e.g., `VanillaMiniSWEAgent(...)` throws), the except at line 80 returns `("", type(e).__name__, 0.0)`. The `0.0` is correct — no agent was created, so no cost was incurred. If `agent.run()` succeeds but `env.execute({"command": "git diff"})` fails, the except at line 80 still returns `cost=0.0` — this is a **WARN** because the agent *did* run and incurred cost, but the diff extraction failure masks it.

### 3d. `run_sweagent_official_baseline.py`

**PASS.** Line 59: `cost = 0.0` initialized before try block. If `DefaultAgent()` construction fails, the except at line 73 leaves cost as `0.0`. If `agent.run()` succeeds but a later line fails before `cost = agent.cost` at line 68 — this is impossible because line 68 is *inside* the same try block immediately after `agent.run()`, so it would execute before any subsequent failure.

### 3e. `BestOfNSampler` — single attempt failure

**WARN.** If `DefaultAgent(...)` construction fails inside the loop at line 35, the exception propagates out of `run_multi_attempts` entirely — there is no per-attempt try/catch. This means if attempt 2 of 3 fails at agent construction, the entire sampler run fails rather than recording a `cost=0.0` for that attempt and continuing. However, this is a design choice (fail-fast) rather than a cost-tracking bug.

---

## Summary Table

| # | Check | Verdict |
|---|-------|---------|
| 1a | `run_sweagent_pipeline.py` reads `agent.cost` + `agent.n_calls` | **PASS** |
| 1b | `run_control_groups.py` uses 3-tuple, all baselines read `agent.cost` | **PASS** |
| 1c | `run_sweagent_official_baseline.py` reads `agent.cost` | **PASS** |
| 1d | `DefaultAgent` has `.cost` and `.n_calls` attributes, accumulates correctly | **PASS** |
| 2  | `BestOfNSampler` stores `agent.cost` per attempt, returns winner's cost | **PASS** |
| 3a | `run_sweagent_pipeline.py` edge case (creation failure) → cost = 0.0 | **PASS** |
| 3b | `run_control_groups.py` outer failure → cost = 0.0 | **PASS** |
| 3c | `_run_single_baseline` agent runs but git-diff fails → cost = 0.0 | **WARN** |
| 3d | `run_sweagent_official_baseline.py` edge case → cost = 0.0 | **PASS** |
| 3e | `BestOfNSampler` single attempt failure → entire sampler fails | **WARN** |

---

## Verdict

**The fix is correct.** All three runners now read cost from `agent.cost` (populated by `DefaultAgent.__init__` and accumulated in `DefaultAgent.query()`), not from the non-existent `model._cost`. The `_run_single_baseline` function correctly returns a 3-tuple. Cost defaults to `0.0` on all failure paths where no agent is created.

### Warnings (non-blocking)

1. **`_run_single_baseline` masks cost on post-run failure.** If `agent.run()` succeeds (incurring real cost) but the subsequent `env.execute({"command": "git diff"})` on lines 55/61/68 throws, the except clause at line 80 returns `cost=0.0` — the real cost is lost. **Impact:** Minor. The git-diff command is unlikely to fail, and the patch text is also lost in this case, so the entire result is unusable regardless.

2. **`BestOfNSampler` has no per-attempt error isolation.** If any single attempt fails at agent construction, the entire `run_multi_attempts` raises rather than gracefully recording a zero-cost failed attempt and continuing to the next. **Impact:** Low. The outer `_run_single_baseline` catch at line 80 handles this, returning `cost=0.0`, but you lose partial results from earlier successful attempts.
