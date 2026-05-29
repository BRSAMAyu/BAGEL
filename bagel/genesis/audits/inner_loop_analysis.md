# BAGEL Inner-Loop Runtime Analysis

## 1. End-to-End Execution Flow: CodingTask to TaskResult

### 1.1 High-Level Pipeline

```
CodingTask
  --> run_task()
    --> [Phase 0: Initialization & Belief Proposal]
    --> [Phase 1: Initial Test Run]
    --> [Phase 2..N: Iteration Loop]
        --> attribution_cycle()
          --> shadow graph projection
          --> audit (primary +/- adversarial)
          --> evidence matrix build
          --> arbiter decision
          --> probe execution (conditional)
          --> safe revision check
        --> _retry_repair()
          --> ToolAugmentedExecutor.propose_repair_with_tools()
          --> patch apply + test run
    --> _finalize()
  --> TaskResult
```

### 1.2 Phase 0: Initialization (Lines 113-142 of runtime.py)

**Actions performed:**
1. Event recording: `TaskStarted`, `RepoPrepared`, `PromptRegistrySnapshot`
2. Workspace preparation: copy repo, detect metadata (language, framework), detect install command
3. FIG graph initialization
4. Belief proposal: `executor.propose_initial_belief(task, fig)` -- the primary belief
5. Context belief proposal: `executor.propose_context_beliefs(task)` -- environment/dependency/speculative beliefs
6. Belief validation event

**LLM calls in Phase 0:**
- `ModelBackedExecutor.propose_initial_belief()`: 1 LLM call (if model-enabled), structured output -> `BeliefCommit`
- `propose_context_beliefs()`: **always deterministic** (falls through to `DeterministicExecutor`), no LLM call

**Prompt structure for initial belief:**
- System: `EXECUTOR_SYSTEM` ("You are the Executor inside BAGEL-Coder...")
- User msg 1: JSON containing task, contract, field_constraints, allowed_values, minimal_valid_shape
- User msg 2: FIG context (active beliefs) if any, or "No additional fig_context."

### 1.3 Phase 1: Initial Test Run (Lines 145-164)

**Actions performed:**
1. Propose test action (deterministic, no LLM)
2. Materialize action fingerprint via `StaticAnalyzer`
3. Backfill belief identity (upgrade provisional -> confirmed/mismatch)
4. Execute action: `sandbox.run_tests()` -- no LLM
5. If passed: immediate success, mark all beliefs survived, finalize

**LLM calls in Phase 1:**
- Zero LLM calls. The test action is a deterministic wrapper around `task.test_command`.

### 1.4 Phase 2..N: Iteration Loop (Lines 167-292)

This is the core loop. Each iteration performs:

#### 1.4.1 Pre-iteration Checks

- `valid_while_structured` constraint enforcement: if a target file is deleted, stale the belief
- Budget checks: wall clock, token budget, tool call count
- Event: `IterationStarted`

#### 1.4.2 Attribution Cycle (`attribution_cycle()`, Lines 393-550)

**Sub-steps per iteration:**

1. **Freeze graph snapshot** -- no LLM
2. **Extract omitted necessity candidates** via `StaticAnalyzer.extract_necessity()` -- no LLM
3. **Compute patch diff** -- no LLM
4. **Project shadow graph** (`ShadowGraphProjector.project()`) -- no LLM, graph projection
5. **Primary audit** (`PrimaryAuditor.audit()`) -- **deterministic**, no LLM
6. **Conditional adversarial audit** (`AdversarialAuditor.challenge_attribution()`) -- **deterministic**, no LLM
   - Trigger conditions: high entropy, repeated failure, hub belief challenged, final delivery, auditor conflict
7. **Build evidence matrix** (`EvidenceMatrixBuilder.build()`) -- no LLM, rule-based classification
8. **Merge auditor cells** into matrix -- no LLM
9. **Arbiter decision** (`Arbiter.decide()`) -- no LLM, scoring function + softmax + entropy threshold
10. **Probe execution** (conditional on decision):
    - `ProbeEngine.propose_from_decision()` -- no LLM (generates probes from decision)
    - `ProbeSanityChecker.check()` -- no LLM
    - `sandbox.run_tests()` for each probe -- no LLM
    - Volatility detection: re-run probes to detect flaky signals
