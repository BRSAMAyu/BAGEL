# BAGEL-Coder Wave 2-5 Refined Execution Plan v2

> **Self-review of v1 → v2 changes**:
> v1 的核心问题是：**像在写一个功能清单，不像在写一个能赢的比赛方案**。
> v2 基于竞品逆向分析（Claude Code / OpenHands / SWE-agent / Aider / Codex）和
> BAGEL 内部代码逐文件审查，重新聚焦于：什么能让 BAGEL 在 weaker model 上
> 超过 stronger model + vanilla scaffold。

---

## 0. Competitive Reality Check

### 0.1 SWE-bench Verified Leaderboard (2026-05)

| Agent | Model | Score | Scaffold complexity |
|-------|-------|-------|---------------------|
| Claude Mythos Preview | Claude Mythos | 93.9% | 2 tools, minimal prompt |
| Codex GPT-5.5 | GPT-5.5 | 88.7% | Guardian AI, Rust CLI |
| Claude Opus 4.7 | Claude 4.7 | 87.6% | 2 tools, minimal prompt |
| Augment (Claude 3.7+o1) | Multi-model | 83.2% | Multi-agent |
| OpenHands 5-try | Claude 4 + critic | 66.4% | CodeAct + TD critic |
| Agentless | Claude 4 | 50.8% | Pipeline, no agent |
| Mini-SWE-agent | Claude 3.7 | 65% | 100 lines Python |

### 0.2 核心事实

1. **排行榜被 Claude 系模型统治**。Top 20 中 19 个用 Claude。
2. **Scaffold 越简单越好**。Claude Code 只用 2 个 tool（bash + str_replace），却达到 87.6%。
3. **Model 能力 > scaffold 设计**。同一 scaffold 下，Claude 3.5→4→4.7 每跳提升 10-15%。
4. **ACI（Agent-Computer Interface）设计能把性能翻 3 倍**（SWE-agent 论文核心发现）。
5. **Architect/Editor 分离能加 3-10%**（Aider 核心发现），即使同一 model。
6. **失败主因是推理错误（65%），不是知识缺失（25%）或环境问题（10%）**。

### 0.3 BAGEL 的现实定位

**BAGEL 不能靠 model 赢 Claude Code**。glm-5.1 和 MiniMax-M2.7 是好模型，但不在 Claude 4.7 的同一量级。

**BAGEL 能赢的方式**：

| 战场 | 为什么能赢 | 证据 |
|------|-----------|------|
| **同模型同预算下 scaffold 优势** | BAGEL 的 belief attribution + safe revision + evidence matrix 是真机制优势，不是 prompt trick | SWE-agent 证明 ACI 设计能 3x 性能 |
| **长程恢复任务** | 当 first attempt 失败时，BAGEL 有结构化恢复路径，而 baseline 只能盲目重试 | arXiv:2509.13941 显示 50% agent 失败在 iteration 阶段（cognitive deadlock） |
| **回归规避** | Safe revision + cascade risk 是独有能力，baseline 没有等价机制 | SWE-bench 中 PASS_TO_PASS 测试失败是常见失败模式 |
| **成本效率** | BAGEL 的 probe + evidence 能精准定位，减少无效迭代 | cost_to_success 应显著低于 best_of_n |
| **弱模型上的表现差距更大** | 强 model 不需要好 scaffold 就能解决大部分问题；弱 model 更依赖 scaffold 质量 | Mini-SWE-agent 在 100 行代码里用 Claude 3.7 拿到 65% |

### 0.4 模型部署策略

**当前状态**：glm-5.1 和 MiniMax-M2.7 都已集成在 gateway 中。

**推荐策略**：**角色分级的混合部署**，不是单一 model。

```
角色          → 推荐模型           → 原因
─────────────────────────────────────────────────────
Executor      → MiniMax-M2.7       → reasoning_split=true, 成本极低($0.1/M), 支持推理过程分离
(生成 patch)  →   或 glm-5.1       → coding PAAS endpoint, 代码理解强
Auditor       → MiniMax-M2.7       → 不需要最强 model, 只需要结构化检查
Probe Engine  → 无需 model         → 确定性 mutators
Arbiter       → 无需 model         → 确定性评分
Summarizer    → glm-5.1            → 需要好的语言能力
Report Writer → glm-5.1            → 需要好的语言能力
```

**关键原则**：
- **Executor 是 model 密集型角色**，patch 质量直接决定 SWE-bench 成绩
- **Meta 角色（auditor/arbiter/probe）不需要最强 model**，因为它们是确定性机制 + 弱 model 辅助
- **BAGEL 的 meta budget ≤ 30%** 意味着 70% token 预算应花在 executor 上
- **如果预算允许，Executor 应该用可用的最强模型**

**具体配置建议**：

```yaml
# configs/swebench_competitive.yaml
models:
  executor:
    provider: minimax          # 或 glm
    model: MiniMax-M2.7        # 成本最低，推理能力强
    enabled: true
    reasoning_split: true      # 分离推理过程，提高 patch 质量
    max_completion_tokens: 4096 # SWE-bench patch 需要更多 token
    temperature: 0.3           # 降低随机性，提高 patch 正确率
  primary_auditor:
    provider: minimax
    model: MiniMax-M2.7
    enabled: true
    max_completion_tokens: 2048
    temperature: 0.5
  adversarial_auditor:
    provider: minimax
    model: MiniMax-M2.7
    enabled: true
    max_completion_tokens: 1024
    temperature: 0.8           # 更高 temperature 鼓励对抗性发现
```

---

## 1. Wave 1 → Wave 2 过渡：从 v1 继承的部分

Wave 1 (Mechanism Dev v2) 的 24 tasks 保持不变（已在 `examples/mechanism_tasks/` 中实现）。

**Wave 1 验收门槛**（必须通过才能进入 Wave 2）：
- single_pass success ≤ 70%
- 至少 3 个 ablation 显著低于 bagel_full
- 所有 task 无 runtime crash
- Cost tracking 准确

---

## 2. Wave 2: Mechanism Validation v1

### 2.1 设计原则变更（vs v1）

**v1 的问题**：Validation tasks 仍然是单文件微程序，与真实 SWE-bench 距离太大。即使 Validation 通过，也不能证明 BAGEL 能处理真实 repo。

