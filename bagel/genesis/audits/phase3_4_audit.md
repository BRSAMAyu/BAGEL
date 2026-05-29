# Phase 3-4 Audit Report

**Auditor:** Code Review Agent
**Date:** 2026-05-28
**Scope:** coordinator.py (Phase 3), review.py (Phase 3), coherence.py (Phase 4), ledger.py (Phase 4), stubs.py (Phase 4)
**Reference Documents:** genesis-vision.md, genesis-execution-guidance.md

---

## Summary

Phase 3 delivers two of the three required components (ParallelAgentCoordinator and ReviewOrchestrator). ExplorationOrchestrator is completely missing. Phase 4 delivers all four required components (CoherenceInvariantSet, Hard Gates, DecisionLedger, StubRegistry) with significant implementation depth. The most critical finding is that none of these five components are integrated into the runtime, exported from `__init__.py`, or tested. Several design constraints from the vision document are only partially honored.

**Findings:** 3 CRITICAL, 5 MAJOR, 8 MINOR, 5 INFO

---

## Phase 3: Parallel & Review

### C-01 [CRITICAL] ExplorationOrchestrator is completely missing

**File:** N/A
**Design requirement:** Phase 3 item #12 -- "ExplorationOrchestrator -- multi-round exploration agent (for Sentinel)"

The execution guidance document explicitly lists:
> 12. **ExplorationOrchestrator** -- multi-round exploration agent (for Sentinel)

The vision document's guideline #6 requires:
> Each round up to 3 agents, up to 4 rounds. Each round the main agent verifies key findings. Generates summary report linking to each agent's independent document.

There is no `exploration.py`, no `ExplorationOrchestrator` class, and no reference to one anywhere in the codebase. The Sentinel phase `explore` in `runtime.py` is a no-op stub (`return PhaseResult(phase_id=phase.id, success=True)`). This means the entire Sentinel "Scope > Explore > Triage > Fix > Verify > Report" pipeline has a gaping hole in its exploration phase.

**Impact:** Sentinel missions cannot perform multi-round codebase exploration.

---

### C-02 [CRITICAL] No integration with GenesisRuntime or GenesisContext

**Files:** runtime.py, __init__.py

None of the Phase 3-4 classes appear in `GenesisRuntime` or `GenesisContext`. Specifically:
- `GenesisRuntime._execute_value_slices()` does not use `ParallelAgentCoordinator`
- `GenesisRuntime` does not instantiate `ReviewOrchestrator` for async review dispatch
- `GenesisRuntime` does not use `CoherenceInvariantSet` as a gate between phases
- `GenesisRuntime` does not record decisions via `GenesisDecisionLedger`
- `GenesisRuntime` does not register stubs via `StubRegistry`

The `__init__.py` exports nothing from Phase 3-4 modules. Only `simulation_l1.py` imports `CoherenceInvariantSet` for a single static method call.

**Impact:** All five components exist in isolation. They are dead code from the perspective of the running system.

---

### C-03 [CRITICAL] No unit tests for any Phase 3-4 component

**Files:** N/A

The `tests/` directory contains `test_genesis_mission.py`, `test_genesis_mpd.py`, `test_genesis_redteam.py`, and `test_genesis_simulation_l1.py` -- all for Phase 1-2 components. There are zero test files for coordinator, review, coherence, ledger, or stubs.

**Impact:** No verification that any of these components work correctly. The commit message says "add unit tests for all genesis modules" but Phase 3-4 tests are absent.

---

### M-01 [MAJOR] ReviewOrchestrator does not run in independent worktree

**File:** review.py, lines 64-114
**Design requirement:** "Review agents run in independent git worktree"

The execution guidance states:
> Review Agent runs in independent git worktree

The current `ReviewOrchestrator._run_review()` runs in a background `threading.Thread` doing static pattern matching on the diff string. It does not:
1. Create or checkout a git worktree
2. Run in an isolated filesystem context
3. Use `GitDiscipline.create_shadow_worktree()` (which already exists in Phase 1)

