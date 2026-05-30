# BAGEL-Coder 工程实践定稿 v1.1

**项目代号**：BAGEL-Coder  
**理论底座**：BAGEL — Belief Attribution Graphs for Executable-feedback Learning  
**工程目标**：构建一个可复现、可扩展、可开源、可量化评测的长程 Coding Agent Runtime，使同一基座模型在固定预算下获得更高的失败恢复率、最终交付成功率与工程可靠性。  
**核心原则**：不是做一个简陋 demo，而是把 BAGEL 理论完整工程化，形成可用于论文实验、开源项目和未来产品化的高质量 Agent Runtime。

**v1.1 更新重点**：本版补齐落地前的关键理论与工程缺口：Feedback Coupling 的双时序生命周期、Belief Identity 的两阶段 bootstrap、Evidence Matrix 的非对称证据聚合、CascadeRisk 的可计算定义、`attribution_cycle` 的展开流程、`valid_while` 的结构化检测、Probe Type-Probing、Git Worktree Shadowing、ExtractNecessity 剪枝，以及第一个 tensor broadcasting mismatch case study 建议。

---

## 0. 总体目标与成功标准

BAGEL-Coder 的最终目标不是“比某个模型第一轮回答更聪明”，而是：

> **在相同模型、相同工具权限、相同 token / 时间 / 执行预算下，通过可证伪信念归因、异构审计、证据裁决和安全修正，显著提升长程软件任务的最终交付质量。**

工程成功不以“系统跑起来”为标准，而以以下能力为标准：

1. **可完成真实 repo-level coding tasks**：能读取 issue、定位代码、生成 patch、运行测试、分析失败并修正。
2. **可证明失败后恢复能力强**：不是只看 first-pass success，而是重点看 recovery-after-first-failure。
3. **可量化击败强 baseline**：尤其是同预算 Best-of-N + Verifier、ReAct-style agent、Reflexion-style agent、fixed multi-agent。
4. **可复现实验链路**：每次 agent 运行均有不可变事件日志、图快照、模型调用记录、patch diff、测试输出。
5. **可开源复用**：架构清晰、模块解耦、接口稳定、文档完整、单元测试充分、可替换模型与工具后端。
6. **可迁移扩展**：Coding 是第一战场，但运行时设计应能扩展到 GUI / 游戏 / 深度学习框架修复 / fuzzing。

---

## 1. 非目标与边界

第一阶段不要试图一次性实现全部宏大愿景。必须避免工程过载。

### 1.1 第一阶段非目标

- 不训练新大模型。
- 不微调本地 LLM。
- 不实现 token-level attention mask。
- 不构建大型分布式图数据库。
- 不承诺覆盖所有软件任务。
- 不把 Amortized Failure Memory 作为第一阶段核心闭环。
- 不做没有评测协议的花哨 demo。

### 1.2 第一阶段必须完成

- FIG：Falsifiable Intervention Graph。
- 不可变事件流。
- Executor pre-commit。
- Shadow Fingerprint Graph。
- Independent Auditor。
- Evidence Matrix。
- Programmatic Arbiter。
- Adversarial / falsification probe。
- Safe Revision。
- Sandbox execution。
- 同预算 benchmark harness。

---

## 2. 核心工程哲学

### 2.1 Evidence over debate

多 Agent 不是自然语言辩论。任何分歧必须落到：

```text
belief -> probe -> executable feedback -> evidence matrix -> arbiter update
```

### 2.2 Event-sourced by default

所有关键状态变化必须进入不可变事件流。系统中的任何结果都必须能够 replay。

### 2.3 Local before global

失败后优先做局部归因、局部证伪、局部修正。只有当 Safe Revision 不成立时，才扩大范围或全局重试。

### 2.4 Model-agnostic runtime

BAGEL-Coder 不是某个模型的 wrapper。模型只是运行时中的可替换生成器、审计器或解释器。

### 2.5 Sandbox-first execution

任何代码编辑、测试、命令执行都必须在隔离环境中完成，保留完整日志和资源限制。

### 2.6 Research-grade reproducibility

每次实验必须能重放：

- 输入任务；
- repo snapshot；
- model id；
- prompt hash；
- output hash；
- event stream；
- graph snapshots；
- commands；
- test logs；
- final diff；
- metrics。

### 2.7 Nominal first, attributed later

Feedback Coupling 不能作为 Belief 的前向入图条件，因为在 pre-commit 阶段 Action 和 Feedback 尚未发生。工程上必须区分两类状态：

```text
Nominal Belief:
  前向注册期成立。
  满足 action-relevance、falsifiability、intervenability-by-design。

Attributed Belief:
  反向审计期成立。
  经过 attribution cycle 或 probe 后，确认其干预与外部 feedback 变化存在经验耦合。
```

因此，`validate_belief_commit` 只做前向结构约束校验；`feedback_coupling` 是事后质量验证，用于 attribution quality、belief survival 统计和后续 failure memory。

### 2.8 Asymmetric falsification

一个强矛盾信号比大量无关通过信号更重要。Evidence aggregation 必须避免“99 个无关测试通过淹没 1 个核心测试失败”的消极稀释问题。Arbiter 应采用非对称因果激活，而非朴素线性加和。

---

## 3. 总体架构

```text
BAGEL-Coder
├── Runtime Orchestrator
├── Event Store / Provenance Layer
├── FIG Graph Layer
├── Model Gateway
├── Executor Agent
├── Auditor Agent(s)
├── Probe Engine
├── Evidence Matrix Builder
├── Programmatic Arbiter
├── Safe Revision Manager
├── Sandbox Execution Engine
├── Repository Workspace Manager
├── Evaluation Harness
├── Observability / Trace Dashboard
└── CLI / API / Experiment Runner
```

### 3.1 推荐技术栈

第一阶段推荐：

