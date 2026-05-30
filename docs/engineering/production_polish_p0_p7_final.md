# BAGEL Genesis Production Polish P0-P7 Final Plan

Status: Final execution specification
Target branch: `feat/wave2-4-aci`
Scope: BAGEL agent production reliability, tool governance, sandboxing, prompt/context compilation, model gateway hardening, Genesis runtime closure, and CLI control surface.

This document is the handoff baseline for coding agents. It supersedes earlier informal P0-P7 notes. Do not implement from memory or from partial chat summaries; use this file as the execution contract.

## Non-Negotiable Constraints

1. Do not rewrite `BagelRuntime.run_task()`.
   Genesis remains the outer runtime. `BagelRuntime` remains the inner single-task FIG/Evidence/Arbiter engine.

2. Preserve deterministic attribution.
   Audit, evidence matrix, arbiter, probe selection, FIG slicing, and SafeRevisionChecker remain deterministic unless a later design explicitly says otherwise.

3. Preserve event sourcing.
   SQLite event store is the audit backbone. Do not replace it with ad hoc JSON files.

4. Preserve FIG selective slicing priority.
   `challenged > feedback > action > nominal` remains the context-priority order.

5. Preserve SafeRevisionChecker.
   Its cascade-risk logic is part of the anti-regression core.

6. Prefer integrating existing components before creating new ones.
   The repository already has `PermissionManager`, `TrustDomain`, `ModelRouter`, `PromptOrganizer`, `ContextBudget`, `DecisionJournal`, `AuditLog`, `HeartbeatEmitter`, and sandbox classes. Make them real in the runtime path before adding parallel replacements.

7. Every P phase must be independently reviewable.
   Each phase needs implementation, negative tests, smoke validation, and a short audit note. P3/P4 may ship as one PR with separate commits because their interfaces are intentionally coupled.

## Architecture Decisions For This Cycle

1. Keep the model gateway synchronous.
   Do not introduce `asyncio` or a new async HTTP stack in this polish cycle. Use callbacks for step-level progress and `ThreadPoolExecutor` only where existing parallel agent orchestration needs it.

2. Streaming requirement is step-level, not token-level.
   Full token streaming is optional for this cycle. REPL users must still see intermediate runtime/tool progress while `run_task()` is executing.

3. Native tool calling is a transport upgrade.
   Keep `StepDecision` as the internal tool-step representation. Anthropic `tool_use` and OpenAI tools/function calls must be adapted into that internal representation.

## Revised Execution Order

The high-level order remains P0-P7, but several items move earlier for reliability:

- P1 is split into P1a and P1b.
  P1a wires existing permission checks into actual execution. P1b consolidates policy.

- P3 and P4 are designed together as one Prompt + Context Compiler.
  Tool schema, stable prefix, context budget, and cache breakpoints cannot be designed independently.

- Core P5 safety features move earlier.
  HTTP retry, cost guard, budget fuse, and `ModelRouter` integration must land before expensive prompt/context work is relied on.

- Slice-level task grouping moves into P1/P6 boundary.
  Stop running a full `BagelRuntime.run_task()` once per file inside the same Value Slice.

## P0: Baseline Stabilization And Measurement

### Goal

Create a clean, measurable, reproducible baseline before touching runtime behavior.

### Required Work

1. Lock `.gitignore` policy first.
   Add or confirm ignores for:

   ```gitignore
   runs/
   *.bak
   .sandbox_containment/
   .pycache_isolated/
   .pytest_cache_isolated/
   .pip_cache_isolated/
   .cache_isolated/
   examples/swebench_repos/
   ratty/
   ```

   If any generated run artifacts are already tracked, remove them from the index without deleting user files:

   ```bash
   git rm -r --cached runs/
   ```

   Only do this if those paths are tracked. Never delete user work.

2. Record current dirty state.
   The execution agent must write a short audit note listing:

   - branch
   - modified tracked files
   - untracked files relevant to this plan
   - ignored generated artifacts
   - current test count and duration

