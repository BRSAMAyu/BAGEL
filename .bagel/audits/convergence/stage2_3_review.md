# Stage 2-3 Review: hardening/final-convergence

Reviewer: independent agent review
Date: 2026-05-29
Commits: 5984562 (FIG), 4efef00 (EventStore), dbb0427 (DockerSandbox)
Test results: 650/650 passed, 0 failures

---

## Summary

Three commits add retire/expand/condensation APIs to FIG, harden EventStore with indexes/UPSERT/migration/integrity-check, and introduce a real DockerSandbox. Code is well-structured and test-covered. Several real issues found below.

---

## Issues

### ISSUE-1 [MEDIUM] expand_condensed does not actually restore nodes

**File**: `bagel/graph/fig_store.py:86-99`

`expand_condensed` returns `source_ids` from the payload but does not restore the removed nodes back into the graph. The comment on line 95-96 acknowledges this ("We can't restore them directly"), but the method's docstring says "Returns restored node IDs" -- these IDs refer to nodes that no longer exist in the graph. Any caller that uses the returned IDs to access graph nodes will get KeyError or silently fail.

The method only marks the condensed node as "expanded" and increments version. The `source_nodes` list in the payload is the only record of what was lost.

**Impact**: The expand API is effectively a no-op beyond a status change. Downstream code that tries to use the returned IDs as real graph nodes will break.

**Recommendation**: Either (a) change the docstring/return to make the semantics clear (returning "source IDs that were condensed, not restorable"), or (b) if restoration is intended, store full node payloads in `CondensedNodePayload` before removal so they can be reconstituted.

---

### ISSUE-2 [MEDIUM] DockerSandbox bypasses LocalSandbox command validation

**File**: `bagel/sandbox/docker_runner.py:117-137`

`DockerSandbox.run_command` overrides `LocalSandbox.run_command` but does not call `self._validate_command(command, cwd)` before execution. The base class enforces blocklist tokens (rm, curl, wget, etc.), inline python execution checks, and whitelist/blocklist mode.

In DockerSandbox, none of these checks run. A caller can execute `rm -rf /workspace`, `curl malicious.example.com`, or `python -c "import os; os.system('...')"` through the Docker sandbox without any command-level validation.

**Impact**: Security boundary bypass. While Docker provides container isolation, the command policy layer is completely skipped.

**Recommendation**: Add `self._validate_command(command, cwd)` at the top of `DockerSandbox.run_command`, or explicitly document that Docker isolation replaces command-level validation and ensure that is intentional.

---

### ISSUE-3 [LOW] DockerSandbox docstring claims "argv-style execution (no shell wrapping)" but uses /bin/sh -c

**File**: `bagel/sandbox/docker_runner.py:1-14, 114`

The module docstring states "argv-style execution (no shell wrapping)" but the actual implementation passes the command string to `/bin/sh -c` inside the container (line 114: `argv.extend(["/bin/sh", "-c", command])`). This means shell metacharacters in `command` (?, *, $, backticks, etc.) will be interpreted by /bin/sh inside the container.

The argv list for `docker run` itself is properly constructed without shell wrapping, so the host side is safe. But inside the container, the command undergoes full shell interpretation.

**Impact**: Misleading documentation. If callers assume no shell wrapping, they may not escape metacharacters properly. The actual risk is low since the container is isolated, but it contradicts the stated contract.

**Recommendation**: Fix the docstring to accurately describe that the docker argv is built without host-side shell wrapping, but the command is executed via `/bin/sh -c` inside the container.

---

### ISSUE-4 [LOW] rebuild_from_events constructs a FIGStore that is immediately discarded

**File**: `bagel/event_store/sqlite_store.py:380-481`

`rebuild_from_events` creates a `FIGStore()` instance on line 398, populates it by replaying events, but never returns it. The reconstructed FIG is thrown away. Only the derived SQL tables (nodes, edges) are repopulated.

This means: (a) wasted CPU cycles building an in-memory graph for no purpose, (b) callers who might want the reconstructed FIG cannot get it, (c) the FIG import creates a circular dependency risk (event_store -> graph.fig_store -> schemas -> ...).

**Impact**: Performance waste and unused functionality. Not a correctness bug.

**Recommendation**: Either remove the FIG reconstruction entirely (only rebuild SQL tables) or return the FIG for callers to use.

---

### ISSUE-5 [LOW] persist_edge uses bare INSERT without UPSERT, unlike persist_node

