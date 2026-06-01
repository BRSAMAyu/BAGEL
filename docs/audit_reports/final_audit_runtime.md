# Audit Report: Runtime Package Decomposition and BagelEvent Schema

**Branch:** fix/phase0-experiment-credibility
**Date:** 2026-05-31
**Scope:** `bagel/runtime/` package decomposition, BagelEvent schema, BagelEventStream, test coverage

---

## 1. Backward Compatibility

**Rating: PASS**

`from bagel.runtime import BagelRuntime` resolves correctly. The package `__init__.py` re-exports `BagelRuntime` from `_runtime.py` and all 16 event types plus `BagelEventStream` from `events.py`. The `__all__` list contains 22 entries and every entry is importable.

Verified:
- `from bagel.runtime import BagelRuntime` -- OK
- `from bagel.runtime import BagelEvent, BagelEventStream` -- OK
- All 16 concrete event types importable from `bagel.runtime` -- OK
- Test `test_bagel_runtime_import_still_works` and `test_import_from_runtime_package` both pass

---

## 2. Mixin Composition

**Rating: PASS**

`BagelRuntime` inherits from all three mixins in this order:

```
BagelRuntime -> MetricsMixin -> ExecutionMixin -> FinalizationMixin -> object
```

No MRO conflicts detected. No method is defined in more than one mixin. The `_event` helper lives in `FinalizationMixin` and is called from all three mixins; this resolves correctly through `self` on the composed `BagelRuntime` instance.

Cross-mixin attribute references (e.g., `self.config`, `self.executor`, `self.budget`, `self.sandbox`, `self.workspace_manager`, `self.static`, `self._model_token_total`, `self._model_cost_total`, `self.lazy_tier_metrics`, `self.model_router`, `self.event_callback`) are all initialized in `BagelRuntime.__init__`.

---

## 3. Method Preservation

**Rating: WARN (25 of expected 26)**

The decomposed `BagelRuntime` exposes 25 public methods (non-dunder, callable):

| Source | Count | Methods |
|--------|-------|---------|
| `_runtime.py` | 12 | `run_task`, `_run_task_inner`, `_retry_repair`, `_route_model_config`, `_task_analysis`, `_model_capability_pressure`, `_mark_all_survived`, `_handle_stale_actions`, `_proxy_intervention_contract`, `_build_repair_contract`, `attribution_cycle`, `_maybe_create_causal_bridge` |
| `_metrics.py` | 4 | `_compute_omitted_belief_metrics`, `_compute_attribution_success_metrics`, `_record_feedback_shift_metric`, `_record_model_calls` |
| `_execution.py` | 4 | `_materialize_action`, `_execute_action`, `_execute_probe_with_volatility`, `_materialize_stale_shadow_worktrees` |
| `_finalization.py` | 5 | `_finalize`, `_write_report`, `_write_reproducibility_inputs`, `_causal_diagnostics_text`, `_event` |

This is 25 methods, not 26. The audit checklist states "26 original methods." The discrepancy could indicate either (a) a method was lost during extraction, or (b) the original count of 26 was inflated. Manual inspection of `_runtime.py` (1025 lines of monolithic runtime code before decomposition) and the three mixins shows complete coverage of the runtime's functional surface -- no method body appears to have been dropped. The "26th method" may refer to `__init__`, which is not a public method in the counting sense.

**Recommendation:** Clarify the expected method count. If 26 is correct, identify the missing method and add it back.

---

## 4. Event Schema

**Rating: PASS**

All 16 event types are defined as Pydantic BaseModel subclasses of `BagelEvent`:

| Event | Fields |
|-------|--------|
| `RunStarted` | run_id, task_id, model, mode |
| `RunFinished` | run_id, exit_status, total_cost, total_tokens, duration_s |
| `RunFailed` | run_id, error_type, error_msg, last_checkpoint_turn (opt) |
| `TurnStarted` | turn_id, run_id |
| `ModelStreamDelta` | turn_id, delta_text, thinking_text |
| `ToolQueued` | turn_id, tool_name, tool_input_hash |
| `ToolStarted` | turn_id, tool_name |
| `ToolFinished` | turn_id, tool_name, success, output_hash, duration_ms |
| `PermissionRequested` | turn_id, tool_name, input_summary, decision_required |
| `PermissionResolved` | turn_id, tool_name, decision, source |
| `ContextCompacted` | turn_id, reason, before_tokens, after_tokens, compression_ratio |
| `CheckpointWritten` | run_id, turn_id, path |
| `RecoveryAttempted` | run_id, turn_id, error_type, strategy |
| `FallbackModelUsed` | run_id, original_model, fallback_model, reason |
| `EvidenceUpdated` | run_id, belief_id, signal_id, evidence_value |
| `SafeRevisionTriggered` | run_id, belief_id, revision_id, is_safe |

