# Phase 1-2 Implementation Audit Report

**Reviewer:** Code Audit Agent
**Date:** 2026-05-28
**Scope:** `bagel/genesis/` Phase 1 (Mission/MPD/Git/Runtime) and Phase 2 (Constitution/Horizon/Phases/Slice/Skeleton)
**Files reviewed:** `mission.py`, `mpd.py`, `git_discipline.py`, `runtime.py`, `constitution.py`, `horizon.py`, `phases.py`, `slice.py`, `skeleton.py`, `__init__.py`

---

## Summary

Phase 1-2 implementation delivers a solid foundation that largely follows the design documents. The architecture correctly positions Genesis as an outer loop wrapping BagelRuntime, the Mission abstraction supports both Genesis and Sentinel types, and the MPD/phase/slice hierarchy matches the spec. However, there are several CRITICAL bugs (ValueSlice class declaration, dead gate check, resume logic not reconciling state) and MAJOR gaps (Phase 2 modules not exported, constitution scaffolded as YAML despite .json extension) that must be fixed before the system can run end-to-end.

**Verdict: NOT READY for end-to-end execution. 4 CRITICAL + 5 MAJOR issues must be resolved first.**

---

## CRITICAL Issues

### C1. ValueSlice uses `@dataclass` decorator on a `StrictBaseModel` subclass (slice.py:17)

**Severity:** CRITICAL

`ValueSlice` inherits from `StrictBaseModel` (a Pydantic `BaseModel`) but is also decorated with `@dataclass`. This creates a class that is a hybrid of two incompatible metaclass systems. Instantiation fails at runtime:

```
TypeError: ValueSlice.__init__() missing 10 required positional arguments
```

Pydantic models use keyword-only arguments with defaults handled by the model's own validation system. The `@dataclass` decorator overrides `__init__` and treats all fields without defaults as required positional arguments, even though `field(default_factory=...)` was used.

The same issue affects `SliceManifest` at line 64.

**Fix:** Remove `@dataclass` from both `ValueSlice` and `SliceManifest`. `StrictBaseModel` already provides field defaults, validation, and serialization via Pydantic. Alternatively, if `@dataclass` is intended, remove the `StrictBaseModel` parent and handle serialization manually.

### C2. `mark_completed` in PhaseStateMachine writes to nonexistent `p.duration` attribute (phases.py:130)

**Severity:** CRITICAL

```python
def mark_completed(self) -> Phase | None:
    p = self.current_phase()
    if p:
        p.status = PhaseStatus.COMPLETED
        p.completed_at = time.time()
        p.duration = p.completed_at - p.started_at if p.started_at else 0.0  # BUG
    return p
```

The `Phase` dataclass (defined in `mission.py`) does not have a `duration` field. It has a `duration_seconds()` method. This line silently sets a new attribute on the dataclass instance (Python allows this), but the value is never read by anything. Meanwhile `get_summary()` at line 166 calls `p.duration_seconds()` which works correctly.

**Fix:** Remove the `p.duration = ...` line. The `duration_seconds()` method already computes this dynamically.

### C3. `resume_mission` does not reconcile MPD state into fresh Phase objects (runtime.py:141-192)

**Severity:** CRITICAL

`resume_mission` loads the MPD from `progress.md`, then calls `mission.get_phases()` which returns a fresh list of Phase objects all with status `PENDING`. It then iterates `phases[resume_idx:]` and checks `phase.status == PhaseStatus.COMPLETED` (line 176), but since all phases are fresh from `get_phases()`, every phase will be treated as pending -- even those already completed in a prior run.

The MPD's `completed_phases`, `skipped_phases`, and `failed_phases` lists are loaded but never applied to the fresh Phase objects. This means `resume_mission` will re-execute every phase from `resume_idx` onward regardless of prior completion.

**Fix:** After loading MPD and getting fresh phases, iterate the MPD's completed/skipped/failed lists and set the corresponding Phase objects' statuses before entering the execution loop.

### C4. Ghost Ship coherence gate check is dead code (skeleton.py:212-224)

**Severity:** CRITICAL

