# BAGEL CLI Framework Gap Review Summary

Date: 2026-05-31

This is the merged execution plan from three independent reference reviews:

- [Claude Code gap review](/Users/a/code/BAGEL/docs/audit_reports/cli_framework_gap_review/claude_code_gap.md)
- [Codex / OpenCode gap review](/Users/a/code/BAGEL/docs/audit_reports/cli_framework_gap_review/codex_opencode_gap.md)
- [OpenHands / Workflow gap review](/Users/a/code/BAGEL/docs/audit_reports/cli_framework_gap_review/openhands_workflow_gap.md)

## Current Position

BAGEL is unusually strong in theory and experiment infrastructure: FIG, Safe
Revision, Shadow Graph, probe attribution, cost-aware model roles, Genesis MPD,
and ICLR-grade benchmark sidecars. The main gap is product/framework closure:
many parts exist, but they are not yet one coherent CLI agent kernel.

The target architecture is not a Claude Code/OpenHands/OpenCode clone. BAGEL
should absorb their strongest production patterns and keep its own causal
belief workflow as the differentiator.

## Non-Negotiable Target

The BAGEL CLI must support two native modes:

1. Vibe fast path
   - Low ceremony, quick daily coding.
   - Uses risk router, fast model, minimal FIG overhead, immediate diff/test feedback.
   - Still preserves protected paths, cost guard, and reversible patch transactions.

2. Agentic long-horizon path
   - Vision-to-product Genesis workflow.
   - MPD/status view, phase gates, bounded delegation, background review, typed events,
     shadow-first autonomy, and audited git checkpoints.

Both modes should share the same event store, permission profile, tool registry,
model gateway, patch transaction layer, and observability.

## P0 Execution Plan

1. Unified runtime event kernel
   - Add `bagel/runtime/kernel.py` as the async generator surface.
   - Normalize runtime, REPL, TUI, experiments, and Genesis to consume typed events.
   - Keep FIG repair loop inside the kernel; do not replace it with a generic loop.

2. Tool and permission closure
   - Make `ToolSpec` the single source for schemas, read/write metadata,
     concurrency, permission, model serialization, and TUI rendering.
   - Route `ask` into a pending approval store instead of denying directly.
   - Keep protected paths enforced in every mode, including bypass and yolo.
   - Completed in this pass: base `Tool` and unknown registry entries are now fail-closed.

3. Streaming and retry visibility
   - Use `ModelGateway.stream()` from REPL/TUI.
   - Emit retry, fallback, compaction, and circuit-breaker events.
   - Completed in this pass: `ModelGateway.stream()` was moved out of dead nested code and tested.

4. Workflow policy as default contract
   - Project workflow policy lives at `.bagel/workflow.yaml`.
   - CLI can create/show it through `bagel workflow init/show`.
   - REPL injects compact workflow context into interactive tasks.
   - Completed in this pass: `bagel/workflow/policy.py`, default YAML, CLI commands, and `/workflow`.

5. Headless fast path
   - Add `bagel exec/-p` for prompt/stdin-driven one-shot execution.
   - Support `--jsonl`, `--output-last-message`, `--fast`, `--full`, and `--eval-trace`.
   - Low-risk read/explain tasks must avoid full Genesis/FIG ceremony.

6. Session unification
   - Move interactive session history from JSON-only storage to the same event-store
     family used for experiments.
   - Record config hash, git state, sandbox backend, permission profile, approvals,
     patch transactions, cost, and terminal reason.

7. Safer patch transactions
   - Replace blunt interactive rollback paths with typed patch transactions.
   - Require before/after hashes, apply result, affected files, verification result,
     and rollback plan.
   - Global destructive git operations are allowed only in disposable run/shadow workspaces.

## P1 Execution Plan

1. PermissionProfile and exec policy
   - Filesystem read/write/deny, network policy, protected metadata, prompt/deny/allow
     rules, and durable amendments.

2. Platform adapter
   - `bagel/platform/base.py`, `posix.py`, `windows.py`.
   - Centralize shell wrapping, quoting, path normalization, process-tree termination,
     encoding, and executable normalization.

3. Windows native sandbox MVP
   - Job Object lifecycle object, Restricted Token, workspace ACL policy, protected
     credentials, and doctor JSON output.

4. Real `bench --parallel`
   - Process-sharded execution with atomic checkpoints and sidecar merge.
   - Include OS/sandbox/profile/approval/rollback provenance.

5. ReviewTask and DelegatedTask
   - Independent worktree, strongest configured model role, written report,
     structured findings, critical blockers.
   - Delegated tasks declare write scope and forbidden scope; parent reviews output.

6. Event-driven TUI
   - Approval, tools, diff, cost, FIG, tests, and review screens consume the same
     session event bus.

## P2 Execution Plan

1. Project/user/local memory discovery
   - `BAGEL.md`/compatible instruction layers with provenance and compaction hooks.

2. ToolSearch and deferred tools
   - Reduce prompt pollution by injecting only core tools and discovering long-tail
     tools on demand.

3. Environment surface
   - `EnvironmentInfo`: sandbox state, exposed URLs, dev server, browser snapshot,
     visual verification events.

4. External CLI benchmark adapters
   - Standard wrappers for Codex, Claude Code, OpenCode, and OpenHands under the
     same budget and sidecar protocol.

## Immediate Risks

1. Multiple event stores and checkpoint systems still overlap.
2. `ask` permissions are not yet a real approval flow.
3. Workflow policy is loaded and visible, but not yet enforced as hooks.
4. Windows support has strong foundations, but native sandbox isolation remains incomplete.
5. TUI screens exist, but many still pull state from runtime attributes instead of events.

## Designs To Keep

- FIG and belief/action/feedback trace.
- Safe Revision and conservative rollback.
- Genesis MPD and vision-to-product workflow.
- CostGuard, ModelRouter, and multi-model audit roles.
- ICLR-grade experiment sidecars.
- Shadow worktree safety as the basis for yolo-safe autonomy.