3. Establish performance baseline.
   Record:

   - full test count
   - full `pytest` wall time
   - targeted Genesis test wall time
   - `tests/test_caching_and_sandbox.py` wall time if present
   - mock `ModelGateway.complete_structured()` average latency
   - `extract_json_object()` p99 latency on representative malformed outputs
   - `ContextManager.get_context_for_model()` latency

   Later phases should not decrease test count or exceed performance baseline by more than 15% without explicit justification.

4. Introduce a unified `TokenCounter` abstraction.
   Current `len(prompt.split())` token estimation is not acceptable for budget enforcement.

   Required behavior:

   - Prefer model-aware token counting when available.
   - Use `tiktoken` for OpenAI-compatible models if installed.
   - Use provider token counting APIs where available and cheap enough.
   - Fallback to `ceil(len(text) / 3.5)`, not whitespace splitting.
   - All context budget and response accounting must call this abstraction.

5. Define resume semantics before implementation.
   Recommended minimum:

   - Checkpoint equals git commit or explicit workspace snapshot.
   - On resume after interruption, restore to the checkpoint and re-run from a phase/slice boundary.
   - Do not attempt mid-tool replay unless tool calls are proven idempotent.

### Required Tests

- MPD save/load round-trip preserves completed/skipped/failed phases, current phase, current slice, blocking issues, next steps, key files, and cost.
- Full test suite passes.
- Performance baseline script or documented commands are reproducible.

### Acceptance Criteria

- Dirty state is understood and documented.
- Generated artifacts are ignored or explicitly classified.
- Token counting has one central API.
- Baseline numbers are recorded before functional changes.

## P1a: Wire Existing Permission Checks Into Execution

### Goal

Make the existing permission system real. The current risk is not primarily the absence of a new engine; it is that `PermissionManager.verify()` and `TrustDomain.verify()` are not on the main execution path.

### Required Work

1. Insert permission checks into ACI execution.
   The path `BagelRuntime.run_task() -> ToolAugmentedExecutor -> Tool.run()` must consult permission policy before every tool call.

2. Insert permission checks into sandbox execution.
   `LocalSandbox.run_command()` and `LocalSandbox.apply_patch()` must receive or resolve a permission context before executing.

3. Define a shared `ExecutionContext`.
   Include at minimum:

   - `session_id`
   - `run_id`
   - `workspace_id`
   - `workspace_root`
   - `phase`
   - `tool_name`
   - `target_files`
   - `permission_mode`

   This is required now so later multi-agent work does not require a rewrite.

4. Ensure policy decisions are auditable.
   Every tool call must record:

   - requested tool
   - requested path or command
   - permission decision: allow, deny, ask, shadow
   - reason
   - actor
   - session/run ids

5. Block workspace escape before tool execution.
   Do not rely on individual tools to remember path validation.

6. Add dangerous Python invocation handling.
   Plain executable allowlists are insufficient because `python` can bypass shell restrictions.

   Minimum rule:

   - Deny `python -c`, `python3 -c`, and equivalent inline execution by default.
   - Allow `python -m pytest`, `python -m unittest`, and execution of workspace-local files.
   - If inline Python must be allowed for tests, require an explicit policy override and scan for dangerous modules/functions such as `shutil.rmtree`, `os.remove`, `subprocess`, socket/network use, and absolute paths.

### Required Tests

- Permission bypass test: ACI tool attempts to read/write outside workspace and is denied.
- Permission execution test: `PermissionManager.verify()` is actually called in the tool path.
- Shell injection test: `python -c "import shutil; shutil.rmtree(...)"` is denied.
- LocalSandbox permission test: command is denied before subprocess creation.
- Audit test: denied calls are recorded with reason.

### Acceptance Criteria

- Existing permission classes are no longer decorative.
- No ACI or sandbox command path bypasses permission verification.
- All denies are visible in event/audit logs.

## P1b: Consolidate Tool Policy

### Goal

Replace the current fragmented permission model with one declarative policy layer while retaining backwards compatibility.