11. **Safe revision check** (`SafeRevisionChecker.check_safe_revision()`) -- no LLM
12. **Belief state transitions** based on arbiter decision -- no LLM

**LLM calls in attribution_cycle:**
- **Zero LLM calls.** The entire attribution cycle is deterministic/rule-based.

#### 1.4.3 Repair Execution (`_retry_repair()`, Lines 309-375)

This is where LLM calls happen during iterations.

1. **ToolAugmentedExecutor.propose_repair_with_tools()**:
   - Creates a `WorkingMemory` and `ToolAugmentedExecutor`
   - Enters a tool-use loop (up to `max_tool_calls=10`)
   - Each loop iteration = 1 LLM call to decide next step

   **Prompt structure per tool call:**
   - System: `"You are a tool-use coding executor inside BAGEL-Coder."`
   - User: JSON containing:
     - `task`: full CodingTask schema
     - `belief`: full BeliefCommit schema
     - `tools_available`: concatenated tool name + description strings
     - `history`: formatted WorkingMemory steps
     - `context`: phase-specific context from ContextManager
     - `instruction`: StepDecision schema instruction

   **Tool call loop:**
   ```
   for call_idx in range(max_tool_calls):
     LLM call -> StepDecision { thought, tool, args }
     if tool == "finish": return ActionProposal
     else: execute tool, record in WorkingMemory
   ```

   **Context compression:**
   - When `history_str > 200,000 chars` and >= 3 steps, compress early steps
   - Compression: LLM call to summarize early history (1 additional LLM call)
   - Fallback: truncate old outputs to 500 chars

2. **Patch application**: `sandbox.apply_patch()` -- no LLM
3. **Test execution**: `sandbox.run_tests()` -- no LLM
4. **Belief identity backfill**: `backfill_belief_identity()` -- no LLM

**Total LLM calls per iteration:**
- Tool-augmented repair: N calls (1 to 10 per repair attempt, typically 3-7)
- Optional context compression: 1 call (when history exceeds 200k chars)
- Total per iteration: **1-11 LLM calls**, average likely 4-6

### 1.5 Special Iteration Paths

#### `broader_retry` (Lines 237-261)
- Re-proposes initial belief: 1 LLM call (via `executor.propose_initial_belief`)
- Re-runs test action (deterministic)
- No repair attempted; resets to "fresh start"

#### `mark_stale` (Lines 263-278)
- Handles stale actions via shadow worktrees
- Then calls `_retry_repair()` -- same LLM cost as normal iteration

#### `stop_failure` (Lines 233-234)
- Immediate break, no more LLM calls

---

## 2. ACI Tool Layer

### 2.1 Tool Inventory

| Tool | Class | Category | Description |
|------|-------|----------|-------------|
| `view` | `ViewFileTool` | Navigation | Windowed file view (100 lines default), with line numbers |
| `search_dir` | `SearchDirTool` | Navigation | Text pattern search across workspace, returns filenames + match counts |
| `search_file` | `SearchFileTool` | Navigation | In-file text search, returns line numbers + truncated lines |
| `find_file` | `FindFileTool` | Navigation | Glob-based file finder |
| `str_replace` | `StrReplaceTool` | Editing | Exact string replace with syntax validation and auto-revert |
| `insert` | `InsertTool` | Editing | Insert lines after a specific line number, with syntax check |
| `run_tests` | `RunTestsTool` | Execution | Run pytest with traceback parsing |
| `run_command` | `RunCommandTool` | Execution | Sandboxed command execution (allowlisted executables) |
| `repo_map` | `RepoMapTool` | Repo Analysis | AST-based repo structure map (classes, signatures) |
| `get_deps` | `GetDepsTool` | Repo Analysis | Import dependency graph for a file |

### 2.2 Tool Definition Format

Tools follow an abstract base class pattern:

```python
class Tool(ABC):
    name: str          # unique identifier
    description: str   # natural language description for LLM

    def run(self, workspace: Path, args: dict[str, Any]) -> ToolResult
```

