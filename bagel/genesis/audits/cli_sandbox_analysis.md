# BAGEL Config / CLI / Sandbox / MPD Deep Analysis

**Date:** 2026-05-28
**Scope:** Configuration system, CLI integration, REPL loop, permissions/trust, workspace management, sandbox isolation, MPD system-prompt injection, and full data-flow from user input to LLM call.

---

## 1. Configuration System

### 1.1 BagelConfig Structure

**File:** `bagel/config/loader.py`

`BagelConfig` is a Pydantic `StrictBaseModel` (extra=forbid, validate_assignment) with six top-level sections:

| Section | Type | Purpose |
|---|---|---|
| `runtime` | `RuntimeConfig` | max_iterations=20, max_tokens=200k, max_wall_time_minutes=60, snapshot_isolation, runs_dir, meta_budget_fraction=0.30 |
| `arbiter` | `ArbiterConfig` | theta_low/high, entropy_threshold, temperature, alpha_survival, tau_conflict |
| `probe` | `ProbeConfig` | max_probes_per_failure=3, timeout, sanity_check, volatility_reexecutions=3 |
| `revision` | `RevisionConfig` | max_topological_impact, cascade_risk_threshold, lazy_stale_marking, use_shadow_worktree |
| `static_analysis` | `StaticAnalysisConfig` | identity_fallback method, extract_necessity limits |
| `models` | `dict[str, ModelRoleConfig]` | Per-role model config (provider, model, api_key_env, base_url, temperature, costs) |

All sections use Pydantic `Field(default_factory=...)`, so constructing `BagelConfig()` with no arguments yields a fully valid default config.

### 1.2 Agent Profiles

**File:** `bagel/config/profiles.py`

`AgentProfile` enum defines five agent profiles (bagel_core, bagel_coder_infra, bagel_benchmark_adapter, bagel_memory_ext, bagel_general_agent), each mapping to a capability set. This is currently **not wired into BagelConfig** -- it is only imported externally. The profiles are informational; no runtime code restricts behavior based on profile.

### 1.3 Loading and Validation

`load_config(path: Path | None) -> BagelConfig`:
- If `path is None`: returns `BagelConfig()` with all defaults.
- Otherwise: `yaml.safe_load()` + `BagelConfig.model_validate()`.
- No environment-variable overrides, no layered config merging at this level.
- No schema versioning or migration path.

### 1.4 Issues

1. **No config layering.** There is no mechanism for global/user/project config merging. The `ConfigSubsystem` in `bagel/cli/config/settings.py` handles some of this, but `load_config()` itself is flat.
2. **No env-var substitution.** API keys must be provided via env vars at runtime, but config values like `base_url` cannot be overridden by env vars.
3. **profiles.py is disconnected.** Agent profiles are defined but never consumed by `BagelConfig` or `BagelRuntime`. They appear to be a planned feature that was never wired in.

---

## 2. CLI Integration

### 2.1 Entry Point

**File:** `bagel/cli/main.py`

Uses Typer. The default action (`@app.callback()`) launches the REPL if stdin is a TTY:

```
if sys.stdin.isatty():
    REPLChatApp().start()
```

Key subcommands:
- `chat` -- Full REPL with session management, model/mode switching, Genesis commands
- `run-task` / `run-suite` / `run-benchmark` -- Headless task execution
- `create` -- Genesis mission creation
- `replay` / `inspect-run` -- Post-hoc analysis
- `config` subgroup -- init/set/get/list/path

### 2.2 REPL Loop

**File:** `bagel/cli/chat/repl.py`

The `REPLChatApp` class manages the interactive loop:

```
start() -> while True:
    user_input = Prompt.ask(...)
    if starts with "/" -> slash_registry.dispatch()
    else -> _run_prompt_task(user_input)
```

`_run_prompt_task()`:
1. Appends `ChatMessageItem(role="user")` to session
2. Detects project metadata via `runtime.workspace_manager.detect_metadata()`
3. Discovers target files via `_discover_target_files()` (glob-based, limit=8)
4. Builds a `CodingTask` from the prompt
5. Calls `self.runtime.run_task(task)` -- the full BagelRuntime inner loop
6. Displays results: beliefs, audit matrix, diff
7. Appends `ChatMessageItem(role="assistant")` and saves session

### 2.3 Slash Commands