**v2 的改进**：增加 **Bridge Tasks**——介于 mechanism tasks 和 SWE-bench 之间的多文件中型任务。

### 2.2 任务结构（三层）

| 层 | 数量 | 用途 | 复杂度 |
|----|------|------|--------|
| **Mechanism Validation** | 60 | 验证 6 大机制在独立任务上的泛化 | 单文件，可控 |
| **Bridge Tasks** | 24 | 多文件 + 真实 repo 结构 + 真实 traceback | 3-5 文件，有 import 链 |
| **Smoke Tasks** | 10 | 从 SWE-bench Verified 精选的最简单 10 个 | 真实 repo |

### 2.3 Mechanism Validation（60 tasks，保留 v1 设计）

v1 的 60 task 规格保留不变（每 family 10 tasks，3 difficulty tiers）。
新增字段和设计原则同 v1。此处不重复。

**新增要求**：每个 task 必须保存 **expected failure pattern**：

```json
{
  "expected_failure_pattern": {
    "single_pass_will": "fix surface symptom, miss root cause",
    "no_probe_will": "pass happy path, fail on edge case",
    "no_safe_revision_will": "fix bug but break existing test",
    "linear_evidence_will": "dilute signal, fail to attribute correctly"
  }
}
```

这允许我们在跑实验时验证：baseline 是否按预期方式失败。

### 2.4 Bridge Tasks（24 tasks，新增）

**目的**：测试 BAGEL 在多文件场景下的归因能力。

**设计规格**：

每个 Bridge Task 是一个微型 Python 包：

```
bridge_task_001/
  repo/
    myapp/
      __init__.py
      models.py       # 数据模型定义
      parser.py       # 包含 bug 的解析器
      transform.py    # 调用 parser 的转换层
      utils.py        # 工具函数
    tests/
      test_parser.py  # 失败的测试
      test_models.py  # 通过的测试（噪音）
      test_utils.py   # 通过的测试（噪音）
  task.json
```

**Bridge Task 的 4 种模式**：

| 模式 | Bug 位置 | 失败表现 | 需要 BAGEL 的原因 |
|------|---------|---------|-------------------|
| **跨文件传播** | parser.py 有 shape 假设错误 | transform.py 的测试失败，但 parser.py 的测试通过 | 需要 probe 定位到上游 |
| **接口契约** | models.py 的返回类型变了 | parser.py 假设旧类型 | 需要 API contract belief |
| **隐藏回归** | 修复 parser 会破坏 utils | 所有测试通过但 edge case 暴露 | 需要 safe revision |
| **延迟反馈** | 正常输入通过，边界输入在 3 层后才出错 | test_parser 通过，test_transform 失败 | 需要精确归因 |

每种模式 6 个 tasks，共 24 个。

### 2.5 Smoke Tasks（10 tasks，新增）

从 SWE-bench Verified 中手工挑选 10 个最简单的真实 task：

**选择标准**：
- 单文件 patch
- 有明确的 FAIL_TO_PASS 测试
- 安装依赖 < 2 分钟
- Issue 描述清晰
- 覆盖至少 5 个不同 repo

**目的**：不是追求高分，而是验证整个 adapter + tools 管线在真实数据上跑通。

### 2.6 Validation Runner 升级

`bagel/evaluation/runner.py` 需要增加以下能力：

```python
class ExperimentRunner:
    # 现有 run_suite 保留

    def run_validation_suite(
        self,
        tasks: list[CodingTask],
        agents: list[AgentConfig],
        output_dir: Path,
        *,
        repeat_runs: int = 3,
        seed: int = 42,
        enforce_split: str = "validation",
        auto_optimize: bool = False,  # MUST be False for validation
    ) -> ValidationReport:
        """
        Frozen validation: repeat_runs × (task × agent) matrix.
        Statistical analysis: bootstrap CI, McNemar test, paired win/loss/tie.
        """
        ...

    def run_bridge_tasks(
        self,
        tasks: list[CodingTask],
        agents: list[AgentConfig],
        output_dir: Path,
    ) -> BridgeReport:
        """Bridge tasks: single run, detailed trace analysis."""
        ...
```

**新增 `bagel/evaluation/statistics.py`**：

```python
def bootstrap_ci(values: list[float], n_bootstrap: int = 1000, alpha: float = 0.05) -> tuple[float, float]:
    """Percentile bootstrap confidence interval."""

def mcnemar_test(pairs: list[tuple[bool, bool]]) -> tuple[float, float]:
    """McNemar's test for paired binary outcomes. Returns (statistic, p-value)."""

def paired_win_loss_tie(
    bagel_results: list[TaskResult],
    baseline_results: list[TaskResult],
) -> dict[str, int]:
    """Per-task paired comparison: win/loss/tie."""

def cohens_d(group_a: list[float], group_b: list[float]) -> float:
    """Effect size between two groups."""

def power_analysis(
    effect_size: float,
    alpha: float = 0.05,
    power: float = 0.80,
) -> int:
    """Minimum sample size needed to detect given effect size."""
```

### 2.7 Wave 2 验收标准

| 指标 | 标准 | 如果不满足 |
|------|------|-----------|
| Mechanism Validation 区分度 | ≥ 3 ablations 显著低于 bagel_full (p<0.05) | 回到 Wave 1 调整难度 |
| single_pass 上限 | ≤ 70% | 任务仍太容易 |
| bagel_full 下限 | ≥ 40% | 任务太难或 BAGEL 有 bug |
| Bridge Task 区分度 | bagel_full 比 best baseline 高 ≥ 5% on multi-file tasks | 需要增强跨文件归因 |
| Smoke Task 基础设施 | ≥ 8/10 完成（不管是否解决） | 修复 adapter/工具管线 |
| Recovery 信号 | bagel_full recovery_after_first_failure > baseline + 10pp | BAGEL 恢复机制有问题 |

---

## 3. Wave 3: Agent-Computer Interface (ACI) Sprint

### 3.1 v1 的问题 → v2 的重大改进

**v1 的致命问题**：

