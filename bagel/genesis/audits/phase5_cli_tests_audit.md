# Phase 5 / CLI / Tests -- Code Audit Report

**Date:** 2026-05-28
**Auditor:** Automated review
**Scope:** simulation_l1.py, simulation_l2.py, redteam.py, CLI integration (main.py, repl.py, commands.py), test_genesis_simulation_l1.py, test_genesis_redteam.py, test_genesis_mission.py, test_genesis_mpd.py

---

## Summary

The Phase 5 verification suite (L1, L2, Red-Team) is structurally present and all 45 tests pass. However, there are significant gaps between the design specification and the implementation: L1 checks have weak detection logic, L2 generates only skeleton TODO scripts, Red-Team evaluation is hardcoded heuristic rather than model-driven, CLI integration has attribute-reference bugs that will crash at runtime, and several design-mandated commands and coverage requirements are missing.

**All 45 tests pass**, but the tests largely verify data structure plumbing rather than the correctness of detection/attack logic.

---

## 1. L1 Deterministic Simulation (`simulation_l1.py`)

### CRITICAL: L1 spec mandates 6 checks; implementation has 8 but key checks are vacuous

The design document specifies 6 L1 checks:
1. Routes accessible
2. No dead-end navigation
3. Buttons have names
4. Forms have validation
5. Async has loading/error/retry
6. Protected routes have auth guards

The implementation provides 8 checks, adding NO-HARDCODED-SECRETS and NO-ABSOLUTE-PATHS (which are fine additions). However, the "Buttons have names" check is entirely missing. Several implemented checks have trivially passing logic:

**CRITICAL -- `_check_no_dead_end_navigation` is a no-op.** Lines 97-116: The method finds hrefs in HTML files but then does `pass` inside the loop with a comment "Can't easily verify without running server." It always returns `passed=True`. This check provides zero value and creates a false sense of safety.

**MAJOR -- `_check_routes_accessible` defaults to passing.** Lines 72-95: When no route files are found, it returns `passed=True` with "No routes required." There is no logic to determine whether routes *should* exist (e.g., from a skeleton or manifest). A project with a declared API surface but no route files would silently pass.

**MAJOR -- `_check_auth_guards_exist` has narrow detection.** Lines 182-211: It only flags files whose names contain "protected" or "private." Files with standard route names that happen to require authentication are not checked. The check is effectively a naming convention check, not a real auth guard check.

**MINOR -- `_check_async_has_loading_error_retry` uses Python-centric detection.** Line 131: It checks for `"fetch("` (JavaScript) in `.py` files, which would only catch Python code that wraps JS string literals. The check misses Python-native async patterns like `httpx`, `aiohttp`, `requests`.

### INFO: Design document says "6 items"; implementation has 8

The two additional checks (NO-HARDCODED-SECRETS, NO-ABSOLUTE-PATHS) are reasonable additions. However, the "buttons have names" check from the design spec is missing entirely. The spec says buttons should have accessible names; this is never verified.

---

## 2. L2 Scenario Simulation (`simulation_l2.py`)

### CRITICAL: L2 scripts are TODO scaffolds, not auto-generated test scenarios

Lines 77-121: The `_generate_happy_path_script` method generates Playwright files where every interaction step is a `// TODO` comment:
```typescript
// TODO: Implement interaction for 'feature'
// await page.click('[data-testid="TODO"]');
```

The design specification requires: "L2 scripts are auto-generated from UPMG journey nodes, not hand-written." The current implementation generates file-shaped TODO comments. There is no UPMG journey node integration. The `journey_nodes` field on `ScenarioScript` is set to fabricated values like `"journey:{slice.id}:main"` but nothing reads or processes these.

**MAJOR -- `run_scripts` will always fail.** Lines 160-186: `_run_playwright` calls `npx playwright test` on `.spec.ts` files filled with commented-out code. These scripts will either fail to run (no actual test body) or produce misleading results.

### INFO: L2 is acceptable as a v1 scaffold if documented as such

If L2 is explicitly marked as "scaffold only, integration pending," this is fine. But the current code presents itself as functional.