**File:** `bagel/cli/chat/commands.py`

28 registered slash commands organized into 11 groups:
- Navigation: `/help`, `/clear`
- Session: `/compact`, `/undo`, `/redo`
- View: `/diff`, `/status`
- Causal structures: `/beliefs`, `/audit`, `/evidence`, `/probes`, `/graph`
- Config: `/model`, `/mode`, `/theme`
- Financial: `/cost`, `/usage`
- Session recovery: `/history`, `/export`, `/save`, `/resume`
- Diagnostics: `/doctor`, `/config`, `/btw`
- Mode directives: `/plan`, `/build`, `/auto`
- Genesis: `/genesis`, `/progress`, `/review`

Commands use simple lambda dispatch with string args parsing. No argument validation or structured parsing.

### 2.4 Data Flow: User Input to LLM Call

```
User types prompt in REPL
  |
  v
REPLChatApp._run_prompt_task()
  |-- Appends to session.messages
  |-- runtime.workspace_manager.detect_metadata() -> RepoMetadata
  |-- _discover_target_files() -> list[str]
  |-- CodingTask(name, repo_path, test_command, description, target_files)
  |
  v
BagelRuntime.run_task(task)
  |-- workspace_manager.prepare() -> Workspace (copies repo to runs/)
  |-- SQLiteEventStore initialized
  |-- FIGStore initialized
  |-- executor.propose_initial_belief(task, fig)
  |     |-- ModelBackedExecutor -> ModelGateway.complete_structured()
  |           |-- provider.chat(messages, config) -> ChatCompletion
  |           |-- validate_structured_output() -> parse JSON from LLM output
  |           |-- RunCostLedger.record()
  |-- executor.propose_test_action()
  |-- sandbox.run_tests() or sandbox.apply_patch()
  |-- Attribution cycle loop (max_iterations):
  |     |-- ShadowGraphProjector.project()
  |     |-- AuditCommittee.run_audit()
  |     |-- EvidenceMatrixBuilder.build()
  |     |-- Arbiter.decide()
  |     |-- ProbeEngine.execute()
  |     |-- SafeRevisionChecker
  |     |-- ToolAugmentedExecutor.propose_repair_with_tools()
  |           |-- Each tool call: Tool.run(workspace, args) -> ToolResult
  |-- _finalize() -> TaskResult
  |
  v
REPLChatApp displays results, updates session cost
```

The key LLM call path:
```
executor.propose_initial_belief() / propose_repair_with_tools()
  -> ModelGateway.complete_structured(role, config, messages, schema)
    -> provider.chat(messages, config)  [MiniMaxProvider / GLMProvider / etc.]
    -> extract_json_object(raw_output) -> Pydantic schema validation
    -> RunCostLedger.record()
```

### 2.5 ModelGateway

**File:** `bagel/models/gateway.py`

- Providers: minimax, glm, claude (lazy import), openai (lazy import), ollama (lazy import)
- Role isolation via `ROLE_CONTEXT_RULES` (executor gets active_fig_slice, auditors get shadow_graph, etc.)
- Structured output: JSON extraction with brace-balancing fallback, trailing comma cleanup
- Retries: re-prompts with validation error message on parse failure
- Cost tracking: `RunCostLedger` with configurable per-role pricing

### 2.6 Session Management

**File:** `bagel/cli/chat/session.py`

- `Session` Pydantic model: session_id, title, messages list, cost_usd, token_usage, workspace_path
- `SessionStore`: JSON file storage in `~/.local/share/bagel/sessions/`
- Save/load/list_recent/delete operations
- Sessions are persisted as individual JSON files

### 2.7 Issues

1. **REPL does not stream LLM output.** The entire `run_task()` completes before any output is shown. For long-running tasks, the user sees only a spinner.
2. **No conversation context accumulation.** Each `_run_prompt_task()` creates a fresh `CodingTask` and runs the full BagelRuntime pipeline. Previous messages in the session are never fed to the LLM -- they are only saved for session persistence. The REPL is effectively stateless per-turn.
3. **Undo/redo uses git checkout.** `_undo_last_action()` runs `git checkout .` which is destructive -- it reverts all uncommitted changes, not just the last BAGEL action.
4. **No graceful shutdown in REPL.** KeyboardInterrupt is caught but does not stop the running `run_task()`. The runtime catches it in `run_task()` but the workspace may be in an inconsistent state.
5. **`_discover_target_files()` is naive.** It globs for `*.py` and `bagel/**/*.py`, limited to 8 files, ignoring the actual task description. This often misses relevant files or includes irrelevant ones.

