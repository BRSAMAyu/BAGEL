# BAGEL-Coder Wave 2-4 Detailed Execution Plan

> This document supplements the master roadmap `BAGEL-Coder 下一阶段实验与能力扩展路线 v1`
> with concrete, coding-agent-executable specifications for Waves 2, 3, and 4.
> Wave 1 (Mechanism Dev v2) is already defined in the master roadmap and is NOT repeated here.

---

## Table of Contents

1. [Wave 2: Mechanism Validation v1](#wave-2-mechanism-validation-v1)
2. [Wave 3: Public Benchmark Adapter Sprint](#wave-3-public-benchmark-adapter-sprint)
3. [Wave 4: Public Benchmark Runs](#wave-4-public-benchmark-runs)
4. [Cross-Wave Infrastructure: Shared Utilities](#cross-wave-infrastructure)
5. [Quality Gates Between Waves](#quality-gates-between-waves)
6. [File-Level Implementation Checklist](#file-level-implementation-checklist)

---

## Wave 2: Mechanism Validation v1

### 2.1 Purpose

Mechanism Dev v2 (Wave 1, 24 tasks) is used during development and auto-optimization. Validation v1 is an **independent, frozen** task set used ONLY to confirm that improvements observed on Dev v2 generalize. No auto-optimization is permitted on Validation v1.

### 2.2 Scale and Structure

- **60 tasks total**: 10 tasks per mechanism family
- **6 mechanism families** (same as Dev v2):
  1. `shape_broadcasting` — 10 tasks
  2. `dtype_promotion` — 10 tasks
  3. `api_contract` — 10 tasks
  4. `omitted_belief` — 10 tasks
  5. `hidden_regression` — 10 tasks
  6. `evidence_dilution` — 10 tasks

### 2.3 Task Independence Requirements

Every Validation task MUST differ from Dev v2 in at least 3 of the following 5 dimensions:

| Dimension | How to ensure independence |
|-----------|---------------------------|
| **Code structure** | Different function signatures, different variable names, different control flow shape |
| **Bug placement** | Fault must be in a different code position relative to entry point |
| **Edge case type** | Different concrete edge case (e.g., Dev uses `len==0`, Validation uses `nested empty list`) |
| **Downstream delay** | Error surfaces at a different depth in call chain |
| **Noise pattern** | Different irrelevant test count, different test names, different file organization |

No Validation task may copy more than 3 consecutive lines from any Dev v2 task's repo code.

### 2.4 Task Schema (Validation-specific fields)

Each task `task.json` must include ALL fields from Dev v2 PLUS these additional fields:

```json
{
  "task_id": "val_shape_broadcasting_001",
  "name": "Mechanism Validation v1: shape_broadcasting 001",
  "repo_path": "examples/validation_tasks/shape_broadcasting_001/repo",
  "test_command": "python -m pytest -q",
  "description": "...",
  "target_files": ["bagel_target.py"],
  "target_symbol": "bagel_target:target",
  "success_pattern": "passed",
  "metadata": {
    "split": "validation",
    "mechanism_suite": "mechanism_validation_v1",
    "mechanism_family": "shape_broadcasting",
    "mechanism_tags": ["shape_broadcasting", "validation", "frozen"],
    "expected_faulty_belief": "...",
    "expected_probe_type": "...",
    "safe_revision": true,
    "t_err_over_t": 0.6,
    "repair_patch": "...",
    "baseline_naive_patch": "...",
    "best_of_n_candidate_patches": ["...", "..."],
    "ablation_oracle_denied_for": ["..."],

    "validation_specific": {
      "independence_dimensions": ["code_structure", "bug_placement", "noise_pattern"],
      "dev_v2_nearest_neighbor": "shape_broadcasting_001",
      "dev_v2_similarity_score": 0.25,
      "ground_truth_fault_line": 7,
      "ground_truth_fault_type": "index_out_of_range",
      "expected_belief_type": "shape_invariant",
      "expected_recovery_iterations": 2,
      "difficulty_tier": 2
    },
    "controlled_mechanism_dev": false,
    "frozen": true
  }
}
```

### 2.5 Difficulty Tiers

Validation tasks are stratified into 3 difficulty tiers to ensure signal spread:

| Tier | Tasks | single_pass target | bagel_full target | Design rules |
|------|-------|--------------------|--------------------|-------------|
| Tier 1 (Easy) | 2 per family = 12 | 40-70% | 80-100% | Single bug location, clear error message, 1-2 edge cases |
| Tier 2 (Medium) | 4 per family = 24 | 20-50% | 70-90% | Multiple edge cases, delayed failure, 3-5 irrelevant tests |
| Tier 3 (Hard) | 4 per family = 24 | 5-30% | 50-80% | Multi-file, deeply delayed failure, 8+ irrelevant tests, regression trap |

### 2.6 Task Generation: Concrete Per-Family Specifications

#### 2.6.1 shape_broadcasting (10 tasks)

| Task ID | Scenario | Bug | Edge cases | Delay depth | Irrelevant tests |
|---------|----------|-----|-----------|-------------|-----------------|
| val_shape_broadcasting_001 | 2D matrix flatten to 1D while preserving empty rows | Flattening skips empty sub-lists | `[]`, `[[]]`, `[[1]]`, `[[1],[2,3]]` | 2 calls deep | 4 |
| val_shape_broadcasting_002 | Batch normalization assumes 2D input | `.mean(axis=1)` on 1D crashes | 1D input, 3D input, single-element batch | 1 call | 6 |
| val_shape_broadcasting_003 | Padding function assumes uniform sub-list length | `zip(*batch)` truncates uneven | `[[1],[2,3]]`, `[[1,2,3],[]]`, all same length | 3 calls deep | 5 |
| val_shape_broadcasting_004 | Strided slice assumes step divides length | Slice with negative step on short list | Length 0, 1, step > length | 2 calls | 4 |
| val_shape_broadcasting_005 | Stack assumes all elements are same shape | `zip` silently truncates | Mixed shapes, empty, nested empty | 2 calls | 8 |
| val_shape_broadcasting_006 | Transpose assumes square matrix | Swap axes on non-square | 1xN, Nx1, 0xN | 1 call | 5 |
| val_shape_broadcasting_007 | Cumulative sum assumes non-negative integers for bucket logic | Integer overflow / negative wrap | Negative values, large values, single value | 2 calls | 3 |
| val_shape_broadcasting_008 | Chunking assumes chunk_size divides total | Last chunk dropped | Prime length, length=1, length=chunk_size | 1 call | 7 |
| val_shape_broadcasting_009 | Group-by assumes all keys present | Missing key returns None instead of empty list | Missing key, duplicate key, empty input | 3 calls | 5 |
| val_shape_broadcasting_010 | Interleave assumes equal-length sequences | Unequal lengths silently drop tail | Unequal lengths, empty, single element | 2 calls | 6 |

#### 2.6.2 dtype_promotion (10 tasks)

| Task ID | Scenario | Hidden dtype bug | Affected dtypes | Delay |
|---------|----------|-----------------|----------------|-------|
| val_dtype_promotion_001 | Division of integers loses precision | `//` instead of `/` | int, bool | 2 calls |
| val_dtype_promotion_002 | Comparison with float sentinel fails for int | `== 0.0` misses `0` | int, float | 1 call |
| val_dtype_promotion_003 | Accumulator initialized as int can't hold float sum | `total = 0` then adds floats | int→float overflow | 3 calls |
| val_dtype_promotion_004 | Boolean indexing returns int instead of bool | `int(True)` used as index | bool | 2 calls |
| val_dtype_promotion_005 | String-to-number conversion assumes int but gets float | `int(x)` fails on `"1.5"` | str, float | 1 call |
| val_dtype_promotion_006 | Bitwise operation on signed integer boundary | `<< 31` overflow | int32 boundary | 2 calls |
| val_dtype_promotion_007 | JSON serialization loses type info on numpy types | `json.dumps(np.int64)` fails | numpy types | 3 calls |
| val_dtype_promotion_008 | Mixed-type dict keys cause silent lookup failure | `d[1]` vs `d[1.0]` in strict mode | int/float dict key | 2 calls |
| val_dtype_promotion_009 | Floor division rounding differs for negative numbers | `-7 // 2` = -4 not -3 | negative integers | 1 call |
| val_dtype_promotion_010 | Type coercion in list comprehension changes semantics | `[float(x) for x in range(n)]` loses precision | float64 precision | 2 calls |

#### 2.6.3 api_contract (10 tasks)

| Task ID | Scenario | API mismatch | Downstream effect |
|---------|----------|-------------|-------------------|
| val_api_contract_001 | Function returns list but caller expects generator | Indexing on generator fails | TypeError 2 levels down |
| val_api_contract_002 | Callback receives keyword args but handler expects positional | TypeError on keyword-only | 3 levels deep |
| val_api_contract_003 | Config dict uses hyphen-keys but code accesses underscore-keys | KeyError silently returns default | Wrong behavior, no crash |
| val_api_contract_004 | Serializer returns bytes but deserializer expects str | Decode error in consumer | 2 levels deep |
| val_api_contract_005 | Pagination returns `None` for empty but caller checks `[]` | Infinite loop | Runtime hang |
| val_api_contract_006 | Error raised is Exception subclass but catch block catches base | Exception propagates past handler | 1 level past catch |
| val_api_contract_007 | Function signature changed: optional arg moved | Keyword arg silently wrong | Wrong output, no crash |
| val_api_contract_008 | Version string comparison uses str comparison | `"2.10" < "2.9"` is True | Wrong branch taken |
| val_api_contract_009 | Async function returns coroutine instead of result | Coroutine used as value | AttributeError |
| val_api_contract_010 | Nested config update mutates shared default dict | Side effect across calls | Intermittent failure |

#### 2.6.4 omitted_belief (10 tasks)

| Task ID | Hidden assumption | How it manifests | Probe needed |
|---------|-------------------|-----------------|-------------|
| val_omitted_belief_001 | Assumes input list is sorted | Binary search fails on unsorted | Sortedness probe |
| val_omitted_belief_002 | Assumes filesystem paths are absolute | Relative path join produces wrong path | Path format probe |
| val_omitted_belief_003 | Assumes dict iteration order is insertion order (Python 3.7+) | Works on CPython, fails conceptually | Order-dependency probe |
| val_omitted_belief_004 | Assumes thread safety of shared list | Concurrent append corrupts data | Concurrency probe |
| val_omitted_belief_005 | Assumes env variable is set | Missing env causes default to be None | Environment probe |
| val_omitted_belief_006 | Assumes input encoding is UTF-8 | Latin-1 characters produce mojibake | Encoding probe |
| val_omitted_belief_007 | Assumes all elements have `.id` attribute | Dict input causes AttributeError | Type-structure probe |
| val_omitted_belief_008 | assumes recursion depth < 1000 | Stack overflow on deep input | Depth probe |
| val_omitted_belief_009 | Assumes time.now() is monotonic | Clock skew causes wrong ordering | Temporal probe |
| val_omitted_belief_010 | Assumes hash consistency across runs | `hash()` randomized in Python 3.3+ | Hash stability probe |

#### 2.6.5 hidden_regression (10 tasks)

| Task ID | Naive fix | Regression trap | Safe fix |
|---------|-----------|-----------------|----------|
| val_hidden_regression_001 | Add `if not x: return []` | Breaks when x is falsy but valid (e.g., `0`, `""`) | Type-aware guard |
| val_hidden_regression_002 | Replace `is` with `==` for comparison | Breaks cached singleton patterns | Use `is` for singletons, `==` for values |
| val_hidden_regression_003 | Catch all exceptions broadly | Swallows KeyboardInterrupt, SystemExit | Catch specific exceptions |
| val_hidden_regression_004 | Change default mutuable arg to `[]` | Shared mutable default across calls | Use `None` + create inside |
| val_hidden_regression_005 | Sort in place for efficiency | Caller holding reference sees mutated order | Return new sorted list |
| val_hidden_regression_006 | Early return on first match | Misses duplicate matches that should be counted | Continue after first match |
| val_hidden_regression_007 | Use `dict.get(key, [])` for default | Returns same list object on every miss | Use `dict.get(key)` + conditional create |
| val_hidden_regression_008 | Remove assertion for performance | Removes input validation that catches upstream bug | Convert to explicit check |
| val_hidden_regression_009 | Change list comprehension to generator | Downstream code calls `.append()` on it | Keep as list or wrap in `list()` |
| val_hidden_regression_010 | Flatten nested list with `sum(lists, [])` | O(n^2) performance on large input | Use `itertools.chain` |

#### 2.6.6 evidence_dilution (10 tasks)

| Task ID | Core contradiction | Noise count | Dilution trap |
|---------|-------------------|-------------|---------------|
| val_evidence_dilution_001 | 1 failing shape test vs 15 passing string tests | 15 | Shape bug masked by string success |
| val_evidence_dilution_002 | 1 failing dtype test vs 12 passing logic tests | 12 | Type bug masked by logic success |
| val_evidence_dilution_003 | 1 failing API test vs 20 passing utility tests | 20 | API bug masked by utility success |
| val_evidence_dilution_004 | 1 failing boundary test vs 10 passing happy-path tests | 10 | Boundary bug masked |
| val_evidence_dilution_005 | 1 failing concurrency test vs 8 passing sequential tests | 8 | Race condition masked |
| val_evidence_dilution_006 | 1 failing encoding test vs 14 passing ASCII tests | 14 | Encoding bug masked |
| val_evidence_dilution_007 | 1 failing large-input test vs 6 passing small-input tests | 6 | Scalability bug masked |
| val_evidence_dilution_008 | 1 failing error-path test vs 18 passing success-path tests | 18 | Error handling masked |
| val_evidence_dilution_009 | 1 failing cross-platform test vs 9 passing Unix tests | 9 | Platform assumption masked |
| val_evidence_dilution_010 | 1 failing versioned test vs 11 passing current-version tests | 11 | Backward compat masked |

### 2.7 Validation Runner Configuration

Create `configs/mechanism_validation_v1.yaml`:

```yaml
suite_id: mechanism_validation_v1
description: >
  Frozen Validation-only mechanism benchmark with 60 tasks across six BAGEL
  mechanism families. This suite MUST NOT be used for auto-optimization.
  split=validation, auto_optimize=false enforced at runner level.

sources:
  - name: mechanism_validation_v1
    format: bagel_json
    path: ../examples/validation_v1_suite.json

agents:
  - name: bagel_full
    kind: bagel_full
    budget_iterations: 5
  - name: single_pass
    kind: single_pass
    budget_iterations: 1
  - name: react_style
    kind: react
    budget_iterations: 5
  - name: reflexion_style
    kind: reflexion
    budget_iterations: 5
  - name: best_of_n_verifier
    kind: best_of_n_verifier
    budget_iterations: 5
    n: 3
  - name: bagel_no_fig
    kind: bagel_no_fig
    budget_iterations: 5
  - name: bagel_no_probe
    kind: bagel_no_probe
    budget_iterations: 5
  - name: bagel_no_safe_revision
    kind: bagel_no_safe_revision
    budget_iterations: 5
  - name: bagel_linear_evidence
    kind: bagel_linear_evidence
    budget_iterations: 5
  - name: bagel_no_omitted_belief
    kind: bagel_no_omitted_belief
    budget_iterations: 5
  - name: bagel_no_shadow_audit
    kind: bagel_no_shadow_audit
    budget_iterations: 5

output: runs/mechanism_validation_v1_report.json

# CRITICAL: enforce these at runner level
enforce:
  split: validation
  auto_optimize: false
  repeat_runs: 3
  seed: 42
```

### 2.8 Statistical Methodology for Validation v1

#### 2.8.1 Repeat Runs

Each (task, agent) pair is run **3 times** with different seeds. Report:
- Mean success rate per agent
- Standard deviation
- 95% bootstrap confidence interval (1000 resamples)

#### 2.8.2 Paired Comparison

For each task, compute win/loss/tie between `bagel_full` and each baseline:
- **Win**: bagel_full succeeds in fewer iterations than baseline
- **Tie**: both succeed in same iterations, or both fail
- **Loss**: baseline succeeds faster or bagel_full fails while baseline succeeds

Report aggregated win/loss/tie counts with McNemar's test p-values.

#### 2.8.3 Required Outputs

```
runs/mechanism_validation_v1/
  per_task_results/
    val_shape_broadcasting_001/
      bagel_full_run_0.json
      bagel_full_run_1.json
      bagel_full_run_2.json
      single_pass_run_0.json
      ...
  aggregate/
    success_rate_by_agent.json
    cost_to_success_by_agent.json
    recovery_rate_by_agent.json
    paired_comparisons.json
    bootstrap_ci.json
  reports/
    validation_v1_report.md
    validation_v1_report.json
    mechanism_contribution_table.md
    ablation_heatmap.json
```

#### 2.8.4 Acceptance Criteria for Wave 2

The validation run is **acceptable** if:

1. **Discrimination**: At least 3 ablation agents have statistically significantly lower success rate than `bagel_full` (p < 0.05, McNemar's test)
2. **No ceiling**: `single_pass` success rate < 75% (otherwise tasks are still too easy)
3. **No floor**: `bagel_full` success rate > 40% (otherwise tasks are too hard)
4. **Recovery signal**: `bagel_full` recovery_after_first_failure > best baseline's recovery by at least 10 percentage points
5. **Cost efficiency**: `bagel_full` cost_to_success < `best_of_n` cost_to_success when both succeed

If criteria are not met, DO NOT tune on Validation. Go back to Wave 1, adjust difficulty, and regenerate.

---

## Wave 3: Public Benchmark Adapter Sprint

### 3.1 Purpose

Build the agent infrastructure layer required to run public benchmarks (SWE-bench, Terminal-Bench, etc.). This layer is the `bagel_coder_infra` profile — it adds repo navigation, search, editing, and test tools ON TOP of the core BAGEL mechanisms.

**Critical principle**: All infrastructure built here must be available to baselines too, to maintain experimental fairness.

### 3.2 Architecture Overview

```
bagel/
  adapters/                     # NEW: benchmark adapter layer
    __init__.py
    base_adapter.py             # Abstract adapter interface
    swebench_adapter.py         # SWE-bench input/output
    terminal_bench_adapter.py   # Terminal-Bench format
    aider_polyglot_adapter.py   # Aider Polyglot format
    adapter_registry.py         # Registry + auto-discovery

  tools/                        # NEW: agent tool layer
    __init__.py
    tool_base.py                # Tool protocol + ToolResult
    file_tools.py               # read_file, write_file, list_directory
    search_tools.py             # grep, symbol_search, file_search
    edit_tools.py               # apply_patch, replace_text, insert_lines
    test_tools.py               # run_tests, discover_tests, parse_traceback
    repo_tools.py               # build_repo_map, get_symbols, track_changes
    shell_tools.py              # run_command (with safety checks)

  memory/                       # NEW: working memory for within-task context
    __init__.py
    working_memory.py           # Short-term scratchpad
    trace_recorder.py           # Records tool calls, findings, failures

  planning/                     # NEW: task decomposition
    __init__.py
    planner.py                  # Issue → subtask decomposition
    task_graph.py               # Dependency-aware subtask DAG
```

### 3.3 Detailed Specifications: `bagel/tools/`

#### 3.3.1 `tool_base.py`

```python
class ToolResult(BaseModel):
    success: bool
    output: str
    error: str | None = None
    metadata: dict[str, Any] = {}

class Tool(Protocol):
    name: str
    description: str  # For model prompt injection

    def run(self, workspace: Path, args: dict[str, Any]) -> ToolResult: ...
```

Every tool must:
- Accept `workspace: Path` as root (never operate outside it)
- Return `ToolResult` with structured metadata
- Log the invocation to the event store
- Respect budget limits (checked by caller)

#### 3.3.2 `file_tools.py` — 4 tools

| Tool | Args | Description |
|------|------|-------------|
| `read_file` | `path: str, start?: int, end?: int` | Read file lines, with line numbers |
| `write_file` | `path: str, content: str` | Create or overwrite file |
| `list_directory` | `path: str, recursive?: bool` | List files/dirs, with sizes |
| `get_file_info` | `path: str` | Size, modification time, language |

**Safety**: `read_file` and `write_file` must reject paths outside workspace. No symlinks out of workspace.

#### 3.3.3 `search_tools.py` — 5 tools

| Tool | Args | Description |
|------|------|-------------|
| `grep` | `pattern: str, file_pattern?: str, max_results?: int` | Regex search across files |
| `symbol_search` | `name: str, kind?: str` | Find function/class definitions by name |
| `find_references` | `symbol: str, file: str` | Find usages of a symbol (AST-based) |
| `file_search` | `glob_pattern: str` | Find files matching glob |
| `recent_changes` | `base_ref?: str` | Show git diff from base |

These wrap the existing `RepoSearch` class but add:
- ToolResult protocol compliance
- Invocation logging
- Result truncation (max 200 lines returned, with "truncated" flag)

#### 3.3.4 `edit_tools.py` — 4 tools

| Tool | Args | Description |
|------|------|-------------|
| `apply_patch` | `patch: str` | Apply unified diff patch |
| `replace_text` | `file: str, old: str, new: str` | String replacement in file |
| `replace_lines` | `file: str, start: int, end: int, new_lines: list[str]` | Line-range replacement |
| `validate_patch` | `patch: str, allowed_files: list[str]` | Validate patch syntax + scope |

**Critical**: `apply_patch` must:
1. Validate patch syntax before applying
2. Check that only allowed files are modified
3. Compute and record a diff checksum
4. Return the applied diff as output
5. Support dry-run mode (validate without applying)

#### 3.3.5 `test_tools.py` — 4 tools

| Tool | Args | Description |
|------|------|-------------|
| `discover_tests` | `target_files?: list[str]` | Find relevant test commands |
| `run_tests` | `command: str, timeout?: int, target?: str` | Execute tests and capture output |
| `parse_traceback` | `output: str` | Extract structured error info |
| `run_targeted` | `target_file: str, test_name?: str` | Run specific test file or test case |

`run_tests` wraps `LocalSandbox.run_command` with:
- Automatic timeout enforcement
- Output truncation (keep first 50 + last 100 lines)
- Traceback parsing into structured `{file, line, error_type, message}`

#### 3.3.6 `repo_tools.py` — 3 tools

| Tool | Args | Description |
|------|------|-------------|
| `build_repo_map` | `max_files?: int` | Build symbol index of repo |
| `get_symbol_context` | `file: str, symbol: str, context_lines?: int` | Get symbol definition with surrounding context |
| `track_changes` | `base_ref?: str` | List files modified since base |

#### 3.3.7 `shell_tools.py` — 1 tool

| Tool | Args | Description |
|------|------|-------------|
| `run_command` | `command: str, timeout?: int` | Execute shell command with safety checks |

Safety checks:
- Block `rm -rf /`, `sudo`, `curl | sh`, network commands
- Enforce resource limits from `ResourceLimits`
- Network isolation by default (override via flag)

### 3.4 Detailed Specifications: `bagel/memory/`

#### 3.4.1 `working_memory.py`

Short-term within-task scratchpad. Stores findings, hypotheses, and observations across iterations.

```python
class WorkingMemory:
    """Per-task working memory that persists across BAGEL iterations."""

    def __init__(self, max_entries: int = 100) -> None: ...

    def add(self, category: str, content: str, metadata: dict | None = None) -> str:
        """Add an entry. Returns entry_id."""
        ...

    def query(self, category: str | None = None, limit: int = 20) -> list[MemoryEntry]:
        """Query entries by category."""
        ...

    def search(self, query: str, limit: int = 10) -> list[MemoryEntry]:
        """Simple keyword search over entries."""
        ...

    def summarize(self, max_chars: int = 2000) -> str:
        """Condensed summary for context window injection."""
        ...

    def snapshot(self) -> dict:
        """Full state for event recording."""
        ...
```

Categories:
- `finding`: Discovered facts about the code
- `hypothesis`: Current beliefs about the bug
- `observation`: Test results, error messages
- `action_taken`: What was tried and what happened
- `file_state`: Key file contents at a point in time

**Maximum size**: 100 entries, auto-evicts oldest when full.
**Injected into**: Executor prompt (last 10 entries), Auditor context (relevant entries by category).

#### 3.4.2 `trace_recorder.py`

Records every tool invocation for replay and debugging:

```python
class TraceRecorder:
    def record_tool_call(self, tool: str, args: dict, result: ToolResult, latency_ms: int) -> None: ...
    def record_model_call(self, role: str, prompt_hash: str, output_hash: str, tokens: int) -> None: ...
    def get_summary(self) -> TraceSummary: ...
    def export(self) -> list[dict]: ...
```

### 3.5 Detailed Specifications: `bagel/planning/`

#### 3.5.1 `planner.py`

Decomposes an issue/task description into subtasks:

```python
class SubTask(BaseModel):
    id: str
    description: str
    phase: Literal["localize", "hypothesize", "implement", "verify"]
    depends_on: list[str] = []
    estimated_tools: list[str] = []
    status: Literal["pending", "in_progress", "done", "failed"] = "pending"

class TaskPlan(BaseModel):
    task_id: str
    subtasks: list[SubTask]
    current_phase: str = "localize"

class Planner:
    def plan(self, task: CodingTask, repo_map: RepoMap) -> TaskPlan:
        """Generate a phased execution plan."""
        ...
```

Default plan template:
1. **Localize**: `build_repo_map` → `grep` for error keywords → `read_file` suspects
2. **Hypothesize**: Analyze code → form initial belief
3. **Implement**: `apply_patch` or `replace_text`
4. **Verify**: `run_tests` → `parse_traceback` if failure → loop

The planner is **shared infrastructure** — all baselines get the same plan. BAGEL's advantage comes from belief attribution within each phase, not from better planning.

### 3.6 Detailed Specifications: `bagel/adapters/`

#### 3.6.1 `base_adapter.py`

```python
class BenchmarkAdapter(Protocol):
    adapter_name: str

    def load_tasks(self, source: Path, limit: int | None = None) -> list[CodingTask]: ...
    def setup_workspace(self, task: CodingTask, workspace: Path) -> Path: ...
    def extract_result(self, workspace: Path, task: CodingTask) -> TaskEvaluation: ...
    def format_report(self, results: list[TaskEvaluation]) -> str: ...

class TaskEvaluation(BaseModel):
    task_id: str
    resolved: bool
    patch_applied: bool
    tests_pass: bool
    cost_usd: float
    wall_seconds: float
    iterations: int
    error: str | None = None
```

#### 3.6.2 `swebench_adapter.py`

SWE-bench specific:

```python
class SWEBenchAdapter:
    adapter_name = "swebench"

    def load_tasks(self, source: Path, limit: int | None = None) -> list[CodingTask]:
        """
        Load from JSONL with fields:
        instance_id, repo, base_commit, problem_statement,
        hints_text, created_at, version, test_patch,
        PASS_TO_PASS, FAIL_TO_PASS
        """
        ...

    def setup_workspace(self, task: CodingTask, workspace: Path) -> Path:
        """
        1. Clone repo at base_commit
        2. Apply test_patch if present
        3. Install dependencies
        4. Return workspace path
        """
        ...

    def extract_result(self, workspace: Path, task: CodingTask) -> TaskEvaluation:
        """
        1. Extract generated patch from workspace
        2. Run FAIL_TO_PASS tests
        3. Run PASS_TO_PASS tests (regression check)
        4. Score: resolved = all FAIL_TO_PASS pass AND all PASS_TO_PASS pass
        """
        ...
```

**Key implementation details**:
- Repo cloning: use `git clone --depth 1` at specific commit
- Dependency installation: detect package manager, install in isolated env
- Test execution: run FAIL_TO_PASS first (fast fail), then PASS_TO_PASS
- Timeout per test: 60 seconds default

#### 3.6.3 `terminal_bench_adapter.py`

Terminal-Bench specific:

```python
class TerminalBenchAdapter:
    adapter_name = "terminal_bench"

    def load_tasks(self, source: Path, limit: int | None = None) -> list[CodingTask]:
        """
        Load from JSONL with fields:
        task_id, description, setup_commands, evaluation_commands,
        success_criteria, working_directory, timeout_seconds
        """
        ...

    def setup_workspace(self, task: CodingTask, workspace: Path) -> Path:
        """
        1. Create workspace from template
        2. Run setup_commands
        3. Return workspace path
        """
        ...

    def extract_result(self, workspace: Path, task: CodingTask) -> TaskEvaluation:
        """
        1. Run evaluation_commands in workspace
        2. Check success_criteria (exit code, output pattern, file existence)
        3. Score: resolved = all criteria met
        """
        ...
```

#### 3.6.4 `aider_polyglot_adapter.py`

```python
class AiderPolyglotAdapter:
    adapter_name = "aider_polyglot"

    def load_tasks(self, source: Path, limit: int | None = None) -> list[CodingTask]:
        """Load from JSON format with: task_id, language, code, test, instructions."""
        ...

    def setup_workspace(self, task: CodingTask, workspace: Path) -> Path:
        """Create minimal workspace with source file and test file."""
        ...

    def extract_result(self, workspace: Path, task: CodingTask) -> TaskEvaluation:
        """Run language-specific test command and check pass/fail."""
        ...
```

### 3.7 Tool Integration into Runtime

Modify `bagel/runtime.py` to support tool-augmented execution:

```python
class BagelRuntime:
    def __init__(self, config, *, tools: list[Tool] | None = None) -> None:
        ...
        self.tools = tools or []
        self.working_memory = WorkingMemory()
        self.trace_recorder = TraceRecorder()
        self.planner = Planner()

    def run_task_with_tools(self, task: CodingTask, workspace: Path) -> TaskResult:
        """Tool-augmented run that uses search/edit/test tools at each iteration."""
        ...
```

The tool-augmented loop:

```
for iteration in range(max_iterations):
    1. Plan: if first iteration, generate TaskPlan; else update plan
    2. Search: use grep/read_file to gather code context
    3. Propose belief: based on code context + test output
    4. Propose action: generate patch using edit tools
    5. Apply: use apply_patch tool
    6. Verify: use run_tests tool
    7. Record: update working_memory + trace_recorder
    8. Audit: run shadow audit (core BAGEL mechanism)
    9. Decide: arbiter decision
    10. Loop or terminate
```

### 3.8 Baseline Tool Fairness

**Rule**: All baselines that use `bagel_coder_infra` profile get access to the SAME tools with the SAME budget.

Implementation:
- `BaselineRunner` receives `tools: list[Tool]` parameter
- Each baseline gets its own `WorkingMemory` instance
- Tool call budgets are tracked per-run
- Baselines cannot access BAGEL-specific tools (FIG, probe engine, audit committee)

Tools that ONLY BAGEL gets (theory mechanisms):
- Belief precommit
- Shadow audit
- Probe engine
- Evidence matrix / arbiter
- Safe revision / cascade risk
- Counterfactual priming

Tools that ALL agents get (infrastructure):
- read_file, write_file, list_directory
- grep, symbol_search, find_references, file_search
- apply_patch, replace_text, replace_lines
- discover_tests, run_tests, parse_traceback
- build_repo_map, get_symbol_context

### 3.9 Wave 3 Acceptance Criteria

Wave 3 is complete when:

1. All tools in `bagel/tools/` are implemented and unit-tested
2. `WorkingMemory` and `TraceRecorder` are implemented and tested
3. `Planner` generates valid plans for 90%+ of mechanism tasks
4. `SWEBenchAdapter` can load, setup, and score at least 5 SWE-bench instances
5. `TerminalBenchAdapter` can handle basic terminal tasks
6. Tool-augmented runtime successfully runs mechanism tasks
7. All baselines can use tools (fairness verified)
8. Existing tests still pass (no regressions)
9. New test coverage > 80% for new code

---

## Wave 4: Public Benchmark Runs

### 4.1 Purpose

Run public benchmarks with frozen configuration to produce paper-ready results. Configuration is frozen after Wave 3 acceptance.

### 4.2 Phase 4A: SWE-bench Smoke (20 tasks)

#### 4.2.1 Task Selection

Select 20 tasks from SWE-bench Verified that satisfy:

| Criterion | Rule |
|-----------|------|
| Difficulty spread | 5 easy, 10 medium, 5 hard (based on existing solver pass rates) |
| Language | Python only (first round) |
| Repository diversity | At least 5 different repos |
| Test availability | All must have executable test patches |
| Dependency feasibility | Must install within 5 minutes on standard hardware |

#### 4.2.2 Run Configuration

```yaml
# configs/swebench_smoke.yaml
suite_id: swebench_smoke_20
description: "SWE-bench Verified 20-task smoke subset"

adapter: swebench
source: data/swebench_verified_20.jsonl

agents:
  - name: bagel_coder_infra
    kind: bagel_full
    profile: bagel_coder_infra
    budget_iterations: 10
    token_budget: 500000
    time_budget_minutes: 30
  - name: react_with_tools
    kind: react
    profile: bagel_coder_infra
    budget_iterations: 10
    token_budget: 500000
    time_budget_minutes: 30
  - name: best_of_3_with_tools
    kind: best_of_n_verifier
    profile: bagel_coder_infra
    budget_iterations: 10
    n: 3
    token_budget: 500000
    time_budget_minutes: 30

output: runs/swebench_smoke_report.json

enforce:
  same_base_tools: true
  same_model: true
  same_budget: true
  repeat_runs: 1  # Smoke: single run
```

#### 4.2.3 Smoke Run Checklist

Before declaring smoke run complete, verify:

- [ ] At least 15/20 tasks complete without runtime error
- [ ] No task exceeds time budget
- [ ] At least 1 task resolved by each agent
- [ ] Patch format is valid unified diff for all attempts
- [ ] Test execution produces clear pass/fail verdicts
- [ ] Cost tracking is accurate (spot-check 3 tasks)
- [ ] Tool traces are complete and parseable

If smoke fails, debug and fix infrastructure. Do NOT tune BAGEL mechanisms.

### 4.3 Phase 4B: SWE-bench Stratified (50 tasks)

#### 4.3.1 Task Selection

Expand to 50 tasks maintaining:
- 10 easy, 25 medium, 15 hard
- At least 10 different repos
- Include at least 3 tasks with multi-file patches
- Include at least 5 tasks requiring new dependency installation

#### 4.3.2 Run Configuration

```yaml
# configs/swebench_50.yaml
suite_id: swebench_stratified_50
description: "SWE-bench Verified 50-task stratified subset"

adapter: swebench
source: data/swebench_verified_50.jsonl

agents:
  - name: bagel_coder_infra
    kind: bagel_full
    profile: bagel_coder_infra
    budget_iterations: 15
    token_budget: 500000
    time_budget_minutes: 30
  - name: single_pass_with_tools
    kind: single_pass
    profile: bagel_coder_infra
    budget_iterations: 1
    token_budget: 500000
    time_budget_minutes: 30
  - name: react_with_tools
    kind: react
    profile: bagel_coder_infra
    budget_iterations: 15
    token_budget: 500000
    time_budget_minutes: 30
  - name: reflexion_with_tools
    kind: reflexion
    profile: bagel_coder_infra
    budget_iterations: 15
    token_budget: 500000
    time_budget_minutes: 30
  - name: best_of_3_with_tools
    kind: best_of_n_verifier
    profile: bagel_coder_infra
    budget_iterations: 15
    n: 3
    token_budget: 500000
    time_budget_minutes: 30

output: runs/swebench_50_report.json

enforce:
  same_base_tools: true
  same_model: true
  same_budget: true
  repeat_runs: 2
  seed: 42
```

#### 4.3.3 Analysis Outputs

Generate:
1. **Per-task results**: `runs/swebench_50/per_task/` — one JSON per (task, agent, run)
2. **Aggregate table**: success rate, cost, iterations by agent
3. **Paired comparison**: bagel_full vs each baseline, win/loss/tie
4. **Category analysis**: performance by difficulty tier, by repo, by patch complexity
5. **Failure analysis**: cluster unresolved tasks, attribute to infrastructure gap vs theory gap

### 4.4 Phase 4C: SWE-bench Validation (100 tasks)

Same structure as 4B but with 100 tasks. This is the pre-final checkpoint before full Verified run.

Additional analysis:
- Confidence intervals on success rate
- Power analysis: is 100 tasks enough to detect 5% difference?
- Correlation analysis: mechanism task performance vs SWE-bench performance

### 4.5 Phase 4D: Terminal-Bench Subset

#### 4.5.1 Task Selection

Select 20 Terminal-Bench tasks:
- 5 file manipulation tasks
- 5 multi-step shell tasks
- 5 data processing tasks
- 5 debugging/diagnosis tasks

#### 4.5.2 Required Capabilities

Terminal-Bench requires tools that SWE-bench doesn't:
- `shell_executor`: Execute arbitrary commands with state tracking
- `command_memory`: Remember previous command outputs
- `state_tracker`: Track file system state across commands
- `multi_step_planner`: Plan command sequences with dependencies

#### 4.5.3 Specific Implementation

Add to `bagel/tools/shell_tools.py`:

```python
class ShellExecutor:
    """Stateful shell executor for Terminal-Bench style tasks."""

    def __init__(self, workspace: Path, max_history: int = 50) -> None:
        self.workspace = workspace
        self.history: list[CommandRecord] = []
        self.env_vars: dict[str, str] = {}

    def execute(self, command: str, timeout: int = 60) -> CommandResult:
        """
        Execute command in workspace with:
        - Environment variable persistence
        - Working directory tracking
        - Output history recording
        - Safety validation
        """
        ...

    def get_history(self, last_n: int = 10) -> list[CommandRecord]:
        """Return recent command history for context injection."""
        ...

    def get_state_snapshot(self) -> dict:
        """Return current file system state summary."""
        ...
```

### 4.6 Phase 4E: Aider Polyglot Sanity (optional)

Purpose: Verify BAGEL doesn't sacrifice basic coding speed for its advanced mechanisms.

Run 20 Aider Polyglot tasks across:
- 5 Python
- 5 JavaScript
- 5 TypeScript
- 5 Other (Rust, Go, etc.)

**Expected outcome**: BAGEL should be within 10% of baseline success rate on these simple tasks, while showing advantage on harder tasks.

### 4.7 Phase 4F: Frozen Full Run

After all smoke/stratified runs are stable:

1. **Freeze configuration**: Git tag `eval-freeze-v1`
2. **Run full SWE-bench Verified** (500 tasks)
3. **Run SWE-bench Live** (if applicable)
4. **Run Terminal-Bench** (selected subset)
5. **Generate paper-ready tables**

#### 4.7.1 Paper-Ready Output Format

```markdown
## Table 1: SWE-bench Verified Results

| Agent | % Resolved | Avg Cost ($) | Avg Iterations | Recovery Rate |
|-------|-----------|-------------|----------------|---------------|
| BAGEL (full) | XX.X% | $X.XX | X.X | XX.X% |
| BAGEL (no FIG) | XX.X% | $X.XX | X.X | XX.X% |
| ReAct | XX.X% | $X.XX | X.X | XX.X% |
| Reflexion | XX.X% | $X.XX | X.X | XX.X% |
| Best-of-N | XX.X% | $X.XX | X.X | XX.X% |
| Single-pass | XX.X% | $X.XX | X.X | XX.X% |

## Table 2: Ablation Study (Mechanism Validation v1)

| Agent | Shape | Dtype | API | Omitted | Regression | Evidence | Overall |
|-------|-------|-------|-----|---------|------------|----------|---------|
| BAGEL (full) | ... | ... | ... | ... | ... | ... | ... |
| no FIG | ... | ... | ... | ... | ... | ... | ... |
| no probe | ... | ... | ... | ... | ... | ... | ... |
| no safe revision | ... | ... | ... | ... | ... | ... | ... |
| linear evidence | ... | ... | ... | ... | ... | ... | ... |
| no omitted belief | ... | ... | ... | ... | ... | ... | ... |
```

### 4.8 Wave 4 Acceptance Criteria

Wave 4 is complete when:

1. **Smoke run**: 20 tasks complete without infrastructure failure
2. **Stratified run**: 50 tasks produce meaningful success rate spread
3. **Validation run**: 100 tasks confirm results are stable
4. **Statistical significance**: Key comparisons have p < 0.05
5. **No configuration changes**: Config frozen after 4A
6. **Paper tables generated**: All tables in Section 4.7 populated
7. **Reproducibility**: Same config + same seed produces same results (±1 task)

---

## Cross-Wave Infrastructure

### Shared Utilities Used by All Waves

#### Benchmark Runner Enhancements

Modify `bagel/evaluation/runner.py` to support:

```python
class ExperimentRunner:
    def run_suite(self, ...) -> ExperimentReport:
        # Existing implementation
        ...

    def run_validation_suite(
        self,
        tasks: list[CodingTask],
        agents: list[AgentConfig],
        output_dir: Path,
        *,
        repeat_runs: int = 3,
        seed: int = 42,
        enforce_split: Literal["validation"] = "validation",
        auto_optimize: bool = False,
    ) -> ValidationReport:
        """Run frozen validation suite with statistical analysis."""
        ...

    def run_benchmark(
        self,
        adapter: BenchmarkAdapter,
        source: Path,
        agents: list[AgentConfig],
        output_dir: Path,
        *,
        same_base_tools: bool = True,
        repeat_runs: int = 1,
        seed: int = 42,
    ) -> BenchmarkReport:
        """Run public benchmark with adapter."""
        ...
```

#### New Schema: `ValidationReport`

```python
class ValidationReport(StrictBaseModel):
    suite_id: str
    split: str = "validation"
    frozen: bool = True
    per_task_results: list[dict]
    aggregate_metrics: dict[str, dict[str, float]]
    paired_comparisons: dict[str, dict[str, int]]  # agent -> {win, loss, tie}
    bootstrap_ci: dict[str, dict[str, tuple[float, float]]]
    mcnemar_pvalues: dict[str, float]
    repeat_runs: int = 3
    seed: int = 42
```

#### New Schema: `BenchmarkReport`

```python
class BenchmarkReport(StrictBaseModel):
    adapter: str
    suite_id: str
    source: str
    total_tasks: int
    resolved_counts: dict[str, int]
    cost_by_agent: dict[str, float]
    time_by_agent: dict[str, float]
    per_task_evaluations: list[TaskEvaluation]
    config_hash: str
    frozen: bool = False
```

### Config Versioning

Every run must record:
- Full config YAML content
- SHA256 of config
- Git commit hash of BAGEL codebase
- Model versions used
- Timestamp

This is already partially supported via `PromptRegistry.snapshot()` but needs extension to cover full config.

---

## Quality Gates Between Waves

### Gate 1 → 2 (Dev v2 → Validation v1)

**Must pass ALL**:
- [ ] Dev v2 shows non-100% success for at least 3 baselines
- [ ] `bagel_full` > best baseline by ≥ 5% success rate
- [ ] At least 2 ablations significantly different from `bagel_full`
- [ ] No task causes runtime crash or infinite loop
- [ ] Cost tracking is accurate across all runs
- [ ] Task difficulty calibration complete (no floor/ceiling effects)

**If gate fails**: Iterate on Dev v2 task difficulty, not on BAGEL mechanisms.

### Gate 2 → 3 (Validation v1 → Benchmark Sprint)

**Must pass ALL**:
- [ ] Validation v1 confirms Dev v2 findings (same direction, similar magnitude)
- [ ] Statistical significance achieved for key comparisons (p < 0.05)
- [ ] No overfitting: Dev improvement → Validation improvement ratio > 0.5
- [ ] Failure analysis complete: understand WHY baselines fail
- [ ] BAGEL module attribution clear: know WHICH modules contribute

**If gate fails**: Debug BAGEL mechanisms on failure cases, then re-run Dev v2.

### Gate 3 → 4 (Benchmark Sprint → Benchmark Runs)

**Must pass ALL**:
- [ ] All tools implemented and tested
- [ ] SWE-bench adapter loads and scores 5+ tasks correctly
- [ ] Tool-augmented runtime runs mechanism tasks successfully
- [ ] Baseline fairness verified: same tools, same budget, same model
- [ ] All existing tests pass
- [ ] Memory usage stable under load (no leaks in long runs)

**If gate fails**: Fix infrastructure, do NOT weaken tool access for baselines.

---

## File-Level Implementation Checklist

### Wave 2 Files (to create/modify)

| File | Action | Description |
|------|--------|-------------|
| `examples/validation_tasks/` | CREATE DIR | 60 task directories |
| `examples/validation_tasks/{family}_{NNN}/task.json` | CREATE | 60 task.json files |
| `examples/validation_tasks/{family}_{NNN}/repo/` | CREATE | 60 mini repo directories |
| `examples/validation_tasks/{family}_{NNN}/repo/bagel_target.py` | CREATE | Buggy code files |
| `examples/validation_tasks/{family}_{NNN}/repo/tests/test_target.py` | CREATE | Test files |
| `examples/validation_v1_suite.json` | CREATE | Suite manifest |
| `configs/mechanism_validation_v1.yaml` | CREATE | Validation runner config |
| `bagel/evaluation/statistics.py` | CREATE | Bootstrap CI, McNemar, paired comparison |
| `scripts/build_validation_v1.py` | CREATE | Task generation script |
| `scripts/run_validation_v1.py` | CREATE | Validation runner script |
| `bagel/evaluation/runner.py` | MODIFY | Add `run_validation_suite()` |

### Wave 3 Files (to create)

| File | Action | Description |
|------|--------|-------------|
| `bagel/tools/__init__.py` | CREATE | Tools package |
| `bagel/tools/tool_base.py` | CREATE | Tool protocol + ToolResult |
| `bagel/tools/file_tools.py` | CREATE | 4 file operation tools |
| `bagel/tools/search_tools.py` | CREATE | 5 search tools |
| `bagel/tools/edit_tools.py` | CREATE | 4 edit tools |
| `bagel/tools/test_tools.py` | CREATE | 4 test execution tools |
| `bagel/tools/repo_tools.py` | CREATE | 3 repo analysis tools |
| `bagel/tools/shell_tools.py` | MODIFY | Add ShellExecutor |
| `bagel/memory/__init__.py` | CREATE | Memory package |
| `bagel/memory/working_memory.py` | CREATE | Short-term scratchpad |
| `bagel/memory/trace_recorder.py` | CREATE | Tool call trace recorder |
| `bagel/planning/__init__.py` | CREATE | Planning package |
| `bagel/planning/planner.py` | CREATE | Task decomposition |
| `bagel/planning/task_graph.py` | CREATE | Subtask DAG |
| `bagel/adapters/__init__.py` | CREATE | Adapters package |
| `bagel/adapters/base_adapter.py` | CREATE | Abstract adapter interface |
| `bagel/adapters/swebench_adapter.py` | CREATE | SWE-bench adapter |
| `bagel/adapters/terminal_bench_adapter.py` | CREATE | Terminal-Bench adapter |
| `bagel/adapters/aider_polyglot_adapter.py` | CREATE | Aider adapter |
| `bagel/adapters/adapter_registry.py` | CREATE | Adapter registry |
| `bagel/runtime.py` | MODIFY | Tool-augmented execution path |
| `bagel/evaluation/runner.py` | MODIFY | Tool-aware baseline runner |

### Wave 3 Test Files (to create)

| File | Description |
|------|-------------|
| `tests/test_tools.py` | All tool unit tests |
| `tests/test_memory.py` | WorkingMemory + TraceRecorder tests |
| `tests/test_planning.py` | Planner tests |
| `tests/test_adapters.py` | Adapter loading/scoring tests |
| `tests/test_tool_fairness.py` | Verify baselines get same tools |
| `tests/test_tool_augmented_runtime.py` | Integration test |

### Wave 4 Files (to create)

| File | Action | Description |
|------|--------|-------------|
| `configs/swebench_smoke.yaml` | CREATE | 20-task smoke config |
| `configs/swebench_50.yaml` | CREATE | 50-task stratified config |
| `configs/swebench_100.yaml` | CREATE | 100-task validation config |
| `configs/swebench_verified.yaml` | CREATE | Full verified config |
| `configs/terminal_bench.yaml` | CREATE | Terminal-Bench config |
| `configs/aider_polyglot.yaml` | CREATE | Aider sanity config |
| `scripts/run_swebench_smoke.py` | CREATE | Smoke runner |
| `scripts/run_swebench_stratified.py` | CREATE | Stratified runner |
| `scripts/generate_paper_tables.py` | CREATE | Paper table generator |
| `bagel/evaluation/paper_tables.py` | CREATE | Paper table formatting |

---

## Execution Priority Order

```
Wave 2A: Create validation task generation script    [Day 1-2]
Wave 2B: Generate all 60 validation tasks            [Day 2-4]
Wave 2C: Implement statistics module                  [Day 3-4]
Wave 2D: Run Validation v1                           [Day 5-7]
Wave 2E: Analyze + accept/reject                     [Day 7-8]

Wave 3A: Implement tool_base + file_tools             [Day 9-10]
Wave 3B: Implement search_tools + edit_tools          [Day 10-11]
Wave 3C: Implement test_tools + repo_tools            [Day 11-12]
Wave 3D: Implement working_memory + trace_recorder    [Day 12-13]
Wave 3E: Implement planner                            [Day 13-14]
Wave 3F: Implement swebench_adapter                   [Day 14-16]
Wave 3G: Implement terminal_bench_adapter             [Day 16-17]
Wave 3H: Wire tools into runtime + baselines          [Day 17-18]
Wave 3I: Test everything, verify fairness             [Day 18-20]

Wave 4A: SWE-bench smoke (20 tasks)                  [Day 21-22]
Wave 4B: Analyze smoke, fix infra                     [Day 22-23]
Wave 4C: SWE-bench stratified (50 tasks)              [Day 23-26]
Wave 4D: Terminal-Bench subset (20 tasks)             [Day 26-28]
Wave 4E: Generate paper tables                        [Day 28-30]
```

Total estimated duration: **30 working days** for a single coding agent running sequentially. Can be parallelized across Wave 2 task generation and Wave 3 tool implementation.