---

## 3. Counterfactual Red-Team (`redteam.py`)

### MAJOR: Red-Team coverage requirements are not met

The design spec mandates coverage of:
- All Class C committed decisions
- All Class D decisions
- All P0 value slices
- All privacy-sensitive flows
- All first-session journeys

The `run()` method (line 131) accepts `decisions` but defaults to `slice.user_goal` for each slice. There is no concept of decision classes (C/D), no privacy flow identification, and no first-session journey detection. The oracle iterates over a fixed set of 23 attack strings against whatever `decisions` list is provided.

### MAJOR: `_evaluate_attack` is deterministic heuristic, not adversarial evaluation

Lines 163-237: The evaluation logic uses substring matching on Chinese characters:
```python
if "地铁" in attack_text or "网络" in attack_text:
    verdict = "PASS"  # Would need runtime inspection
if "小屏幕" in attack_text:
    verdict = "REVISE"
```

This means the same attack always produces the same verdict regardless of the actual code, product, or decision being evaluated. The design spec says this should be model-driven for production but at minimum the heuristic should be context-aware (e.g., checking the workspace for responsive breakpoints when evaluating "small screen" attacks).

### MINOR: Attack text is Chinese while field names and IDs are English

The `ATTACK_FAMILIES` dict uses Chinese descriptions. The `render_markdown()` output will mix Chinese and English. This is intentional (product is Chinese-facing) but the `_evaluate_attack` substring matching makes this fragile -- changing the attack text language would silently break evaluation.

### MINOR: `decision_id` field is missing from RedTeamAttack

The design spec requires Red-Team output to include `decision_id`. The `RedTeamAttack` dataclass has `target_decision` (a comma-joined string of up to 2 decisions) but no `decision_id`. This makes it impossible to trace attacks back to specific decisions.

### INFO: `run_targeted` is a useful addition

The ability to run specific attack families independently is a good practical addition not in the original spec.

---

## 4. CLI Integration

### CRITICAL: `repl.py` references non-existent MPD attributes

`_genesis_progress()` (lines 478-514) accesses:
- `mpd.phases.get(phase.id, {}).get("status", "pending")` -- MPD has no `phases` dict attribute
- `mpd.cost_breakdown` -- MPD has no `cost_breakdown` attribute (it uses `cost.by_role`)

These will raise `AttributeError` at runtime when `/progress` is invoked in the REPL.

### CRITICAL: `main.py` references non-existent MPD attributes

`create_mission` command (lines 344-347):
- `mpd.vision_summary = ...` -- MPD has no `vision_summary` attribute
- `mpd.output_dir = ...` -- MPD has no `output_dir` attribute

These will raise `AttributeError` at runtime when `bagel create` is invoked.

### MAJOR: Design-mandated CLI commands are missing

The design spec requires these commands:
| Command | Status |
|---------|--------|
| `bagel create --vision --mode --horizon` | Partially implemented (missing `--mode` and `--horizon` flags) |
| `bagel status` | Missing (only available as `/genesis` slash command) |
| `bagel resume` | Not implemented as CLI command |
| `bagel report` | Missing |
| `bagel amend --proposal` | Missing |

Only `bagel create` exists as a top-level CLI command. `status` is available only as `/genesis` inside the REPL chat. `resume`, `report`, and `amend` are not implemented.

### MAJOR: `create` command creates `GenesisRuntime(mission, cfg)` but `__init__` only takes `config`

Line 351 of main.py:
```python
runtime = GenesisRuntime(mission, cfg)
```

But `GenesisRuntime.__init__` (runtime.py line 71) only accepts `config: BagelConfig | None`. Passing `(mission, cfg)` will raise a TypeError. The `mission` argument is extraneous and the call will fail.

### MAJOR: `_genesis_mpd` is set twice in `__init__`

Lines 82-98 of repl.py: `_load_genesis_mpd()` is called once in `__init__` (line 83), setting `self._genesis_mpd`. Then `_load_genesis_mpd` itself contains lines 96-98 that set `self._genesis_mpd = None` and call `self._load_genesis_mpd()` again, creating infinite recursion.