---

## 3. Permissions and Trust

### 3.1 PermissionManager

**File:** `bagel/cli/chat/permissions.py`

Four modes:
- **BUILD** (default): reads allowed, writes require "ask"
- **PLAN**: all writes/execution denied
- **AUTO**: all allowed
- **BYPASS**: all allowed

Default rules:
- Read tools (view, search_dir, search_file, find_file, repo_map, get_deps, run_tests): `allow`
- Write tools (str_replace, insert, run_command): `ask`

Custom rules loaded from YAML, inserted at front for priority.

**Critical gap: PermissionManager.verify() is never called in the actual runtime path.** The REPL's `_run_prompt_task()` goes directly to `BagelRuntime.run_task()`, which calls `ToolAugmentedExecutor` and `LocalSandbox` without any permission checks. The permission system is purely decorative in the current implementation.

### 3.2 TrustDomain

**File:** `bagel/cli/chat/trust.py`

A parallel permission model designed for Autopilot mode:
- Policies: "allow", "deny", "ask", "shadow"
- Read operations: "allow"
- Write operations: "shadow" (isolated in shadow branch)
- Network whitelist (pypi.org, registry.npmjs.org, api.github.com)

**TrustDomain is also not wired into the runtime.** It has a `verify()` method but nothing calls it. It appears to be a design stub for future Autopilot integration.

### 3.3 Issues

1. **Two disconnected permission models.** `PermissionManager` (for interactive REPL) and `TrustDomain` (for Autopilot) are completely independent, with different rule formats, different policy actions, and no shared infrastructure.
2. **Neither is enforced.** The actual tool execution in `ToolAugmentedExecutor` and `LocalSandbox` does not check permissions at all. All permission logic is UI-only.
3. **No permission prompting.** The "ask" action is defined but there is no UI code to actually prompt the user. If verify() returned "ask", the runtime would have no way to handle it.

---

## 4. Sandbox and Workspace Isolation

### 4.1 WorkspaceManager

**File:** `bagel/repo/workspace.py`

**Workspace structure:**
```
runs/<run_id>/
  workspace/              # Copy of source repo
  workspace_snapshots/    # Checkpoint snapshots
  logs/                   # Execution logs
  shadow_graphs/          # Shadow Fingerprint Graph JSON
  sandbox_logs/           # Command execution logs
  probe_logs/             # Probe execution logs
  artifacts/              # Patch files
  graph_snapshots/        # FIG freeze snapshots
  prompts/                # Model prompt texts
  model_outputs/          # Model output texts
  events.sqlite           # Event store
  final.patch             # Result patch
  metrics.json            # Run metrics
  final_report.md         # Human report
  config.yaml             # Run config
  repo_snapshot.txt       # File listing
  task.json               # Task definition
```

**Workspace preparation (`prepare()`):**
1. Creates directory structure
2. `shutil.copytree()` with ignore patterns (.git, __pycache__, .pytest_cache, .venv, runs)
3. `_ensure_git()` initializes git repo with configured email/name
4. `commit_snapshot()` creates initial commit

**Shadow workspace (`create_shadow_workspace()`):**
1. Creates `shadow_worktrees/shadow_wt_<action_id>_<random>/` directory
2. Attempts `git worktree add` from specified commit hash
3. Falls back to `shutil.copytree()` if worktree fails
4. Returns path to isolated workspace

**Shadow branch (`create_shadow_branch()`):**
1. Creates branch `agent/shadow-<task_id>-<timestamp>`
2. `git worktree add` with new branch
3. Falls back to full copy + `git checkout -b`

**Merge shadow branch (`merge_shadow_branch()`):**
1. Uses `git format-patch` + `git am` (not merge) to avoid branch pollution
2. Captures ALL commits since base_commit
3. Handles empty diffs and conflicts
4. Cleans up worktree after merge

### 4.2 LocalSandbox

**File:** `bagel/sandbox/command_runner.py`

**Security layers:**

