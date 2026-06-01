# Claude Code Gap Review

Date: 2026-05-31

Scope: `references/claude-code-study/docs-en`, `references/claude-code-sourcemap/restored-src`, and BAGEL modules under `bagel/cli`, `bagel/aci`, `bagel/models`, `bagel/runtime`, `bagel/sandbox`, `bagel/agents`, `bagel/genesis`.

## Summary

BAGEL has stronger theory primitives than Claude Code: FIG, Safe Revision, Shadow Graph, probe attribution, cost-aware model roles, and Genesis long-horizon state. The gap is framework closure. Claude Code's strengths are the unified conversation loop, single tool protocol, permission pipeline, hooks, command system, memory loading, and subagent isolation.

## Critical Gaps

1. Agent loop
   - Claude Code centers on an async generator loop that streams events, runs tools, records transitions, and recovers from context/model failures.
   - BAGEL's `bagel/runtime/_runtime.py` remains synchronous and task-oriented; `bagel/runtime/turn.py` and `bagel/runtime/events.py` are not yet the single kernel contract.
   - Action: introduce `bagel/runtime/kernel.py` as a generator event loop that hosts FIG repair rather than replacing it.

2. Tool protocol
   - Claude Code's `Tool` interface combines schema, permission, rendering, read-only status, concurrency, and enablement.
   - BAGEL still splits `bagel/aci/tool_base.py`, `bagel/aci/tool_spec.py`, `bagel/aci/execution_context.py`, and CLI permission logic.
   - Fixed in this pass: unknown/default tools are no longer treated as read-only/concurrency-safe by default.
   - Action: make `ToolSpec` the single registry source for model schema, permission, scheduling, TUI render, and audit trace.

3. Permission and approval
   - Claude Code has a layered permission pipeline with ask/deny/allow, source priority, and background-agent no-prompt behavior.
   - BAGEL has `PermissionManager`, `TrustDomain`, and `ExecutionContext`, but `ask` still lacks an end-to-end pending approval flow.
   - Action: route `ask` into `PermissionRequested` events consumed by REPL/TUI/headless policy.

4. Retry, streaming, and recovery
   - Claude Code exposes retry/fallback/compaction as user-visible loop transitions.
   - BAGEL has `CostGuard`, circuit breaker, fallback, and context overflow handling, but retry state is not a first-class stream.
   - Fixed in this pass: `ModelGateway.stream()` is now an actual `ModelGateway` method, not dead nested code.
   - Action: emit `RetryBackoff`, `FallbackModelUsed`, `ContextCompactStarted`, and terminal reasons into typed events.

5. Hooks
   - Claude Code supports lifecycle hooks such as pre/post tool, stop, and compaction.
   - BAGEL does not yet have runtime hooks; review/git/progress behavior is hardcoded in separate modules.
   - Action: implement minimum hooks: `PreToolUse`, `PostToolUse`, `PermissionRequest`, `Stop`, `PreCompact`, `PostCompact`.

6. Memory and commands
   - Claude Code has layered memory discovery and command objects.
   - BAGEL has MPD and slash commands, but no unified command schema or persistent memory taxonomy.
   - Action: add project/user/local `BAGEL.md` discovery and replace slash dicts with command metadata shared by REPL/TUI.

7. Subagents
   - Claude Code uses agent definitions, isolated context, sidechain transcripts, and memory scope.
   - BAGEL has Genesis review/parallel prototypes but not a common subagent runtime.
   - Action: introduce `AgentDefinition` and make Genesis review/parallel workers use it.

## BAGEL Designs To Preserve

- FIG belief/action/feedback lifecycle.
- Safe Revision and conservative rollback.
- Genesis MPD, phase gates, decision ledger, bounded parallel coordinator.
- CostGuard, model routing, lazy tier metrics.
- SQLite replay and prompt hash snapshots for experiment reproducibility.

## Priority

P0: unified kernel, tool/permission protocol, typed event stream.  
P1: streaming/retry events, hooks, command objects.  
P2: persistent memory, subagent definitions, project skills.
