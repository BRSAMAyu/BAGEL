# Stage 1 Review: Commits 2c3e03e and c9620dc

**Reviewer**: Independent audit
**Date**: 2026-05-29
**Branch**: `hardening/final-convergence`

---

## Issues Found

### MEDIUM -- `patch_no_forbidden_files` is never actually computed

**Files**: `bagel/runtime.py` lines 157, 1040-1046

The metric `patch_no_forbidden_files` is initialized to `False` (line 157), and in `_finalize()` it defaults to `True` via `metrics.get("patch_no_forbidden_files", True)` (line 1040). But no code anywhere in the runtime or sandbox actually sets this flag to `True` during execution. On success it is force-set to `True` (line 1045), but on failure the only way it becomes `True` is via the `.get(..., True)` default on line 1040.

This means the "no forbidden files" leg of the B1.3 patch_correctness triple-check (`patch_applies_cleanly AND patch_target_tests_pass AND patch_no_forbidden_files`) is effectively a no-op on the failure path: it always defaults `True` when not explicitly set. The metric is never actively validated against any forbidden-file list.

**Impact**: The B1.3 multi-level validation claim is partially unfulfilled. The third condition (no forbidden files) provides no real protection because it is never checked against actual file changes. The first two conditions (patch applies cleanly + target tests pass) are correctly wired.

**Recommendation**: Either (a) add actual forbidden-file checking logic in `_retry_repair` or `_finalize` that compares `repair_action.target_files` against the diff, or (b) remove the `patch_no_forbidden_files` condition from the patch_correctness gate and document it as a future enhancement.

### LOW -- `wasted_retry_ratio` fallback formula differs from aggregate formula

**Files**: `bagel/runtime.py` lines 1029-1035, `bagel/evaluation/metrics.py` lines 164-167

When `total_retries > 0` (i.e., at least one consecutive failure pair), `_finalize()` correctly computes `wasted_retries / total_retries`. But when `total_retries == 0` (no consecutive failures or first-pass success), it falls back to a heuristic `(iterations - success_offset) / iterations`. Meanwhile, the aggregate `compute_metrics()` in `metrics.py` uses a completely different formula: `(total_iterations - successes) / total_iterations`.

This is not a bug per se -- the per-run metric and aggregate metric serve different purposes. But the fallback heuristic in `_finalize` means the per-run `wasted_retry_ratio` can be non-zero even when no actual retries were wasted, which slightly misrepresents B1.2's intent of tracking "actual wasted retries."

**Impact**: Low. The primary path (when retries exist) is correct. The fallback only fires when there are no retries to waste.

### LOW -- B1.7 test for `model_capability_suspected` does not test the actual runtime code path

**File**: `tests/test_stage1_fixes.py` lines 127-202

The test `test_model_capability_suspected_detected` re-implements the detection logic inline (iterations >= max * 0.8 AND wasted_ratio > 0.8 AND valid_probe_rate > 0.5) rather than calling `_finalize()` or any runtime method directly. It verifies the formula is correct but does not verify the formula is wired into `_finalize()` correctly.

The second test `test_model_capability_suspected_in_metrics_output` does verify `compute_single_run_metrics` reads the key from disk, which partially covers the integration.

**Impact**: Low. The logic in `_finalize()` (lines 1051-1064) is simple and matches the test's inline computation. But a future refactor could break one without breaking the other.

### LOW -- `noise_disturbance` transition in `attribution_cycle` has no lifecycle state guard

**File**: `bagel/runtime.py` lines 743-748

When a probe is skipped due to `should_skip`, beliefs are transitioned to `noise_disturbance` without checking if the belief is already `survived` or `retired`. Line 745 does check `not in {"survived", "retired", "noise_disturbance"}`, which is correct. However, the noisy_signal handler at line 777 does NOT have this guard -- it transitions any belief to `noise_disturbance` regardless of current state (even `survived` or `retired`).

**Impact**: Low in practice because noisy probes are unlikely to target already-survived beliefs, but it is an inconsistency between the two noise_disturbance transition sites.