1. **Tools 太原始**。v1 设计的 tools（read_file, grep, apply_patch）基本是人类命令行工具的薄封装。SWE-agent 论文证明：**给 model 人类工具 vs 给 model agent 工具，性能差 3 倍**。
2. **没有 context 管理**。v1 直接读整个文件喂给 model。真实 repo 文件动辄 2000+ 行。
3. **Edit 没有验证**。v1 的 `apply_patch` 直接写磁盘，不检查语法。SWE-agent 的核心创新之一就是 edit 后自动 lint + auto-revert。
4. **没有 repo 导航策略**。v1 的 search 就是 grep。SWE-bench 的核心挑战是 **fault localization**（占 51.3% 的 pipeline 失败原因）。
5. **没有 model tool-use**。v1 的 model 只能一次性生成完整 patch。SOTA agent 都让 model 在推理过程中调用工具。

**v2 的设计哲学**（从竞品学习）：

| 竞品洞察 | BAGEL 应用 |
|---------|-----------|
| SWE-agent: 窗口化浏览（100 行 window） | 实现 `view_file` with windowed display |
| SWE-agent: search 返回 counts 不是 lines | 实现 `search_dir` 返回文件名 + 匹配数 |
| SWE-agent: edit + 自动 lint + auto-revert | 实现 `edit_file` with lint guard |
| Claude Code: str_replace exact match | 实现 `str_replace` with uniqueness check |
| Claude Code: 工具描述是一等设计物 | 精心打磨每个 tool 的 description |
| Aider: repo map 作为 context 压缩 | 实现 smart repo map with token budget |
| Aider: architect/editor 分离 | BAGEL 已有 belief/action 分离，天然优势 |
| OpenHands: TD-learned critic | BAGEL 用 evidence matrix 替代（确定性，无需训练） |
| Codex: Guardian AI review | BAGEL 用 shadow audit 替代 |

### 3.2 ACI Tool 设计（Agent-Computer Interface）

**设计原则**（从 SWE-agent 论文提炼）：

1. **Bounded output**：每个 tool 返回有界长度的输出，永不溢出 context window
2. **Reduce memory burden**：tool 输出包含模型需要的全部信息，不需要跨 turn 记忆
3. **Guardrails on destructive actions**：edit 前验证，lint 后检查，失败自动回滚
4. **Meaningful error messages**：当 tool 失败时，返回 model 能理解并修正的错误信息

#### 3.2.1 导航类 Tools（4 个）

```python
class ViewFileTool:
    """SWE-agent 风格的窗口化文件浏览。

    不使用 cat/Read，而是 100 行 window + 滚动。
    始终显示行号 + "X more lines above" / "Y more lines below" 标记。
    """
    name = "view"
    description = (
        "Open a file with a windowed view (100 lines). "
        "Use 'goto <line>' to scroll to a specific line. "
        "Use 'scroll_up' / 'scroll_down' to navigate. "
        "Line numbers are always shown. "
        "Only views one file at a time."
    )

    def run(self, workspace, args) -> ToolResult:
        # path: str, start_line?: int, end_line?: int
        # window_size = 100
        # overlap = 2 lines on scroll
        # Show: line numbers, content, "N more lines above/below"
        ...

class SearchDirTool:
    """SWE-agent 风格的目录搜索。

    返回 FILENAME + MATCH COUNT，不返回匹配行。
    硬上限 100 个文件——超过时告诉 model 缩小范围。
    """
    name = "search_dir"
    description = (
        "Search for a term across all files in a directory. "
        "Returns filenames and match counts, NOT matching lines. "
        "Maximum 100 files shown - narrow your search if exceeded. "
        "Use this to find which files are relevant, then use 'view' to read them."
    )

    def run(self, workspace, args) -> ToolResult:
        # pattern: str, dir?: str
        # Return: [{file: str, matches: int}]
        # Sort by match count descending
        ...

class SearchFileTool:
    """在单个文件内搜索。

    返回匹配行号 + 截断内容（每行 ≤ 200 chars）。
    """
    name = "search_file"
    description = (
        "Search for a term within a specific file. "
        "Returns matching line numbers and truncated content. "
        "Use after 'search_dir' to see specific matches."
    )

class FindFileTool:
    """按文件名模式查找文件。"""
    name = "find_file"
    description = (
        "Find files by name pattern (glob). "
        "Returns relative paths. Use to locate test files, config files, etc."
    )
```

#### 3.2.2 编辑类 Tools（2 个）

```python
class StrReplaceTool:
    """Claude Code 风格的精确字符串替换。

    核心约束：old_str 必须在文件中恰好匹配一次。
    如果匹配 0 次或多次，返回错误让 model 修正。
    这是 Claude Code 达到 87.6% 的核心编辑机制。
    """
    name = "str_replace"
    description = (
        "Replace exact text in a file. "
        "The 'old_str' parameter must match EXACTLY ONE location in the file. "
        "If it matches zero or multiple times, you will get an error - adjust 'old_str' to be more specific. "
        "IMPORTANT: Include enough surrounding context in 'old_str' to make the match unique. "
        "The replacement preserves the exact indentation of 'old_str'."
    )

    def run(self, workspace, args) -> ToolResult:
        # file: str, old_str: str, new_str: str
        # 1. Read file
        # 2. Count occurrences of old_str
        # 3. If != 1, return error with context
        # 4. Replace
        # 5. Write to disk
        # 6. Run syntax check (compile for Python, node --check for JS)
        # 7. If syntax error: auto-revert, return error
        # 8. Return diff preview
        ...

class InsertTool:
    """在指定行之后插入新内容。"""
    name = "insert"
    description = (
        "Insert new lines after a specific line number in a file. "
        "Use for adding new functions, imports, or code blocks. "
        "Line numbers are 1-based. Use 0 to insert at the beginning."
    )

    def run(self, workspace, args) -> ToolResult:
        # file: str, after_line: int, new_str: str
        # Same syntax check + auto-revert as StrReplaceTool
        ...
```

#### 3.2.3 执行类 Tools（2 个）

```python
class RunTestsTool:
    """智能测试执行。

    支持：
    - 运行全部测试
    - 运行指定文件
    - 运行指定测试函数/类
    - 自动超时管理
    - 输出结构化：只保留 traceback + 结果摘要
    """
    name = "run_tests"
    description = (
        "Run tests and return structured results. "
        "Options: run all tests, a specific test file, or a specific test function. "
        "Returns: pass/fail counts, failure tracebacks (file:line:message), "
        "and overall test result. "
        "Timeout is 60 seconds per test run."
    )

    def run(self, workspace, args) -> ToolResult:
        # command?: str, test_file?: str, test_name?: str, timeout?: int
        # Parse output into structured result:
        # {passed: N, failed: N, errors: [{file, line, type, message}]}
        ...

class RunCommandTool:
    """受限 shell 命令执行。"""
    name = "run_command"
    description = (
        "Execute a shell command in the workspace. "
        "Commands are sandboxed: no network access, resource limits enforced. "
        "Returns stdout, stderr, and exit code. "
        "Output is truncated to 500 lines max."
    )
```