`ToolResult` contains:
- `success: bool` -- whether the operation succeeded
- `output: str` -- text output for the LLM
- `error: str | None` -- error message if failed
- `metadata: dict` -- structured data (e.g., exit codes, match locations)

### 2.3 Safety Features

- **Path traversal protection**: `validate_path_in_workspace()` resolves paths and checks they stay within workspace
- **Syntax validation**: `EditValidator` compiles Python files after edit; auto-reverts on failure
- **Executable allowlist**: `RunCommandTool` only allows pre-approved executables
- **Credential stripping**: `_build_safe_env()` removes AWS/GCP/Azure/API keys from subprocess env
- **Output truncation**: test output limited to 100 lines, command output to 500 lines
- **Backup files**: editing tools create `.bak` files before modification

### 2.4 How Tool Results Enter Context

Tool results flow into LLM context through `WorkingMemory`:

1. `ToolAugmentedExecutor` calls `tool.run(workspace, args)` -> `ToolResult`
2. Result recorded in `WorkingMemory.record_step(thought, tool, args, output, success)`
3. Next LLM call includes `memory.format_history_for_model()` which renders all steps as text:
   ```
   === Step 1 ===
   Thought: <reasoning>
   Tool Call: <tool_name>(<args>)
   Tool Exit Status: Success/Failure
   Tool Output:
   <output text>
   ```

---

## 3. FIG Store / Evidence Matrix / Arbiter

### 3.1 FIG Store (`fig_store.py`)

The **Fingerprint Identity Graph** is a `networkx.MultiDiGraph` with:

**Node types:** `belief`, `action`, `feedback`, `probe`, `attribution`, `evidence_matrix`, `arbiter_decision`, `artifact`, `condensed_survivor`, `failure_mode`

**Edge types:** `depends_on`, `supports`, `uses`, `contradicts`, `falsifies`, `invalidates`, `revises`, `stales`, `condensed_from`, `amortizes_to`, `generated`, `observed`, `explains`

**Key operations:**
- `active_beliefs()`: returns beliefs not retired/stale
- `selective_slice(context_budget_nodes=32)`: returns a budget-constrained subgraph with priority ordering (challenged > feedback > action > nominal > probe)
- `mark_stale_downstream(belief_id)`: marks all descendant actions as stale
- `downstream_actions(belief_id)`: returns all descendant actions

**Version tracking:** every mutation increments `fig.version`, used for event sourcing and snapshots.

### 3.2 Shadow Graph Projection (`shadow_projector.py`)

The `ShadowFingerprintGraph` is a projected view of the FIG augmented with:
- `omitted_belief_anchors`: necessity candidates not yet committed as beliefs
- `patch_diff_fingerprints`: SHA256 of the current diff
- AST and dataflow summaries
- The patch text itself

This is the auditor's data view.

### 3.3 Evidence Matrix (`evidence_matrix.py`)

The `EvidenceMatrix` has:
- `candidate_beliefs`: IDs of non-retired, non-stale beliefs
- `signals`: feedback IDs
- `cells`: list of `EvidenceCell(belief_id, signal_id, value, weight, rationale, auditor_id, signal_role)`

**Signal roles:** `core_contradiction` (+1), `survival` (-1), `tie_breaker`, `noise`, `irrelevant`

**Signal weight calculation:**
```python
weight = QUALITY_WEIGHT[signal_quality] * max(0, 1 - volatility_index)
```
- `valid_signal`: weight 1.0
- `noisy_signal`: weight 0.2
- `environment_error`/`insufficient_signal`: weight 0.0

**Classification logic (`_classify`):**
- Failed test + belief claim/target overlaps with error summary -> `core_contradiction`
- Failed test + no overlap -> `irrelevant`
- Passed test + overlap -> `survival`
- Passed test + no overlap -> `irrelevant`
- Other -> `noise`

**Entropy:** `compute_empirical_entropy()` uses Shannon entropy over the distribution of contradiction signals across beliefs.

### 3.4 Arbiter (`arbiter.py`)