```text
Language: Python 3.11+
Schemas: Pydantic v2
Graph: NetworkX MultiDiGraph
Persistent Store: SQLite WAL
Sandbox: Docker / local isolated worktree
Repo Operations: git worktree + git diff + patch apply
Test Execution: pytest / unittest / project-specific command adapter
Static Analysis: Python ast, tree-sitter optional, ruff, mypy optional
Property-based Testing: Hypothesis optional
Model APIs: OpenAI / Anthropic / Gemini / DeepSeek adapters
CLI: Typer or Click
Logging: structlog / standard JSON logging
Metrics: JSONL + SQLite + optional MLflow/W&B later
```

后续可扩展：

```text
Vector Memory: LanceDB / Chroma / FAISS
Graph DB: Kuzu if graph query becomes bottleneck
Distributed Runs: Ray / Celery / Kubernetes jobs
Dashboard: FastAPI + React / Streamlit for internal analysis
```

---

## 4. 分层架构设计

## 4.1 Runtime Orchestrator

Runtime Orchestrator 是主循环控制器。它不直接做推理，而是调度各模块。

职责：

- 加载任务与 repo；
- 创建 workspace；
- 初始化 FIG；
- 调用 Executor 生成 BeliefCommit / ActionProposal；
- 执行动作；
- 触发审计；
- 构建 Evidence Matrix；
- 调用 Arbiter；
- 执行 Safe Revision；
- 记录所有事件；
- 输出 final artifact 和 trace report。

伪代码：

```python
class BagelRuntime:
    def run_task(self, task: CodingTask) -> TaskResult:
        ctx = self.initialize_context(task)
        while not ctx.done and ctx.budget.remaining():
            graph_slice = self.graph.select_active_slice(ctx)
            commit = self.executor.propose_belief_commit(graph_slice, ctx)
            self.validator.validate_belief_commit(commit)
            self.events.append(BeliefCommitted(commit))

            action = self.executor.propose_action(commit, graph_slice, ctx)
            self.validator.validate_action(action)
            self.events.append(ActionProposed(action))

            feedback = self.sandbox.execute(action, ctx.workspace)
            self.events.append(FeedbackReceived(feedback))
            self.graph.update_from_feedback(feedback)

            if self.success_checker.is_success(ctx):
                return self.finalize_success(ctx)

            cycle = self.attribution_cycle(ctx, feedback)
            self.revision_manager.apply_decision(cycle.decision, ctx)

        return self.finalize_failure(ctx)

    def attribution_cycle(self, ctx: RuntimeContext, feedback: FeedbackNode) -> AttributionCycleResult:
        """Failure-time attribution pipeline.

        This function is intentionally explicit because it is the core BAGEL loop.
        It must remain decomposable for ablation and debugging.
        """
        snapshot = self.graph.freeze_snapshot(ctx.run_id)
        self.events.append(AttributionCycleStarted(snapshot_id=snapshot.id, feedback_id=feedback.feedback_id))

        shadow = self.graph.project_shadow_graph(snapshot.id)
        self.events.append(ShadowGraphProjected(snapshot_id=snapshot.id, shadow_id=shadow.id))

        samples = self.local_attributor.sample_candidates(shadow, feedback, k=ctx.config.attribution.k_samples)
        entropy = empirical_entropy(samples)
        high_impact = self.graph.has_hub_belief_challenged(shadow, feedback)

        if entropy > ctx.config.arbiter.entropy_threshold or high_impact:
            audits = self.audit_committee.run_heterogeneous_audit(shadow, feedback)
        else:
            audits = [self.primary_auditor.audit(shadow, feedback)]

        raw_matrix = self.evidence_builder.build(shadow, feedback, audits)
        matrix = self.evidence_builder.apply_signal_quality_and_credibility(raw_matrix)
        self.events.append(EvidenceMatrixBuilt(matrix_id=matrix.matrix_id))

        probe_candidates = self.probe_engine.propose_from_matrix(matrix, shadow)
        valid_probes = []
        for probe in probe_candidates:
            sanity = self.probe_sanity_checker.check(probe, ctx.workspace)
            self.events.append(ProbeSanityChecked(probe_id=probe.probe_id, result=sanity.status))
            if sanity.accepted:
                result = self.probe_engine.execute(probe, ctx.workspace)
                valid_probes.append(result)
                self.events.append(ProbeExecuted(probe_id=probe.probe_id, result=result.feedback_id))

        if valid_probes:
            matrix = self.evidence_builder.update_with_probe_results(matrix, valid_probes)

        decision = self.arbiter.decide(matrix, self.graph)
        safe = self.revision_manager.check_safe_revision(decision, self.graph, ctx.workspace)
        decision.safe_revision_required = not safe.is_safe
        self.events.append(ArbiterDecisionMade(decision_id=decision.decision_id))
        self.events.append(SafeRevisionChecked(decision_id=decision.decision_id, result=safe.status))

        return AttributionCycleResult(snapshot=snapshot, shadow=shadow, matrix=matrix, decision=decision, safe_revision=safe)
```

---

## 4.2 Event Store / Provenance Layer

### 4.2.1 设计原则

底层真相源必须是不可变事件流。

任何状态变化不得直接覆盖旧状态，只能 append 新事件。

### 4.2.2 SQLite 表结构

```sql
CREATE TABLE events (
  event_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  graph_version INTEGER NOT NULL,
  event_type TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  actor TEXT,
  model_id TEXT,
  prompt_hash TEXT,
  output_hash TEXT
);

CREATE TABLE nodes (
  node_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  graph_version INTEGER NOT NULL,
  node_type TEXT NOT NULL,
  status TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  updated_at INTEGER NOT NULL
);

CREATE TABLE edges (
  edge_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  graph_version INTEGER NOT NULL,
  src_node_id TEXT NOT NULL,
  dst_node_id TEXT NOT NULL,
  edge_type TEXT NOT NULL,
  payload_json TEXT,
  created_at INTEGER NOT NULL
);

CREATE TABLE artifacts (
  artifact_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  artifact_type TEXT NOT NULL,
  path TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  metadata_json TEXT,
  created_at INTEGER NOT NULL
);

CREATE TABLE snapshots (
  snapshot_id TEXT PRIMARY KEY,
  run_id TEXT NOT NULL,
  task_id TEXT NOT NULL,
  graph_version INTEGER NOT NULL,
  serialized_graph_path TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  created_at INTEGER NOT NULL
);
```