### Current Fragmentation

- `PermissionManager` controls CLI-style allow/ask/deny.
- `TrustDomain` controls autopilot allow/shadow/ask.
- `LocalSandbox._validate_command()` has a separate command whitelist/blocklist.
- ACI tools perform their own validation.

These must converge.

### Required Work

1. Create a single policy entry point.
   Suggested name: `ToolPolicyEngine`.

2. Use declarative config.
   Add project-level policy support, for example `.bagel/policy.yaml`.

   Required config dimensions:

   ```yaml
   tool_policies:
     default:
       network: deny
       workspace_escape: deny
       secret_env: strip
       output_redaction: true
       audit: true
       max_stdout_bytes: 100000
       max_stderr_bytes: 100000
     overrides:
       run_tests:
         network: deny
         timeout: 120
       run_command:
         network: deny
         shell: false
         allowed_executables:
           - python
           - python3
           - pytest
           - git
           - uv
           - bash
           - sh
   ```

3. Freeze public tool schema.
   Tool schemas used in prompts must expose only stable public contract:

   - `name`
   - `description`
   - `parameters` JSON Schema

   Runtime-only policy outputs such as `policy_decision` must go to event/audit logs, not into stable prompt prefixes.

4. Add output-side secret redaction.
   Input env stripping is not enough.

   Redact secrets from:

   - stdout
   - stderr
   - file contents returned by `view`
   - traceback output
   - final reports

   Minimum patterns:

   - OpenAI/Anthropic-like API keys
   - GitHub tokens
   - AWS access keys
   - long base64/hex strings
   - `DATABASE_URL`, `REDIS_URL`, `MONGO*`
   - `.env`, `.secret`, `credentials.*` files

5. Add postcondition checks.
   After write-class tool calls (`str_replace`, `insert`, `run_command`) or after a tool-use loop completes, inspect workspace diff:

   - modified files must be within allowed target scope or explicitly justified
   - `.git/` modifications are suspicious
   - large deletions trigger warning or rollback
   - unexpected generated files are flagged

### Required Tests

- Output redaction test: tool returns a fake secret; context and logs contain redacted value.
- `.env` view test: denied or redacted by default.
- Policy config override test: project policy changes allow/deny behavior.
- Postcondition test: tool modifies non-target file and is marked suspicious.

### Acceptance Criteria

- All tool execution paths call the same policy engine.
- Policy is configurable without code changes.
- Tool prompt schema remains stable across policy changes.

## P2: Sandbox Production Hardening

### Goal

Make local and Docker execution safe, bounded, observable, and recoverable.

### Required Work

1. Harden `LocalSandbox`.
   Required behavior:

   - process group creation
   - timeout with SIGTERM then SIGKILL
   - isolated cache directories
   - network denied by default
   - env secret stripping
   - output redaction
   - artifact snapshot
   - environment hash

2. Fix shadow workspace fallback.
   If `git worktree add` fails and `copytree` is used, explicitly exclude:

   - `.git`
   - `.venv`
   - `runs`
   - cache directories
   - sandbox containment directories

   Copying `.git` into a shadow workspace breaks isolation.

3. Rework `DockerSandbox`.
   Do not just build a docker shell command and pass it back through `LocalSandbox`.

   Use argv-style docker execution and set:

   - `--network=none` by default for execution
   - CPU limit
   - memory limit
   - pids limit
   - non-root user when feasible
   - isolated cache volume
   - explicit workspace mount

4. Split setup phase from execution phase.
   Some benchmark tasks need network during dependency setup.

   Required policy distinction:

   - setup phase: network allowed only to package registries or configured whitelist
   - execution phase: network denied by default

5. Add postcondition rollback hook.
   If sandbox execution modifies forbidden paths or deletes too much code, mark suspicious and restore checkpoint if configured.

### Required Tests

- Timeout process group test: child process does not survive timeout.
- Network denial test: outbound non-local network fails by default.
- Setup-vs-execution network policy test.
- Shadow fallback test: copied shadow workspace has no `.git`.
- Docker tests skip cleanly when Docker unavailable.
- Postcondition rollback test.