1. **Command validation:**
   - Blocklist: rm, shutdown, reboot, mkfs, dd, curl, wget, ssh, scp
   - Whitelist: python, python3, pytest, git, uv, bash, sh, docker
   - Shell operator splitting (handles ;, &&, ||, |, &)

2. **Environment isolation (`_isolated_env()`):**
   - PYTHONPYCACHEPREFIX, PYTEST_CACHE_DIR, PIP_CACHE_DIR, XDG_CACHE_HOME -- all redirected to workspace-local dirs
   - Network blocking via proxy env vars (http_proxy/https_proxy -> 127.0.0.1:1)
   - **Socket-level network containment:** generates a `sitecustomize.py` that monkey-patches `socket.socket.connect()` and `connect_ex()` to block non-localhost connections
   - PYTHONPATH injection to load the sitecustomize

3. **Resource limits (POSIX only, skipped on Darwin):**
   - CPU: 120s default
   - Memory: 2048MB default
   - Uses `resource.setrlimit()` in preexec_fn

4. **Process management:**
   - `setsid()` for process group isolation
   - Double-barrier termination: SIGTERM -> wait 2s -> SIGKILL
   - Timeout enforcement via `subprocess.TimeoutExpired`

5. **Patch validation:**
   - Rejects absolute paths in unified diffs

6. **Signal quality labeling:**
   - valid_signal: exit_code==0, assertion failures with stack traces
   - noisy_signal: timeouts, flaky indicators
   - environment_error: syntax/import/setup errors
   - insufficient_signal: empty output

### 4.3 ACI Tool System

**File:** `bagel/aci/tool_base.py`

- Abstract `Tool` base class with `run(workspace, args) -> ToolResult`
- `validate_path_in_workspace()` prevents path traversal (resolves against workspace root)
- 10 tools: ViewFileTool, SearchDirTool, SearchFileTool, FindFileTool, StrReplaceTool, InsertTool, RunTestsTool, RunCommandTool, RepoMapTool, GetDepsTool

### 4.4 Issues

1. **Shadow workspace copytree fallback leaks .git.** When `git worktree add` fails, the fallback `shutil.copytree()` copies everything including .git (the ignore only excludes it in `prepare()`). This means shadow workspaces may share git state with the main workspace.
2. **Network containment is bypassable.** The sitecustomize.py approach only patches `socket.socket.connect`. Any code using `socket.create_connection`, raw file descriptors, or C extensions can bypass it. The proxy env vars are trivially bypassable by tools that don't respect them.
3. **Resource limits disabled on macOS.** The preexec_fn is skipped on Darwin (`platform.system() != "Darwin"`), which means resource limits are not enforced on the development platform.
4. **Blocklist is too narrow.** `python -c "import shutil; shutil.rmtree('/')"`` is not blocked because `python` is whitelisted and the blocklist only checks top-level tokens.
5. **Merge shadow branch has no conflict resolution.** On `git am` failure, it aborts and returns (False, error_message). There is no three-way merge or manual resolution path.
6. **create_shadow_workspace creates orphaned worktrees.** If the runtime crashes between creation and cleanup, shadow worktrees and branches persist with no garbage collection.
7. **snapshot_isolation config flag is unused.** `RuntimeConfig.snapshot_isolation` is defined but never checked anywhere in the codebase.

---

## 5. MPD System Prompt Injection

### 5.1 MasterProgressDocument

**File:** `bagel/genesis/mpd.py`

The MPD is the "survival mechanism" for context compaction. It persists to `.bagel/progress.md` as a dual-purpose document:
- Human-readable status dashboard
- Machine-parseable for context recovery after compaction

**State tracked:**
- mission_type, vision, product_name
- current_phase (PhaseSnapshot with id, name, status, started_at, completed_at, commit_sha)
- completed/skipped/failed phases
- current_slice, completed_slices
- blocking_issues
- key_files_modified (last 50, trimmed to last 10 in prompt)
- cost (total_usd, by_role, total_tokens)
- next_steps

### 5.2 `to_system_prompt()` Output Format

```markdown
# BAGEL Genesis -- Mission Progress (Context Recovery)
**Mission Type:** genesis
**Product:** <name>

**Current Phase:** Phase Name (phase_id)
**Phase Status:** running
**Completed Phases:** id1, id2, id3
**Skipped Phases:** id4
**Failed Phases:** id5