### 4.2.3 必须记录的事件类型

```text
TaskStarted
RepoPrepared
GraphInitialized
BeliefCommitted
BeliefValidated
ActionProposed
ActionExecuted
FeedbackReceived
SignalQualityLabeled
AttributionCycleStarted
ShadowGraphProjected
AuditRequested
AuditCompleted
EvidenceMatrixBuilt
ProbeProposed
ProbeSanityChecked
ProbeExecuted
ArbiterDecisionMade
BeliefRevised
BeliefRetired
BeliefStaled
ActionRegenerated
SafeRevisionChecked
TaskSucceeded
TaskFailed
FinalReportGenerated
```

---

## 4.3 FIG Graph Layer

### 4.3.1 内存图

使用 `networkx.MultiDiGraph`。

原因：

- 同一节点之间可能有多种边；
- 支持局部子图遍历；
- 支持快速原型；
- 方便序列化；
- 后续可迁移到 Kuzu 或专用 graph backend。

### 4.3.2 节点类型

```python
NodeType = Literal[
    "belief",
    "action",
    "feedback",
    "probe",
    "attribution",
    "evidence_matrix",
    "arbiter_decision",
    "artifact",
    "condensed_survivor",
    "failure_mode"
]
```

### 4.3.3 边类型

```python
EdgeType = Literal[
    "depends_on",
    "supports",
    "uses",
    "contradicts",
    "falsifies",
    "invalidates",
    "revises",
    "stales",
    "condensed_from",
    "amortizes_to",
    "generated",
    "observed",
    "explains"
]
```

### 4.3.4 图操作 API

```python
class FIGStore:
    def add_belief(self, belief: BeliefNode) -> None: ...
    def add_action(self, action: ActionNode) -> None: ...
    def add_feedback(self, feedback: FeedbackNode) -> None: ...
    def add_probe(self, probe: ProbeNode) -> None: ...

    def add_edge(self, src: str, dst: str, edge_type: EdgeType, payload: dict | None = None) -> None: ...

    def active_beliefs(self) -> list[BeliefNode]: ...
    def downstream_actions(self, belief_id: str) -> list[ActionNode]: ...
    def affected_subgraph(self, belief_id: str) -> nx.MultiDiGraph: ...
    def mark_stale_downstream(self, belief_id: str) -> None: ...
    def project_shadow_graph(self, snapshot_id: str) -> ShadowFingerprintGraph: ...
```

---

## 5. 数据契约：核心 Schema

工程上必须使用强 schema。所有模型输出必须通过 Pydantic 校验。

## 5.1 BeliefCommit

```python
class BeliefIdentity(BaseModel):
    target_object: str
    causal_role: str
    supported_action_fingerprint: str
    fingerprint_status: Literal["provisional", "confirmed", "mismatch"] = "provisional"
    fingerprint_source: Literal["intent", "symbolic_anchor", "ast", "dataflow", "hybrid"] = "intent"

class BeliefCommit(BaseModel):
    belief_id: str
    identity: BeliefIdentity
    claim: str
    evidence_refs: list[str]
    dependencies: list[str] = []
    supported_actions: list[str] = []
    falsification_condition: str
    valid_while: list[str] = []
    valid_while_structured: list[dict] = []
    invalidated_by: list[str] = []
    confidence_textual: str | None = None
    risk_level: Literal["low", "medium", "high"] = "medium"
    belief_type: Literal[
        "bug_localization",
        "causal_hypothesis",
        "environment_assumption",
        "api_contract",
        "shape_invariant",
        "dtype_invariant",
        "test_intent",
        "patch_strategy",
        "dependency_assumption",
        "other"
    ]
```

注意：`confidence_textual` 不用于统计决策，只保留作解释材料。

#### Belief Identity 两阶段 Bootstrap

Belief 必须在 Action 前 pre-commit，因此 pre-commit 阶段无法拥有真实 AST/dataflow 指纹。实现上必须支持两阶段身份确认：

```text
Phase 1: pre-commit
  supported_action_fingerprint = intent-level description
  fingerprint_status = provisional
  fingerprint_source = intent

Phase 2: after ActionProposal / patch materialization
  Runtime extracts symbolic/AST/dataflow fingerprint
  supported_action_fingerprint is backfilled or linked to confirmed fingerprint
  fingerprint_status = confirmed or mismatch
```

若实际 Action 指纹与 Belief intent 差异过大，触发 `identity_mismatch_alert`，该 Belief 不能直接用于高置信归因，必须进入 Auditor 审查。

#### valid_while 的结构化检测

`valid_while: list[str]` 只用于人类可读报告，不可作为自动检测依据。自动 staleness 检测必须优先使用 `valid_while_structured`：

```json
{
  "kind": "file_hash_unchanged | ast_symbol_unchanged | function_signature_unchanged | dependency_version_unchanged | test_contract_unchanged",
  "target": "path_or_symbol",
  "expected_hash": "sha256_or_ast_hash"
}
```

第一版若无法结构化检测某条件，则必须标记为 `report_only`，不得参与自动 staleness 决策。

---

## 5.2 ActionProposal

```python
class ActionProposal(BaseModel):
    action_id: str
    action_type: Literal[
        "code_edit",
        "test_run",
        "shell_command",
        "probe_execution",
        "repo_inspection",
        "static_analysis"
    ]
    intent: str
    supported_by_beliefs: list[str]
    expected_effect: str
    required_checks: list[str] = []
    risk: str
    target_files: list[str] = []
    command: str | None = None
    patch: str | None = None
```