### Acceptance Criteria

- Sandbox result includes command, cwd, exit code, duration, timeout flag, log path, env hash, artifact snapshot, and policy decision.
- Local and Docker modes share policy semantics.
- No host git state leaks into shadow fallback.

## P3/P4: Prompt + Context Compiler

### Goal

Replace ad hoc prompt assembly and late tool-history compression with a unified compiler that maximizes cache hits, respects token budgets, and prevents context drift.

P3 and P4 should be designed together. They may be implemented as separate commits in one PR.

### Required Data Model

Introduce a `CompiledPrompt` structure with at least:

- stable layers
- semi-stable layers
- volatile layers
- stable prefix hash
- full prompt hash
- token budget metadata
- cache breakpoint metadata
- redaction status

Suggested layers:

1. Stable:
   - role system prompt
   - tool schema public contract
   - project conventions
   - repo index or compressed project map

2. Semi-stable:
   - MPD recovery summary
   - constitution
   - completion horizon
   - current FIG selective slice
   - decision ledger summary

3. Volatile:
   - current user request
   - current task
   - feedback
   - recent tool output summaries
   - current error trace

### Required Work

1. Move stable/volatile separation to gateway/compiler level.
   `model_executor.py` currently performs local stable/volatile splitting. That logic should become a shared compiler facility.

2. Correct Claude prompt caching.
   Current behavior caches every message over a length threshold. That is wrong.

   Required behavior:

   - Provider must not decide cache breakpoints based only on message length.
   - PromptCompiler marks cacheable stable boundaries.
   - Cache only stable or semi-stable prefix content.
   - Do not cache volatile tool output, feedback, or tool history.

3. Parse cache metrics.
   Claude provider must parse and record:

   - `cache_creation_input_tokens`
   - `cache_read_input_tokens`

   OpenAI provider must parse and record cached token details when available.

4. Add OpenAI cache controls.
   Support:

   - `prompt_cache_key`
   - `prompt_cache_retention` where provider/API supports it

5. Lower WorkingMemory compression threshold.
   Change tool-history compression trigger from about 200,000 chars to about 80,000 chars.

   This threshold must be configurable and token-budget aware.

6. Make context budget real.
   `ContextBudget` must be used by prompt compilation, not remain a detached helper.

7. Compress tool outputs before prompt insertion.
   Required rules:

   - test output: preserve failure summary, traceback, and last N lines
   - file view: preserve window with line numbers
   - search: preserve file path, line number, match count
   - command output: redact secrets and truncate deterministically

8. Add ContextDriftDetector.
   After compression, verify critical facts are still present:

   - MPD blocking issues
   - current phase/slice
   - current active belief falsification condition
   - target files
   - human checkpoint requirements
   - forbidden directions

   If any are missing, force-inject them or fail compilation.

9. Adapt meta budget.
   Current fixed `meta_budget_fraction=0.30` wastes budget when meta roles are deterministic.

   Required change for v1:

   - default `meta_budget_fraction` must be 0.10
   - adaptive allocation is optional follow-up, not a substitute for the v1 default

### Required Tests

- Cache prefix stability test: same task with different volatile feedback preserves stable prefix hash.
- Cache metric parsing test for Claude mock response.
- Context hard limit test: large tool history compiles under budget.
- Drift detection test: compressed context missing blocking issue triggers reinjection/failure.
- Active target preservation test: target file remains full or sufficiently windowed.
- Non-target compression test: Python file compresses to imports/classes/functions.
- WorkingMemory threshold test around 80k chars.

### Acceptance Criteria

- Stable prefix is byte-identical across equivalent calls.
- Cache metrics are recorded in RunCostLedger/model trace.
- No prompt exceeds configured context budget.
- Critical mission recovery facts cannot be compressed away.

## P5: Model Gateway Hardening And Native Tool Calling

### Goal

