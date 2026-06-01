# Codex / OpenCode Gap Review

Date: 2026-05-31

Scope: `references/Codex/codex-rs`, `references/Codex/docs`, `references/Codex/patches`, `references/OpenCode/cmd`, `references/OpenCode/internal`, and BAGEL CLI/runtime/sandbox/evaluation modules.

## Summary

Codex contributes the strongest examples of permission profiles, sandbox contracts, exec policy, verified patching, rollout recording, and Windows hardening. OpenCode contributes a clean service graph: app/session/message/history/permission/TUI coordinated through pubsub. BAGEL is stronger on FIG, multi-agent audit, and benchmark science, but weaker on production CLI closure.

## Critical Gaps

1. Simple task fast path
   - Codex/OpenCode both make one-shot prompt execution first-class.
   - BAGEL has `chat`, `run-task`, `run-suite`, and `bench`, but no ergonomic `bagel exec/-p` path with JSONL/headless automation.
   - Action: add `bagel exec PROMPT`, stdin prompt, `--jsonl`, `--output-last-message`, and risk-router fast/full selection.

2. Permission profile and exec policy
   - Codex models filesystem/network sandbox and exec policy as explicit protocols.
   - BAGEL still has mode strings and pattern rules scattered across CLI and ACI.
   - Action: add `PermissionProfile` with filesystem read/write/deny, network policy, protected paths, and policy amendments.

3. Windows native support
   - Codex contains serious Windows sandbox work: ACLs, read grants, users, private/elevated setup, and unified exec.
   - BAGEL has a strong plan and initial command runner fixes, but no platform adapter or complete native sandbox.
   - Action: implement `bagel/platform/{base,posix,windows}.py`, then Job Object lifecycle, Restricted Token, and workspace ACL MVP.

4. TUI and event bus
   - OpenCode drives TUI through services and pubsub. Codex approval events carry rich command/cwd/network context.
   - BAGEL TUI has many screens but no shared event bus backing approval/tool/diff/cost/session updates.
   - Action: add `SessionEvent`, `ToolEvent`, `ApprovalEvent`, `DiffEvent`, `CostEvent`, and have REPL/TUI consume the same stream.

5. Configuration
   - Codex has config layering/origin/fingerprints; OpenCode generates JSON Schema.
   - BAGEL has strict Pydantic config but single YAML loading is too thin for product use.
   - Action: add `bagel config schema`, `bagel config explain`, and default < user < project < session layering.

6. Patch and rollback
   - Codex/OpenCode both have typed patch grammars and failure models.
   - BAGEL can parse many patch formats, but some rollback paths still risk blunt git operations.
   - Action: introduce `PatchTransaction` with before/after hashes, typed apply result, test result, and reversible rollback command.

7. Sessions and replay
   - Codex rollout and OpenCode DB sessions are unified session histories.
   - BAGEL interactive JSON sessions and evaluation event stores are separate.
   - Action: move interactive sessions into the same SQLite/event-store system used for experiments.

8. Benchmark harness
   - BAGEL is already stronger than both references on evaluation sidecars and metrics.
   - Remaining gap: `bench --parallel` is still sequential and provenance should include sandbox/profile/approval/rollback data.
   - Action: implement process-sharded `bench --parallel` and standard adapters for Codex/OpenCode external CLI baselines.

## BAGEL Can Exceed

- Use FIG and patch transactions to make every fix auditable at belief/action/feedback granularity.
- Use SameBudget + sidecars to produce benchmark evidence that normal CLI agents do not expose.
- Make Windows native support a product differentiator instead of a best-effort compatibility note.

## Priority

P0: `bagel exec`, real approval flow, unified session store, no unsafe interactive rollback, real `bench --parallel`.  
P1: permission profiles, config schema/layers, platform adapter, typed patch transactions.  
P2: Windows native sandbox, event-driven TUI, external CLI benchmark adapters.