The `shutil` import on line 10 is unused, suggesting worktree isolation was planned but not implemented.

**Impact:** Review agent operates on the same working tree as the main agent, violating isolation guarantees.

---

### M-02 [MAJOR] ReviewOrchestrator._model_review() is a no-op

**File:** review.py, lines 209-218

The method signature accepts parameters but returns an empty list with the comment "v1: no model call -- return deterministic findings only." While the comment acknowledges this is v1, the `strongest_model` field and the `ModelGateway` import suggest model-based review was intended to be functional.

The `model_messages` parameter in `dispatch_review()` is accepted but never passed to `_perform_review()`. This means even if `_model_review()` were implemented, it would never receive the messages.

**Impact:** Review is limited to trivial pattern matching (TODO detection, hardcoded credentials). No substantive architectural or logic review occurs.

---

### M-03 [MAJOR] ParallelAgentCoordinator does not enforce MAX_PARALLEL=3 at execution time

**File:** coordinator.py, lines 139-196

`MAX_PARALLEL = 3` is defined as a class constant and used to split `parallel_groups` into `MAX_PARALLEL - 1 = 2` groups. However:
1. `execute_parallel()` accepts an arbitrary `max_workers` parameter that overrides the limit
2. The `partition_work()` method does not validate that `parallel_groups` length <= `MAX_PARALLEL - 1`
3. There is no enforcement preventing a caller from creating more than 2 parallel groups manually

The partition logic on line 116 (`for i in range(0, len(parallel_files), chunk_size)`) can create more than 2 groups if the chunking arithmetic produces extra chunks (e.g., 3 files with `max_parallel_groups=2` and `chunk_size=1` produces 3 groups).

**Impact:** The "max 3 parallel agents" constraint can be violated through chunking edge cases or caller override.

---

### M-04 [MAJOR] CoherenceInvariantSet does not distinguish auto vs manual check types

**File:** coherence.py
**Design requirement:** "Coherence Rules分为auto（可自动检查）和manual（需人工）"

The vision document specifies a clear split between auto-checkable and manual rules. The current implementation uses `detector_type` with four values (`deterministic_static`, `deterministic_runtime`, `heuristic`, `llm_review`), but:
1. There is no `auto`/`manual` classification or mapping
2. Rules without `check_fn` are silently marked as `passed=True` with `enforcement="advisory"` -- this means a hard_gate rule without a check function passes by default (lines 164-172)
3. The `run_hard_gates()` method only runs rules that have `check_fn`, silently skipping unimplemented hard gates

This means hard gate rules that lack implementation (ALL-COLORS-TOKEN, ACTION-DENSITY, ASYNC-LOADING-STATE, AUTH-GUARD) automatically pass, which violates the "Hard Gates不可绕过" principle.

**Impact:** Unimplemented hard gates silently pass instead of blocking. This undermines the entire gate enforcement mechanism.

---

### M-05 [MAJOR] GenesisDecisionLedger._flush() violates append-only semantics

**File:** ledger.py, lines 104-110 and 69-75

The docstring says "append-only JSONL" and the class description claims "No overwrite of historical decisions (audit trail)." However:
1. `update_outcome()` on line 69 modifies existing entries in memory then calls `_flush()` which re-appends the last entry
2. `_flush()` always writes only the last entry (`self._entries[-1]`), so after `update_outcome()` which modifies an older entry, the modified entry is NOT rewritten -- the modification exists only in the in-memory list
3. On reload via `_load()`, the original entry is restored, silently losing the outcome update
4. The `_flush` name suggests full rewrites but only appends the last entry

**Impact:** Outcome updates are lost on restart. The "append-only" claim is misleading -- updates happen in memory but are not persisted correctly for non-last entries.

---

## Phase 4: Governance

### m-01 [MINOR] CoherenceRule uses @dataclass but also inherits from StrictBaseModel

**File:** coherence.py, line 17

```python
@dataclass
class CoherenceRule:
```