**Decision logic:**

```
For each candidate belief:
  score = contradiction + weak_support + density_bonus - alpha_survival * survival

If max_auditor_conflict > tau_conflict:
  -> request_probe (tie-breaker)

If top_score < theta_low:
  -> request_probe (weak signal)

If entropy > threshold AND multiple candidates:
  -> trigger_heterogeneous_audit

If top_score >= theta_high:
  -> revise_belief

Else:
  -> broader_retry
```

### 3.5 Safe Revision (`safe_revision.py`)

Computes cascade risk for each target belief:
```
cascade_risk = affected_ratio * avg_coupling * (1 - verification_coverage)
```

Outcomes:
- All safe -> `safe_local_revision`
- Unsafe + lazy_stale_marking -> `lazy_stale_marking` (mark downstream actions stale)
- Unsafe + partial risk -> `expanded_revision`
- Unsafe + full risk -> `broader_retry` or `abort`

### 3.6 How These Affect Prompt Construction

The FIG store affects prompts in two places:

1. **`ModelBackedExecutor.propose_initial_belief()`**: Reads `fig.active_beliefs()` to avoid duplicating claims. Injects as `fig_context` in user message.

2. **`project_fig_slice_for_executor()`** (used in `propose_repair_action()`): Generates a structured text summary of the FIG with priority ordering:
   - Challenged beliefs (up to 5)
   - Beliefs supporting pending actions (up to 5)
   - Recent feedback (up to 3)
   - Attribution candidates (up to 5)
   - Recent actions (up to 5)
   - Other active beliefs
   - Survived beliefs (count only)

This slice is injected as `fig_context` in the repair prompt's volatile section.

---

## 4. Event Store

### 4.1 Architecture

SQLite-backed append-only event store with derived materialized views:

**Tables:**
- `events` (immutable source of truth): event_id, run_id, task_id, graph_version, event_type, payload_json, created_at, actor, model_id, prompt_hash, output_hash
- `nodes` (derived): node_id, run_id, task_id, graph_version, node_type, status, payload_json
- `edges` (derived): edge_id, run_id, task_id, graph_version, src_node_id, dst_node_id, edge_type, payload_json
- `artifacts` (derived): artifact_id, run_id, task_id, artifact_type, path, sha256
- `snapshots` (derived): snapshot_id, run_id, task_id, graph_version, serialized_graph_path, sha256

**Key invariant:** The `events` table is the source of truth. Nodes/edges can be rebuilt via `rebuild_from_events()`.

### 4.2 Event Types

**Required events (must be present for complete run):**
`TaskStarted`, `RepoPrepared`, `GraphInitialized`, `BeliefCommitted`, `BeliefValidated`, `ActionProposed`, `ActionExecuted`, `FeedbackReceived`, `SignalQualityLabeled`, `AttributionCycleStarted`, `ShadowGraphProjected`, `AuditRequested`, `AuditCompleted`, `EvidenceMatrixBuilt`, `ProbeProposed`, `ProbeSanityChecked`, `ProbeExecuted`, `ArbiterDecisionMade`, `BeliefRevised`, `BeliefRetired`, `BeliefStaled`, `ActionRegenerated`, `SafeRevisionChecked`, `TaskSucceeded`, `TaskFailed`, `FinalReportGenerated`

**Extension events:**
`ModelCallRecorded`, `IdentityMismatchAlert`, `ShadowWorkspaceCreated`, `StaleActionReactivated`, `RepoMetadataDetected`, `DependencyInstallDetected`, `BenchmarkStarted`, `BenchmarkFinished`, `BeliefSurvived`, `BudgetPartitionUpdated`, `BudgetExhausted`, `PromptRegistrySnapshot`, `TiebreakerProbeInconclusive`, `ModelCallRetried`, `IterationStarted`, `IterationEnded`, `ProbeResultReceived`, `AutomaticRollbackExecuted`

### 4.3 Event Generation Pattern

The runtime generates events via `_event()` helper, which:
1. Validates event type against registry
2. Serializes payload (supports pydantic models via `model_dump()`)
3. Appends to SQLite with current graph version