The base `BagelEvent` auto-populates:
- `type` via `@model_validator(mode="after")` -- set to the class name
- `timestamp` via `default_factory` -- set to `datetime.now(timezone.utc)`

Both are `init=False` so they are never user-supplied. Verified programmatically that `ev.type == ClassName` and `before <= ev.timestamp <= after` for all 16 types.

---

## 5. Event Stream

**Rating: PASS**

`BagelEventStream` implements:
- **`append(event)`** -- adds to internal list, learns turn_id -> run_id mapping from `TurnStarted` and dual-attribute events
- **`replay(run_id)`** -- returns events matching run_id directly or via turn_id mapping, in insertion order
- **`all_events()`** -- returns full event list
- **`clear()`** -- empties events and turn-to-run map
- **`dump()`** -- returns `list[dict]` via `model_dump(mode="json")`
- **`dump_json()`** -- returns JSON string

The replay filtering correctly handles turn-scoped events (e.g., `ToolQueued`, `ToolStarted`, `ToolFinished`) by maintaining a `_turn_to_run` mapping. Events with both `turn_id` and `run_id` attributes also contribute to this mapping.

---

## 6. Test Coverage

**Rating: PASS (15 tests, all passing)**

Tests in `tests/test_bagel_events.py`:

| Class | Test | What it verifies |
|-------|------|------------------|
| `TestEventCreation` | `test_type_auto_set` | `type` field auto-populated |
| | `test_timestamp_auto_set` | `timestamp` in valid range |
| | `test_all_event_types_have_correct_type_field` | All 16 types produce correct `type` |
| | `test_model_dump_produces_clean_dict` | `model_dump(mode="json")` returns dict with expected keys |
| | `test_json_round_trip` | Serialize -> deserialize preserves type, success, duration |
| | `test_run_failed_optional_checkpoint` | Optional `last_checkpoint_turn` defaults to None |
| | `test_run_failed_with_checkpoint` | Optional field accepts value |
| `TestBagelEventStream` | `test_append_and_replay` | 6-event run replays correctly |
| | `test_replay_filters_by_run_id` | Two runs isolated, unknown run returns empty |
| | `test_all_events` | `all_events()` returns full list |
| | `test_clear` | `clear()` empties stream |
| | `test_dump_json_round_trip` | JSON serialization preserves order and types |
| | `test_dump_returns_dicts` | `dump()` returns list of dicts |
| `TestPackageImport` | `test_import_from_runtime_package` | Event types importable from package |
| | `test_bagel_runtime_import_still_works` | `BagelRuntime` importable from package |

**Gaps observed:**
- No test for concurrent/overlapping runs in `BagelEventStream` (two runs with interleaved events)
- No test for replay when `TurnStarted` events are missing (turn-scoped events would be orphaned)
- No negative test for invalid event construction (missing required fields)
- No test verifying `BagelEvent` is abstract-ish (it can be instantiated but has no domain fields)

These gaps are minor and do not affect correctness for the current use case.

---

## 7. No Regressions

**Rating: PASS**

```
tests/test_bagel_events.py ............... (15 passed, 0.22s)
tests/test_swebench_runner_contract.py ... (6 passed, 1.63s)
```

All 21 tests pass. No failures, no warnings, no skip messages.

---

## Summary

| Check | Rating |
|-------|--------|
| 1. Backward Compatibility | **PASS** |
| 2. Mixin Composition | **PASS** |
| 3. Method Preservation | **WARN** -- 25/26 methods, possible count discrepancy |
| 4. Event Schema | **PASS** |
| 5. Event Stream | **PASS** |
| 6. Test Coverage | **PASS** -- 15/15 passing, minor gaps noted |
| 7. No Regressions | **PASS** -- 21/21 tests passing |

**Overall: PASS with one WARN** on the method count (25 vs expected 26). The decomposition is structurally sound, the event schema is complete, and no regressions were detected.