Make model calls resilient, routed, budget-aware, and capable of using provider-native tools instead of custom JSON-only ReAct loops.

Some P5 safety work should land early, directly after P1a/P1b if possible.

### Required Work

1. Add HTTP-level retry before schema retry.
   Required provider error handling:

   - 429: exponential backoff with jitter
   - 5xx: retry up to configured limit
   - timeout: retry if idempotent and budget allows
   - provider unavailable: fallback if configured
   - malformed response: schema retry

2. Integrate existing `ModelRouter`.
   Do not build a new routing system before using the existing one.

   Runtime should route by:

   - task risk
   - target files
   - security-sensitive keywords
   - phase
   - budget remaining
   - retry/failure state

3. Add provider capability matrix.
   Track whether each provider supports:

   - structured output
   - native tool use
   - prompt caching
   - streaming
   - reasoning budget
   - token counting

4. Replace custom StepDecision parsing with native tool calling where supported.
   Current `ToolAugmentedExecutor` asks the model to emit StepDecision JSON manually.

   Target behavior:

   - Anthropic: use `tool_use`
   - OpenAI: use function calling/tools
   - fallback providers: use existing StepDecision JSON loop

   Priority: native tool calling is higher priority than streaming.

   Implementation path:

   - `ToolAugmentedExecutor` checks provider capabilities.
   - If `native_tool_use` is supported, send the same public tool schema through the provider-native tools API.
   - Convert provider-specific tool results into the internal `StepDecision` representation.
   - If unsupported or malformed, fall back to the existing StepDecision JSON-in-text loop.

5. Keep deterministic fallback.
   If native tool calling is unsupported or fails, fallback must be explicit and recorded.

6. Externalize pricing.
   Move pricing to `configs/pricing.yaml`.

   Include:

   - model pattern
   - input per million
   - output per million
   - cached input per million if available
   - last_updated
   - estimated flag for fallback prices

   Warn if pricing data is older than 90 days.

7. Add cost guard.
   Enforce:

   - per-call max cost
   - per-phase max cost
   - per-run max cost
   - spike detection against baseline or rolling average

   Default values, overridable by config:

   ```yaml
   cost_guard:
     per_call_max_usd: 2.0
     per_phase_max_usd: 20.0
     per_run_max_usd: 200.0
     spike_ratio: 3.0
     spike_window: 10
   ```

8. Record model trace uniformly.
   Every model response must record:

   - role
   - provider
   - model
   - route decision
   - prompt hashes
   - cache metrics
   - token counts
   - cost
   - latency
   - retry count
   - fallback reason if any

### Required Tests

- 429 retry test: mock provider raises 429 then succeeds.
- 5xx retry test.
- Schema retry success test: invalid JSON then valid JSON succeeds.
- Cost spike detection test.
- ModelRouter integration test: high-risk task routes to stronger role/model.
- Native tool call adapter test with mock provider.
- Fallback test: native tool unsupported falls back to StepDecision loop.

### Acceptance Criteria

- Transient provider failures do not crash long tasks immediately.
- Route decisions are visible in traces.
- Native tool calls are used where supported.
- Costs and cache savings are measurable.

## P6: Genesis Runtime Closure

### Goal

Make Genesis phases actually govern execution rather than merely existing as modules.

### Required Work

1. Fix Value Slice execution granularity.
   Current anti-pattern: each file in a slice creates a separate `CodingTask` and runs a full `BagelRuntime.run_task()` pipeline.

   Required minimum:

   - one `CodingTask` per Value Slice or coherent slice subtask
   - pass multiple files via `target_files`
   - share workspace and FIG within that slice execution
   - do not reinitialize full runtime per file

2. Integrate phase gates.
   Each Genesis phase must:

   - update MPD
   - record decision ledger entries
   - run relevant hard gates
   - dispatch or collect review
   - checkpoint when appropriate
   - stop on blocking issues

3. Coherence hard gates must not silently pass.
   If a hard gate has no deterministic check:

   - implement it,
   - downgrade it to advisory/manual explicitly, or
   - block with manual checkpoint.