Typical event density per iteration: 15-25 events.

---

## 5. LLM Call Accounting

### 5.1 Complete LLM Call Map Per Task Lifecycle

| Phase | LLM Call | Trigger | Prompt Size Estimate |
|-------|----------|---------|---------------------|
| Phase 0 | `propose_initial_belief` | Always | ~2-4k tokens (task schema + constraints + fig context) |
| Phase 0 | `propose_context_beliefs` | Never (deterministic) | 0 |
| Phase 1 | Test action | Never (deterministic) | 0 |
| Iteration N | Tool-use loop (3-10 calls) | `revise_belief` or `mark_stale` | ~3-8k tokens each (task + belief + history + context) |
| Iteration N | Context compression | History >200k chars | ~5-15k tokens (summarization prompt) |
| Iteration N | `broader_retry` re-proposal | Arbiter decision | ~2-4k tokens |
| Attribution | All audit/arbiter/probe | Never (all deterministic) | 0 |
| Finalize | Report generation | Always | 0 (deterministic string assembly) |

### 5.2 Typical LLM Call Count

**Best case (first-pass success):** 1 LLM call
**Typical failure-repair cycle (3 iterations):** 1 + (4-6 * 3) = 13-19 LLM calls
**Worst case (max iterations, full tool budget):** 1 + (11 * N) LLM calls

### 5.3 Token Budget

`TokenBudgetPartition` splits tokens into:
- **Executor budget** (70% default): for belief proposal and repair tool-use
- **Meta budget** (30% default): for auditor/probe/summarizer/report_writer roles

The meta budget is tracked but currently no LLM calls are made by auditors/probes (all deterministic). This means the meta budget is effectively unused in the current implementation.

---

## 6. Context Accumulation and Compression

### 6.1 Context Manager (`context_manager.py`)

Manages phase-specific context with hard token limits:
- `localization` phase: 3000 chars
- `belief_proposal` phase: 2000 chars
- `patch_generation` phase: 4000 chars
- `verification` phase: 2000 chars

Maintains:
- `file_cache`: file path -> content (populated by `view` tool calls)
- `findings`: deduplicated text findings
- `error_history`: last 5 error summaries (older ones dropped)

### 6.2 Working Memory (`working_memory.py`)

Tracks tool-use steps within a single repair turn:
- Steps recorded as `{thought, tool, args, output, success}`
- Rendered via `format_history_for_model()`: full text dump of all steps

### 6.3 Compression in Tool-Augmented Executor

When `history_str > 200,000 chars` and >= 3 steps:
1. Extract early steps (all but last 2)
2. LLM call to summarize early history
3. Replace early steps with single "history_summary" step
4. Fallback: truncate old step outputs to 500 chars

**Weakness:** The 200k char threshold is in characters, not tokens. For a ~4 char/token ratio, this means compression triggers at ~50k tokens of tool history alone, which is very large.

### 6.4 FIG Slice for Executor

`project_fig_slice_for_executor()` generates a prioritized text summary:
- Up to 15 beliefs, 10 actions, 5 feedback nodes
- Structured text format with section headers
- Estimated ~2-4k tokens

---

## 7. Error Recovery Paths

### 7.1 Model Call Failures

1. **Schema validation failure:** `ModelGateway.complete_structured()` retries up to `max_retries` times, injecting the validation error as a correction prompt
2. **Provider unavailability:** `ModelBackedExecutor` falls back to `DeterministicExecutor` when `allow_deterministic_fallback=True`
3. **Tool execution error in repair loop:** Falls back to deterministic repair via `self.fallback.propose_repair_action()`
4. **Max tool calls exhausted:** Falls back to deterministic repair or returns empty patch

### 7.2 Patch Application Failures

1. `sandbox.apply_patch()` returns non-zero exit code
2. Runtime creates a `FeedbackNode` with `result="error"` and the stderr
3. This feeds into the next attribution cycle as a regular feedback signal
4. No automatic retry; the arbiter decides the next action

### 7.3 Test Flakiness