Wait -- re-reading: lines 82-98 show `_load_genesis_mpd` method definition. The `__init__` at line 83 calls it. But the method body (lines 85-98) ends with `self._genesis_mpd = None` and `self._load_genesis_mpd()` at lines 97-98. This is an **infinite recursion bug** -- `_load_genesis_mpd` calls itself unconditionally at the end.

### MINOR: Duplicate import in `runtime.py`

Lines 17-36 of runtime.py: The imports from `bagel.genesis.mpd` and `bagel.genesis.mission` are duplicated verbatim.

---

## 5. Tests

### MAJOR: Tests verify plumbing, not detection correctness

**test_genesis_simulation_l1.py** (8 tests):
- 5 tests verify dataclass creation and field defaults
- 2 tests verify individual check methods pass on trivially clean workspaces
- 1 test verifies report aggregation

Missing test coverage:
- No test verifies a check correctly **fails** when violations are present
- No test for `_check_no_dead_end_navigation` logic
- No test for `_check_destructive_requires_confirm` with actual destructive code
- No test for `_check_auth_guards_exist` with unguarded routes
- No test for `_check_no_hardcoded_secrets` with actual secrets
- No test for `_check_forms_have_validation` with forms lacking validation

The test at line 76-86 creates a form.html with `<input required>` but does not assert the result is `passed=True` or `passed=False` -- it only asserts the `check_id` matches.

**test_genesis_redteam.py** (8 tests):
- Tests verify dataclass creation, report rendering, family counts, and severity mapping
- No test verifies that `_evaluate_attack` produces correct verdicts for specific attack+decision combinations
- No test for BLOCK verdicts
- No test for the `run()` method with non-empty forbidden_directions affecting verdicts
- No test that `decision_id` / `target_decision` is correctly populated

**test_genesis_mission.py** (19 tests): Good coverage of Phase, Mission, factory. Adequate.

**test_genesis_mpd.py** (12 tests): Good coverage of MPD mutations and persistence. Missing:
- No test for `_parse_markdown` round-trip fidelity (save then load then verify all fields)
- No test for `to_system_prompt` with blocking issues and next steps
- No test for slice operations (`update_current_slice`, `complete_slice`)

### MINOR: test_genesis_mission.py has bare try/except instead of pytest.raises

Line 155-158: Uses `try: ... except ValueError as e: assert ...` instead of `with pytest.raises(ValueError)`. This means if no exception is raised, the test silently passes.

---

## 6. Phase Integration (CLI -> Phase 1-4 modules)

### MAJOR: `_execute_user_simulation` in runtime.py is a no-op

Lines 341-344 of runtime.py:
```python
def _execute_user_simulation(self, phase, ctx):
    result = PhaseResult(phase_id=phase.id, success=True)
    return result
```

Despite L1, L2, and Red-Team modules being fully implemented, the runtime phase executor does not call any of them. The `user_simulation` phase always succeeds without running any checks. This means the entire Phase 5 verification suite is disconnected from the mission execution pipeline.

### MAJOR: L2 simulation is never imported or called from the runtime

The `simulation_l2.py` module exists and has a `L2ScenarioGenerator` class, but no code in `runtime.py`, `main.py`, or `repl.py` ever imports or instantiates it. Same for `L1DeterministicSimulator` and `RedTeamOracle` -- they are never called from the runtime pipeline.

### INFO: GenesisRuntime `_execute_release` does not populate DeliveryPackage report fields

The `DeliveryPackage` has fields `redteam_report`, `coherence_report`, `stub_closeout_report`, `test_report`, and `contract_report`. None of these are populated by `_execute_release` or `_build_delivery_package`.

---

## Findings Summary