强规则：高影响 action 必须至少引用一个 Belief。

---

## 5.3 FeedbackNode

```python
class FeedbackNode(BaseModel):
    feedback_id: str
    source: Literal[
        "pytest",
        "unittest",
        "compiler",
        "static_analyzer",
        "coverage",
        "sandbox",
        "custom_test",
        "manual_oracle"
    ]
    result: Literal["passed", "failed", "error", "timeout", "skipped"]
    raw_output_ref: str
    signal_quality: Literal[
        "valid_signal",
        "noisy_signal",
        "environment_error",
        "insufficient_signal"
    ]
    observed_summary: str
    touched_files: list[str] = []
    related_actions: list[str] = []
```

---

## 5.4 ProbeProposal

```python
class ProbeProposal(BaseModel):
    probe_id: str
    target_beliefs: list[str]
    target_invariant: str
    mutation_operator: str
    expected_discrimination: str
    probe_type: Literal[
        "unit_test",
        "property_test",
        "differential_test",
        "static_check",
        "trace_check",
        "minimal_reproducer"
    ]
    expected_outcomes: dict[str, str]
    risk: Literal["low", "medium", "high"]
```

---

## 5.5 EvidenceMatrix

```python
class EvidenceCell(BaseModel):
    belief_id: str
    signal_id: str
    value: Literal[-1, 0, 1]
    weight: float
    rationale: str
    auditor_id: str | None = None
    signal_role: Literal["core_contradiction", "survival", "irrelevant", "tie_breaker", "noise"] = "irrelevant"

class EvidenceMatrix(BaseModel):
    matrix_id: str
    candidate_beliefs: list[str]
    signals: list[str]
    cells: list[EvidenceCell]
    ignored_signals: list[str] = []
```

含义：

```text
+1: signal supports belief being faulty
 0: irrelevant
-1: signal supports belief survival / not faulty
```

---

## 5.6 ArbiterDecision

```python
class ArbiterDecision(BaseModel):
    decision_id: str
    ranked_beliefs: list[dict]
    entropy: float
    decision: Literal[
        "revise_belief",
        "request_probe",
        "trigger_heterogeneous_audit",
        "mark_stale",
        "broader_retry",
        "stop_failure"
    ]
    target_beliefs: list[str]
    basis_signals: list[str]
    safe_revision_required: bool = True
```

---

## 6. Model Gateway

### 6.1 目标

统一不同模型厂商的调用接口，支持：

- structured output；
- retries；
- JSON schema validation；
- prompt hashing；
- output hashing；
- cost accounting；
- latency accounting；
- model role isolation。

### 6.2 Model Roles

```python
ModelRole = Literal[
    "executor",
    "primary_auditor",
    "adversarial_auditor",
    "summarizer",
    "report_writer"
]
```

### 6.3 Role Isolation

不同角色必须使用不同 prompt template、不同 system instruction、不同 context view。

尤其：

```text
Executor sees active FIG slice.
Auditor sees Shadow Fingerprint Graph.
Arbiter sees Evidence Matrix only.
```

### 6.4 不要让模型最终裁决

LLM 只能填充结构化候选、解释证据、提出 probe。最终状态更新由程序 Arbiter 执行。

---

## 7. Executor Agent

### 7.1 职责

- 读取任务和 active FIG slice；
- 明确提出 BeliefCommit；
- 基于 BeliefCommit 提出 ActionProposal；
- 在 Arbiter 决策后执行局部修正；
- 生成 final patch 与 report。

### 7.2 Executor Prompt 要求

必须强制：

```text
Before proposing any high-impact action, emit BeliefCommit.
Every ActionProposal must reference supporting beliefs.
Every belief must include falsification_condition.
Do not hide assumptions.
If uncertain, mark as speculative_hypothesis.
```

### 7.3 防策略性隐藏

引入三类 belief responsibility：

```text
explicit_driver: 直接驱动 action，必须 pre-commit
assumed_context: 背景前提，可简写但必须可追踪
speculative_hypothesis: 探索性假说，必须低风险执行
```

若后续 Critic 发现 omitted explicit_driver，则降低 Executor ledger credibility。

---

## 8. Auditor Agent

### 8.1 Primary Auditor

职责：

- 读取 Shadow Fingerprint Graph；
- 审计 Belief 与 Action 的依赖是否完整；
- 提出 candidate faulty beliefs；
- 提出 omitted beliefs，但必须引用 trace/AST/dataflow anchor；
- 填充 Evidence Matrix 候选；
- 提出 probe。

### 8.2 Adversarial Auditor

只在高不确定或高风险时触发。

职责不是“再给意见”，而是：

> 假设 Primary Auditor 的归因是错的，设计能推翻它的最小 probe。

### 8.3 Auditor 禁止事项

- 不允许凭空发明 omitted belief；
- 不允许输出无锚点的归因；
- 不允许自然语言辩论替代 probe；
- 不允许修改 FIG，只能提出建议。

---

## 9. Shadow Fingerprint Graph

### 9.1 目的

隔离 Executor 的叙事偏见，同时给 Critic 足够语义做审计。

### 9.2 生成输入

- immutable event stream；
- active FIG；
- patch diff；
- AST summary；
- dataflow summary；
- test output summary；
- feedback quality labels。

### 9.3 包含内容

```text
atomic belief claims
belief identities
evidence references
supported actions
action fingerprints
patch diff fingerprints
AST/dataflow necessity set
raw feedback summaries
signal quality
dependency edges
candidate omitted belief anchors
```

### 9.4 排除内容

```text
Executor unstructured CoT
long natural-language self-justification
conversation filler
emotional phrasing
irrelevant logs
```

### 9.5 投影接口

```python
class ShadowGraphProjector:
    def project(self, snapshot: GraphSnapshot) -> ShadowFingerprintGraph:
        ...
```

---

## 10. Evidence Matrix Builder

### 10.1 输入