1. **Probe volatility detection:** Re-executes probes `volatility_reexecutions` times
2. If results flip across re-executions, marks as `noisy_signal`
3. Noisy signals get weight 0.2 (vs 1.0 for valid)
4. Inconclusive tiebreaker probes transition targeted beliefs to `noise_disturbance` state

### 7.4 Safe Revision Rollback

1. When `SafeRevisionChecker` detects unsafe cascade risk AND `lazy_stale_marking` is enabled
2. Runtime restores workspace to last known-good checkpoint
3. Event: `AutomaticRollbackExecuted`
4. Continues iteration with fresh state

### 7.5 KeyboardInterrupt

Caught at top level, triggers `GracefulShutdownTriggered` event, finalizes as failure with partial metrics.

---

## 8. Token Waste and Optimization Opportunities

### 8.1 Token Waste Sources

**W1: Full task schema in every tool-use call**
Each of the 3-10 tool-use LLM calls within `_retry_repair()` includes the full `task.model_dump()` JSON. For a task with metadata, this can be 500-2000 tokens repeated 3-10 times per iteration. **Estimated waste: 1.5-18k tokens/iteration.**

**W2: Full belief schema in every tool-use call**
Similarly, the full `belief.model_dump()` is included in every tool-use call. This is mostly static across a repair turn. **Estimated waste: 1-5k tokens/iteration.**

**W3: Context Manager is separate from WorkingMemory**
`ContextManager.get_context_for_model("patch_generation")` and `WorkingMemory.format_history_for_model()` are separate systems. The context manager's findings and file cache may duplicate information already present in tool history. **Overlap waste: 500-2000 tokens/iteration.**

**W4: Unused meta budget**
The `TokenBudgetPartition` reserves 30% of tokens for meta roles (auditors, probes, summarizer, report_writer), but none of these currently make LLM calls. This means only 70% of the token budget is usable. **Waste: 30% of total budget.**

**W5: No compression of stable prompt sections**
The "stable_prompt" in `ModelBackedExecutor` (contract, field_constraints, allowed_values, minimal_valid_shape) is ~1-2k tokens sent identically in every call. Could be cached via prompt caching or moved to a shared system prompt prefix.

**W6: FIG slice includes low-value beliefs**
`project_fig_slice_for_executor()` includes "other active beliefs" and "survived beliefs" (count only) which add ~200-500 tokens of marginal value for the repair executor.

**W7: Event recording overhead**
`_event()` is called ~20-30 times per iteration, each calling SQLite. While not a token cost, this adds wall-clock latency.

### 8.2 Optimization Recommendations

**O1: Separate task context from tool-use loop**
Inject `task` and `belief` as a single system/user message prefix that can be prompt-cached, rather than re-serializing in every tool-use call. Estimated savings: 3-15k tokens/iteration.

**O2: Merge ContextManager into WorkingMemory**
Unify findings, file cache, and error history into a single context object with a unified token budget. Deduplicate against tool history. Estimated savings: 500-2000 tokens/iteration.

**O3: Reduce meta budget fraction or make it adaptive**
Since meta roles currently make zero LLM calls, reduce `meta_budget_fraction` from 0.30 to 0.10, or make it adaptive based on actual meta-role usage. Immediate effective budget increase of ~20%.

**O4: Compress tool history more aggressively**
Current threshold is 200k chars (~50k tokens). Reduce to ~80k chars (~20k tokens) or trigger compression at a token count rather than character count. Consider proactive compression after 4 steps instead of waiting for size threshold.

**O5: Cache stable prompt sections**
Use Anthropic prompt caching (or equivalent) for the stable parts of the executor prompt (contract, field_constraints, allowed_values). These change rarely and could be cached as a system prompt prefix.

**O6: Skip full FIG slice for simple repairs**
When there are <3 active beliefs, skip `project_fig_slice_for_executor()` and just include the challenged belief directly. Reduces ~2-4k tokens to ~500 tokens for simple cases.

**O7: WorkingMemory format optimization**
Current format is verbose text. Switch to a more compact JSON representation:
```
Step 1: view(path=foo.py) -> Success [100 lines shown]
Step 2: str_replace(path=foo.py, old=..., new=...) -> Success [diff applied]
```
Estimated savings: 30-50% of history token cost.