| # | Severity | File | Description |
|---|----------|------|-------------|
| 1 | CRITICAL | simulation_l1.py:97-116 | `_check_no_dead_end_navigation` is a no-op (always passes) |
| 2 | CRITICAL | simulation_l2.py:77-121 | L2 scripts are TODO scaffolds, not auto-generated test scenarios |
| 3 | CRITICAL | repl.py:479-480,509-512 | `_genesis_progress` references non-existent `mpd.phases` and `mpd.cost_breakdown` -- crashes at runtime |
| 4 | CRITICAL | main.py:345-346 | `create_mission` references non-existent `mpd.vision_summary` and `mpd.output_dir` -- crashes at runtime |
| 5 | CRITICAL | repl.py:97-98 | `_load_genesis_mpd` calls itself, causing infinite recursion |
| 6 | MAJOR | simulation_l1.py | "Buttons have names" check from design spec is missing |
| 7 | MAJOR | simulation_l1.py:72-95 | `_check_routes_accessible` defaults to passing when no routes found |
| 8 | MAJOR | simulation_l1.py:182-211 | `_check_auth_guards_exist` only checks file names, not actual auth guards |
| 9 | MAJOR | redteam.py | Red-Team does not cover Class C/D decisions, P0 slices, privacy flows, or first-session journeys |
| 10 | MAJOR | redteam.py:163-237 | `_evaluate_attack` is hardcoded heuristic, not context-aware |
| 11 | MAJOR | redteam.py | `decision_id` field missing from RedTeamAttack (design spec requires it) |
| 12 | MAJOR | main.py | Missing CLI commands: `status`, `resume`, `report`, `amend` |
| 13 | MAJOR | main.py:308-315 | `create` command missing `--mode` and `--horizon` flags from design spec |
| 14 | MAJOR | main.py:351 | `GenesisRuntime(mission, cfg)` call will fail -- __init__ only accepts `config` |
| 15 | MAJOR | runtime.py:341-344 | `_execute_user_simulation` is a no-op, never calls L1/L2/RedTeam |
| 16 | MAJOR | runtime.py | L1/L2/RedTeam modules never imported or called from runtime |
| 17 | MAJOR | tests | L1 tests never verify that checks correctly fail on violating code |
| 18 | MAJOR | tests | RedTeam tests never verify verdict correctness for specific attack+decision combos |
| 19 | MINOR | simulation_l1.py:131 | Async check uses JS `fetch(` pattern on Python files |
| 20 | MINOR | test_genesis_mission.py:155-158 | Uses bare try/except instead of pytest.raises |
| 21 | MINOR | runtime.py:17-36 | Duplicate imports of mpd and mission modules |
| 22 | MINOR | tests | No test for `_parse_markdown` round-trip fidelity |
| 23 | INFO | simulation_l1.py | 8 checks vs spec's 6 -- acceptable if "buttons have names" is added |
| 24 | INFO | simulation_l2.py | L2 acceptable as v1 scaffold if documented as placeholder |
| 25 | INFO | redteam.py | `run_targeted` is a useful extension beyond the spec |
| 26 | INFO | runtime.py | `_execute_release` does not populate DeliveryPackage report fields |

---

## Recommendations (Priority Order)

1. **Fix runtime crashers** (#3, #4, #5): Add `phases` dict and `cost_breakdown` to MPD, or fix REPL/main to use existing MPD attributes. Fix the infinite recursion in `_load_genesis_mpd`.

2. **Fix GenesisRuntime initialization** (#14): Change `GenesisRuntime(mission, cfg)` to `GenesisRuntime(cfg)` in main.py.

3. **Connect Phase 5 to runtime** (#15, #16): Make `_execute_user_simulation` actually call `L1DeterministicSimulator.run()`, `L2ScenarioGenerator.generate()`, and `RedTeamOracle.run()`.

4. **Fix NO-DEAD-ENDS check** (#1): Either implement a meaningful static check or remove the check and mark it as deferred.

5. **Add negative test cases** (#17, #18): Create test fixtures with violating code and verify checks fail correctly.

6. **Implement missing CLI commands** (#12, #13): Add `bagel status`, `bagel resume`, `bagel report`, `bagel amend` commands, and add `--mode` and `--horizon` flags to `create`.

7. **Improve Red-Team coverage** (#9, #10, #11): Add decision classification, context-aware evaluation, and `decision_id` tracking.