#### 3.2.4 Repo 分析 Tools（2 个）

```python
class RepoMapTool:
    """Aider 风格的 repo map，带 token budget。

    不是返回整个 repo 的文件列表，而是返回一个紧凑的符号摘要：
    - 每个 .py 文件：类名 + 方法名（带签名），无实现
    - 压缩到可配 token budget（默认 1024 tokens）
    - 优先级：已修改文件 > import 链上的文件 > 其他
    """
    name = "repo_map"
    description = (
        "Get a compact map of the repository structure. "
        "Shows files, classes, and function signatures without implementations. "
        "Use this first to understand the codebase before reading specific files."
    )

class GetDepsTool:
    """获取文件/符号的依赖关系。

    返回：
    - imports（该文件 import 了谁）
    - imported_by（谁 import 了该文件）
    - callers（谁调用了该函数）—— AST 级别，不需要运行
    - callees（该函数调用了谁）
    """
    name = "get_deps"
    description = (
        "Get dependency information for a file or symbol. "
        "Shows what it imports, what imports it, callers, and callees. "
        "Use to trace bug propagation across files."
    )
```

### 3.3 Context Window 管理

**v1 的问题**：每次迭代重新读所有 target files，prompt 线性增长，20 轮后 context 爆炸。

**v2 的策略**：

```python
class ContextManager:
    """管理跨迭代的 context window 预算。"""

    def __init__(self, max_context_tokens: int = 8000):
        self.max_tokens = max_context_tokens
        self.file_cache: dict[str, FileView] = {}  # 按需加载
        self.findings: list[str] = []               # 关键发现摘要
        self.error_history: list[ErrorSummary] = [] # 错误历史（压缩）

    def get_context_for_model(self, phase: str) -> str:
        """根据 phase 返回压缩后的 context。

        Phase           → Context 内容                    → Token budget
        ─────────────────────────────────────────────────────────────
        localization    → repo_map + search results       → 3000
        belief_proposal → error trace + relevant code     → 2000
        patch_generation → target file window + beliefs    → 4000
        verification   → test output + belief status      → 2000
        """
        ...

    def record_finding(self, text: str) -> None:
        """记录一个关键发现（自动去重和压缩）。"""
        ...

    def get_error_trace(self) -> ErrorTrace:
        """结构化错误信息：[{file, line, error_type, message, relevant_code}]"""
        ...
```

**核心原则**：
- **从不一次性读整个文件**。用 windowed view。
- **从不重复发送相同内容**。file cache 去重。
- **错误历史只保留摘要**，不保留原始输出。
- **每个 phase 有独立 token budget**。

### 3.4 错误追踪解析器

**v1 的问题**：sandbox 只返回最后 20 行输出，model 收到的是原始文本 blob。

**v2 的改进**：

```python
class TracebackParser:
    """从测试输出中提取结构化错误信息。"""

    def parse(self, output: str) -> ErrorTrace:
        """提取：
        - 每个失败测试的 traceback
        - 每帧的 file:line:function
        - 最终异常类型和消息
        - 关联的代码片段（如果文件可读）
        """
        ...

    def format_for_model(self, trace: ErrorTrace, max_tokens: int = 500) -> str:
        """格式化为 model 友好的表示：
        FAILED test_file.py::test_name
          File "parser.py", line 42, in parse_row
            result = row[0] + row[1]
          IndexError: list index out of range

          Root cause location: parser.py:42 (parse_row)
          Likely issue: accessing index without bounds check
        """
        ...
```

### 3.5 编辑验证流水线

**v1 的问题**：patch 直接写入磁盘，语法错误要到测试阶段才发现。

**v2 的改进**（学习 SWE-agent 的 lint + auto-revert）：

```python
class EditValidator:
    """Edit 后自动验证，失败自动回滚。"""

    def validate_edit(self, workspace: Path, file: str, new_content: str) -> EditValidation:
        """
        1. Syntax check: compile() for Python, node --check for JS
        2. Import check: verify new imports are resolvable
        3. Diff check: compute diff, verify it's not empty
        4. Scope check: verify only allowed files are modified
        Returns: valid=True/False + specific error messages
        """
        ...

    def apply_with_guard(self, workspace: Path, file: str, old: str, new: str) -> ToolResult:
        """
        1. Backup file
        2. Apply edit
        3. Run validate_edit
        4. If validation fails: auto-revert, return error
        5. If validation passes: return success + diff
        """
        ...
```

### 3.6 Fault Localization Engine

**v1 的问题**：BAGEL 没有专门的 fault localization 能力，完全依赖 model 自己定位。

**v2 的改进**：

```python
class FaultLocalizer:
    """从 issue description → 候选文件/行的定位引擎。"""

    def localize(
        self,
        task_description: str,
        repo_map: RepoMap,
        error_trace: ErrorTrace | None = None,
    ) -> LocalizationResult:
        """
        1. 从 issue 提取关键词（函数名、类名、模块名）
        2. 在 repo_map 中搜索匹配符号
        3. 如果有 error_trace，从 traceback 最深帧开始
        4. 用 import graph 向上追踪相关文件
        5. 对候选文件排序：traceback 提及 > 符号匹配 > import 距离

        Returns: ranked list of (file, line_range, confidence, reason)
        """
        ...

    def extract_keywords(self, description: str) -> list[str]:
        """从 issue description 中提取可能的代码符号。"""
        ...
```

### 3.7 模型驱动的工具调用循环

**v1 的问题**：model 只能一次性输出完整 patch。不能在生成过程中浏览代码。

**v2 的改进**：让 model 在 BAGEL 框架内使用工具。