---

## 9. Complete LLM Call Trace: Typical 3-Iteration Run

```
LLM Call #1:  propose_initial_belief
  System: EXECUTOR_SYSTEM
  User 1: {task, contract, field_constraints, allowed_values, minimal_valid_shape}
  User 2: {fig_context or "No additional fig_context."}
  Output: BeliefCommit JSON

[Phase 1: deterministic test run -> fails]

--- Iteration 1 ---
[Attribution cycle: all deterministic, 0 LLM calls]
Decision: revise_belief

LLM Call #2:  tool-use step 1 (view)
  System: "You are a tool-use coding executor..."
  User: {task, belief, tools_available, history="No steps yet", context, instruction}
  Output: StepDecision{tool="view", args={path: "src/foo.py"}}

LLM Call #3:  tool-use step 2 (search_file)
  System: same
  User: {task, belief, tools_available, history=<step 1 output>, context, instruction}
  Output: StepDecision{tool="search_file", args={path: "src/foo.py", pattern: "broadcast"}}

LLM Call #4:  tool-use step 3 (view)
  System: same
  User: {task, belief, tools_available, history=<steps 1-2>, context, instruction}
  Output: StepDecision{tool="view", args={path: "src/foo.py", start_line: 42, end_line: 80}}

LLM Call #5:  tool-use step 4 (str_replace)
  System: same
  User: {task, belief, tools_available, history=<steps 1-3>, context, instruction}
  Output: StepDecision{tool="str_replace", args={path: "src/foo.py", old_str: ..., new_str: ...}}

LLM Call #6:  tool-use step 5 (run_tests)
  System: same
  User: {task, belief, tools_available, history=<steps 1-4>, context, instruction}
  Output: StepDecision{tool="run_tests", args={test_file: "tests/test_foo.py"}}

LLM Call #7:  tool-use step 6 (finish)
  System: same
  User: {task, belief, tools_available, history=<steps 1-5>, context, instruction}
  Output: StepDecision{tool="finish", args=ActionProposal{patch: "..."}}

[Sandbox: apply patch -> test -> fails]

--- Iteration 2 ---
[Attribution cycle: deterministic]
Decision: revise_belief

LLM Call #8-13:  Similar tool-use loop (6 calls)

[Sandbox: apply patch -> test -> fails]

--- Iteration 3 ---
[Attribution cycle: deterministic]
Decision: revise_belief

LLM Call #14-19:  Similar tool-use loop (6 calls)

[Sandbox: apply patch -> test -> passes]

Total: ~19 LLM calls, ~60-100k tokens consumed
```

---

## 10. Key Architectural Observations

### 10.1 Strengths

1. **Clean separation of concerns**: Attribution cycle is fully deterministic; LLM is only used for the creative repair step
2. **Comprehensive event sourcing**: Every state transition recorded, enabling full replay and debugging
3. **Belief lifecycle management**: Beliefs go through nominal -> challenged -> revised/survived/stale -> retired with clear semantics
4. **Safe revision cascade analysis**: Prevents uncontrolled propagation of changes through the belief graph
5. **Multi-auditor system**: Primary + adversarial auditors provide heterogeneous perspectives, though adversarial is deterministic

### 10.2 Architectural Concerns

1. **Two separate context systems**: `ContextManager` and `WorkingMemory` operate independently with no unified budget tracking
2. **No prompt caching**: Stable prompt sections are re-serialized on every LLM call
3. **Meta budget underutilized**: 30% of token budget reserved for roles that make zero LLM calls
4. **Compression threshold too high**: 200k chars triggers at ~50k tokens of tool history
5. **Deterministic auditors limit system capability**: The adversarial auditor uses only graph topology heuristics, not semantic understanding. This is intentional for cost control but limits the quality of alternative attributions.
6. **`propose_context_beliefs` bypasses LLM even when model-enabled**: Always falls through to deterministic executor, creating fixed environment assumptions
7. **Report generation is fully deterministic string assembly**: The report writer role exists in the prompt registry but is never called via LLM