Unlike `GenesisDecisionEntry` and `StubRecord` which use `@dataclass` with `(StrictBaseModel)`, `CoherenceRule` is a plain dataclass. It has a `Callable` field (`check_fn`) which is not JSON-serializable, so it cannot use StrictBaseModel directly. This is pragmatically correct but inconsistent with the project's serialization pattern.

`CoherenceCheckResult` on line 28 is also a plain dataclass. If these need to be persisted or transmitted, they would need a serialization layer.

---

### m-02 [MINOR] StubRecord.is_blocking() has a logic error

**File:** stubs.py, lines 48-49

```python
def is_blocking(self) -> bool:
    return (self.is_expired() or self.status == "deprecated") and self.status != "implemented"
```

The second condition `self.status != "implemented"` is redundant when `self.status == "deprecated"` -- a status cannot be both "deprecated" and "implemented" simultaneously (they are different Literal values). The real intent is likely: a stub is blocking if it's expired AND not yet implemented, OR if it's deprecated. The current logic is correct but the redundancy suggests unclear intent.

---

### m-03 [MINOR] Coordinator imports shutil but never uses it

**File:** coordinator.py, line 9

`import shutil` is imported but no function from this module is called anywhere in the file. Likely a leftover from planned worktree-based execution.

---

### m-04 [MINOR] ReviewOrchestrator._pending_reviews uses threading.Event but events are never set

**File:** review.py, line 99

```python
review_event = threading.Event()
self._pending_reviews[phase_id] = review_event
```

The event is created and stored, but `event.set()` is never called in `_run_review()`. This means `wait_for_review()` on line 239 will always timeout, because the event is popped in the `finally` block (line 151) without ever being set. The `wait()` call on line 244 would either find no event (already popped) or wait forever.

**Impact:** `wait_for_review()` is effectively broken -- it returns the cached result only if the review thread happened to finish before the `pop()` in `finally`, which is a race condition.

---

### m-05 [MINOR] GenesisDecisionLedger accepts empty decision_class and invalid values

**File:** ledger.py, line 33

`decision_class: str = "B"` has no validation. The design specifies A/B/C/D taxonomy, but any string is accepted. Should use `Literal["A", "B", "C", "D"]` for type safety.

Similarly, `uncertainty_level: str = "medium"` should be `Literal["high", "medium", "low"]`, and `blast_radius: str = "local"` should be `Literal["local", "slice", "global"]`.

---

### m-06 [MINOR] Coordinator.partition_work uses keyword-based file classification that misclassifies peripheral files as core

**File:** coordinator.py, lines 105-108

The keyword check:
```python
any(kw in str(f).lower() for kw in ["api", "model", "service", "logic", "core", "domain", "handler"])
```

This will match files like `documentation.md`, `api_reference.html`, `service_worker.js`, `core_values.md`, `domain_model.txt` -- all of which are peripheral files that get incorrectly classified as core. A path-component-based check would be more precise.

---

### m-07 [MINOR] StubRegistry.register() silently ignores duplicates by ID

**File:** stubs.py, lines 70-72

```python
if any(s.id == stub.id for s in self.records):
    return  # Already registered
```

Silent no-op on duplicate registration makes debugging difficult. Should at minimum log a warning or return a boolean indicating whether registration occurred.

---

### m-08 [MINOR] Ledger _flush creates directory on every call

**File:** ledger.py, line 106

`self.ledger_dir.mkdir(parents=True, exist_ok=True)` is called on every `_flush()`, which is on every `record()` call. The directory existence check should be done once in `__init__`.

---

## Cross-Cutting Concerns

### I-01 [INFO] UPMG not implemented -- correct per guidance

The execution guidance explicitly defers UPMG: "永远推迟: UPMG 完整实现 -- 用 SQLite + 简单关系表替代". None of the Phase 3-4 components attempt UPMG implementation. This is correct.

---

### I-02 [INFO] Persistence format choices align with guidance