```python
class ToolAugmentedExecutor:
    """在 BAGEL belief-action-probe 框架内，让 model 通过 tool-use 探索代码。"""

    def propose_repair_with_tools(
        self,
        task: CodingTask,
        belief: BeliefCommit,
        workspace: Path,
        tools: list[Tool],
        context_manager: ContextManager,
        max_tool_calls: int = 10,
    ) -> ActionProposal:
        """
        不再一次性生成 patch，而是：

        1. 给 model 工具列表 + belief context + 错误信息
        2. Model 在 loop 中调用工具：
           - view(parser.py, start=40, end=60)
           - search_dir("broadcast")
           - view(transform.py, start=10, end=30)
           - str_replace(parser.py, old="...", new="...")
        3. 每次 tool 调用记录到 working_memory
        4. 当 model 输出 str_replace 时，应用并验证
        5. 如果 str_replace 失败，错误信息返回给 model 重试
        6. 最多 max_tool_calls 次工具调用
        7. 最终返回包含 patch 的 ActionProposal

        这就是 SWE-agent / Claude Code 的核心循环，
        但包裹在 BAGEL 的 belief attribution 框架内。
        """
        ...
```

**关键设计决策**：
- Model 的 tool-use loop 是 **BAGEL 一个 iteration 内部** 的循环
- 工具调用不计入 BAGEL 的 iteration count
- 工具调用 **计入** token budget
- 如果 model 用了 10 次 tool call 还没生成 patch，强制结束当前 iteration
- BAGEL 的 probe / audit / evidence 机制在 **iteration 之间** 运行

### 3.8 Baseline 工具公平性（强化）

**原则**：所有 baseline 获得完全相同的工具和预算。

**具体实现**：

```python
# 所有 agent 共享同一个 tool set
SHARED_TOOLS = [ViewFileTool, SearchDirTool, SearchFileTool, FindFileTool,
                StrReplaceTool, InsertTool, RunTestsTool, RunCommandTool,
                RepoMapTool, GetDepsTool]

# BAGEL 独有的机制（不共享）
BAGEL_ONLY = [FIGStore, ProbeEngine, AuditCommittee,
              EvidenceMatrix, Arbiter, SafeRevisionChecker,
              ShadowGraphProjector]
```

### 3.9 SWE-bench Adapter（升级）

```python
class SWEBenchAdapter:
    """v2 adapter with real repo handling."""

    def setup_workspace(self, task: CodingTask, workspace: Path) -> Path:
        """
        1. git clone --depth 1 at base_commit
        2. Apply test_patch
        3. Detect package manager
        4. Install dependencies (with timeout)
        5. Build repo map
        6. Verify FAIL_TO_PASS tests fail initially
        7. Verify PASS_TO_PASS tests pass initially
        """
        ...

    def extract_result(self, workspace: Path, task: CodingTask) -> TaskEvaluation:
        """
        1. Extract generated patch (git diff)
        2. Run FAIL_TO_PASS tests first (fast fail)
        3. Run PASS_TO_PASS tests (regression check)
        4. Score:
           - resolved = all FAIL_TO_PASS pass AND all PASS_TO_PASS pass
           - partial = some FAIL_TO_PASS pass but not all
           - failed = no FAIL_TO_PASS pass
        5. Return structured TaskEvaluation
        """
        ...
```

### 3.10 Wave 3 文件清单

| 文件 | 动作 | 行数估计 |
|------|------|---------|
| `bagel/aci/__init__.py` | CREATE | 5 |
| `bagel/aci/tool_base.py` | CREATE | 60 |
| `bagel/aci/navigation.py` | CREATE | 250 (4 tools) |
| `bagel/aci/editing.py` | CREATE | 200 (2 tools + validation) |
| `bagel/aci/execution.py` | CREATE | 180 (2 tools) |
| `bagel/aci/repo_analysis.py` | CREATE | 200 (2 tools + deps) |
| `bagel/aci/context_manager.py` | CREATE | 150 |
| `bagel/aci/traceback_parser.py` | CREATE | 120 |
| `bagel/aci/fault_localizer.py` | CREATE | 200 |
| `bagel/aci/tool_augmented_executor.py` | CREATE | 300 |
| `bagel/memory/__init__.py` | CREATE | 5 |
| `bagel/memory/working_memory.py` | CREATE | 100 |
| `bagel/memory/trace_recorder.py` | CREATE | 80 |
| `bagel/adapters/__init__.py` | CREATE | 5 |
| `bagel/adapters/base_adapter.py` | CREATE | 60 |
| `bagel/adapters/swebench_adapter.py` | CREATE | 200 |
| `bagel/adapters/terminal_bench_adapter.py` | CREATE | 150 |
| `bagel/evaluation/statistics.py` | CREATE | 150 |
| `bagel/runtime.py` | MODIFY | +200 |
| `bagel/evaluation/runner.py` | MODIFY | +150 |
| `tests/test_aci_tools.py` | CREATE | 300 |
| `tests/test_memory.py` | CREATE | 100 |
| `tests/test_adapters.py` | CREATE | 150 |
| `tests/test_fault_localizer.py` | CREATE | 100 |
| `tests/test_tool_fairness.py` | CREATE | 80 |

**总计**：~2,940 行新代码 + ~350 行修改。

### 3.11 Wave 3 验收标准

| 指标 | 标准 |
|------|------|
| 所有 ACI tools 单元测试通过 | 100% |
| Edit validation 捕获 ≥ 90% 语法错误 | lint + auto-revert 正常工作 |
| Context manager 在 20 轮迭代后不溢出 | token budget 保持稳定 |
| Fault localizer 在 mechanism tasks 上 top-3 准确率 ≥ 80% | 前 3 个候选中包含正确文件 |
| Tool-augmented executor 成功生成 patch | ≥ 90% mechanism tasks |
| SWE-bench adapter 成功 setup 10 个 smoke tasks | ≥ 8/10 无基础设施错误 |
| Baseline 公平性验证通过 | 所有 agent 使用相同 tools |
| 现有 194 测试不回归 | 0 failures |

---

## 4. Wave 4: Public Benchmark Runs

### 4.1 跑分策略

**原则**：渐进式扩展，每阶段验证上一阶段结果。

| 阶段 | Tasks | 目的 | 配置冻结 |
|------|-------|------|---------|
| 4A: Smoke | 10 | 验证管线 | No |
| 4B: Stratified 50 | 50 | 初步分数 | No |
| 4C: Validation 100 | 100 | 稳定性验证 | No |
| 4D: Terminal-Bench | 20 | 多模态验证 | No |
| 4E: Aider Sanity | 20 | 基础编码能力 | No |
| 4F: Frozen Full | 500+ | 论文结果 | **YES** |