- candidate beliefs；
- feedback signals；
- probe results；
- Auditor annotations；
- signal quality weights；
- model credibility profile。

### 10.2 输出

标准 EvidenceMatrix。

### 10.3 构建规则

每个 cell 必须有：

```text
belief_id
signal_id
value in {-1,0,+1}
weight
rationale
auditor_id
```

若 signal quality 为 environment_error 或 insufficient_signal，则该信号不进入矩阵，或权重为 0。

### 10.4 非对称证据聚合原则

Evidence Matrix 不能使用朴素线性加和，否则大量无关通过信号会稀释一个核心矛盾信号。

错误示例：

```text
99 unrelated passing tests -> -99
1 core failing test -> +1
linear score = -98, causing false survival
```

BAGEL 使用非对称因果激活：

```text
contradiction_score(b_i) = max_j weight_j for cells where value=+1 and signal_role=core_contradiction
survival_score(b_i)      = sum_j weight_j for cells where value=-1 and signal_role=survival
support_density(b_i)     = contradiction_score(b_i) / (epsilon + contradiction_score + alpha * survival_score)
```

推荐默认：

```text
alpha = 0.05 ~ 0.10
```

含义：

- 一个强核心矛盾信号可直接激活修正路径；
- 大量弱 survival 信号只能缓慢降低怀疑，不得淹没核心失败；
- `value=-1` 只有在该 signal 与 belief 直接相关时才允许进入 survival_score；无关 passing tests 必须记为 `0`，不是 `-1`。

### 10.5 多 Auditor 冲突与 Tie-Breaker Probe

当不同 Auditor 对同一 Belief 给出高权重相反判断时，不允许通过简单平均妥协。

定义冲突系数：

```text
conflict(b_i) = sum over auditor pairs of abs(score_k(b_i) - score_l(b_i)) * credibility_k * credibility_l
```

若：

```text
conflict(b_i) > tau_conflict
```

Arbiter 应触发 `tie_breaker_probe`，而不是直接裁决。Tie-breaker probe 的目标是区分 Auditor 假设集合中的关键不变量断层。

---

## 11. Programmatic Arbiter

### 11.1 Arbiter 不做什么

- 不读 raw transcript；
- 不做自然语言理解；
- 不调用 LLM 决策；
- 不投票选谁说得像真话。

### 11.2 Arbiter 做什么

- 聚合 Evidence Matrix；
- 计算 fault_score；
- 计算 empirical entropy；
- 判断是否需要 probe / heterogeneous audit / revision；
- 调用 SafeRevisionChecker。

### 11.3 最小算法

```python
class Arbiter:
    def decide(self, matrix: EvidenceMatrix, graph: FIGStore) -> ArbiterDecision:
        scores = {}
        conflicts = {}
        for belief_id in matrix.candidate_beliefs:
            contradiction = max(
                [c.weight for c in matrix.cells
                 if c.belief_id == belief_id and c.value == 1 and c.signal_role == "core_contradiction"],
                default=0.0,
            )
            survival = sum(
                c.weight for c in matrix.cells
                if c.belief_id == belief_id and c.value == -1 and c.signal_role == "survival"
            )
            weak_support = sum(
                c.weight for c in matrix.cells
                if c.belief_id == belief_id and c.value == 1 and c.signal_role != "core_contradiction"
            )
            scores[belief_id] = contradiction + weak_support - self.config.alpha_survival * survival
            conflicts[belief_id] = compute_auditor_conflict(matrix, belief_id)

        if max(conflicts.values(), default=0.0) > self.config.tau_conflict:
            return request_tie_breaker_probe(rank(conflicts))

        probs = softmax(scores, temperature=self.config.temperature)
        entropy = shannon_entropy(probs)
        top = rank(scores)

        if max(scores.values(), default=0.0) < self.config.theta_low:
            return request_more_evidence(top, entropy)
        if entropy > self.config.entropy_threshold:
            return trigger_heterogeneous_audit(top, entropy)
        if max(scores.values()) > self.config.theta_high:
            return propose_revision(top[0], entropy)
        return request_probe(top, entropy)
```

该算法的核心是：强矛盾信号优先、无关通过不稀释、强冲突触发 tie-breaker probe。

---

## 12. Probe Engine

### 12.1 设计目标

Probe Engine 负责把 Auditor 的抽象探针意图变成安全、可执行、可解释的测试。

### 12.2 Probe 类型

```text
unit_test_probe
property_test_probe
differential_test_probe
minimal_reproducer_probe
static_assertion_probe
trace_probe
coverage_probe
```

### 12.3 Coding 场景 mutation operators

```text
inject_empty_dimension
inject_singleton_dimension
inject_nan
inject_inf
change_dtype
cpu_gpu_differential
boundary_index
empty_input
large_input
mock_dependency_failure
api_contract_violation
```

### 12.4 Sanity Checker

Probe Sanity Checker 分为规则层与语义层。

规则层必须确定性完成：

```text
target clarity
sandbox safety
timeout risk
environment dependency
reproducibility
mutation operator signature
```

语义层在 MVP 可使用 LLM 辅助，但必须显式标记：

```text
expected discrimination between candidate beliefs
alignment with falsification_condition
```

后续应逐步替换为基于 falsification templates 的匹配。

```python
class ProbeSanityChecker:
    def check(self, probe: ProbeProposal, workspace: Workspace) -> ProbeSanityResult:
        # deterministic checks
        # optional semantic check
        # pre-flight type profiling
        ...
```

### 12.5 Pre-flight Execution Profiling

在正式生成或执行变异探针前，必须做轻量运行时类型探测，避免 mutation operator 与真实运行时类型不匹配。

示例：

```python
if probe.mutation_operator == "inject_empty_dimension":
    runtime_type = self.type_profiler.inspect(probe.target_symbol, workspace)
    if not runtime_type.is_tensor_like():
        return ProbeSanityResult(
            status="rejected",
            reason="invalid_signature: inject_empty_dimension requires tensor-like runtime object",
        )
```

