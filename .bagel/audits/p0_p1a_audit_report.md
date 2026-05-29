# P0 / P1a Production Polish Audit

**Date:** 2026-05-28
**Commits:** `511152c` (P0), `024a67c` (P1a)
**Auditor:** Independent code review

---

## 1. Summary

| Phase | Verdict |
|-------|---------|
| P0 -- TokenCounter, gitignore, meta budget | **PASS** |
| P1a -- Permission wiring, python -c blocking | **PASS with caveats** |

All 25 tests pass (13 token_counter + 12 p1a_permission_wiring). The code is functionally correct and ships no regressions. Two issues identified: one non-critical performance bug, one architectural gap in production permission enforcement.

---

## 2. Critical Issues

### None

The critical path check passes: `BagelRuntime._retry_repair()` at `runtime.py:328-339` creates an `ExecutionContext` and passes it to `ToolAugmentedExecutor(execution_context=exec_ctx)`. The wiring exists and will fire.

**Caveat:** The `ExecutionContext` is created **without** a `permission_checker`:

```python
exec_ctx = ExecutionContext(
    run_id=run_id,
    workspace_root=workspace.root,
    phase="repair",
    target_files=[...],
)
```

This means `exec_ctx.permission_checker is None`, so `check_permission()` always returns `"allow"` and the permission branch in `ToolAugmentedExecutor` (line 190-198) is never reached in practice. The `PermissionManager` lives only in `cli/tui/app.py` and `cli/chat/repl.py` and is never wired into `BagelRuntime`.

**Impact:** The permission infrastructure is structurally correct and tested, but in production every tool call bypasses permission checking and goes straight to `tool.run()`. This is not a regression (no permissions existed before P1a), but the wiring is currently theoretical -- it will only enforce when a future change passes a `permission_checker` into the `ExecutionContext`.

---

## 3. Non-Critical Issues

### 3.1 Double evaluation in `TokenCounter.count()` (token_counter.py:39-40)

```python
if model_id and self._try_tiktoken(text, model_id) is not None:
    return self._try_tiktoken(text, model_id)
```

`_try_tiktoken` is called twice: once for the null check, once for the return value. This doubles encoding cost for OpenAI-family models. Fix is trivial:

```python
result = self._try_tiktoken(text, model_id)
if result is not None:
    return result
```

### 3.2 CJK ratio adjustment is one-directional (token_counter.py:87)

When non-ASCII exceeds 15%, the ratio drops by 0.5 (from 3.0 to 2.5), producing higher token estimates. For pure CJK this is correct (each CJK character is ~1-2 tokens). However, the 2.5 ratio may still underestimate for pure CJK where actual tokens-per-char is closer to 1.0-1.5. The comment says "conservative" and `math.ceil` is used, so this is acceptable but worth noting.

---

## 4. Verified Items

### P0 Verification

1. **TokenCounter (token_counter.py)** -- Layered fallback is correct: tiktoken first for OpenAI-family models, then char-ratio fallback. CJK detection works: when non-ASCII > 15% of text, ratio decreases from 3.0 to 2.5, producing higher (more conservative) token counts. The `chars_to_tokens()` uses `math.ceil` to always round up. Char ratio of 3.0 is conservative vs the common 4.0 assumption.

2. **gateway.py replacement** -- Line 418-419 correctly uses `count_tokens(prompt)` and `count_tokens(raw_output)` instead of `len(prompt.split())`. The old `len(prompt.split())` was removed. Import at line 15 is correct.

3. **context_budget.py** -- Lines 89, 90, 93 use `self._counter.chars_to_tokens()` via a `TokenCounter` instance at line 66. No remnants of `CHARS_PER_TOKEN` or `len // 4`.

4. **meta_budget_fraction** -- Both `runtime_budget.py:8` and `config/loader.py:18` have `meta_budget_fraction: float = 0.10`. No other files define a conflicting value.

5. **.gitignore** -- Covers all required entries: `runs/`, `*.bak`, `.sandbox_containment/`, `examples/swebench_repos/`, `ratty/`. Also includes `shadow_worktrees/`, isolated cache dirs, Rust artifacts, and `.env`.

6. **Test regressions** -- No references to old `CHARS_PER_TOKEN` constant remain in test files. All tests use `TokenCounter.FALLBACK_CHARS_PER_TOKEN`.

### P1a Verification

1. **ExecutionContext (execution_context.py)** -- Protocol-based `PermissionChecker` avoids circular imports (no import from `cli.chat.permissions`). The Protocol pattern is correct and decoupled. The file is self-contained with only stdlib imports. `for_runtime` factory works correctly.

2. **ToolAugmentedExecutor permission check** -- The check at lines 190-202 is inserted BEFORE `tool.run()` in the successful code path. The branching logic is:
   - `escaped_path` -> returns error ToolResult (no tool.run)
   - `execution_context is not None` -> checks permission, only calls tool.run on "allow"
   - `else` (no execution_context) -> calls tool.run directly

   **This is correct.** The `else` branch is the no-context backward-compatible path. The permission check cannot be bypassed when an ExecutionContext is provided -- the deny case returns a ToolResult without calling tool.run.

3. **python -c blocking (command_runner.py:591-605)** -- `_check_python_inline` correctly iterates all `shlex.split` parts before shell-operator segmentation. It catches `python -c` and `python3 -c` in chained commands (`&&`, `;`, `|`). Verified: `python -m pytest`, `python -m unittest`, and `python script.py` all pass. The check runs at line 548, before the executable whitelist/blocklist check at line 564.

4. **ExecutionContext wiring in runtime** -- `_retry_repair()` at runtime.py:328-339 creates `ExecutionContext` with `run_id`, `workspace_root`, `phase="repair"`, and `target_files`, then passes it as `execution_context=exec_ctx` to `ToolAugmentedExecutor`. The import exists at runtime.py:45.

5. **Gap analysis: else branch** -- When no `execution_context` is provided (backward-compat), `tool.run()` executes without permission check. This is intentional and documented. The only gap is that the current production path provides an `ExecutionContext` **without** a `permission_checker`, so the effective behavior is the same as the no-context path.

---

## 5. Recommendations

1. **Wire PermissionManager into BagelRuntime.** The `BagelRuntime.__init__` or `run_task()` should accept an optional `PermissionChecker` and pass it through to `ExecutionContext`. The TUI and REPL already instantiate `PermissionManager` -- they just need to pass it to the runtime. This is a small change in each caller plus a constructor parameter.

2. **Fix double _try_tiktoken evaluation.** Replace the two-call pattern with a single local variable. Minor performance fix.

3. **Consider logging when no permission_checker is provided.** When `ToolAugmentedExecutor` is constructed without an execution context, log a warning so that missing wiring is detectable in production logs.

4. **Add integration test for full wiring.** Construct a `BagelRuntime` with a mock `PermissionChecker` that denies certain tools, then verify that `run_task()` respects the deny decision (returns error ToolResult, does not call tool.run). This would catch future wiring regressions.