---

## Verification Results

### Test Execution

| Suite | Tests | Result |
|-------|-------|--------|
| `tests/test_stage1_fixes.py` | 4 | All pass |
| `tests/test_counterfactual_fidelity.py` | 12 | All pass |
| **Stage 1 total** | **16** | **All pass** |
| Full suite | 619 passed, 1 failed | 1 pre-existing failure |

The single failure (`test_fig_stage2.py::test_retire_node_preserves_edges`) is pre-existing: it exists on the Stage 0 baseline commit `0d0c0a8` and is caused by dirty working tree files from Stage 2 development. It is NOT caused by Stage 1 changes.

### Deliverable Verification

| ID | Deliverable | Status | Notes |
|----|-------------|--------|-------|
| B0.1 | environment_error feedback shift returns 0.0 | PASS | `QUALITY_WEIGHTS["environment_error"] = 0.0` correctly zeroes out weight; `_has_usable_feedback` returns False for env_error-only lists |
| B0.4 | noise_disturbance blocks faulty promotion | PASS | `should_skip` triggers `noise_disturbance` transition at line 746; lifecycle guard excludes survived/retired; test verifies belief cannot be in attributed/nominal/challenged/revised |
| B1.7 | model_capability_suspected in `_finalize()` | PASS | Lines 1051-1064 implement the detection with correct formula; metric persisted to `metrics.json` and read back by `compute_single_run_metrics` |
| B1.2 | wasted_retry_ratio tracks actual retries | PASS | Lines 462-469 track `wasted_retries`/`total_retries` with failure_unit comparison + IFS threshold < 0.01; ratio computed at line 1032 |
| B1.3 | patch_correctness multi-level validation | PARTIAL | `patch_applies_cleanly` and `patch_target_tests_pass` are correctly set in `_retry_repair`. `patch_no_forbidden_files` is never actively computed (see Medium issue above) |
| B1.1 | Counterfactual Priming via ProxyInterventionContract | PASS | `_build_repair_contract` (lines 549-596) builds contract before repair; passed to `propose_repair_action` via `intervention_contract` kwarg; `ModelBackedExecutor` includes contract as `scope_constraint` in prompt (lines 203-215) |
| B1.6 | Fidelity checks block hard attribution | PASS | `compute_fidelity` called at line 398; low-fidelity forces `lifecycle_state = "revised"` at line 418, preventing entry into `attributed`; `fidelity_pass_rate` metric recorded |

### Interface Compatibility

| Interface | Status |
|-----------|--------|
| `runtime.py -> executor.propose_repair_action(intervention_contract=...)` | PASS -- both DeterministicExecutor and ModelBackedExecutor accept the kwarg |
| `runtime.py -> model_executor.propose_repair_with_tools(...)` | Uses ToolAugmentedExecutor path, no contract passed (correct -- augmented path handles constraints via tools) |
| `fidelity.py <- ProxyInterventionContract schema` | PASS -- uses `contract.allowed_change_scope.files` and `contract.frozen_context` correctly |
| `feedback_shift.py` -> `environment_error` handling | PASS -- weight 0.0, `_has_usable_feedback` correctly filters |

---

## Recommendations

1. **Implement `patch_no_forbidden_files` check** (Medium priority). Compare files in the generated patch against the `AllowedChangeScope.files` from the intervention contract. This completes the B1.3 deliverable. Suggested location: after `compute_fidelity` in `_retry_repair`, set `metrics["patch_no_forbidden_files"]` based on whether all changed files are in the allowed scope.

2. **Add lifecycle guard to noisy_signal handler** (Low priority). Line 777 should check `active.lifecycle_state not in {"survived", "retired", "noise_disturbance"}` before transitioning, matching the guard at line 745.

3. **Add a direct `_finalize` test for model_capability_suspected** (Low priority). The existing test duplicates the logic inline rather than calling the runtime. A unit test that constructs a `BagelRuntime`, injects metrics, and calls `_finalize` directly would be more robust.