目标：避免 `AttributeError`、timeout 或 environment_error 污染归因。

---

## 13. Sandbox Execution Engine

### 13.1 必须功能

- 隔离执行；
- 超时控制；
- CPU / memory 限制；
- 网络禁用默认；
- 命令白名单；
- 完整 stdout/stderr 记录；
- exit code 记录；
- artifact snapshot；
- reproducible environment hash。

### 13.2 Sandbox API

```python
class Sandbox:
    def run_command(self, command: str, cwd: Path, timeout: int) -> CommandResult: ...
    def apply_patch(self, patch: str, workspace: Workspace) -> PatchResult: ...
    def run_tests(self, test_command: str, workspace: Workspace) -> FeedbackNode: ...
```

### 13.3 安全原则

- 默认不可访问宿主敏感目录；
- 默认不联网；
- destructive command 拦截；
- 每个任务使用独立 worktree；
- 每次 patch 前后保存 diff。

---

## 14. Safe Revision Manager

### 14.1 输入

- target belief；
- affected subgraph；
- action dependency edges；
- test coverage；
- regression risk；
- current budget。

### 14.2 输出

```text
safe_local_revision
lazy_stale_marking
expanded_revision
broader_retry
abort
```

### 14.3 Cascade Risk

CascadeRisk 不能是黑盒。第一版采用可计算近似：

```text
CascadeRisk(b_i) =
    affected_ratio(b_i)
  * avg_downstream_coupling_score(b_i)
  * (1 - independent_verification_coverage(b_i))
```

其中：

```text
affected_ratio(b_i) = |Affected(b_i)| / max(1, |total_actions|)

avg_downstream_coupling_score(b_i) = mean over downstream actions a_j:
  1.0 if a_j is directly supported by b_i
  0.5 if a_j transitively depends on b_i
  0.0 if independent

independent_verification_coverage(b_i) =
  (# downstream actions verified by independent probes or regression checks)
  / max(1, |Affected(b_i)|)
```

可选扩展项：

```text
+ hub_centrality_penalty
+ touched_files_penalty
+ test_coverage_gap
+ historical_fragility
```

该公式必须可配置、可消融，并在 trace report 中输出各组成项。

### 14.4 Lazy Stale Marking

如果 hub belief 被挑战但局部修正不安全：

```text
mark downstream nodes stale
freeze direct execution
JIT regenerate stale action when needed
run targeted probe before execution
```

### 14.5 Git Worktree Topology Shadowing

Lazy Revision 不能在被后续动作污染的当前工作区上直接 JIT regenerate。每次有效 ActionExecuted 后，Repository Workspace Manager 必须保存一个轻量 git commit 或 patch snapshot。

当 stale action 被重新激活时：

```text
1. 找到 stale action 父辈出生时刻的 workspace commit hash
2. 创建 shadow worktree
3. 在 shadow worktree 中执行 JIT regeneration 和 probe
4. 验证通过后，将局部 diff merge/apply 回主工作区
5. 若冲突，升级为 expanded_revision 或 broader_retry
```

示例：

```bash
git worktree add ../shadow_wt_{action_id} {parent_workspace_commit_hash}
```

这避免工作区状态交叉污染，保证局部修正的时间一致性。

---

## 15. Repository Workspace Manager

### 15.1 职责

- 克隆 / 解压 repo；
- 创建 git worktree；
- 安装依赖；
- 识别测试命令；
- 管理 patch；
- 生成 diff；
- 恢复快照；
- 为每个有效 ActionExecuted 创建轻量 workspace commit；
- 为 Lazy Revision 创建 shadow worktree；
- 导出 final patch。

### 15.2 Repo Metadata

```python
class RepoMetadata(BaseModel):
    language: str
    test_commands: list[str]
    package_manager: str | None
    source_roots: list[str]
    test_roots: list[str]
    dependency_files: list[str]
```

### 15.3 Lexical-Structural Hybrid Anchoring

Python 静态数据流在动态元编程、kwargs、运行时类型推断场景中容易断裂。第一版不能过度依赖完美 dataflow。

若 AST/dataflow 指纹无法稳定生成，则降级为有界符号锚点：

```text
Fingerprint = Hash(Module_Path :: Class_Name :: Function_Name :: Symbolic_Diff_Identifiers)
```

只要修改仍在同一函数实体内，且核心控制流变量和外部调用 contract 保持近似同构，系统应保持 Belief Identity 连续性，而不是盲目新建孤立 Belief。

### 15.4 ExtractNecessity 剪枝

Omitted Belief 提取必须控制上下文爆炸。

规则：

```text
1. 从 modified lines 出发，在 AST/call graph 上计算 geodesic distance。
2. 默认只保留 D <= 2 的必要条件。
3. 单次 attribution cycle 新增 omitted belief 上限默认为 5。
4. 高中心度全局依赖压缩为 black-box grouped axiom node。
5. 超出窗口的候选只进入 artifacts，不进入 active FIG。
```

这防止 ExtractNecessity 把核心基础文件的数百个静态依赖全部塞入 FIG。

---

## 16. Evaluation Harness

### 16.1 Baselines

必须实现或接入：

```text
Single-pass Executor
ReAct-style agent
Reflexion-style agent
Fixed multi-agent
Best-of-N + Verifier
BAGEL without FIG
BAGEL without pre-commit
BAGEL without omitted audit
BAGEL without adversarial probes
BAGEL without heterogeneous audit
BAGEL full
```

### 16.2 Metrics

```text
final_success_rate
first_pass_success_rate
recovery_after_first_failure
cost_to_success
wasted_retry_ratio
token_cost
tool_call_count
wall_clock_time
valid_probe_rate
noisy_probe_rate
entropy_reduction
omitted_belief_precision
omitted_belief_recall
cascade_failure_rate
regression_breakage_rate
patch_correctness
```