```python
def _gate_no_hard_coherence_violation(self) -> tuple[bool, str]:
    if self.constitution.forbidden_directions:
        forbidden_found = []
        for direction in self.constitution.forbidden_directions:
            if direction.lower() in ["neon glow", "cyber visual"]:
                pass  # Does nothing
        if forbidden_found:
            return False, ...
    return True, "No hard coherence violations detected"
```

The loop body is a bare `pass` -- it never appends anything to `forbidden_found`. This means the coherence gate ALWAYS passes, making the entire check meaningless. The design spec requires Ghost Ship Gate to verify "no hard coherence gate violations" as an exit condition.

**Fix:** Implement actual coherence checking logic, even if basic for v1 (e.g., search workspace files for forbidden patterns).

---

## MAJOR Issues

### M1. Phase 2 modules not exported from `__init__.py`

**Severity:** MAJOR

`__init__.py` exports Phase 1 modules (`mission`, `mpd`, `git_discipline`, `runtime`) but does not export any Phase 2 modules: `constitution`, `horizon`, `phases`, `slice`, `skeleton`. External consumers doing `from bagel.genesis import VisionConstitution` will get `ImportError`.

**Fix:** Add Phase 2 exports to `__init__.py`:
```python
from bagel.genesis.constitution import VisionConstitution, load_constitution, save_constitution, scaffold_constitution
from bagel.genesis.horizon import CompletionHorizon, load_horizon, save_horizon, scaffold_mvp_horizon
from bagel.genesis.phases import PhaseStateMachine, PhaseTransition
from bagel.genesis.slice import ValueSlice, SliceManifest, load_slices_from_manifest, save_slices_manifest
from bagel.genesis.skeleton import SkeletonBuilder, SkeletonResult, GhostShipGateResult
```

### M2. Constitution scaffolded as YAML despite `.json` extension (runtime.py:273)

**Severity:** MAJOR

In `_execute_constitution`, when no constitution file exists, a scaffold is written:
```python
constitution_path = ctx.workspace / ".bagel" / "constitution.json"  # .json extension
...
constitution_path.write_text(yaml.dump(scaffold), encoding="utf-8")  # writes YAML content
```

This writes YAML content to a `.json` file. When `load_constitution` later tries to parse it, it will check `path.suffix == ".json"` and call `json.loads()`, which will fail on YAML content.

**Fix:** Use `json.dumps(scaffold, indent=2, ensure_ascii=False)` instead of `yaml.dump(scaffold)`.

### M3. MPD parser incomplete -- does not parse completed/skipped/failed phases (mpd.py:317-349)

**Severity:** MAJOR

The `_parse_markdown` method parses mission type, product name, vision text, and current phase status, but it does NOT parse the completed/skipped/failed phase lists back into `self.completed_phases`, `self.skipped_phases`, or `self.failed_phases`. After `load()`, these lists are always empty.

This means `to_system_prompt()` will always report zero completed phases after a reload, defeating the MPD's core purpose as a "survival mechanism for context compaction."

**Fix:** Extend `_parse_markdown` to parse the "Completed Phases", "Skipped", and "Failed" sections back into the appropriate lists.

### M4. `phases.py` imports `GENESIS_PHASES` and `SENTINEL_PHASES` but never uses them

**Severity:** MAJOR

Line 15: `from bagel.genesis.mission import GENESIS_PHASES, SENTINEL_PHASES, Mission, Phase, PhaseStatus`

`GENESIS_PHASES` and `SENTINEL_PHASES` are imported but never referenced in the module. Only `Mission`, `Phase`, and `PhaseStatus` are used (in `from_mission`). This is a minor code quality issue on its own but suggests the module may have been intended to define default rollback/dependency maps dynamically from phase definitions rather than hardcoding them.

**Fix:** Remove unused imports.

### M5. GenesisRuntime `__init__` imports BagelRuntime from wrong path (runtime.py:74-75)

**Severity:** MAJOR (but currently works as runtime.py is at top level)

```python
from bagel.runtime import BagelRuntime
```

