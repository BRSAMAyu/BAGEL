# Final Audit: CLI Command Fixes (/audit, /compact, /evidence)

**Branch:** `fix/phase0-experiment-credibility`
**Date:** 2026-05-31
**Scope:** `bagel/cli/chat/repl.py` `_display_audit_status`, `bagel/cli/chat/commands.py` `/compact` registration, and related codepaths.

---

## 1. No Crash on /audit — PASS

**File:** `bagel/cli/chat/repl.py`, lines 346-368

`_display_audit_status` handles missing FIG gracefully:

```python
fig = getattr(self.runtime, "latest_fig", None)
if not fig:
    self.console.print("[yellow]No shadow audit data available for the current session.[/yellow]")
    return ""
```

- Returns early with a clear user-facing message if `latest_fig` is `None` or not set.
- The `evidence_builder` is never accessed from this method, so `None evidence_builder` is not a concern at the display layer. The `EvidenceMatrixBuilder` lives on the runtime (`_runtime.py:72`) and is only called during task execution, never from the REPL display path.
- Line 355 uses a redundant `hasattr(fig, "active_beliefs")` guard even though `fig` is already confirmed to be truthy. This is defensive but harmless -- the FIGStore class always has this method.
- `BeliefCardRenderer().render()` is only called if `beliefs` is non-empty, so no crash risk from empty lists.

**Verdict: PASS** -- No crash path identified for missing FIG or None evidence_builder.

---

## 2. No False Success on /compact — PASS

**File:** `bagel/cli/chat/commands.py`, line 43

```python
registry.register("/compact", "Compress session conversation history context",
    lambda _: "Context compaction is not yet implemented. Track progress at Phase 2.")
```

- Returns an honest, explicit message stating compaction is not implemented.
- Does not claim to have performed any work.
- Points the user to a tracking milestone (Phase 2).

**Verdict: PASS** -- Honest feedback, no false success.

---

## 3. No Remaining build_matrix Calls — PASS

```
grep -rn "build_matrix" bagel/  =>  (no output)
```

Zero results across the entire `bagel/` directory. The deprecated `build_matrix` method has been fully removed.

**Verdict: PASS**

---

## 4. Code Quality — WARN

### 4a. /audit and /evidence dispatch to the same handler

**File:** `bagel/cli/chat/commands.py`, lines 53-54

```python
registry.register("/audit", "...", lambda _: app_instance._display_audit_status() ...)
registry.register("/evidence", "...", lambda _: app_instance._display_audit_status() ...)
```

Both `/audit` and `/evidence` call the identical `_display_audit_status()` method. The `/evidence` command description says "Show live Evidence weight Matrix" but the actual method does not show any evidence matrix -- it shows belief summaries and a disclaimer message. This is misleading to the user.

### 4b. Dead import: EvidenceTableRenderer

**File:** `bagel/cli/chat/repl.py`, line 25

`EvidenceTableRenderer` is imported but never used anywhere in `repl.py`. The `_display_audit_status` method falls back to `BeliefCardRenderer` instead. The `EvidenceTableRenderer` class itself is well-implemented in `widgets.py` (lines 60-99) but has no callers.

### 4c. Redundant hasattr guard

**File:** `bagel/cli/chat/repl.py`, line 355

```python
beliefs = fig.active_beliefs() if hasattr(fig, "active_beliefs") else []
```

This `hasattr` check is unnecessary. The `fig` variable is confirmed truthy on line 348, and `FIGStore.active_beliefs()` is a concrete method on the class. The guard adds noise without safety value.

### 4d. _display_audit_status prints to console AND returns ""

The method both prints directly to `self.console` and returns an empty string. The dispatcher in `commands.py` will `console.print(res)` the return value, which prints an empty line. This is consistent with other handlers in the file but is a minor style concern.

**Verdict: WARN** -- Functional but has dead import, misleading /evidence behavior, and minor code hygiene issues.

---

## 5. Edge Cases — WARN

### 5a. /audit with no active session (no task run yet)

If the user starts the REPL and runs `/audit` before executing any task, `self.runtime.latest_fig` will be `None` (the attribute is set in `_runtime.py:110` during `_run_task_inner`). The method handles this correctly with the early return on line 348-349.

**Result: Handled correctly.**

### 5b. /evidence with no active session

Identical behavior to `/audit` since both dispatch to `_display_audit_status`. Same graceful handling.

**Result: Handled correctly (but misleading -- user expects evidence matrix, gets belief summary).**

### 5c. /audit after a task that created FIG but has no beliefs

`fig` is truthy (a `FIGStore()` was created), `active_beliefs()` returns `[]`, so the code enters the `else` branch on line 362: prints `[dim]No active beliefs in current FIG.[/dim]` followed by the disclaimer. This is correct.

**Result: Handled correctly.**

### 5d. /audit when app_instance is None in commands.py

The lambda guard `app_instance._display_audit_status() if app_instance else "No shadow audit data available."` handles this. In practice, `setup_default_commands` is always called with `self` in the REPL constructor, so `app_instance` will never be `None` in normal operation. The guard is defensive.

**Result: Handled correctly.**

**Verdict: WARN** -- All edge cases are handled, but /evidence is semantically misleading.

---

## Summary

| Check | Verdict | Notes |
|-------|---------|-------|
| 1. No Crash on /audit | **PASS** | Graceful None handling, no evidence_builder exposure |
| 2. No False Success on /compact | **PASS** | Honest "not implemented" message |
| 3. No Remaining build_matrix | **PASS** | Zero hits across bagel/ |
| 4. Code Quality | **WARN** | Dead import, /evidence same as /audit, redundant hasattr |
| 5. Edge Cases | **WARN** | All handled, but /evidence is misleading |

### Recommended Follow-ups (non-blocking)

1. Remove unused `EvidenceTableRenderer` import from `repl.py:25`.
2. Either implement a distinct `/evidence` handler that uses `EvidenceTableRenderer` with matrix data from the runtime, or change the description to match the actual behavior (e.g., "Show belief summary (evidence matrix not yet available in REPL)").
3. Remove redundant `hasattr(fig, "active_beliefs")` guard on line 355.
