# Phase 0 Experiment Credibility Audit Report

**Branch:** `fix/phase0-experiment-credibility`
**Commits audited:** `56dbce9`, `47bd055`, `e4ac5f3`, `e83d3e4`, `9647790`
**Date:** 2026-05-31
**Scope:** API correctness, Docker image naming, belief fabrication removal, CLI crash fixes, contract test quality

---

## Executive Summary

The Phase 0 fixes address real, critical bugs: incorrect API calls to mini-swe-agent, fabricated Docker image names, a crash-inducing `/audit` command, and a heuristic belief fabrication fallback. The direction of all fixes is correct and the high-value changes are sound. However, the audit uncovered **one hard FAIL** (a runtime TypeError in the Best-of-N baseline path due to a keyword argument mismatch) and **several WARN** items around test quality and fairness enforcement gaps. The test suite passes but some tests verify surface syntax rather than behavioral contracts, and would pass even if the underlying code were subtly broken.

**Overall Verdict:** Conditional PASS. Merge after fixing the `base_config` TypeError in `run_control_groups.py:74`.

---

## A. Correctness

### A1. `get_model(config=model_config)` signature match

**PASS**

The runner scripts (`run_sweagent_pipeline.py:79`, `run_control_groups.py:122`) now call `get_model(config=model_config)` as a keyword argument. The actual signature in `baselines/swebench_scaffold/mini-swe-agent-repo/src/minisweagent/models/__init__.py:45` is:

```python
def get_model(input_model_name: str | None = None, config: dict | None = None) -> Model:
```

Both parameters are keyword-optional. The old code `get_model(model_config)` passed a dict as `input_model_name`, which would resolve to a dict as the model name and then fail deep inside model class resolution. The fix correctly uses `config=` keyword.

### A2. `get_swebench_docker_image_name(inst)` produces correct image names

**PASS**

Both runner scripts now delegate to the official `get_swebench_docker_image_name` from `minisweagent.run.benchmarks.swebench` (line 68-76 of that module). This function:

1. First checks `instance.get("image_name")` or `instance.get("docker_image")` (for pre-built images)
2. Falls back to constructing `docker.io/swebench/sweb.eval.x86_64.{id_docker_compatible}:latest`

The old code `f"swebench/swebench-eval-{inst.get('repo')}:latest"` was catastrophically wrong -- it would produce strings like `swebench/swebench-eval-django/django:latest` which are not valid Docker image references (contain slashes from the repo name).

### A3. `get_environment(env_config)` called correctly (no more `default_type` positional)

**PASS**

The old code `get_environment(env_config, default_type="docker")` passed `default_type` as a positional argument. The actual signature is:

```python
def get_environment(config: dict, *, default_type: str = "") -> Environment:
```

The `*` makes `default_type` keyword-only. Both runner scripts now call `get_environment(env_config)` without `default_type`. This is correct because `env_config` already contains `"environment_class": "docker"`, making `default_type` unnecessary.

### A4. `_extract_belief_commit` returns a proper tuple

**PASS**

The method signature is now `-> tuple[BeliefCommit | None, BeliefExtractionStatus]`. All return paths produce a `(BeliefCommit, BeliefExtractionStatus.ok)` or `(None, <status>)` tuple:

- Line 172: `return None, BeliefExtractionStatus.model_extraction_failed`
- Line 175: `return None, BeliefExtractionStatus.model_extraction_failed`
- Line 183: `return None, BeliefExtractionStatus.invalid`
- Line 198: `return belief, BeliefExtractionStatus.ok`
- Line 200: `return None, BeliefExtractionStatus.invalid`
- Line 203: `return None, BeliefExtractionStatus.missing`

All paths are covered. The caller correctly unpacks with `belief_commit, extraction_status = self._extract_belief_commit(raw_text)` (line 80).

### A5. `_display_audit_status` fix prevents crashes

**PASS**

The old code at `repl.py:349-367` called `self.runtime.evidence_builder.build_matrix(fig)` which would crash because `evidence_builder` does not exist as a runtime attribute and the full evidence matrix pipeline requires an active shadow graph + feedback node. The fix replaces this with a safe FIG belief summary display:

- Checks `fig` existence (line 347-349)
- Uses `hasattr(fig, "active_beliefs")` guard (line 355)
- Falls back to a dim message if no beliefs (line 362)
- Prints an informational note about the full matrix requirements (line 364-367)

This will no longer crash.

---

## B. Completeness

### B1. No remaining references to `build_matrix` in BAGEL code

**PASS**

`grep -rn "build_matrix" --include="*.py"` returns zero results. The old `repl.py` call to `self.runtime.evidence_builder.build_matrix(fig)` has been fully removed.