The `BagelRuntime` class is defined in `/bagel/runtime.py` (top-level `bagel` package, not in a `runtime/` subpackage). The import is correct for the current file layout. However, if the runtime module is ever reorganized into a package, this will break. The import is lazy (inside `__init__`), which is acceptable but should be noted.

Also, `GenesisRuntime` imports `BagelRuntime` but never actually calls `run_task()` on it anywhere. The design spec says "GenesisRuntime is a wrapper that calls BagelRuntime for micro-level coding tasks," but no such delegation is implemented yet. The `_execute_value_slices` method mentions "delegates to BagelRuntime per task" in a comment but does not actually do it.

**Fix:** This is expected for Phase 1-2 scope (Phase 3 would add actual delegation), but the fact that `_bagel` is instantiated but never used should be documented or stubbed more explicitly.

---

## MINOR Issues

### m1. Duplicate imports in runtime.py (lines 16-36)

**Severity:** MINOR

`runtime.py` has two identical import blocks:
```python
from bagel.genesis.mpd import MasterProgressDocument, PhaseSnapshot, SliceSnapshot
from bagel.genesis.mission import (
    GENESIS_PHASES,
    Mission,
    Phase,
    PhaseResult,
    PhaseStatus,
    SENTINEL_PHASES,
    create_mission,
)
```
These appear at lines 16-21 and again at lines 27-36. One copy should be removed.

### m2. `_execute_constitution` lazy import comment is misleading (runtime.py:255)

**Severity:** MINOR

```python
from bagel.genesis.constitution import VisionConstitution, load_constitution  # lazy: Phase 2
```

The comment "lazy: Phase 2" suggests this import is for Phase 2 code, but `constitution.py` is already implemented and reviewed as part of this audit. The comment is stale.

### m3. `CostSnapshot` is a Pydantic model but used as a plain data holder (mpd.py:32-37)

**Severity:** MINOR

`CostSnapshot` inherits from `StrictBaseModel` while everything else in `mpd.py` uses `@dataclass`. This inconsistency means `CostSnapshot` must be instantiated with keyword arguments and cannot be freely assigned as attributes. For example, `self.cost = CostSnapshot()` works, but mixing with `@dataclass` classes in the same module is confusing.

### m4. `_build_delivery_package` uses local import alias (runtime.py:466)

**Severity:** MINOR

```python
def _build_delivery_package(self, ctx: GenesisContext, phases: list[Phase], duration: float):
    from bagel.genesis.mission import DeliveryPackage as DP
```

`DeliveryPackage` is already imported at the top of the file. This local re-import with alias is unnecessary and reduces readability.

### m5. PhaseStateMachine `_rollback_allowed` and `_dependencies` are hardcoded (phases.py:34-50)

**Severity:** MINOR

The rollback map and dependency graph are hardcoded as class-level defaults. They only cover Genesis phases, not Sentinel. If `PhaseStateMachine.from_mission()` is called with a `SentinelMission`, the rollback/dependency maps will be Genesis-specific, which is incorrect.

**Fix:** Either generate these maps dynamically from the mission's phase list, or make them configurable per mission type.

### m6. `SkeletonBuilder._build_react_skeleton` delegates to `_build_nextjs_skeleton` (skeleton.py:281)

**Severity:** MINOR

React and Next.js are different stacks. A pure React app does not have API routes in the Next.js sense. The delegation creates a `api_health.json` contract that may not be meaningful for a pure React app.

### m7. `save_constitution` uses `__dict__` for serialization (constitution.py:100-102)

**Severity:** MINOR

`save_constitution` serializes using `constitution.__dict__`, which includes all internal Python attributes. If `VisionConstitution` were ever converted to a Pydantic model, this would break. It would be more robust to serialize explicitly.

### m8. `_parse_markdown` does not handle multiline field values (mpd.py:317-349)

**Severity:** MINOR

The parser handles the Vision section (multi-line) but does not handle multi-line values in other sections. If any summary or description contains newlines, parsing will be incorrect.

---

## INFO (Observations & Suggestions)

### I1. Phase execution dispatch is a long if/elif chain (runtime.py:198-233)

