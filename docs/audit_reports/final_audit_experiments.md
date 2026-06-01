# Final Audit Report: BAGEL Experiment Pipeline

**Branch:** `fix/phase0-experiment-credibility`
**Date:** 2026-05-31
**Auditor Role:** ICLR Reviewer (external reproducibility audit)
**Scope:** All experiment runner scripts and baseline agents

---

## Files Audited

| # | File | Purpose |
|---|------|---------|
| 1 | `experiments/swebench/scripts/run_sweagent_pipeline.py` | BAGEL main pipeline runner |
| 2 | `experiments/swebench/scripts/run_control_groups.py` | Baseline batch runner (vanilla, ReAct, Reflexion, Best-of-N) |
| 3 | `experiments/swebench/scripts/run_sweagent_official_baseline.py` | Official mini-swe-agent DefaultAgent baseline |
| 4 | `baselines/swebench_scaffold/bagel_agent.py` | BAGEL belief-attribution agent |
| 5 | `baselines/swebench_scaffold/agent.py` | Vanilla mini-swe-agent scaffold |
| 6 | `baselines/react_baseline/agent.py` | ReAct baseline (Yao et al., ICLR 2023) |
| 7 | `baselines/reflexion_baseline/agent.py` | Reflexion baseline (Shinn et al., NeurIPS 2023) |
| 8 | `baselines/best_of_n_baseline/sampler.py` | Best-of-N sampling baseline |

**Reference implementations consulted:**
- `baselines/swebench_scaffold/mini-swe-agent-repo/src/minisweagent/models/__init__.py` (get_model signature)
- `baselines/swebench_scaffold/mini-swe-agent-repo/src/minisweagent/run/benchmarks/swebench.py` (Docker image, environment helpers)
- `baselines/swebench_scaffold/mini-swe-agent-repo/src/minisweagent/agents/default.py` (DefaultAgent, AgentConfig)
- `baselines/swebench_scaffold/mini-swe-agent-repo/src/minisweagent/models/litellm_model.py` (LitellmModel, cost tracking)

---

## Checklist Results

### 1. API Correctness: get_model() invocation

**Verdict: PASS**

All three runner scripts call `get_model(config=...)` with a dictionary containing `model_class` and `model_name`. The real signature is:

```python
def get_model(input_model_name: str | None = None, config: dict | None = None) -> Model:
```

| Runner | Call | Correct? |
|--------|------|----------|
| `run_sweagent_pipeline.py:79` | `get_model(config=model_config)` where `model_config={"model_class":"litellm","model_name":model_name}` | Yes |
| `run_control_groups.py:122` | `get_model(config=model_config)` where `model_config={"model_class":"litellm","model_name":model_name}` | Yes |
| `run_sweagent_official_baseline.py:62` | `get_model(config=config.get("model",{}))` where config contains same keys | Yes |

Inside `get_model`, `get_model_name(None, config)` reads `config["model_name"]`, and `get_model_class()` reads `config.pop("model_class", "")`. Both resolve correctly for all callers.

---

### 2. Docker Image: No hardcoded patterns

**Verdict: PASS**

No hardcoded Docker image patterns found outside `mini-swe-agent-repo/`. All runners use the official resolver:

| Runner | Mechanism | Line |
|--------|-----------|------|
| `run_sweagent_pipeline.py` | `get_swebench_docker_image_name(inst)` | L63 |
| `run_control_groups.py` | `get_swebench_docker_image_name(inst)` | L109 |
| `run_sweagent_official_baseline.py` | `get_sb_environment(config, instance)` which internally calls `get_swebench_docker_image_name` | L63 |

The official resolver at `minisweagent/run/benchmarks/swebench.py:68-76` checks `instance.get("image_name")` first, then falls back to constructing the standard `swebench/sweb.eval.x86_64.*` pattern. All runners delegate to this function.

---

### 3. Fair Comparison: Consistent step_limit and cost_limit

**Verdict: PASS (with notes)**

All runners use identical limits:

| Runner | step_limit | cost_limit |
|--------|-----------|------------|
| `run_sweagent_pipeline.py` (BAGEL) | 15 | 5.0 |
| `run_control_groups.py` (all baselines) | 15 | 5.0 |
| `run_sweagent_official_baseline.py` | 15 | 5.0 |

These are defined centrally in `AGENT_CONFIG` / `AGENT_KWARGS` dicts in each runner and passed as `**kwargs` to the agent constructors.

**Note:** The Reflexion baseline (`reflexion_baseline/agent.py`) runs up to 3 attempts (`max_attempts=3`) per instance, each of which can use up to 15 steps. This means Reflexion can use up to 45 LLM calls per instance while the vanilla baseline is capped at 15. Similarly, Best-of-N (`n=3`) can use up to 45 calls. This is an intentional design choice (these baselines trade cost for quality), but it should be clearly disclosed in any comparison table. The cost_limit of 5.0 USD does provide a dollar-denominated ceiling that applies uniformly.

---

### 4. Failure Transparency: Predictions written on failure

**Verdict: PASS**

All three runners write prediction lines even when exceptions occur:

| Runner | Always writes? | exit_status on error | cost on error |
|--------|---------------|---------------------|---------------|
| `run_sweagent_pipeline.py` | Yes (L106-119 outside try/except) | `type(e).__name__` | `getattr(model, "_cost", 0.0)` -- see Check 6 |
| `run_control_groups.py` | Yes (L144-155 outside try/except) | `type(e).__name__` | `getattr(model, "_cost", 0.0)` -- see Check 6 |
| `run_sweagent_official_baseline.py` | Yes (L79-95 outside try/except) | `type(e).__name__` | `getattr(model, "_cost", 0.0)` -- see Check 6 |

All runners include `exit_status` and `cost` in the prediction line. Error messages are truncated to 500 characters and included when present.

---

### 5. Belief Integrity: No fabricated beliefs in bagel_agent.py

**Verdict: PASS**

`BAGELAgent._extract_belief_commit()` (L142-203) has a strict failure taxonomy using `BeliefExtractionStatus`:

```
ok           -> BeliefCommit returned
missing      -> No YAML block found, model extraction also failed -> returns (None, missing)
invalid      -> YAML parsed but claim empty/trivial (< 5 chars) -> returns (None, invalid)
model_extraction_failed -> Model query for extraction failed -> returns (None, model_extraction_failed)
```

Key integrity properties:
- Every failure path returns `(None, status)` -- no synthetic BeliefCommit is ever constructed.
- The minimum claim length check (5 chars) prevents trivial/empty beliefs from entering the FIG.
- Belief extraction failures are counted in `self.belief_extraction_stats` for post-hoc auditing.
- The method never falls through to creating a default belief; the final return at L203 is `(None, BeliefExtractionStatus.missing)`.

---

### 6. Cost Tracking: Correct accumulation

**Verdict: FAIL -- Cost always reports $0.0000**

**Critical Bug:** All three runners read cost via `getattr(model, "_cost", 0.0)`. The `LitellmModel` class has **no** `_cost` attribute. Cost is tracked at two levels:

1. **Per-agent:** `DefaultAgent.cost` (set in `__init__` at `default.py:45`, accumulated in `query()` at `default.py:131`).
2. **Global:** `GLOBAL_MODEL_STATS._cost` (in `models/__init__.py:17`).

Since `model._cost` does not exist, `getattr(model, "_cost", 0.0)` **always returns 0.0**. Every published cost figure will be $0.0000 regardless of actual API spend. This silently destroys cost accountability.

**Evidence:**

| File | Line | Code |
|------|------|------|
| `run_sweagent_pipeline.py` | 92 | `cost = getattr(model, "_cost", 0.0)` |
| `run_control_groups.py` | 131 | `cost = getattr(model, "_cost", 0.0)` |
| `run_sweagent_official_baseline.py` | 68 | `cost = getattr(model, "_cost", 0.0)` |

**Fix:** Read from the agent instance instead: `agent.cost`, or from the global tracker: `GLOBAL_MODEL_STATS.cost`. For per-instance tracking, the agent's `.cost` attribute is correct since `DefaultAgent.query()` accumulates `message["extra"]["cost"]` into `self.cost` at every step.

