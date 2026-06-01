# Final Re-Audit R2 — CLI Commands

Date: 2026-05-31
Auditor: Independent re-audit of prior "3 PASS, 2 WARN" result.

---

## Check 1: /audit no crash with None FIG

`_display_audit_status` (repl.py:346) opens with:

```python
fig = getattr(self.runtime, "latest_fig", None)
if not fig:
    self.console.print("[yellow]No shadow audit data available...[/yellow]")
    return ""
```

Gracefully handles missing/None FIG. Returns empty string, prints a yellow notice, no traceback.

**Verdict: PASS**

---

## Check 2: /compact honest — says "not yet implemented"

`commands.py:43`:

```python
registry.register("/compact", "...", lambda _: "Context compaction is not yet implemented. Track progress at Phase 2.")
```

Honest about unimplemented state.

**Verdict: PASS**

---

## Check 3: No build_matrix in bagel/

```
grep -rn "build_matrix" bagel/ --include="*.py" → (zero hits)
```

Confirmed: no stale `build_matrix` references remain anywhere in the `bagel/` tree.

**Verdict: PASS**

---

## Check 4a (WARN follow-up): Dead EvidenceTableRenderer import

`EvidenceTableRenderer` is defined in `bagel/cli/display/widgets.py:60` and imported at `repl.py:25`. It is **never used** anywhere in the codebase — only referenced in the import line. The prior WARN was **not addressed**. Dead import persists.

**Verdict: WARN (unchanged)**

---

## Check 4b (WARN follow-up): /evidence misleading behavior

`commands.py:54`:

```python
registry.register("/evidence", "Show live Evidence weight Matrix",
    lambda _: app_instance._display_audit_status() ...)
```

`/evidence` still delegates to `_display_audit_status`, which prints a FIG belief summary and then a dim disclaimer:

> "Full evidence matrix requires active shadow graph and feedback data. Use /beliefs for detailed belief inspection."

The help text says "Show live Evidence weight Matrix" but the actual output is a belief summary + disclaimer. The description remains misleading relative to actual behavior. Prior WARN was **partially addressed** (the disclaimer was added inside the handler), but the command description string was not corrected.

**Verdict: WARN (improved but still misleading description)**

---

## Summary

| # | Check | Verdict |
|---|-------|---------|
| 1 | /audit no crash (None FIG) | **PASS** |
| 2 | /compact honest | **PASS** |
| 3 | No build_matrix in bagel/ | **PASS** |
| 4a | Dead EvidenceTableRenderer import removed? | **WARN** — import still present, unused |
| 4b | /evidence description corrected? | **WARN** — handler has disclaimer but command description still says "Show live Evidence weight Matrix" |

**Overall: 3 PASS, 2 WARN.** Same as prior audit. No FAIL items. The two WARNs are low-severity (unused import, inaccurate help text) and carry no crash or correctness risk.