The `_execute_phase` method uses a 15-branch if/elif chain to dispatch to phase-specific executors. This is functional but scales poorly. A dispatch table (dict mapping phase_id to handler method) would be cleaner:
```python
_PHASE_HANDLERS = {
    "vision_intake": _execute_vision_intake,
    "constitution": _execute_constitution,
    ...
}
```

### I2. GenesisRuntime does not use PhaseStateMachine

`runtime.py` manages phase sequencing manually with a for-loop over `phases`. The `PhaseStateMachine` from `phases.py` provides skip, rollback, and dependency checking but is never used by `GenesisRuntime`. This means:
- No rollback support in the runtime
- No dependency validation
- No `can_start_phase` checks

This seems like an integration gap -- PhaseStateMachine was built but not wired in.

### I3. Skeleton builder gate checks are shallow

Several gate checks (e.g., `_gate_all_routes_exist`, `_gate_no_hard_coherence_violation`) are minimal stubs. `_gate_all_routes_exist` returns True even when no routes are found ("No routes required for this project type"). For v1 this is acceptable but should be strengthened in Phase 3-4.

### I4. No test coverage for Phase 2 modules

The test suite (referenced in git log as `d026f7a test(genesis): add unit tests for all genesis modules`) should be verified to cover the Phase 2 modules. Based on the bugs found (C1, C2, C3, C4), it appears either tests are insufficient or not running against the actual code paths.

### I5. Design alignment notes

The implementation correctly follows these design constraints:
- Genesis is the outer loop; BagelRuntime is the inner loop (confirmed by architecture)
- Mission abstraction is not hardcoded to 17 states (confirmed: Phase list is flexible)
- PhaseStateMachine supports skip and rollback (confirmed: `can_skip_phase`, `goto`, `can_go_back`)
- Git Discipline has `commit_on_phase_complete`, `commit_on_slice_complete`, `commit_on_test_pass` (confirmed)
- MPD serves as context-recovery mechanism (confirmed: `to_system_prompt()`)
- GenesisRuntime does not modify BagelRuntime (confirmed: only instantiates it)
- ValueSlice is user-value-closed, not a feature list (confirmed: `user_goal` field)

---

## Module-by-Module Assessment

| Module | Phase | Completeness | Correctness | Notes |
|--------|-------|-------------|-------------|-------|
| `mission.py` | 1 | Complete | Good | Clean ABC, factory pattern, phase definitions |
| `mpd.py` | 1 | Mostly complete | Major gap in parser | Load/save works but round-trip is lossy |
| `git_discipline.py` | 1 | Complete | Good | Clean delegation to WorkspaceManager |
| `runtime.py` | 1 | Mostly complete | Resume logic broken | Duplicate imports, unused BagelRuntime |
| `constitution.py` | 2 | Complete | Good | Clean load/save/validate |
| `horizon.py` | 2 | Complete | Good | Simple and correct |
| `phases.py` | 2 | Complete | Bug in mark_completed | Unused imports, hardcoded maps |
| `slice.py` | 2 | Complete | Critical class declaration bug | @dataclass on Pydantic model |
| `skeleton.py` | 2 | Mostly complete | Dead coherence gate | Shallow gate checks |
| `__init__.py` | Both | Incomplete | Phase 2 exports missing | Only exports Phase 1 |

---

## Priority Fix Order

1. **C1** - Fix `ValueSlice`/`SliceManifest` class declarations (blocks all slice operations)
2. **C3** - Fix `resume_mission` state reconciliation (blocks resume functionality)
3. **M2** - Fix constitution scaffold serialization (blocks constitution loading)
4. **M3** - Fix MPD parser for completed phases (blocks context recovery)
5. **C2** - Fix `mark_completed` nonexistent attribute (low impact but incorrect)
6. **C4** - Implement coherence gate logic (blocks gate enforcement)
7. **M1** - Add Phase 2 exports to `__init__.py` (blocks external imports)
8. **m1** - Remove duplicate imports in `runtime.py`
9. Remaining MINOR/INFO items as time permits