**ReflexionAgent cost accumulation:** Correct. `ReflexionAgent` inherits `self.cost` from `DefaultAgent` and does not reset it across attempts. The reflection generation at L100-104 correctly calls `self.model.query()` directly (bypassing `DefaultAgent.query()`) and manually adds `self.cost += cost`. This is sound because the direct model query does not go through the agent's cost accumulator.

**BestOfNSampler cost tracking:** Partially correct. The sampler reads `agent.cost` (L58) from each individual `DefaultAgent` instance, which is the right attribute. However, the sampler does not report total cost back to the runner. The runner still reads `model._cost` (which is 0.0), so the Best-of-N cost is also lost.

---

### 7. Prediction Format: JSONL compatibility with SWE-bench harness

**Verdict: PASS (with notes)**

All runners produce JSONL with the required SWE-bench fields:

Required fields (per SWE-bench harness):
- `instance_id`: present in all runners
- `model_name_or_path`: present in all runners
- `model_patch`: present in all runners

Additional fields present: `exit_status`, `cost`, `error` (conditional), `tokens` (pipeline only).

**Notes:**
- `run_sweagent_official_baseline.py` additionally writes the standard `preds.json` format via `update_preds_file()` (L90), which is the native mini-swe-agent output format (a JSON dict keyed by instance_id). This runner produces both `preds.json` and `predictions.jsonl`, providing redundant but compatible output.
- The BAGEL pipeline runner also spawns `swebench.harness.run_evaluation` (L124-136) automatically after batch completion, while other runners do not. This is a convenience feature, not a format issue.
- Extra fields (`cost`, `exit_status`, `tokens`, `error`) in the JSONL are harmless -- the SWE-bench harness ignores unknown keys.

---

## Summary Table

| # | Check | Verdict | Severity |
|---|-------|---------|----------|
| 1 | API Correctness (get_model) | **PASS** | -- |
| 2 | Docker Image (no hardcoded) | **PASS** | -- |
| 3 | Fair Comparison (step/cost limits) | **PASS** | Note: Reflexion and Best-of-N use 3x budget |
| 4 | Failure Transparency | **PASS** | -- |
| 5 | Belief Integrity | **PASS** | -- |
| 6 | Cost Tracking | **FAIL** | **Critical** -- all costs report $0.0000 |
| 7 | Prediction Format (JSONL) | **PASS** | -- |

---

## Recommended Actions (Priority Order)

### P0 -- Must fix before any experimental results are published

1. **Fix cost tracking bug.** All three runners must read cost from the agent instance (`agent.cost`) rather than `model._cost`. For runners that create the agent inside a try block, either:
   - Move the agent instantiation outside the try block (and handle None), or
   - Read `GLOBAL_MODEL_STATS.cost` before and after each instance to compute delta cost.

   Specific fix locations:
   - `run_sweagent_pipeline.py:92` -- change to `cost = agent.cost` (agent is defined at L83)
   - `run_control_groups.py:131` -- the agent is created inside `_run_single_baseline`; either return cost from that function or track via `GLOBAL_MODEL_STATS` delta.
   - `run_sweagent_official_baseline.py:68` -- change to `cost = agent.cost` (agent is defined at L64)

### P1 -- Should fix before paper submission

2. **Disclose asymmetric compute budgets.** Reflexion (3x15 steps) and Best-of-N (3x15 steps) use up to 3x the step budget of vanilla and ReAct. Any comparison table should either:
   - Report cost-normalized resolve rates, or
   - Use the same total step budget across all methods (e.g., give vanilla 45 steps), or
   - Explicitly state the budget asymmetry as a design choice.

### P2 -- Minor improvements

3. **Remove redundant `self.messages = []` in ReflexionAgent** (`reflexion_baseline/agent.py:52`). The `super().run()` call at L56 already resets messages at `default.py:88`. The redundant reset is harmless but misleading.

4. **Add `GLOBAL_MODEL_STATS` reset between instances** in all runners. Currently the global cost tracker accumulates across instances with no per-instance reset, making it unreliable as a secondary cost source.