**Current Slice:** slice_id -- slice_name
**Completed Slices:** slice1, slice2

**Blocking Issues:**
  - issue text

**Next Steps:**
  - step 1
  - step 2

**Cost So Far:** $1.2345
**Key Files:** file1.py, file2.py, ...
**Last Updated:** 2026-05-28 12:00 UTC
```

This is ~15-30 lines of Markdown, suitable for prepending to a compacted context.

### 5.3 Persistence Format

The `_render_markdown()` output is more detailed, with:
- Vision section
- Phase status icons (pending=o, running=~half circle, completed=dot, skipped=empty set, failed=x)
- Per-phase commit SHA and duration
- Value slice checkboxes
- Cost breakdown by role
- Key files with backtick formatting
- ISO timestamp

The `_parse_markdown()` parser handles:
- Section-based parsing with `## ` headers
- Phase detail extraction (name, commit, duration)
- Cost parsing with role breakdown
- Blocking issues and next steps lists

### 5.4 Integration Points

1. **REPLChatApp** loads `.bagel/progress.md` on startup (`_load_genesis_mpd()`)
2. **GenesisRuntime** saves MPD after every phase transition (`_mpd_save()`)
3. **GenesisRuntime** updates cost from `RunCostLedger` before each save
4. **`/genesis` and `/progress` slash commands** display MPD content
5. **ReviewOrchestrator** receives `mpd.to_system_prompt()` when dispatching reviews

### 5.5 Issues

1. **Parser is fragile.** `_parse_markdown()` uses regex and string splitting on a format that is human-edited. Any manual edit to `.bagel/progress.md` can break parsing. No round-trip test is documented.
2. **Phase name parsing has edge cases.** The regex `r'\)\s*(.+)\s*\(([^)]+)\)\s*$'` assumes phase names contain no parentheses. The fallback parser is more lenient but can misparse.
3. **No compaction trigger.** The MPD's `to_system_prompt()` is designed for context compaction, but nothing in the codebase actually triggers compaction. The REPL's `/compact` command returns a hardcoded string.
4. **Cost snapshot is stale.** MPD cost is only updated when `GenesisRuntime._mpd_save()` is called, which happens after each phase. If the runtime crashes mid-phase, the MPD cost is behind.
5. **Key files list is append-only with hard cap.** `add_key_file()` caps at 50 entries, keeping the last 50. But `to_system_prompt()` only shows the last 10. The remaining 40 are persisted but never used.

---

## 6. GenesisRuntime Integration

### 6.1 Outer Loop

**File:** `bagel/genesis/runtime.py`

`GenesisRuntime` orchestrates the outer loop:
- Calls `BagelRuntime` for inner-loop micro-tasks (coding, patching)
- Manages phases (vision_intake, constitution, taste_kernel, static_fuzzing, skeleton, ghost_ship_gate, value_slices, user_simulation, release for Genesis; scope, explore, triage, fix, verify, report for Sentinel)
- Persists MPD after every phase
- Dispatches async reviews via `ReviewOrchestrator`
- Records decisions in `GenesisDecisionLedger`
- Enforces `CompletionHorizon` early stopping

### 6.2 Context Flow

```
GenesisRuntime.run_mission()
  |-- _init_context() -> GenesisContext (workspace, run_dir, mission, mpd, git_discipline, constitution, horizon)
  |-- For each phase:
  |     |-- _execute_phase(phase, ctx)
  |     |     |-- Delegates to phase-specific executor
  |     |     |-- value_slices -> ParallelAgentCoordinator -> BagelRuntime.run_task() per file
  |     |-- git_discipline.commit_on_phase_complete()
  |     |-- mpd.complete_phase() + mpd.save()
  |     |-- review_orchestrator.dispatch_review(mpd.to_system_prompt())
  |     |-- decision_ledger.record()
  |-- _build_delivery_package()
```

### 6.3 Issues

1. **GenesisRuntime is tightly coupled to phase IDs.** Phase dispatch uses if/elif chains on string IDs. Adding a new phase requires modifying `_execute_phase()`.
2. **value_slices uses BagelRuntime.run_task() per file.** Each file gets its own full runtime pipeline (workspace preparation, event store, FIG initialization). This is expensive and doesn't share context across files in the same slice.
3. **No error recovery between phases.** If a phase fails, the next phase is still attempted unless the completion horizon triggers. The blocking_issues list is informational only.
4. **Sentinel phases are mostly stubs.** `_execute_fix()` just appends "fix_generation_complete" without actually generating fixes. `_execute_verify()` runs pytest but doesn't use the results to gate the phase.