All persistence uses JSON/JSONL/YAML files (not SQLite):
- Ledger: JSONL (`.bagel/decisions/decisions.jsonl`)
- Stubs: JSON (`.bagel/stubs.json`)
- Reviews: Markdown (`.bagel/reviews/{phase_id}_review.md`)
- Coherence: in-memory with callable functions

This aligns with the guidance: "UPMG用JSON/YAML文件，不要SQLite图数据库".

---

### I-03 [INFO] ReviewOrchestrator correctly implements non-blocking design

The review dispatch returns immediately with a status message (line 110-114). The review runs in a daemon thread. Critical issues are collected separately and surfaced via `get_blocking_issues()`. This correctly implements "审查不阻塞主线，严重问题才暂停".

---

### I-04 [INFO] StubRegistry correctly uses strong-type contracts

`StubRecord` includes `contract_schema: str` (path to JSON schema), `allowed_behaviors: list[str]`, and `replacement_tests: list[str]`. This aligns with the design requirement to use "强类型契约替代自然语言".

---

### I-05 [INFO] Ledger decision_class taxonomy is present

The `GenesisDecisionEntry` includes `decision_class` (A/B/C/D), `uncertainty_level`, `blast_radius`, `reversible`, and `evidence_basis` fields. These map directly to the vision document's "Decision Confidence Taxonomy" and "不确定性向量" specifications.

---

## Findings Summary

| ID | Severity | Component | Summary |
|----|----------|-----------|---------|
| C-01 | CRITICAL | Phase 3 | ExplorationOrchestrator completely missing |
| C-02 | CRITICAL | Integration | No integration with GenesisRuntime or __init__.py exports |
| C-03 | CRITICAL | Tests | Zero unit tests for any Phase 3-4 component |
| M-01 | MAJOR | review.py | ReviewOrchestrator does not run in independent worktree |
| M-02 | MAJOR | review.py | _model_review() is a no-op; model_messages never passed |
| M-03 | MAJOR | coordinator.py | MAX_PARALLEL=3 not enforced at execution time |
| M-04 | MAJOR | coherence.py | Unimplemented hard gates silently pass |
| M-05 | MAJOR | ledger.py | _flush() does not persist outcome updates correctly |
| m-01 | MINOR | coherence.py | CoherenceRule/CheckResult not serializable (plain dataclass) |
| m-02 | MINOR | stubs.py | is_blocking() has redundant condition |
| m-03 | MINOR | coordinator.py | Unused shutil import |
| m-04 | MINOR | review.py | threading.Event never set, wait_for_review() broken |
| m-05 | MINOR | ledger.py | decision_class/uncertainty_level/blast_radius lack Literal typing |
| m-06 | MINOR | coordinator.py | Keyword-based file classification too broad |
| m-07 | MINOR | stubs.py | Silent duplicate registration |
| m-08 | MINOR | ledger.py | Redundant mkdir on every flush |
| I-01 | INFO | -- | UPMG correctly deferred |
| I-02 | INFO | -- | Persistence format aligns with guidance |
| I-03 | INFO | review.py | Non-blocking design correctly implemented |
| I-04 | INFO | stubs.py | Strong-type contracts present |
| I-05 | INFO | ledger.py | Decision confidence taxonomy present |

---

## Recommended Priority Order

1. **[C-01]** Implement ExplorationOrchestrator (multi-round, up to 3 agents, up to 4 rounds, with summary report)
2. **[M-04]** Fix hard gate enforcement: unimplemented hard gates must BLOCK, not pass silently
3. **[C-02]** Integrate all Phase 3-4 components into GenesisRuntime and export from `__init__.py`
4. **[M-01]** Wire ReviewOrchestrator to use GitDiscipline.create_shadow_worktree()
5. **[M-03]** Add enforcement in partition_work() to cap parallel_groups at MAX_PARALLEL-1
6. **[M-05]** Fix _flush() to correctly persist outcome updates
7. **[m-04]** Fix threading.Event lifecycle in ReviewOrchestrator
8. **[C-03]** Write unit tests for all five components
9. **[M-02]** Implement or properly stub _model_review() with ModelGateway
10. Address remaining MINOR items