### 4.2 SWE-bench 任务选择策略

从 SWE-bench Verified 中分层抽样：

| Tier | 定义 | 数量（50-task subset） | 数量（100-task subset） |
|------|------|----------------------|------------------------|
| Easy | 单文件 patch, ≤ 50 lines changed, clear error | 10 | 20 |
| Medium | 1-3 files, ≤ 200 lines, some reasoning needed | 25 | 50 |
| Hard | 3+ files, > 200 lines, deep understanding needed | 15 | 30 |

**去重规则**：排除在 BAGEL 训练/开发中可能接触过的 repo-version。

### 4.3 对比实验设计

**主实验**（论文 Table 1）：

| Agent | 配置 | 预期 |
|-------|------|------|
| BAGEL (full) | 全部机制 + ACI tools | 最高 success，中等 cost |
| BAGEL (no FIG) | 无 belief graph | 验证 FIG 贡献 |
| BAGEL (no probe) | 无 probe engine | 验证 probe 贡献 |
| BAGEL (no safe revision) | 无 safe revision | 验证回归规避贡献 |
| BAGEL (linear evidence) | 线性证据聚合 | 验证非对称聚合贡献 |
| ReAct + same tools | ReAct loop + ACI tools | 主要 baseline |
| Reflexion + same tools | Reflexion + ACI tools | 主要 baseline |
| Best-of-3 + same tools | 3 次尝试选最优 | 成本对比 baseline |
| Single-pass + same tools | 单次尝试 | 下界 baseline |

**公平性检查清单**：
- [ ] 同一 model
- [ ] 同一 tools
- [ ] 同一 token budget
- [ ] 同一 time budget
- [ ] 同一 test command
- [ ] 同一 workspace setup
- [ ] Only difference: BAGEL mechanisms (FIG, probe, audit, evidence, safe revision)

### 4.4 论文输出格式

```markdown
## Table 1: SWE-bench Verified Results (50-task Stratified Subset)

| Agent | Resolved | Cost ($) | Avg Iter | Recovery Rate | 
|-------|----------|----------|----------|---------------|
| BAGEL (full) | ??% | $?.?? | ?.? | ??% |
| BAGEL (no FIG) | ??% | $?.?? | ?.? | ??% |
| BAGEL (no probe) | ??% | $?.?? | ?.? | ??% |
| BAGEL (no safe revision) | ??% | $?.?? | ?.? | ??% |
| BAGEL (linear evidence) | ??% | $?.?? | ?.? | ??% |
| ReAct | ??% | $?.?? | ?.? | ??% |
| Reflexion | ??% | $?.?? | ?.? | ??% |
| Best-of-3 | ??% | $?.?? | ?.? | ??% |
| Single-pass | ??% | $?.?? | ?.? | ??% |

## Table 2: Mechanism Validation v1 (60 tasks, per-family breakdown)
[同 v1 设计]

## Table 3: Ablation — Which BAGEL Module Contributes Most?
[按 module 归因的成功率差异]

## Table 4: Cost-to-Success Efficiency
[BAGEL vs baselines on cost per resolved task]
```

### 4.5 Wave 4 验收标准

| 指标 | 标准 |
|------|------|
| 50-task subset 完成 | 所有 (task × agent) 对有结果 |
| BAGEL > ReAct | ≥ 5% absolute improvement |
| 至少 3 个 ablation 显著低于 full | p < 0.05 |
| Cost-to-success | BAGEL < Best-of-3 |
| 无基础设施失败 | ≥ 95% tasks 完成（不管是否解决）|
| 配置冻结 | 4F 阶段零配置变更 |

---

## 5. Wave 5: CLI User Interface

### 5.1 设计目标

构建一个与 Claude Code 同水准的 CLI 界面，让用户能直接用 BAGEL 解决真实 coding 问题。

### 5.2 Claude Code CLI 的核心体验（逆向分析）

Claude Code 的 CLI 成功在于三个层面：

| 层面 | Claude Code 的做法 | 用户感知 |
|------|-------------------|---------|
| **交互模型** | 对话式：用户说一句话，agent 开始工作 | "像跟一个同事说话" |
| **可见性** | 实时显示 tool 调用、文件变更、思考过程 | "能看到它在干什么" |
| **控制权** | 权限确认、随时打断、撤销操作 | "我能控制它" |

### 5.3 BAGEL CLI 功能规格

#### 5.3.1 入口命令

```bash
# 启动交互式会话
bagel chat                          # 在当前目录启动

# 单次任务模式
bagel run "Fix the broadcasting bug in parser.py"
bagel run --task task.json          # 从 task 文件加载

# 跑 benchmark
bagel bench --config configs/swebench_50.yaml

# 查看历史
bagel history                       # 列出最近的 run
bagel show <run_id>                 # 查看某个 run 的详情

# 管理
bagel config init                   # 初始化配置
bagel config set model.executor glm-5.1
```

#### 5.3.2 交互式界面（`bagel chat`）

```
╭─────────────────────────────────────────────────────────╮
│ BAGEL-Coder v0.5.0 │ glm-5.1 │ workspace: ~/code/myapp │
│ Type your request, or /help for commands                │
╰─────────────────────────────────────────────────────────╯

> Fix the broadcasting error in the batch processor

🔍 Exploring codebase...
  repo_map: 23 files indexed (2.1s)
  fault_localizer: batch_processor.py:42 identified (confidence: 0.8)

📋 Belief proposed:
  BELIEF_001: "Row-level batch processing assumes uniform length"
  Type: shape_invariant | Risk: medium | Status: nominal
  Falsification: If row-length probing passes, downgrade belief

🧪 Running initial tests...
  ✗ test_batch.py::test_singleton_row FAILED
    IndexError: list index out of range at batch_processor.py:42
  ✓ 12 other tests passed

🔧 Generating repair...
  VIEW batch_processor.py:35-50
  STR_REPLACE batch_processor.py:
    -  return [row[0] + row[1] for row in batch]
    +  out = []
    +  for row in batch:
    +      if len(row) == 0: out.append(0)
    +      elif len(row) == 1: out.append(row[0])
    +      else: out.append(row[0] + row[1])
    +  return out

  ✓ Syntax check passed
  ✓ All 13 tests passed

📊 Run summary:
  Beliefs: 1 explicit_driver, 1 assumed_context
  Actions: 1 code_edit (1 file, 6 lines changed)
  Probes: 0 (not needed)
  Cost: $0.002 | Time: 12.3s | Iterations: 1

  ✓ Task resolved in 1 iteration.

> 
```

