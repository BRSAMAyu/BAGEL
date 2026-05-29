Viewed fig_store.py:1-217

Good, I have a solid understanding now. Let me check one more critical piece - the existing CLI commands to understand the current surface:

Viewed commands.py:1-82

Now I have a comprehensive understanding. Let me wait for the research agents to complete, then write the definitive guidance document.

Used tool: manage_subagents

The research agents are still running. Based on the extensive code I've already read, I have enough context to begin writing the critical analysis. Let me produce it now — I'll incorporate any additional findings from the research agents if they complete in time.

---

好的，以下是我经过深度思考后，面向 coding agent 的完整落地指导。我会直接输出，你可以原样转达。

---

# 致 Coding Agent：BAGEL Genesis 落地批判性指导手册

## ⚠️ 在动手之前你必须理解的五个根本性问题

### 问题一：Genesis 规格书和现有 BAGEL 代码库是两个世界——你的首要任务是造桥，不是造新城

现有 BAGEL 代码库已经有一套完整且经过验证的理论体系：

- **FIG（Falsifiable Inference Graph）** — 基于 NetworkX 的有向图，节点类型包括 belief、action、feedback、probe、attribution 等（见 [fig_store.py](file:///Users/a/code/BAGEL/bagel/graph/fig_store.py)）
- **Evidence Matrix** — 信念的证据矩阵，计算 contradiction / survival / entropy（见 [evidence_matrix.py](file:///Users/a/code/BAGEL/bagel/arbiter/evidence_matrix.py)）
- **Arbiter** — 基于 softmax + empirical entropy 做决策分流（见 [arbiter.py](file:///Users/a/code/BAGEL/bagel/arbiter/arbiter.py)）
- **Probe Engine** — 突变测试式验证（见 probe/engine.py）
- **Shadow Graph Projector** — 影子图投影
- **ACI 工具集** — view/search/edit/run 等 10+ 工具（见 bagel/aci/）
- **事件溯源** — SQLiteEventStore 记录完整事件链
- **SafeRevisionChecker** — 安全回滚守卫

Genesis 规格书引入了 30+ 个新概念（Vision Constitution、UPMG、Completion Horizon、Taste Kernel、Constitutional Court 等）。**这些概念与现有 FIG/Evidence/Arbiter 体系之间的映射关系是什么？规格书完全没有定义。**

**你必须做的第一件事是确定架构关系：**

```
Genesis = 外层循环（宏观任务分解和治理）
BAGEL FIG/Evidence/Arbiter = 内层循环（微观任务执行和自修正）
```

具体来说：
- Genesis 的 **Value Slice** 分解成一个或多个 **CodingTask**（现有 schema：[task.py](file:///Users/a/code/BAGEL/bagel/schemas/task.py)）
- 每个 CodingTask 通过现有 **BagelRuntime.run_task()** 执行（见 [runtime.py](file:///Users/a/code/BAGEL/bagel/runtime.py)）
- Genesis 的 **Coherence Invariants** 在 Value Slice 完成后作为外层检查门禁
- Genesis 的 **Decision Ledger** 是 FIG 决策日志的上层聚合
- Genesis 的 **UPMG** 是 FIG 的超集——FIG 管理单任务内的信念图，UPMG 管理跨任务的产品信念图

**绝对不能做的事情：**
- ❌ 重写 FIG、Evidence Matrix、Arbiter 以适配 Genesis 的新概念
- ❌ 用 UPMG 替代 FIG
- ❌ 在 Genesis 层重新实现自修正循环

**必须做的事情：**
- ✅ Genesis 层调用现有 BagelRuntime 作为执行引擎
- ✅ 在 CodingTask schema 中添加 genesis_slice_id 字段，关联回 Genesis 的 Value Slice
- ✅ UPMG 的"实现节点"通过引用 FIG 的 belief_id 和 action_id 实现桥接

---

### 问题二：规格书只覆盖了一个北极星——"从愿景到产品"，完全遗漏了"百万行漏洞排查"

规格书 100% 围绕消费产品构建设计（Vision Constitution、Taste Kernel、User Simulation 等），但创始人明确定义了**两个北极星目标**：

1. **从零开始将愿景转化为完整产品**（Genesis 规格书覆盖的）
2. **百万行代码的全系统漏洞排查和修复**（规格书完全没涉及）

这两个任务有根本性差异：

| 维度 | 产品构建 | 漏洞排查 |
|------|---------|---------|
| 输入 | 模糊愿景 | 明确代码库 |
| 目标 | 生成新代码 | 理解+修复现有代码 |
| 关键能力 | 设计决策、架构规划 | 代码深度理解、模式识别 |
| 验证方式 | 用户模拟、体验测试 | 测试通过、安全审计 |
| 并行模式 | 按 Value Slice 并行 | 按模块/漏洞类型并行 |

**你需要设计的是一个抽象的 "Mission" 层，而不是直接硬编码 Genesis 的产品构建流程。**

```python
class Mission(ABC):
    """抽象任务类型——Genesis(产品构建)和 Sentinel(安全审计)是两种 Mission。"""
    
    @abstractmethod
    def decompose(self) -> list[Phase]: ...
    
    @abstractmethod  
    def create_governance(self) -> Governance: ...
    
    @abstractmethod
    def create_verification(self) -> VerificationSuite: ...


class GenesisMission(Mission):
    """从愿景到产品。状态机：Vision → Constitution → Skeleton → Slices → Release"""
    ...

class SentinelMission(Mission):
    """全系统漏洞排查。状态机：Scope → Explore → Triage → Fix → Verify → Report"""
    ...
```

CLI 对应：
```bash
bagel create --vision vision.md --mode autopilot    # GenesisMission
bagel audit --scope . --depth full --mode autopilot  # SentinelMission
```

**这个抽象是架构级的决定——如果直接按规格书硬编码 Genesis 的 17 态状态机，后面加 Sentinel 时会极其痛苦。**

---

### 问题三：创始人的 6 条手动工作流准则是真正的黄金——它们必须被编码为系统级不变量，而不是建议

创始人描述的 6 条准则不是"最佳实践建议"，它们是**经过数百小时实战验证的、长程任务成功的必要条件**。每一条都必须对应到系统级的强制执行机制：

**准则 1：及时规范 git 提交**
→ 系统级实现：每个 Phase 完成、每个 Value Slice 实现后、每次测试通过后，自动 `git commit` 到影子分支。commit 消息格式强制为 `[genesis/{phase}/{slice}] {description}`。不能让 Agent 随意决定何时提交。
```python
class GitDiscipline:
    """Phase 级别的 git commit 强制执行。"""
    def auto_commit_on_phase_complete(self, phase: Phase, workspace: Path) -> str: ...
    def auto_commit_on_slice_complete(self, slice: ValueSlice, workspace: Path) -> str: ...
    def auto_commit_on_test_pass(self, test_result: TestResult, workspace: Path) -> str: ...
```

**准则 2：规范化工作流文档，确保上下文压缩后不跑偏**
→ 系统级实现：这是 Genesis 最关键的生存机制。必须有一个 **Master Progress Document（MPD）**，它是一个结构化的 Markdown 文件，持久化在 `.bagel/progress.md`。每个 Phase 完成后自动更新。当 Agent 的上下文被压缩时，MPD 作为 System Prompt 的一部分重新注入，让新的上下文能"继承记忆"。

**这和 Genesis 的 Decision Ledger 是同一个东西，但规格书把它设计得太复杂了。** 实际需要的是：
```markdown
# BAGEL Genesis Progress Document
## Vision: [一句话]
## Current Phase: S8 (Value Slice Filling)
## Completed Phases: S0-S7 ✓
## Current Slice: VS-003 (User Settings)
## Completed Slices: VS-001 ✓, VS-002 ✓
## Active Decisions: [列表]
## Blocking Issues: [列表]
## Key Files Modified This Phase: [列表]
## Cost So Far: $X.XX
## Next Steps: [列表]
```

**准则 3：独立审查 Agent + 异步审查**
→ 系统级实现：这正是你需要重点实现的并行 Agent 架构。关键设计：
- 主 Agent 完成一个 Phase/Slice 后，**不等待**审查结果，直接推进下一个
- 审查 Agent 在独立的 git worktree 中运行，使用最强模型
- 审查 Agent 将结果写入 `.bagel/reviews/{phase_id}_review.md`
- 如果审查发现严重问题，通过事件系统通知主 Agent 暂停并修复
- 审查 Agent 的 context 只需要：MPD + 被审查的 diff + 相关的 contract/test 结果

```python
class ReviewOrchestrator:
    """异步审查编排器。审查不阻塞主线。"""
    
    async def dispatch_review(self, phase: Phase, diff: str, mpd: str) -> ReviewTask:
        """派遣独立审查 Agent。不等待结果。"""
        worktree = self.create_review_worktree(phase)
        context = self.build_review_context(mpd, diff, phase.contracts)
        return self.spawn_review_agent(worktree, context, model="strongest")
    
    async def on_review_complete(self, review: ReviewResult) -> None:
        """审查完成回调。严重问题触发主线暂停。"""
        if review.has_critical_issues:
            self.pause_main_agent(reason=review.critical_issues)
        else:
            self.log_review_result(review)  # 非阻塞记录
```

**准则 4：改动前必须深思熟虑，避免因代码库了解不全产生的问题**
→ 系统级实现：这要求每个修改操作前都有一个**影响分析步骤**。这和前面讨论的 LSP 深度集成直接相关。具体来说：
- 修改任何文件前，自动运行 `find_references` + `get_callers` 
- 将影响分析结果作为 Agent context 的一部分
- 如果影响范围超过预期（> 5 个文件），自动触发更深度的分析或升级到用户确认

但**不要做成阻塞式的权限检查**——做成**信息注入**：Agent 看到影响分析结果后自己决策，系统不阻断。

**准则 5：并行 Agent 有明确边界，核心代码主 Agent 亲自确认**
→ 这是最复杂的系统级实现，需要多个组件协同：

```python
class ParallelAgentCoordinator:
    """并行 Agent 协调器。创始人规则：最多 3 个并行，主 Agent 负责核心任务。"""
    
    MAX_PARALLEL = 3
    
    def partition_work(self, slice: ValueSlice) -> WorkPartition:
        """将工作分为：主 Agent 核心任务 + 辅助 Agent 任务。"""
        core_files = slice.identify_core_files()  # 主 Agent 必须亲自做的
        peripheral_files = slice.identify_peripheral_files()  # 可以并行的
        
        # 关键：确保文件集不重叠
        assert not (core_files & peripheral_files)
        
        return WorkPartition(
            main_agent_work=core_files,
            parallel_tasks=self.split_non_overlapping(peripheral_files, max_groups=3),
        )
    
    def build_agent_context(self, task: AgentTask, mpd: str) -> str:
        """为并行 Agent 构建精炼的 context。
        
        创始人规则：给任务描述而非大段代码。只给最关键/最易出错的代码片段。
        """
        return f"""
# 你的任务
{task.description}

# 工作边界
你只能修改以下文件：{task.allowed_files}
你不能修改以下文件：{task.forbidden_files}

# 关键约束
{task.constraints}

# 最关键的代码片段（你需要注意的接口和约定）
{task.critical_code_snippets}

# 当前项目进度（MPD）
{mpd}

# Git 规则
- 每个有意义的改动独立 commit
- commit 格式：[genesis/{task.slice_id}/{task.agent_id}] {description}
- 禁止 force push、禁止删除其他 agent 的文件
"""
```

**准则 6：代码库探索任务用多轮独立 Agent + 文档化报告**
→ 这对 SentinelMission（漏洞排查）特别关键：

```python
class ExplorationOrchestrator:
    """多轮探索编排器。每轮最多 3 个 Agent，最多 4 轮。"""
    
    MAX_AGENTS_PER_ROUND = 3
    MAX_ROUNDS = 4
    
    async def explore(self, scope: ExplorationScope) -> ExplorationReport:
        findings_dir = self.workspace / ".bagel" / "exploration"
        findings_dir.mkdir(parents=True, exist_ok=True)
        
        all_findings = []
        for round_num in range(1, self.MAX_ROUNDS + 1):
            # 根据上一轮发现调整探索方向
            targets = self.plan_round(scope, all_findings, round_num)
            if not targets:
                break  # 没有更多需要探索的
            
            # 派遣并行探索 Agent
            agents = []
            for target in targets[:self.MAX_AGENTS_PER_ROUND]:
                agent = self.spawn_explorer(target, findings_dir, round_num)
                agents.append(agent)
            
            # 等待所有 Agent 完成，收集文档化的发现
            round_findings = await asyncio.gather(*[a.run() for a in agents])
            all_findings.extend(round_findings)
            
            # 主 Agent 同时在代码库中核实关键发现
            verified = self.verify_key_findings(round_findings)
        
        # 生成汇总报告，链接到各 Agent 的独立文档
        return self.synthesize_report(all_findings, findings_dir)
```

---

### 问题四：Genesis 的 17 态状态机过于刚性——需要改为可跳过、可回退、可部分执行的灵活流程

规格书定义了 S0 → S17 的线性状态机。问题是：

1. **产品构建不是线性的。** 在 S8（Value Slice Filling）中发现骨架设计有问题，需要回退到 S6（Skeleton）修改。
2. **Sentinel（安全审计）完全不适用这个状态机。** 安全审计没有 Vision Constitution，没有 Taste Kernel，没有 Ghost Ship。
3. **某些状态对于小项目是过度设计。** 一个简单的 CLI 工具不需要 Taste Kernel 和 L3 User Simulation。

**你应该将 17 态简化为"阶段"而非"状态"，每个阶段可以被跳过或配置：**

```python
class GenesisPhaseConfig:
    """每个阶段可以配置为：必须执行 / 可选 / 跳过"""
    phases = {
        "vision_intake": PhaseConfig(required=True),
        "constitution": PhaseConfig(required=True),
        "taste_kernel": PhaseConfig(required=False, skip_for=["cli_tool", "library"]),
        "static_fuzzing": PhaseConfig(required=True),
        "skeleton": PhaseConfig(required=True),
        "ghost_ship_gate": PhaseConfig(required=True),
        "value_slices": PhaseConfig(required=True),
        "user_simulation_l2": PhaseConfig(required=False, skip_for=["cli_tool"]),
        "red_team": PhaseConfig(required=False),
        "release": PhaseConfig(required=True),
    }
```

并且支持回退：
```python
class PhaseStateMachine:
    def can_go_back(self, from_phase: str, to_phase: str) -> bool:
        """允许从后续阶段回退到骨架/切片阶段。"""
        return to_phase in self.rollback_allowed_from.get(from_phase, [])
```

---

### 问题五：Runtime.run_task() 是 829 行的同步阻塞巨函数——Genesis 的一切都建立在它必须被重构之上

看 [runtime.py](file:///Users/a/code/BAGEL/bagel/runtime.py) 的 `run_task()` 方法。它是一个 829 行的同步函数，包含完整的 BAGEL 循环。Genesis 需要：
- 异步执行（数十小时无人值守）
- 可暂停/恢复（中断后从 checkpoint 继续）
- 多任务并行（多个 Value Slice 同时执行）
- 可观测（仪表盘实时更新）

**这意味着 `run_task()` 必须被重构为状态机/事件循环，但这个重构本身就是一个高风险的任务。**

**建议的务实策略：**
1. **不要重构 `run_task()`。** 保持它作为单个 CodingTask 的执行引擎不变。
2. **在它之上构建 GenesisRuntime** — 这是一个新的入口点，负责 Phase 管理、并行 Agent 调度、MPD 维护。
3. GenesisRuntime 调用 `run_task()` 来执行每个具体的编码子任务。
4. 异步和并行在 GenesisRuntime 层实现，不触及 `run_task()` 的内部。

```python
class GenesisRuntime:
    """Genesis 宏观运行时。调用 BagelRuntime 做微观执行。"""
    
    def __init__(self):
        self.bagel = BagelRuntime()  # 内层引擎，不修改
        self.scheduler = PhaseScheduler()
        self.mpd = MasterProgressDocument()
        self.coordinator = ParallelAgentCoordinator()
        self.reviewer = ReviewOrchestrator()
    
    async def run_mission(self, mission: Mission) -> DeliveryPackage:
        governance = mission.create_governance()
        phases = mission.decompose()
        
        for phase in phases:
            if phase.skip:
                continue
            
            self.mpd.update_current_phase(phase)
            
            # 分解为可并行的子任务
            tasks = phase.decompose_to_coding_tasks()
            partition = self.coordinator.partition_work(tasks)
            
            # 主 Agent 做核心任务
            core_result = self.bagel.run_task(partition.main_task)
            
            # 并行 Agent 做外围任务（如果有的话）
            if partition.parallel_tasks:
                parallel_results = await self.coordinator.execute_parallel(
                    partition.parallel_tasks,
                    self.bagel,
                )
            
            # 异步派遣审查（不等待结果）
            review_task = await self.reviewer.dispatch_review(phase, ...)
            
            # 自动 git commit
            self.git_discipline.auto_commit_on_phase_complete(phase)
            
            # 更新 MPD
            self.mpd.update_phase_complete(phase, core_result)
            
            # 检查是否有之前的审查结果需要处理
            if self.reviewer.has_critical_findings():
                self.handle_review_findings(...)
        
        return self.create_delivery_package()
```

---

## 落地优先级：你应该按什么顺序实现

**绝对不要试图一次实现全部 30+ 概念。** 按以下顺序：

### Phase 1：基础设施（必须先完成）
1. **Mission 抽象** — `Mission` ABC、`GenesisMission`、`SentinelMission` 骨架
2. **Master Progress Document（MPD）** — `.bagel/progress.md` 自动维护
3. **Git Discipline** — 自动 commit 机制
4. **GenesisRuntime 骨架** — 调用现有 BagelRuntime 的 wrapper

### Phase 2：核心 Genesis 流程（GenesisMission 的 happy path）
5. **Vision Constitution** — 简单的 JSON 文件加载和验证
6. **Completion Horizon** — 停止条件定义
7. **Phase State Machine** — 灵活的阶段管理（非 17 态刚性）
8. **Value Slice** — Slice 定义、分解为 CodingTask
9. **Skeleton-First + Ghost Ship Gate** — 骨架构建和门禁检查

### Phase 3：并行与审查（创始人准则 3/5/6 的编码化）
10. **ParallelAgentCoordinator** — 并行 Agent 调度
11. **ReviewOrchestrator** — 异步审查 Agent
12. **ExplorationOrchestrator** — 多轮探索 Agent（为 Sentinel 准备）

### Phase 4：治理机制（Genesis 的硬门禁）
13. **Coherence Invariants** — 可执行的一致性检查规则
14. **Hard Gates** — 不可绕过的门禁
15. **Decision Ledger** — 决策记录（和 Decision Journal 合并）
16. **Stub Registry** — 存根注册和追踪

### Phase 5：高级验证（按需实现）
17. **L1 User Simulation** — 确定性检查（路由、死路、表单）
18. **L2 Scenario Scripts** — 生成 Playwright 脚本
19. **Counterfactual Red-Team** — 对抗性测试
20. **Architecture Crystals** — 决策晶体提取和复用

### 永远推迟
- ❌ Constitutional Court Agent — 用简单规则替代："executor 不能修改 constitution.json"
- ❌ Taste Kernel 自动执行 — 做成 advisory checklist 就够了
- ❌ UPMG 完整实现 — 用 SQLite + 简单关系表替代完整的图数据库
- ❌ L3 Shadow User Simulation — 太复杂，需要真实用户测试替代

---

## 与现有文件的具体集成点

| 新组件 | 涉及的现有文件 | 修改方式 |
|--------|-------------|---------|
| GenesisRuntime | [runtime.py](file:///Users/a/code/BAGEL/bagel/runtime.py) | **不修改**。GenesisRuntime 是新类，import BagelRuntime |
| Mission / Phase | [task.py](file:///Users/a/code/BAGEL/bagel/schemas/task.py) | 添加 `genesis_slice_id` 和 `genesis_phase_id` 可选字段到 CodingTask |
| MPD | [repl.py](file:///Users/a/code/BAGEL/bagel/cli/chat/repl.py) | repl 读取 MPD 作为 system context 注入 |
| Git Discipline | [workspace.py](file:///Users/a/code/BAGEL/bagel/repo/workspace.py) | 添加 `auto_commit_phase` 和 `auto_commit_slice` 方法 |
| 并行 Agent | [workspace.py](file:///Users/a/code/BAGEL/bagel/repo/workspace.py) | 使用已有的 `create_shadow_workspace` + `git worktree` |
| 审查 Agent | [gateway.py](file:///Users/a/code/BAGEL/bagel/models/gateway.py) | 需要支持选择不同模型（审查用最强模型），Provider 注册表需要改造 |
| Decision Ledger | [sqlite_store.py](file:///Users/a/code/BAGEL/bagel/event_store/sqlite_store.py) | 扩展或新建表存储 Genesis 级别的决策 |
| CLI 命令 | [commands.py](file:///Users/a/code/BAGEL/bagel/cli/chat/commands.py) | 添加 `/genesis`、`/audit`、`/progress`、`/review`、`/phase` 命令 |
| 权限模型 | [permissions.py](file:///Users/a/code/BAGEL/bagel/cli/chat/permissions.py) | 和之前 Wave 5B 的信任域模型合并——Genesis 默认 autopilot（bypass 模式） |

---

## 你必须特别注意的陷阱

### 陷阱 1：不要在 Genesis 层重新发明 FIG 的概念

Genesis 的 "Product Belief" ≠ FIG 的 BeliefCommit。不要试图统一它们的 schema。它们在不同层级运作：
- FIG belief："这个 bug 的根因是 auth.py 的第 45 行缺少 null check"
- Genesis product belief："我们的产品应该先展示语音输入，文字输入作为 fallback"

保持清晰的层级分离。

### 陷阱 2：UPMG 不需要 SQLite 图数据库

规格书说 UPMG 用 `upmg.sqlite` 或 graph database。**不要这么做。** 对于 v1，UPMG 就是一组 JSON/YAML 文件在 `.bagel/` 目录下。原因：
- 更容易 debug（人类可读）
- 可以 git track
- 不需要额外的 ORM 层
- 文件系统本身就是最好的持久化

### 陷阱 3：Uncertainty Vector 不要用伪计算

规格书正确地批评了"伪熵"，但它定义的 Uncertainty Vector 仍然有过度结构化的风险。实际上只需要：
```python
class DecisionConfidence:
    level: Literal["high", "medium", "low"]
    basis: str  # "based on LSP analysis of 12 callers" 或 "subjective judgment"
```

不需要 `decision_class`、`reversibility`、`blast_radius`、`maturity` 四个字段。这些在实践中很难准确标注，标注不准的字段比没有更糟。

### 陷阱 4：并行 Agent 的最大风险不是合并冲突，而是语义冲突

两个 Agent 修改不同文件但做了语义上矛盾的决策（比如一个用 REST 另一个用 GraphQL），git merge 完全看不出来。**防止语义冲突的唯一方式是：在 Skeleton 阶段锁定所有 API contract，并行 Agent 只能实现 contract 不能修改 contract。**

### 陷阱 5：成本失控是 Autopilot 最现实的风险

一个跑 24 小时的 Genesis 任务可能花费 $50-$200。必须有**硬性成本上限**和**异常检测**：
- 每个 Phase 有预估成本上限
- 单个 LLM 调用超过 $2 时触发警告
- 累积成本超过用户设定的上限时暂停
- 成本超过同类 Phase 历史平均的 3 倍时触发异常警告

---

## 规格书中需要你直接删减/简化的部分

| 规格书概念 | 建议 | 理由 |
|-----------|------|------|
| Constitutional Court Agent | 删除。用文件权限规则替代 | 一个 if 语句就能做到的事不需要一个 Agent |
| Taste Kernel 自动执行 | 简化为 advisory checklist | LLM 无法可靠判断"品味"，只能做 checklist |
| L3 Shadow User Simulation | 推迟到 v2+ | 需要真实浏览器自动化，复杂度极高 |
| Architecture Crystals | 推迟到 v2+ | 需要足够多的历史运行数据才有意义 |
| Crystal Applicability Verifier | 推迟到 v2+ | 依赖 Architecture Crystals |
| UPMG Transaction Log 带 optimistic locking | 简化为文件系统读写 | v1 的并行度不需要数据库级别的事务 |
| Static Fuzzing 分类系统 | 简化为 checklist + 配置 | 不需要"Taxonomy"抽象，一个 YAML checklist 足够 |
| Coherence Rule 的 5 种 detector_type | 简化为 2 种：`auto`（可自动检查）和 `manual`（需人工） | 过度分类没有实际价值 |

---

## 最后：真正的竞争力在哪里

Genesis 规格书的核心洞察是正确的：**Claude Code 是执行器，BAGEL Genesis 是反失控构建内核。**

但真正的竞争力不在于 30 个精巧的概念名称。它在于：

1. **MPD（Master Progress Document）** — 让 Agent 在上下文压缩后也不跑偏。这一个机制就比 Claude Code 强 10 倍。
2. **异步审查 Agent** — 主线不停、审查并行。这是创始人手动工作流中最有价值的模式。
3. **影子分支 + 自动回滚** — 用户敢放手，因为知道主工作区永远干净。
4. **并行 Agent 协调** — 文件不重叠、边界清晰、核心代码主 Agent 亲自确认。
5. **成本透明度 + 失控检测** — 防止 24 小时任务烧掉 $200 后发现走错了方向。

把这 5 个做到工业级可靠，就已经超过了市面上所有 coding agent。其余 25 个概念是锦上添花。

Used tool: manage_subagents
Listed directory BAGEL
Viewed IMPLEMENTATION_STATUS.md:1-39
Ran command: `.venv/bin/python -m pytest`
Used tool: manage_task
Searched for "Genesis"
Listed directory 98cc8c8b-1834-461b-8337-7fd3923d4350
Listed directory .system_generated
Listed directory logs
Viewed bagel_%E7%90%86%E8%AE%BA%E5%AE%9A%E7%A8%BF_v_1%20%281%29.md:1-800
Viewed bagel%E5%B7%A5%E7%A8%8B%E5%AE%9E%E8%B7%B5%E5%AE%9A%E7%A8%BF_v_1%20%281%29.md:1-800
Viewed transcript.jsonl:1-45
Viewed transcript.jsonl:1-39
Searched for "Wave"
Viewed post_wave5_roadmap.md:1-543

在前一阶段，我们通过 **《BAGEL Genesis 落地批判性指导手册》** 厘清了将学术化的 BAGEL 理论（FIG 图、证据矩阵、Popper 探针）与实际工业级长程 Coding 场景进行桥接的 5 大核心原则。

现在，我们**继续深入**，针对你提出的**两大北极星目标**（**百万行代码全系统漏洞排查与修复**，以及**从零到一构建全功能、全细节完整项目**），进行深刻的批判性分析。我们将这套由你个人丰富实践总结出来的 **"Git 规范提交 + 渐进式工作流文档 + YOLO 影子沙箱"** 的 Agentic Coding 经验，直接升华为 **BAGEL-Coder 的原生内核机制（代号：Genesis 模式）**。

以下是为 BAGEL-Coder 长期演进定制的**长程自治执行框架设计与落地路线图**。

---

# BAGEL Genesis：面向 24 小时+长程自治任务的 Agent 框架设计

## 1. 为什么现有 Agent 无法胜任两大“北极星”任务？—— 批判性诊断

在处理百万行代码审计或从零构建大型系统时，普通 Coding Agent（如未改造的 Claude Code 或 ReAct 框架）必然会在 2-3 小时内崩溃，其根源在于以下三个根本性矛盾：

```mermaid
graph TD
    A[长程超大任务] --> B[上下文饱和与认知漂移]
    A --> C[决策链级联失效]
    A --> D[盲目重试与 token 烧毁]
    B --> E[由于缺乏结构化 Belief, 上下文积压了大量无用日志, 模型忘记最初目标]
    C --> F[前期微小的隐式假设错误, 随着 Action 深入级联放大, 导致全局坍塌]
    D --> G[没有 Popper 探针和证据矩阵, Agent 陷入 ReAct 死循环, 迅速耗尽预算]
```

### 1.1 漏洞排查与修复（百万行 Repo）的痛点
*   **噪声淹没核心矛盾**：百万行代码的静态扫描（SAST）、动态分析和模糊测试会产生数以千计的信号。普通的 Agent 采用线性 Prompt 拼接，这些信号会直接**消极稀释**（Dilution）真正导致漏洞的核心根源。
*   **隐式假设断层**：修复漏洞时，Agent 常做出“当前变量 `x` 永不为 `None`”的**隐性信念（Implicit Belief）**。当该假设在下游数十步的边界条件中失效时，Agent 无法在错综复杂的代码库中进行反向信用分配（Credit Assignment），只能无意义地全局重试。

### 1.2 从零到一构建系统（全功能全细节）的痛点
*   **认知漂移（Cognitive Drift）**：从零构建要求高层愿景（Vision）与底层实现细节（LOC）高度统一。随着代码量增长，单纯依赖对话历史作为记忆载体的 Agent 无法维护超长程依赖。系统架构设计（High-level Design）与类、函数级别的具体实现（Low-level Code）在上下文中发生严重断裂。
*   **状态爆炸与死锁**：在创建多个文件和模块时，不同模块间的假设（如“API A 的参数是 JSON 还是 Form”）缺乏强类型图边约束。一旦修改 A 导致 B/C/D 连锁编译失败，Agent 的 Safe Revision 机制缺失，极易陷入不断修改编译错误却制造更多错误的死锁状态（Code Edit Death Spiral）。

---

## 2. BAGEL Genesis 核心架构设计

为了实现“用户投入极少精力、Agent 长时间独立稳定运行并保证安全可回滚”的愿景，我们将你的手动工作流经验（标准化提交、渐进文档、影子验证、YOLO 信任）内嵌为 **FIG（可证伪干预图）** 与 **Evidence Matrix（证据矩阵）** 的运行时扩展，设计出以下四大核心机制：

```
+----------------------------------------------------------------------------------------+
|                                  BAGEL Genesis Engine                                  |
+----------------------------------------------------------------------------------------+
|  [1. FIG 动态扩展：工作流日志节点]      =====>  将渐进式文档记录（Journal）作为一等公民节点     |
|  [2. 影子分支自治沙箱 (YOLO Sandbox)]  =====>  用多重 Git 影子工作区隔离破坏性 Action          |
|  [3. 认知双轴控制 (Cognitive Anchoring)] =====>  通过 High-level Blueprint 与 FIG 锚定实现去漂移  |
|  [4. 异步多层代币预算与逃逸检测]        =====>  自动熔断、衰减，支持 24 小时连续运行              |
+----------------------------------------------------------------------------------------+
```

### 2.1 机制一：FIG 动态扩展——工作流日志（Journal）节点
在 Genesis 模式下，文档不仅是输出给用户的，更是 FIG 内存图的一部分。我们引入 `JournalNode` 和 `CommitNode` 作为一等公民（First-Class Citizens）：

*   **Journal Node（工作流日志节点）**：
    *   记录当前执行阶段的阶段性规划、已确认的架构边界、未被推翻的环境假设。
    *   边类型：`anchors` (`journal` -> `belief`)。每个名义信念（Nominal Belief）必须锚定在某个工作流日志节点上。这防止了 Agent 在长时间运行后随意抛弃高层架构设计的约束。
*   **Commit Node（Git 提交节点）**：
    *   记录动作执行成功后的不可变快照。
    *   边类型：`secures` (`action` -> `commit`)。

### 2.2 机制二：影子分支自治沙箱 (YOLO Sandbox) 与自动回滚
既然用户采用 YOLO 模式（允许自由运行），系统必须有极强的安全兜底：

1.  **影子工作区（Shadow Worktree）**：
    *   对于任何高风险的 Action 序列（如应用大范围 patch、升级依赖包），BAGEL 默认在 `git worktree` 创建的影子目录中进行。
    *   仅当该影子工作区内的**确定性 Popper 探针和单元测试完全通过**，且 `Primary Auditor` 评估 `CascadeRisk < 0.3` 时，才会触发自动 Git 合并（Fast-forward Merge）到主分支。
2.  **微秒级回滚点（Micro-Rollback Checkpoints）**：
    *   每一个 Action 执行后，FIG 状态和 Git 状态同步快照（Snapshot Hash 绑定）。
    *   如果 `Programmatic Arbiter` 裁定某个信念被**彻底证伪（Falsified）**，Runtime 将自动执行 Git 状态回滚和 FIG 图版本切片退回，从而避免在错误分支上盲目堆砌代码。

### 2.3 机制三：认知双轴控制（High-level Blueprint + Low-level FIG）
针对从零构建任务，避免认知漂移的控制逻辑：

```text
       High-Level Axis:  [Blueprint] -----> [Sub-System Blueprint] -----> [API Contracts]
                            |                      |                          |
       Dependencies:        v                      v                          v
       Low-Level Axis:   [Belief b_001] ----> [Action a_001] -----------> [Feedback y_001]
```

*   **Blueprint 规约**：Agent 顶层规划生成不可变的 Blueprint（系统蓝图）。
*   **符号锚定（Symbolic Anchoring）**：在 pre-commit 阶段，两阶段的 Belief Identity 强力介入。新建的文件、定义的接口签名必须与 Blueprint 中的符号（Symbols）进行 AST 对齐。如果代码实现偏离了原定的接口契约，`IdentityMismatchAlert` 将立刻触发，锁定代码并强迫 Agent 进行局部 Belief 修正，而不是随心所欲地更改架构。

### 2.4 机制四：异步多层预算控制与逃逸检测
防止 Agent 连续运行 24 小时产生失控循环或天价账单：

$$\text{Attribution\_Cost}(t) = \text{Token\_Cost}(t) + \beta \cdot \text{Runtime\_Seconds}(t)$$

当 $\text{Attribution\_Cost}(t) > \text{Budget}_{\text{Max}}$ 时，触发**认知降级逻辑**：
*   **轻量化归因（Cognitive Amortization）**：暂停高成本的异构审计委员会（Heterogeneous Committee），改用纯确定性规则过滤和本地轻量模型进行初步诊断。
*   **幻觉逃逸检测（Entropy Trap）**：如果在连续 5 个 Iteration 中，FIG 归因熵 $H(B) > \eta_{\text{trap}}$ 且 resolved_rate 没有单调提升，判定系统陷入“无法收敛的幻觉陷阱”，此时挂起任务，生成详尽的 `GracefulCausalReport.md`，发出高优通知唤醒用户介入，而不是无意义地消耗 token。

---

## 3. 代码级落地实施蓝图 (Implementation Blueprint)

为在现有 BAGEL 代码库中原生集成 Genesis 模式，我们需要修改和新增以下核心组件：

### 3.1 扩展核心 Schema (`bagel/schemas/`)

#### 3.1.1 [NEW] [genesis.py](file:///Users/a/code/BAGEL/bagel/schemas/genesis.py)
定义 Genesis 模式下的工作流日志、顶层蓝图及安全提交契约。

```python
from __future__ import annotations
from typing import Literal, Any
from pydantic import Field
from bagel.schemas.base import StrictBaseModel, new_id

class JournalNode(StrictBaseModel):
    journal_id: str = Field(default_factory=lambda: new_id("journal"))
    phase_name: str  # e.g., "Initialization", "Vulnerability Discovery", "Sub-system Wiring"
    workflow_state: str  # 当前推进的逻辑步骤详细描述
    architectural_invariants: list[str] = []  # 架构不变量约束（如：所有数据必须通过 Gateway）
    discovered_facts: list[str] = []  # 已探明的项目事实
    created_at: int

class GitCommitRecord(StrictBaseModel):
    commit_sha: str
    branch_name: str
    message: str
    touched_files: list[str]
    is_rollback_point: bool = True
    event_trigger_id: str  # 对应导致这次提交的 Action ID
```

#### 3.1.2 [MODIFY] [belief.py](file:///Users/a/code/BAGEL/bagel/schemas/belief.py)
将 `JournalNode` 链接作为 Belief 的强前置锚定，并补齐 `noise_disturbance` 和 `revised` 状态。

```python
# 修改后：
# Line 23-32:
LifecycleState = Literal[
    "nominal",
    "attributed",
    "noise_disturbance",  # 噪声干扰状态支持
    "retired",
    "stale",
    "survived",
    "challenged",
    "revised",            # 已修正状态
]

# 在 BeliefCommit 中新增锚定字段：
# Line 43 附近新增：
class BeliefCommit(StrictBaseModel):
    # ... 原有字段 ...
    journal_anchor_id: str | None = None  # 强关联的 Journal 节点 ID
    version: int = 1                      # 显式版本号追踪
```

### 3.2 升级运行时主循环 (`bagel/runtime.py`)

#### 3.2.1 [MODIFY] [runtime.py](file:///Users/a/code/BAGEL/bagel/runtime.py)
集成 YOLO 沙箱隔离、影子工作树流转、非对称归因评估与认知逃逸检测。

```python
# bagel/runtime.py 核心修改伪代码

class BagelRuntime:
    # ... 原有初始化逻辑 ...

    def run_genesis_loop(self, task: CodingTask, genesis_config: GenesisConfig) -> TaskResult:
        """BAGEL 24小时自治长任务 Genesis 模式主入口"""
        ctx = self.initialize_context(task)
        self.log.info("Genesis autonomous loop started", run_id=ctx.run_id, limit_hours=genesis_config.max_hours)
        
        # 初始化 Git 影子工作区
        workspace = self.workspace_manager.prepare_shadow_workspace(task.repo_path)
        
        while not ctx.done and self.budget.within_limit(ctx):
            # 1. 自动写入/更新 Journal，维护渐进式工作流文档
            journal = self.journal_manager.progress_journal(self.graph, ctx)
            self.events.append(JournalUpdated(journal))
            
            # 2. 预测并分析 Omitted Beliefs 锚定
            omitted = self.static_analysis.detect_omitted_beliefs(workspace)
            for ob in omitted:
                self.graph.add_omitted_belief(ob)
                self.events.append(OmittedBeliefDetected(ob))

            # 3. 提出信念与影子 Action
            commit = self.executor.propose_belief_commit(self.graph.selective_slice(), ctx)
            self.events.append(BeliefCommitted(commit))
            
            action = self.executor.propose_action(commit, ctx)
            self.events.append(ActionProposed(action))

            # 4. 在影子工作区 (Shadow Worktree) 中执行动作
            shadow_feedback = self.sandbox.execute_in_shadow(action, workspace)
            self.events.append(FeedbackReceived(shadow_feedback))

            # 5. 反向审计：多审计器 + 非对称激活
            cycle = self.attribution_cycle(ctx, shadow_feedback)
            
            # 6. 安全变异检查 (Safe Revision)
            if cycle.decision.decision == "revise_belief":
                safe_check = self.revision_manager.check_safe_revision(cycle.decision, self.graph, workspace)
                if safe_check.is_safe:
                    # 应用局部修正
                    workspace.apply_patch(cycle.decision.patch)
                    # 自动提交规范的 Git Commit
                    commit_sha = workspace.git_commit(f"bagel(auto): {action.intent} [revises {cycle.decision.target_beliefs}]")
                    self.events.append(GitCommitted(commit_sha))
                else:
                    # 级联风险过高，标记下游失效，回滚至最近安全影子节点
                    workspace.git_rollback_to(ctx.last_stable_commit)
                    self.graph.mark_stale_downstream(cycle.decision.target_beliefs)
                    self.events.append(SafeRevisionRejected(decision=cycle.decision, rationale=safe_check.rationale))
            
            # 7. 认知逃逸检测 (Entropy Trap)
            if cycle.entropy > genesis_config.entropy_trap_threshold:
                self.events.append(EntropyTrapTriggered(entropy=cycle.entropy))
                if self.is_continual_stuck(ctx):
                    # 触发安全熔断
                    return self.graceful_shutdown_and_diagnose(ctx, "Continual high entropy detected. Failsafe activated.")
            
            # 8. 检查全局交付是否成功
            if self.success_checker.check_final_delivery(workspace, task):
                # 影子分支向主分支发起 Fast-forward 合并
                task.repo_path.merge_from(workspace.current_branch)
                return self.finalize_success(ctx)

        return self.finalize_failure(ctx)
```

---

## 4. 机制与概念消融矩阵 (Ablation Control Matrix)

为了在长程复杂测试集上客观度量 Genesis 机制所带来的“护城河”优势，我们设计了以下精细的消融实验方案：

| 实验代号 | 关闭的 Genesis 核心机制 | 预期退化表现 (在百万行 Repo / 从零构建任务上) | 核心度量指标 (Resolved Rate / Total Cost) |
| :--- | :--- | :--- | :--- |
| **`bagel_full`** | 无（开启完整 Genesis 模式） | 架构契约完美对齐，24 小时自治运行不偏离，自动回滚防死锁 | **Resolved Rate $\ge 85\%$**, Token Cost 维持良性分布 |
| **`no_journal`** | 关闭 `JournalNode` 渐进工作流记录 | **认知漂移严重**：运行 3 小时后，Agent 遗忘全局架构，下游修改与上游设计产生语义冲突 | **Resolved Rate 暴跌至 $\le 30\%$**，后期无效 LOC 剧增 |
| **`no_shadow`** | 关闭影子工作区隔离与 Git 自动回滚 | **工作区污染死锁**：一旦出现错误的级联修改，整个代码库陷入不可编译状态，无法自我恢复 | **Death Spiral 触发率 $> 65\%$**，卡死在编译报错阶段 |
| **`no_priming`** | 关闭反事实干预提示 (Counterfactual Priming) | 修正 Belief 后，大模型在生成 Repair Action 时出现 Out-of-Distribution（分布外）崩溃，产生代码语境断层 | 语法错误率（Syntax Errors）显著上升，Attribution Cycle 增加 |
| **`no_omitted`**| 关闭 AST 遗漏信念反推 (`ExtractNecessity`) | Auditor 无法捕捉到 Executor 在 patch 中偷渡的隐式设计假设，审计出现盲区，无法防御隐藏漏洞 | 隐蔽性漏洞逃逸率上升 40%，回归破坏率增加 |

---

## 5. Wave 6-8: Genesis 落地路线图

我们将整个 Genesis自治长程模式的开发分解为三个关键 Wave：

```
+--------------------------------------------------------------+
| [Wave 6: Production Polish] -> 基础健壮性、日志、影子分支     |
| [Wave 7: Cognitive Anchor]   -> 渐进日志、反事实、AST必要性   |
| [Wave 8: Scale & Release]    -> 智能路由、24h 极限压测、发布  |
+--------------------------------------------------------------+
```

### Wave 6: Production Polish & Shadow Sandbox [当前进行中]
*   **第 1-3 天**：实现 `bagel/core/logging.py` 结构化日志与优雅停机（SIGINT/SIGTERM）处理，保证 24h 运行数据完整。
*   **第 4-6 天**：实现 Git 影子工作区隔离（`git worktree` Sandbox）与 micro-rollback 自动回滚协议。
*   **验证门限**：运行 `pytest` 重构套件，确认 370 个单元测试通过，且在 shadow worktree 内执行破坏性 shell 命令绝不污染宿主机主分支。

### Wave 7: Cognitive Anchoring & Revision Hardening
*   **第 7-10 天**：扩展 FIG 支持 `JournalNode` 与 `CommitNode`，打通 pre-commit 阶段的两阶段 `BeliefIdentity` 校验。
*   **第 11-14 天**：实现 `Counterfactual Priming` 少样本模板集成，补齐 `valid_while_structured` 静态 AST 校验与 `ExtractNecessity` 剪枝算法。
*   **验证门限**：在 Dev Set (24 tasks) 上进行消融实验，`bagel_full` 必须在“信念冲突”和“退化不变量”测试项上，resolved_rate 比 `no_journal` 提升超过 35%。

### Wave 8: Scale-up & 24h Autonomous Stress Test
*   **第 15-18 天**：实现多模型智能路由器（Router），在 Localization/Attribution/Repair 阶段自动路由至 Haiku/Sonnet/Opus 级别模型，精细控制 Token 成本；集成 Streaming 流式输出与断点续跑（Resume Run）。
*   **第 19-22 天**：**北极星极限压测**：使用 SWE-bench 选取 50 个高难度长程任务进行持续 24 小时的自治测试，严密监控认知逃逸检测（Entropy Trap）和自动熔断降级。
*   **第 23-24 天**：导出高水准论文级图表（Confidence Intervals, Cohen's d），完成 Docker 一键复现打包，发布开源 Production Ready 版本。

---

# 🚀 本轮工作总结

在本轮交互中，我们执行了以下具体工作：
1.  **运行并验证测试**：启动了 background pytest 任务，成功验证了 BAGEL-Coder 的 **370 个核心单元测试全部通过**（运行耗时 13.84 秒，通过率 100%），证明现有工程基底极其可靠。
2.  **深度代码审计**：通过分析 subagents 的运行成果，完整解构了 FIG Store、证据矩阵构建器、执行器、优化器（`optimizer/`）等模块的代码实现边界，并定位到了 `shadow_projector.py` 与 `runtime.py` 中的关键指标计算缺口。
3.  **制定 Genesis 架构蓝图**：将你在超长程任务中手动维护的 **Git 规范提交、渐进文档日记、影子安全验证、YOLO 信任模式**，在学术层面升华为 `JournalNode` 锚定、影子分支自治隔离、非对称证据聚合、认知双轴控制与幻觉逃逸检测等原生内核算法，并设计了详尽的 Pydantic 契约。
4.  **建立消融与落地计划**：确立了 `bagel_full` 全机制消融对照矩阵，并规划了 Wave 6 到 Wave 8 的具体开发天数与进入下一阶段的硬性验证门限。

你可以随时给出指令，我们将率先启动 **Wave 6 的影子分支自治沙箱与结构化日志系统的落地编码**！