4. Review model behavior.
   Review does not have to mutate a separate worktree. For production v1, review can use independent diff context:

   - checkpoint commit to current diff
   - MPD snapshot
   - contract summary
   - test summary
   - changed files

   Worktree isolation is required only if review itself executes code or needs parallel checkout.

5. Improve L2 scenario generation.
   L2 must not generate pure TODO scripts.

   Minimum:

   - generate executable Playwright scaffolds from slice includes, route map, and contracts
   - include at least one real assertion
   - clearly mark unsupported flows as manual checkpoint, not passing tests

6. Improve RedTeam traceability.
   RedTeam attacks must include:

   - `decision_id`
   - decision class A/B/C/D
   - target slice
   - attack family
   - verdict
   - fix recommendation

   Coverage must include:

   - Class C committed decisions
   - all Class D decisions
   - P0 slices
   - privacy-sensitive flows
   - first-session journeys

7. Enforce stub closeout.
   Release must block on:

   - expired critical stubs
   - missing replacement tests
   - missing contract schema
   - unresolved blocking stub dependencies

8. Add SandboxPostconditionChecker to Genesis phase execution.
   Any unexpected broad diff, forbidden file modification, or large deletion must trigger warning or rollback.

9. Govern Sentinel fix and verify phases.
   Sentinel `_execute_fix()` must delegate to `BagelRuntime.run_task()` for triaged findings. Sentinel `_execute_verify()` must gate on test results; failing tests fail the phase.

### Required Tests

- Slice grouping test: one slice with multiple files creates one `CodingTask` with multiple `target_files`.
- Hard gate no-check test: unimplemented hard gate does not silently pass.
- Review critical issue propagation test: review finding appears in MPD blocking issues.
- L2 no-TODO-only test.
- RedTeam decision_id test.
- Release blocked by expired stub test.
- Postcondition suspicious diff test.

### Acceptance Criteria

- A minimal Genesis mission produces `.bagel/progress.md`, decisions, reviews, reports, contracts, and release summary.
- Phase failures block downstream release.
- Slice execution no longer repeats full runtime once per file.
- Reports identify remaining risks rather than pretending all checks passed.

## P7: CLI, REPL State, Undo, Heartbeat, And Delivery Surface

### Goal

Make long-running tasks controllable and understandable from the CLI/REPL, and fix the current fake multi-turn behavior.

### Required Work

1. Fix REPL conversational state.
   Current issue: each prompt creates a fresh `CodingTask`; `session.messages` are persisted but not injected into model context.

   Minimum fix:

   - take last N session messages
   - summarize if needed
   - inject them into the PromptCompiler volatile layer
   - keep session history separate from `CodingTask` core fields; `CodingTask.metadata` may carry it until PromptCompiler integration is complete

   Required behavior:

   - "change the thing from the previous turn" must have access to previous turn context.

2. Add top-level Genesis commands.
   Required command surface:

   - `bagel genesis create`
   - `bagel genesis status`
   - `bagel genesis resume`
   - `bagel genesis report`
   - `bagel genesis amend`
   - `bagel genesis stop`

3. Keep slash commands consistent.
   REPL slash commands must read the same state source:

   - `/genesis`
   - `/progress`
   - `/review`
   - `/cost`
   - `/usage`
   - `/compact`
   - `/resume`

4. Stream intermediate state to REPL during long-running tasks.
   Minimum: stream each tool-use step's thought/tool/result summary and important runtime events as they complete, rather than buffering all output until `run_task()` returns.

5. Improve prompt-aware file discovery.
   `_discover_target_files()` must use the task description for relevance filtering. Minimum: rank files by prompt keyword matches in path and content, then fall back to deterministic glob order.

6. Replace destructive undo.
   Do not implement undo as `git checkout .`.

   Required behavior:

   - undo restores last BAGEL checkpoint or action-specific snapshot
   - user changes after the checkpoint are detected and protected
   - undo scope is shown before execution