### 16.3 Experiment Runner

```python
class ExperimentRunner:
    def run_suite(self, tasks: list[CodingTask], agents: list[AgentConfig]) -> ExperimentReport:
        ...
```

### 16.4 Reproducibility

每次实验输出：

```text
runs/{run_id}/
├── events.sqlite
├── config.yaml
├── repo_snapshot.txt
├── final.patch
├── metrics.json
├── graph_snapshots/
├── logs/
├── prompts/
├── model_outputs/
└── report.md
```

---

## 17. Observability 与 Trace Report

### 17.1 运行时日志

所有模块输出结构化 JSON 日志。

字段：

```text
run_id
task_id
graph_version
module
event_type
latency_ms
token_in
token_out
cost_usd
status
```

### 17.2 Final Trace Report

每个任务结束输出：

```text
1. Task summary
2. Final result
3. Patch diff
4. Belief timeline
5. Failure timeline
6. Evidence Matrix snapshots
7. Probe results
8. Arbiter decisions
9. Safe revision decisions
10. Cost metrics
11. Reproducibility info
```

这个 report 是论文案例分析和开源项目展示的核心资产。

---

## 18. CLI 设计

示例：

```bash
bagel init
bagel run-task --task tasks/swebench/example.json --agent configs/bagel_full.yaml
bagel run-suite --suite configs/suite_swebench_verified.yaml
bagel replay --run-id RUN123
bagel inspect-graph --run-id RUN123
bagel export-report --run-id RUN123 --format markdown
bagel compare --baseline best_of_n --agent bagel_full
```

---

## 19. 配置系统

使用 YAML。

```yaml
runtime:
  max_iterations: 20
  max_tokens: 200000
  max_wall_time_minutes: 60
  snapshot_isolation: true

models:
  executor:
    provider: anthropic
    model: claude-sonnet
  primary_auditor:
    provider: openai
    model: gpt-reasoning
  adversarial_auditor:
    provider: gemini
    model: gemini-pro
    enabled: conditional

arbiter:
  theta_low: 0.5
  theta_high: 1.5
  entropy_threshold: 1.0
  temperature: 1.0
  alpha_survival: 0.05
  tau_conflict: 1.0

probe:
  max_probes_per_failure: 3
  timeout_seconds: 60
  require_sanity_check: true

revision:
  max_topological_impact: 8
  cascade_risk_threshold: 0.6
  lazy_stale_marking: true
  use_shadow_worktree: true

static_analysis:
  identity_fallback: lexical_structural_hybrid
  extract_necessity_max_distance: 2
  extract_necessity_max_new_beliefs: 5

probe_runtime:
  preflight_type_profiling: true
```

---

## 20. Codex 实现路线图

### Phase 0：项目骨架

目标：建立高质量工程基础。

必须完成：

- Python package skeleton；
- Pydantic schemas；
- SQLite event store；
- NetworkX FIG；
- CLI skeleton；
- structured logging；
- unit test framework；
- config loader。

验收：

```text
pytest passes
can create run
can append events
can create graph
can serialize / replay graph
```

---

### Phase 1：单模型 FIG 闭环

目标：跑通 Executor pre-commit -> action -> feedback -> local attribution。

Phase 1 必须同时处理 Belief Identity bootstrap：pre-commit 时写入 provisional fingerprint，Action materialize 后回填 symbolic/AST fingerprint，并在 mismatch 时发出 identity mismatch alert。

必须完成：

- ModelGateway；
- ExecutorAgent；
- BeliefCommit validation；
- ActionProposal validation；
- Workspace manager；
- Sandbox command execution；
- FeedbackNode；
- Basic Arbiter。

验收：

```text
Given a toy repo with failing test,
BAGEL can propose belief,
apply patch,
run test,
record feedback,
make arbiter decision.
```

---

### Phase 2：Shadow Graph + Auditor

目标：实现独立审计。

必须完成：

- ShadowGraphProjector；
- PrimaryAuditor；
- EvidenceMatrixBuilder；
- omitted belief anchored by AST/simple static analysis；
- evidence matrix aggregation。

验收：

```text
Auditor only receives shadow graph.
Auditor can identify candidate faulty beliefs.
Arbiter ranks beliefs from evidence matrix.
```

---

### Phase 3：Probe Engine

目标：实现伪证探针。

Phase 3 必须包含 Pre-flight Execution Profiling，确保 mutation operator 与目标变量运行时类型兼容。

必须完成：

- ProbeProposal schema；
- ProbeSanityChecker；
- deterministic probe generation for Python tests；
- Hypothesis optional integration；
- probe execution in sandbox；
- signal quality labeling。

验收：

```text
Given candidate shape/dtype/API belief,
BAGEL can generate and run a discriminative probe.
```

---

### Phase 4：Safe Revision

目标：实现失败后的局部安全修正。

Phase 4 必须实现 CascadeRisk 的可计算公式，并支持 Git Worktree Topology Shadowing，避免 lazy revision 在脏工作区中执行。

必须完成：

- affected subgraph computation；
- cascade risk scoring；
- SafeRevisionChecker；
- lazy stale marking；
- local regeneration flow。

验收：

```text
If target belief is faulty,
BAGEL revises local slice without rewriting entire trajectory.
```

---

### Phase 5：Heterogeneous Audit

目标：引入跨模型审计。

必须完成：

- empirical entropy sampling；
- conditional trigger；
- second model auditor adapter；
- model credibility profile；
- optional adversarial auditor。

验收：

```text
High-entropy failure triggers heterogeneous audit.
Low-entropy failure stays single-auditor.
```

---

### Phase 6：Benchmark Harness

目标：可量化实验。

Phase 6 的第一个标志性 case study 建议选择 tensor broadcasting mismatch / shape invariant 类真实或半合成开源 Issue。该任务应具备：persistent belief error、sparse delayed feedback、local revisability、可构造 shape/dtype/device probes。

必须完成：