**File**: `bagel/event_store/sqlite_store.py:333-338`

`persist_node` uses `ON CONFLICT DO UPDATE` (UPSERT) semantics, but `persist_edge` uses a bare `INSERT INTO edges VALUES (...)`. If `rebuild_from_events` is called or an edge with the same `edge_id` is persisted twice, it will raise `sqlite3.IntegrityError`.

The `rebuild_from_events` method works around this by deleting edges first (line 394-396), so it is not currently broken. But the asymmetry between node and edge persistence is a maintenance hazard.

**Impact**: Not currently broken, but any caller that persists edges without first deleting will hit a crash. Inconsistent with the UPSERT pattern used for nodes.

**Recommendation**: Add `ON CONFLICT(edge_id) DO UPDATE SET ...` to `persist_edge` for consistency, or document the invariant that edges must be wiped before re-persisting.

---

### ISSUE-6 [LOW] SQL injection surface in rebuild_from_events via f-string table names

**File**: `bagel/event_store/sqlite_store.py:394-396`

```python
for table in ("nodes", "edges"):
    self._safe_execute(f"DELETE FROM {table} WHERE run_id = ?", (run_id,))
```

The table names are hardcoded in the tuple literal, so this is not currently exploitable. However, the pattern of using f-strings for table names in SQL is a code smell that could become dangerous if someone refactors the tuple to accept external input.

**Impact**: Not currently exploitable. Informational.

---

### ISSUE-7 [LOW] condense_stable_frontier removes nodes that condensed_from edges reference

**File**: `bagel/graph/fig_store.py:191-195`

The method creates `condensed_from` edges from the condensed node to each source node (line 192-193), then immediately removes those source nodes (line 194-195). This leaves the condensed node with edges pointing to non-existent graph nodes. NetworkX silently keeps dangling edges, but any traversal that follows `condensed_from` edges and then tries to access the target node data will fail.

This is related to ISSUE-1 -- the `expand_condensed` method acknowledges that original nodes are gone.

**Impact**: The `condensed_from` edges are effectively broken references. Not a runtime crash today because nothing traverses them, but fragile.

---

### ISSUE-8 [INFO] stats() uses f-string for table names in SQL

**File**: `bagel/event_store/sqlite_store.py:209-218`

```python
row = self.conn.execute(f"SELECT COUNT(*) as cnt FROM {table}").fetchone()
```

Same pattern as ISSUE-6. Table names come from a hardcoded tuple so not exploitable, but the pattern is fragile.

---

## Verified Features

The following features were verified as correctly implemented:

### FIG Store (commit 5984562)
- `retire_node`: correctly marks node as retired with reason, preserves all edges, increments version. Retired nodes excluded from `active_beliefs`.
- `condense_stable_frontier`: conservative condensation that only targets stable states (survived, attributed, retired, noise_disturbance), requires >= 2 nodes. Correctly builds artifact map from identity.target_object, valid_while, and action affected_files.
- `artifact_belief_index`: correctly indexes both regular belief nodes and condensed_survivor nodes. Deduplicates and sorts output.
- `CondensedNodePayload`: properly preserves `belief_index`, `source_nodes`, `interface_contract` with artifact maps.

### EventStore (commit 4efef00)
- Indexes: 9 covering indexes created on first migration. Query plan confirms index usage.
- UPSERT: `persist_node` correctly uses `ON CONFLICT(node_id) DO UPDATE` for idempotent writes.
- Migration system: forward-only, idempotent, tracks version in `schema_migrations` table.
- Integrity checker: checks SQLite integrity, orphan nodes, dangling edges, snapshot consistency.
- `_safe_execute`: proper error handling with rollback for OperationalError, DatabaseError.

### DockerSandbox (commit dbb0427)
- Proper docker argv construction without host-side shell wrapping.
- Network isolation in safe/balanced modes via `--network=none`.
- Resource limits: CPU, memory, PID limits all applied.
- Read-only .git mount, tmpfs for /tmp, environment whitelist.
- Signal handling: SIGTERM then SIGKILL on timeout.
- Output capping at 1MB default.
- Docker availability check with proper error messages.

---

## Test Coverage

- `test_fig_stage2.py`: 5 tests covering retire, expand, artifact index, condensation.
- `test_eventstore_stage2.py`: 11 tests covering indexes, UPSERT, migration, integrity.
- `test_docker_sandbox_stage3.py`: 17 tests covering argv construction, modes, availability, timeout handling.
- Full suite: 650/650 passed, no regressions.