7. Make heartbeat atomic.
   Avoid partial JSONL writes.

   Recommended v1 implementation:

   - append-only JSONL with atomic line writes and line-level recovery

   Acceptable lightweight alternative:

   - atomic overwrite of `.bagel/heartbeat.json` via temp file + rename

   SQLite WAL is acceptable but not required for heartbeat.

8. Graceful shutdown.
   SIGINT/SIGTERM must save:

   - MPD
   - checkpoint state
   - audit log
   - current phase/slice cursor
   - latest cost ledger

   Resume must not repeat completed phases.

9. Delivery package.
   Final report must include:

   - summary
   - changed files
   - diff stats
   - commits/checkpoints
   - tests
   - model costs
   - cache metrics
   - unresolved risks
   - blocking stubs
   - review findings
   - reproduction commands

### Required Tests

- REPL history injection test.
- Undo protects unrelated user modification test.
- SIGINT recovery test: resume does not repeat completed phase.
- Heartbeat atomic write test.
- CLI status/report smoke tests.
- Delivery package contains cost/cache/review/stub fields.

### Acceptance Criteria

- User can understand mission state without reading source.
- Multi-turn REPL context is real.
- Undo cannot wipe unrelated user changes.
- Interrupted long tasks can resume from a safe boundary.

## Cross-Phase Required Negative Tests

These tests must exist by the end of the plan:

1. Permission bypass: workspace escape path is denied.
2. Shell injection: dangerous `python -c` is denied.
3. Cache prefix stability: stable prefix hash is unchanged across volatile changes.
4. Context budget hard limit: oversized tool history compiles under budget.
5. Interrupt recovery: SIGINT state resumes without repeating completed phase.
6. Cost spike detection: over-threshold model call triggers warning or pause.
7. Schema retry success: invalid JSON then valid JSON succeeds.
8. HTTP 429 retry: retry with backoff succeeds.
9. Output secret redaction: fake secrets are not inserted into prompt/logs.
10. Shadow `.git` leak: copy fallback excludes `.git`.
11. Undo safety: user edits are not destroyed.
12. Slice grouping: multi-file slice does not run a full independent pipeline per file.

## Required Final Verification

At the end of P0-P7, run and record:

```bash
.venv/bin/python -m pytest
.venv/bin/python -m pytest tests/test_caching_and_sandbox.py tests/test_genesis_*.py
```

Also run a minimal Genesis smoke:

1. Create a temporary workspace.
2. Run `bagel genesis create`.
3. Run status.
4. Run or simulate one phase.
5. Interrupt and resume.
6. Generate report.

The smoke must produce:

- `.bagel/progress.md`
- `.bagel/decisions/`
- `.bagel/reviews/`
- `.bagel/reports/`
- audit/event trace
- delivery report

## Definition Of Done

The production polish effort is complete only when all of the following are true:

1. Tool and sandbox execution cannot bypass permission policy.
2. Network, filesystem, env, and output-side secret controls are enforced.
3. Prompt cache is applied only to stable prefixes and cache metrics are measured.
4. Context compiler enforces hard token budgets and drift detection.
5. ModelGateway handles HTTP retry, schema retry, routing, budget, and cost trace.
6. Genesis phases actually gate runtime progression.
7. REPL context is stateful.
8. Undo and resume are checkpoint-based, not destructive.
9. CLI exposes mission status, resume, report, amend, and stop.
10. Full tests and production smoke pass.

## What Not To Do

- Do not replace deterministic attribution with LLM auditors.
- Do not create a second policy system without wiring the existing one.
- Do not cache volatile tool outputs.
- Do not rely on whitespace token counting for budgets.
- Do not use `git checkout .` for undo.
- Do not copy `.git` into shadow fallbacks.
- Do not mark unimplemented hard gates as passed.
- Do not generate TODO-only L2 scripts and call them simulations.
- Do not run one full `BagelRuntime` pipeline per file in the same Value Slice.
- Do not claim production reliability from green unit tests alone.