---

## 7. Summary of Critical Findings

### Reliability Issues

| # | Area | Issue | Severity |
|---|---|---|---|
| R1 | REPL | No streaming output -- user sees nothing until task completes | High |
| R2 | REPL | Conversation context is not accumulated across turns | High |
| R3 | Permissions | PermissionManager.verify() is never called in runtime path | Critical |
| R4 | Trust | TrustDomain is completely disconnected from runtime | Critical |
| R5 | MPD | No actual context compaction mechanism exists | Medium |
| R6 | Workspace | Shadow worktree cleanup is not guaranteed on crash | Medium |
| R7 | Sandbox | Resource limits disabled on macOS (primary dev platform) | Medium |
| R8 | Sandbox | Network containment bypassable via C extensions or raw fds | Medium |
| R9 | Genesis | Sentinel fix/verify phases are stubs | Low |
| R10 | Config | Agent profiles defined but never consumed | Low |

### Efficiency Issues

| # | Area | Issue | Severity |
|---|---|---|---|
| E1 | Runtime | value_slices runs full BagelRuntime pipeline per file | High |
| E2 | REPL | _discover_target_files() ignores task description | Medium |
| E3 | Sandbox | Artifact snapshot hashes entire workspace on every command | Medium |
| E4 | MPD | Key files list stores 50 but only shows 10 | Low |
| E5 | Config | No config caching -- load_config re-reads and re-validates YAML each call | Low |

### Architecture Issues

| # | Area | Issue |
|---|---|---|
| A1 | Permissions | Two parallel permission models (PermissionManager + TrustDomain) with no integration |
| A2 | Profiles | AgentProfile capabilities are informational only, not enforced |
| A3 | Phase dispatch | String-based if/elif chain instead of registry pattern |
| A4 | Session | Messages stored but never fed to LLM -- session is persistence-only |
| A5 | Undo | `git checkout .` reverts ALL changes, not just the last action |

---

## Appendix: File Index

| File | Purpose |
|---|---|
| `bagel/config/__init__.py` | Re-exports BagelConfig, load_config |
| `bagel/config/loader.py` | Config schema (6 sections), YAML loader |
| `bagel/config/profiles.py` | Agent profiles + capability sets |
| `bagel/cli/main.py` | Typer CLI entry point, all subcommands |
| `bagel/cli/chat/repl.py` | REPLChatApp -- interactive loop, task dispatch |
| `bagel/cli/chat/commands.py` | SlashCommandRegistry, 28 commands |
| `bagel/cli/chat/permissions.py` | PermissionManager, PermissionMode, default rules |
| `bagel/cli/chat/session.py` | Session model, SessionStore (JSON files) |
| `bagel/cli/chat/trust.py` | TrustDomain, TrustRule, shadow-based policy |
| `bagel/repo/workspace.py` | WorkspaceManager, Workspace dataclass |
| `bagel/repo/edit_engine.py` | StructuredEditEngine (replace_text, replace_line_range) |
| `bagel/repo/repo_map.py` | RepoMapper, FileInfo, SymbolInfo |
| `bagel/repo/search.py` | RepoSearch (grep, symbol_search, open_file) |
| `bagel/repo/static_analysis.py` | StaticAnalyzer, necessity extraction |
| `bagel/repo/test_discovery.py` | TestDiscovery (targeted/regression commands) |
| `bagel/sandbox/command_runner.py` | LocalSandbox, command validation, env isolation |
| `bagel/aci/tool_base.py` | Tool ABC, ToolResult, validate_path_in_workspace |
| `bagel/models/gateway.py` | ModelGateway, providers, structured output, cost ledger |
| `bagel/runtime.py` | BagelRuntime -- inner loop (task execution) |
| `bagel/genesis/runtime.py` | GenesisRuntime -- outer loop (mission orchestration) |
| `bagel/genesis/mpd.py` | MasterProgressDocument, to_system_prompt() |
| `bagel/schemas/base.py` | StrictBaseModel, EventType, EventRecord, utilities |