### B2. No remaining references to "Heuristic fallback" in BAGEL code

**PASS**

`grep -rn "Heuristic fallback" --include="*.py"` returns only test files that assert the string is absent. The production code in `bagel_agent.py` no longer contains any heuristic fallback. The entire 12-line fallback block that created a `BeliefCommit` with `claim="Heuristic fallback hypothesis"` and `supported_action_fingerprint="heuristic_fingerprint"` has been deleted.

### B3. No remaining hardcoded Docker image patterns

**PASS**

`grep -rn "swebench/swebench-eval-" --include="*.py"` returns only test files that assert the pattern is absent. Both runner scripts now use `get_swebench_docker_image_name(inst)`.

### B4. Tests cover claimed failure modes

**WARN** -- Partial. See Section D for detailed analysis.

---

## C. Potential Issues

### C1. Could `BeliefExtractionStatus` enum cause import errors?

**PASS**

The enum is defined at module scope in `bagel_agent.py` (line 23-27), not imported from an external module. No cross-module dependency exists. The `from enum import Enum` import is standard library. No risk.

### C2. Is `belief_extraction_stats` properly initialized?

**PASS**

Initialized in `__init__` at line 42-43:

```python
self.belief_extraction_stats: dict[str, int] = {
    s.value: 0 for s in BeliefExtractionStatus
}
```

This produces `{"ok": 0, "missing": 0, "invalid": 0, "model_extraction_failed": 0}`. Incrementing uses `extraction_status.value` (a string) which correctly indexes the dict. Verified all enum values produce valid dict keys.

### C3. Could `_run_single_baseline` silently swallow errors?

**FAIL**

`_run_single_baseline` at `run_control_groups.py:80-81` catches all exceptions and returns `("", type(e).__name__)`. This is intentional for resilience, but it masks a **real bug**: the Best-of-N path at line 72-75 calls:

```python
sampler.run_multi_attempts(
    task=task,
    base_config={"agent": agent_config},
)
```

But `BestOfNSampler.run_multi_attempts` has this signature:

```python
def run_multi_attempts(self, task: str, agent_config: Dict[str, Any]) -> Dict[str, Any]:
```

The keyword argument name `base_config` does not match the parameter name `agent_config`. This will raise `TypeError: unexpected keyword argument 'base_config'` at runtime. The exception is caught by the `except Exception` block and silently returns `("", "TypeError")` as the exit status. The prediction line is still written with an empty patch and a misleading exit status.

**Severity:** High. Best-of-N baseline will never actually run. Fix: change `base_config={"agent": agent_config}` to `agent_config=agent_config`.

### C4. Edge cases in belief extraction regex

**WARN**

The primary regex `r"```yaml\s*belief_commit:(.*?)```"` uses a non-greedy `.*?` which correctly handles most cases. However:

1. **Nested backticks in YAML content:** If the model outputs ```yaml belief_commit: claim: Use ```python code ``` ``` the regex would match only up to the first ` ``` `, truncating the content. This is acceptable behavior (partial parse -> YAML parse error -> `invalid` status) but should be documented.

2. **Fallback regex is greedy:** `r"belief_commit:(.*)"` with `re.DOTALL` matches from the first occurrence of `belief_commit:` to end of string. If the model outputs multiple belief blocks, only the first is captured and everything after it is included. This could produce invalid YAML. Risk is low since this is a fallback path for unstructured model output.

3. **Empty YAML block:** If `belief_commit:` is present but has no content, `yaml.safe_load` produces `{"belief_commit": None}`. The `.get("belief_commit", {})` then returns `None`, and `None.get("claim")` would crash. However, the code wraps this in a `try/except` at line 199, so it degrades gracefully to `BeliefExtractionStatus.invalid`. This is safe.

---

## D. Test Quality

### D1. Do contract tests verify the RIGHT things?

**WARN** -- Tests verify syntax patterns, not behavioral contracts.

**Test 1 (`test_get_model_accepts_config_kwarg`):** Checks the `get_model` signature has a `config` parameter. This is correct but only verifies the upstream library, not that BAGEL's runner scripts call it correctly.

**Test 2 (`test_get_model_positional_dict_fails`):** Checks that `get_model({"model_name": "test"})` raises an error. This is a good negative test but only verifies one specific instance of the old bug pattern. It does not verify that the runner scripts themselves pass `config=`.

**Test 5 (`test_prediction_always_written`):** Uses a line-by-line scan that checks if `json.dumps` or `open(output_path, "a")` appears anywhere after an `except` line. This is a weak heuristic. The actual structure of `run_sweagent_pipeline.py` writes predictions outside the try/except (correct), but the test does not actually verify this structural invariant -- it just checks for proximity of keywords. A refactored version could break the invariant and still pass the test.

### D2. Are there tests that always pass regardless of the code?

**WARN** -- Three tests are structural tautologies:

1. **`TestBestOfNScorer.test_best_of_n_scorer_uses_test_results`** (line 228-249): Checks that `_score_patch` contains "pytest". This is a valid structural check. However, the assertion `assert "len(" not in score_body or "passed" in score_body` is trivially satisfied because `_score_patch` already contains "passed" (it checks for "passed" in the pytest output). This assertion is vacuous.

2. **`TestReflexionCumulative.test_reflexion_cumulative_tracking`** (line 191-218): Claims to verify "Reflexion must accumulate cost and reflections across attempts" but only checks that `self.cost +=` appears somewhere in the file. In reality, `ReflexionAgent` resets `self.cost = 0.0` at line 53 inside the attempt loop, so cost is NOT accumulated across attempts. The test passes despite the behavioral bug.

3. **`TestSharedAgentConfig.test_all_baselines_use_shared_agent_config`** (line 42-108): Checks that each baseline branch contains the string `"agent_config"`. This passes even for the Best-of-N branch which passes `base_config={"agent": agent_config}` -- the string `agent_config` appears inside the dict literal. But the actual parameter name passed is `base_config`, not `agent_config`, causing the TypeError identified in C3. The test is too weak to catch this.

### D3. Missing test cases

**WARN** -- The following test gaps exist:

1. **No test that `run_sweagent_pipeline.py` and `run_control_groups.py` use the same `step_limit`/`cost_limit`.** The fairness guarantee requires identical resource budgets. Currently both hardcode 15/5.0, but a divergence would not be caught.

2. **No test verifying Best-of-N `run_multi_attempts` parameter names.** The `base_config` vs `agent_config` mismatch would be caught by a simple import-and-inspect test.

3. **No test for the Reflexion cost accumulation bug.** Cost is reset per-attempt but the test only checks `self.cost +=` exists.

4. **No test that `_display_audit_status` does not call `build_matrix`.** The crash fix removed the call, but there is no regression test preventing it from being re-introduced.

5. **No test that `/evidence` and `/audit` are distinct commands with distinct behavior.** Currently both call the same handler (`_display_audit_status`). This may be intentional but is untested.

---

## Summary Table

| Check | Item | Verdict |
|-------|------|---------|
| A1 | `get_model(config=)` signature match | **PASS** |
| A2 | Docker image naming correctness | **PASS** |
| A3 | `get_environment()` call correctness | **PASS** |
| A4 | `_extract_belief_commit` tuple return | **PASS** |
| A5 | `_display_audit_status` crash fix | **PASS** |
| B1 | No remaining `build_matrix` | **PASS** |
| B2 | No remaining "Heuristic fallback" | **PASS** |
| B3 | No remaining hardcoded Docker patterns | **PASS** |
| B4 | Tests cover claimed failure modes | **WARN** |
| C1 | `BeliefExtractionStatus` import safety | **PASS** |
| C2 | `belief_extraction_stats` initialization | **PASS** |
| C3 | `_run_single_baseline` error swallowing | **FAIL** |
| C4 | Belief extraction regex edge cases | **WARN** |
| D1 | Tests verify right things | **WARN** |
| D2 | Tautological tests | **WARN** |
| D3 | Missing test cases | **WARN** |

---

## Actionable Items

### Must Fix Before Merge (FAIL)

1. **`experiments/swebench/scripts/run_control_groups.py:72-75`**: Change `base_config={"agent": agent_config}` to `agent_config=agent_config`. The current code passes `base_config` as a keyword argument to `run_multi_matches(task=, agent_config=)` which does not accept that keyword name, causing a `TypeError` at runtime.

### Should Fix (WARN)

2. **`baselines/reflexion_baseline/agent.py:53`**: `self.cost = 0.0` resets cost each attempt, but the fairness contract test claims cost is "accumulated across attempts." Either remove the reset or update the test to match reality.

3. **`tests/test_baseline_fairness_contract.py`**: The `TestReflexionCumulative` test should verify cost is NOT reset inside the loop, not just that `self.cost +=` exists.

4. **`tests/test_baseline_fairness_contract.py`**: The `TestSharedAgentConfig` test should verify the actual parameter names passed to each baseline constructor, not just that `"agent_config"` appears as a substring.

5. Add a fairness test that verifies `run_sweagent_pipeline.py` and `run_control_groups.py` use identical `step_limit` and `cost_limit` values.

6. Add a regression test that verifies `_display_audit_status` in `repl.py` does not call `build_matrix` or any method that requires an active shadow graph.