- task loader；
- baseline agents；
- metric collector；
- run suite；
- report generator；
- best-of-n comparator。

验收：

```text
Can run same tasks across baselines and BAGEL variants.
Can export metrics table and trace reports.
```

---

## 21. 代码质量标准

### 21.1 必须遵守

- type hints everywhere；
- Pydantic schema validation；
- no silent exception swallowing；
- deterministic replay where possible；
- strict separation of model output and environment feedback；
- all file writes under run directory；
- no destructive host operations；
- unit tests for every core module；
- integration tests for runtime loop；
- golden trace tests for event replay。

### 21.2 目录结构建议

```text
bagel/
├── __init__.py
├── cli.py
├── config/
├── schemas/
│   ├── belief.py
│   ├── action.py
│   ├── feedback.py
│   ├── probe.py
│   ├── evidence.py
│   └── decision.py
├── event_store/
│   ├── sqlite_store.py
│   └── replay.py
├── graph/
│   ├── fig_store.py
│   ├── shadow_projector.py
│   └── snapshots.py
├── models/
│   ├── gateway.py
│   ├── providers/
│   └── structured_output.py
├── agents/
│   ├── executor.py
│   ├── auditor.py
│   └── adversarial_auditor.py
├── sandbox/
│   ├── docker_runner.py
│   └── command_runner.py
├── repo/
│   ├── workspace.py
│   ├── patch.py
│   └── static_analysis.py
├── probe/
│   ├── engine.py
│   ├── sanity.py
│   └── mutators.py
├── arbiter/
│   ├── evidence_matrix.py
│   ├── arbiter.py
│   └── safe_revision.py
├── evaluation/
│   ├── baselines.py
│   ├── runner.py
│   ├── metrics.py
│   └── reports.py
└── tests/
```

---

## 22. 开源与论文复现标准

开源项目必须包含：

```text
README.md
THEORY.md
ENGINEERING.md
EXPERIMENTS.md
REPRODUCIBILITY.md
SECURITY.md
CONTRIBUTING.md
examples/
configs/
tests/
```

论文复现必须提供：

- task list；
- model config placeholders；
- baseline configs；
- run scripts；
- metric scripts；
- anonymized trace examples；
- final table generation scripts。

---

## 23. 最终验收标准

一个实现可以被称为 BAGEL-Coder v1，必须满足：

1. 能在真实 repo 上完成至少一个 failing-test repair loop；
2. 每个 high-impact action 有 pre-commit belief；
3. 失败后能生成 Evidence Matrix；
4. Arbiter 能基于矩阵做 deterministic decision；
5. 至少一种 deterministic probe 可执行；
6. Safe Revision 能计算 affected actions 和 cascade risk；
7. 全流程可 replay；
8. 能与 Best-of-N baseline 做同预算对比；
9. 能输出 trace report；
10. 所有核心模块有单元测试；
11. `attribution_cycle` 的每个子步骤都有 trace event；
12. CascadeRisk 输出可解释分解项；
13. Belief Identity 支持 provisional -> confirmed 两阶段更新；
14. Probe Engine 支持 pre-flight type profiling；
15. Lazy Revision 使用 shadow worktree 或等价快照隔离机制。

最终优秀版本应进一步满足：

1. 在一组真实 coding tasks 上 recovery-after-first-failure 明显优于 baseline；
2. cost-to-success 低于同预算 Best-of-N；
3. probe valid signal rate 高；
4. omitted belief audit 能发现真实隐藏依赖；
5. safe revision 降低 regression breakage；
6. 异构审计只在高价值场景触发，ROI 为正。

---

## 24. 首个 Case Study 建议：Tensor Broadcasting Mismatch

第一战场建议选择 tensor broadcasting mismatch / shape invariant 类任务，而不是普通语法错误或简单单文件 bug。

原因：

```text
1. 错误来自早期 persistent belief，例如 rank / shape / broadcasting 假设。
2. 最终反馈通常稀疏且延迟，例如 RuntimeError: shape mismatch。
3. 传统 ReAct / Best-of-N 容易在最后报错位置附近盲目打补丁。
4. BAGEL 可以通过 pre-commit belief、shape probe、Evidence Matrix、Safe Revision 展示完整优势。
```

理想案例特征：

```text
- Python / PyTorch / NumPy / tensor library
- 有 failing test 或可构造 failing test
- bug 涉及 shape/rank/broadcast/dtype/device
- 局部修正可恢复，不需要全局重写
- 可构造 empty dimension / singleton dimension / dtype differential probe
```

论文展示目标：

```text
Baseline: 在最终报错点附近重复 patch，浪费预算。
BAGEL: 回溯到早期 shape belief，生成伪证 probe，局部修正受污染 action。
```

---

## 25. 最终工程口号

> **BAGEL-Coder turns coding agents from blind retriers into evidence-driven self-repairing systems.**

中文：

> **BAGEL-Coder 让代码 Agent 从盲目重试者，变成由证据驱动的自修复系统。**

---

## 26. 给 Codex 的执行要求

Codex 实现时应遵守以下优先级：

1. **先保证架构纯度，再追求功能数量。**
2. **所有模型输出必须 schema 校验。**
3. **所有外部执行必须进入 sandbox。**
4. **所有状态变化必须进入 immutable event stream。**
5. **不要把自然语言解释混入 raw feedback。**
6. **不要让 LLM 作为最终 Arbiter。**
7. **不要过早优化图数据库或模型底层。**
8. **每个模块都必须可消融。**
9. **每个实验都必须可复现。**
10. **工程实现必须服务理论验证，而不是堆功能。**

这份工程文档是 BAGEL-Coder 的第一版系统蓝图。后续所有实现、实验和论文工程章节都应以此为基准。

v1.1 之后，Codex 的优先任务不是继续扩展概念，而是实现 Phase 0-1，并用第一个 tensor broadcasting mismatch case study 验证完整链路是否可运行、可追踪、可调试。