#### 5.3.3 TUI 组件设计

```python
class BagelTUI:
    """BAGEL 的终端 UI，使用 rich 库实现。"""

    def show_spinner(self, message: str) -> None:
        """显示带动画的 spinner。"""
        # ⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏ Exploring codebase...

    def show_tool_call(self, tool: str, args: dict) -> None:
        """实时显示工具调用。"""
        # 🔍 VIEW batch_processor.py:35-50
        # 🔍 SEARCH_DIR "broadcast" → 3 files matched
        # 🔧 STR_REPLACE batch_processor.py → ✓ applied

    def show_belief(self, belief: BeliefCommit) -> None:
        """美观地展示 belief 信息。"""
        # 📋 BELIEF_001: "claim text..."
        #   Type: shape_invariant | Risk: medium | Falsifiable: yes

    def show_test_result(self, result: TestResult) -> None:
        """显示测试结果。"""
        # ✗ test_name FAILED
        #   File "batch_processor.py", line 42
        #   IndexError: list index out of range

    def show_diff(self, diff: str) -> None:
        """语法高亮显示 diff。"""
        # Red for removed, green for added, with line numbers

    def show_progress_bar(self, current: int, total: int) -> None:
        """显示整体进度。"""
        # Iteration 2/20 | Budget: 45,000/200,000 tokens | Cost: $0.03

    def ask_permission(self, action: str, details: str) -> bool:
        """请求用户确认危险操作。"""
        # ⚠️  About to modify 3 files. Continue? [Y/n/e=edit]

    def show_cost_summary(self, ledger: RunCostLedger) -> None:
        """显示成本摘要。"""
        # 💰 Cost breakdown:
        #   Executor: $0.015 (75%)
        #   Auditor: $0.003 (15%)
        #   Probes: $0.001 (5%)
        #   Other: $0.001 (5%)
        #   Total: $0.020
```

#### 5.3.4 权限模型（学习 Claude Code）

```python
class PermissionMode(StrEnum):
    DEFAULT = "default"           # 读操作自动，写操作需确认
    ACCEPT_EDITS = "accept_edits" # 自动接受所有编辑
    PLAN = "plan"                 # 只规划，不执行
    AUTO = "auto"                 # 全自动（sandbox 模式）
    BYPASS = "bypass"             # 无限制（仅用于 benchmark）

class PermissionManager:
    def check(self, action: str, args: dict, mode: PermissionMode) -> bool:
        """
        DEFAULT: view/search 自动, str_replace/insert 需确认
        ACCEPT_EDITS: 所有自动
        PLAN: 只读，不写
        AUTO: 全自动，但 sandbox 隔离
        BYPASS: 无限制
        """
        ...
```

#### 5.3.5 Slash Commands

```
/help          - 显示帮助
/status        - 当前 run 状态（belief graph 摘要）
/beliefs       - 列出所有 beliefs 及其状态
/history       - 最近的工具调用历史
/diff          - 显示当前 workspace diff
/undo          - 撤销最后一次编辑
/revert        - 恢复到初始状态
/probe         - 手动触发 probe
/audit         - 手动触发 audit
/cost          - 显示当前成本
/model         - 显示/切换当前模型
/save          - 保存当前 run 状态
/export        - 导出 patch 文件
```

#### 5.3.6 BAGEL 特有的 UI 特性

不同于 Claude Code，BAGEL CLI 会展示其独有的机制状态：

```
> /beliefs

╭─ Active Beliefs ────────────────────────────────────────╮
│                                                          │
│ BELIEF_001 [explicit_driver] ● NOMINAL                  │
│   "Row-level batch processing assumes uniform length"    │
│   Type: shape_invariant | Risk: medium                   │
│   Supported by: test_batch.py::test_singleton_row        │
│   Falsification: row-length probe passes → downgrade     │
│                                                          │
│ BELIEF_002 [assumed_context] ● NOMINAL                  │
│   "Python 3.11+ standard library available"              │
│   Type: environment_assumption | Risk: low               │
│                                                          │
╰──────────────────────────────────────────────────────────╯

> /audit

╭─ Shadow Audit Result ───────────────────────────────────╮
│                                                          │
│ Primary Auditor:                                         │
│   ✓ BELIEF_001 identity confirmed (AST fingerprint)     │
│   ✓ No self-justification detected                      │
│                                                          │
│ Adversarial Auditor:                                     │
│   ⚠ Alternative attribution: BELIEF_001 could also be   │
│     explained by "parser.py sends wrong shape upstream"  │
│   → Tie-breaker probe requested                          │
│                                                          │
│ Evidence Matrix:                                         │
│   BELIEF_001: contradiction=0.8, survival=0.2, net=0.6  │
│   Entropy: 0.45 (low → clear attribution)                │
│                                                          │
│ Decision: REVISE_BELIEF                                  │
│                                                          │
╰──────────────────────────────────────────────────────────╯
```

### 5.4 实现架构

```
bagel/
  cli/
    __init__.py
    app.py              # Typer CLI 入口 + 子命令
    chat.py             # 交互式聊天模式
    tui.py              # Rich TUI 组件
    display.py          # 格式化输出（belief, diff, table）
    permissions.py      # 权限管理
    commands.py         # Slash commands 处理
    config_wizard.py    # 配置向导
```

**依赖**：
- `typer` — CLI 框架
- `rich` — TUI 渲染
- `prompt_toolkit` — 交互式输入（auto-complete, history）

### 5.5 Wave 5 验收标准

| 指标 | 标准 |
|------|------|
| `bagel chat` 启动 < 2 秒 | 快速启动 |
| 交互式修复一个 mechanism task | 端到端可用 |
| 权限模型工作 | DEFAULT 模式下编辑需确认 |
| 实时展示 tool calls | 用户能看到 agent 在做什么 |
| `/beliefs` 和 `/audit` 命令工作 | 展示 BAGEL 独有状态 |
| Cost 显示准确 | 与 ledger 一致 |
| `bagel bench` 跑 benchmark | 从 CLI 直接跑实验 |
| `bagel history` 查看历史 | 浏览过去的 run |
| 所有 `bagel --help` 清晰 | 新用户能上手 |

---

## 6. Cross-Wave: Model Deployment & Cost Strategy

### 6.1 推荐配置

```yaml
# configs/swebench_competitive.yaml — 最终比赛配置
runtime:
  max_iterations: 15
  max_tokens: 500000
  max_wall_time_minutes: 30
  snapshot_isolation: true
  runs_dir: runs
  meta_budget_fraction: 0.30

models:
  executor:
    provider: minimax
    model: MiniMax-M2.7
    enabled: true
    api_key_env: OPENAI_API_KEY
    base_url: https://api.minimaxi.com/v1
    temperature: 0.3
    top_p: 0.95
    max_completion_tokens: 4096
    timeout_seconds: 120
    max_retries: 2
    reasoning_split: true
    allow_deterministic_fallback: true
  primary_auditor:
    provider: minimax
    model: MiniMax-M2.7
    enabled: true
    temperature: 0.5
    max_completion_tokens: 2048
  adversarial_auditor:
    provider: minimax
    model: MiniMax-M2.7
    enabled: true
    temperature: 0.8
    max_completion_tokens: 1024

arbiter:
  theta_low: 0.5
  theta_high: 1.0
  entropy_threshold: 1.0
  temperature: 1.0
  alpha_survival: 0.5
  tau_conflict: 1.5

probe:
  max_probes_per_failure: 3
  timeout_seconds: 60
  require_sanity_check: true
  preflight_type_profiling: true

revision:
  max_topological_impact: 8
  cascade_risk_threshold: 0.6
  lazy_stale_marking: true
  use_shadow_worktree: true
```

### 6.2 成本估算

以 MiniMax-M2.7 为例（$0.1/M input, $0.1/M output）：

| 操作 | Input tokens | Output tokens | Cost |
|------|-------------|---------------|------|
| Executor: belief proposal | ~3,000 | ~500 | $0.00035 |
| Executor: repair with tools (avg 5 calls) | ~5,000 × 5 | ~1,000 × 5 | $0.003 |
| Probe execution (avg 2 probes) | ~2,000 × 2 | ~500 × 2 | $0.0005 |
| Primary auditor | ~3,000 | ~500 | $0.00035 |
| Adversarial auditor | ~2,000 | ~300 | $0.00023 |
| **Per iteration** | ~40,000 | ~8,300 | **$0.00483** |
| **Per task (avg 3 iterations)** | ~120,000 | ~25,000 | **$0.0145** |
| **Per 50-task benchmark** | | | **$0.73** |
| **Per 500-task full run** | | | **$7.25** |

这比使用 Claude 4.7（$15/M input）的同等 run（约 $1,125）便宜 **155 倍**。

---

## 7. Timeline & Priority

```
Week 1-2:   Wave 2A — Validation tasks (60 mechanism + 24 bridge + 10 smoke)
Week 2-3:   Wave 2B — Statistics module + validation runner
Week 3-4:   Wave 2C — Run validation + analyze

Week 4-6:   Wave 3A — ACI tools (navigation + editing + execution)
Week 5-6:   Wave 3B — Context manager + traceback parser + fault localizer
Week 6-7:   Wave 3C — Tool-augmented executor + SWE-bench adapter
Week 7-8:   Wave 3D — Integration testing + fairness verification

Week 8-9:   Wave 4A — SWE-bench smoke (10 tasks)
Week 9-10:  Wave 4B — SWE-bench stratified (50 tasks)
Week 10-11: Wave 4C — Analysis + frozen config
Week 11-12: Wave 4D — Terminal-Bench + Aider sanity

Week 13-15: Wave 5A — CLI core (typer + chat mode + TUI)
Week 15-16: Wave 5B — Slash commands + permissions + display
Week 16-17: Wave 5C — Polish + user testing
```

**总工期**：约 17 周（4 个月）。

---

## 8. Risk Register

| 风险 | 概率 | 影响 | 缓解策略 |
|------|------|------|---------|
| glm-5.1/M2.7 patch 质量不足以解 SWE-bench | 高 | 高 | 在 Wave 3 用 smoke tasks 早期验证；如果不够，考虑接入 Claude API 作为 executor model |
| Validation 区分度不够 | 中 | 高 | 回到 Wave 1 调整难度，不调整 BAGEL 机制 |
| ACI tools 不稳定 | 中 | 中 | SWE-agent 已证明 ACI 设计有效，风险在实现质量 |
| 成本超预算 | 低 | 低 | MiniMax-M2.7 极便宜；即使跑 500 tasks 也 < $10 |
| SWE-bench repo 安装失败 | 高 | 中 | 准备预构建 Docker image；限制选 task 到可安装的 subset |
| Baseline 太弱（不公平） | 中 | 高 | 确保 baseline 获得完全相同的 tools + budget |

---

## 9. v1 → v2 变更摘要

| 方面 | v1 | v2 | 原因 |
|------|----|----|------|
| 竞品分析 | 无 | 5 个竞品深度逆向 | 不了解对手无法赢 |
| 工具设计 | 人类工具封装 | ACI 设计（SWE-agent 风格） | ACI 设计性能翻 3 倍 |
| 编辑方式 | apply_patch | str_replace + lint guard | Claude Code 的成功方案 |
| Context 管理 | 无 | 窗口化浏览 + 预算控制 | 避免 context 溢出 |
| 错误处理 | 原始文本 blob | 结构化 traceback parser | Model 需要结构化错误信息 |
| Model 使用 | 单次 patch 生成 | Tool-use loop（model 可浏览代码）| SOTA agent 的核心能力 |
| Fault localization | 无 | 关键词 + traceback + import graph | 51.3% 失败在此 |
| Bridge tasks | 无 | 24 tasks 多文件场景 | 验证跨文件归因能力 |
| Smoke tasks | 无 | 10 tasks 真实 SWE-bench | 早期验证管线 |
| 模型策略 | 未讨论 | 角色分级混合部署 | 成本效率最大化 |
| CLI | 无 | Wave 5 完整 CLI | 用户体验 + 研究工具 |
| 验证流水线 | 无 | Edit → lint → auto-revert | 避免无效迭代 |
