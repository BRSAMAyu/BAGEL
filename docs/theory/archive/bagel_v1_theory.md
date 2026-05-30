# BAGEL 理论定稿 v1.2

**项目代号**：BAGEL — *Belief Attribution Graphs for Executable-feedback Learning*  
**副标题**：From Failure to Falsifiable Belief Revision  
**定位**：面向长程 Agent 的可证伪信念归因与自修复运行时理论  
**当前状态**：理论定稿 v1.2，用于 BAGEL-Coder / BAGEL-GUI / 深度学习框架自动修复 / 长程 Agent Runtime 的统一理论指导。

---

## 0. v1.2 更新摘要

v1.2 保留 v1.1 的核心理论框架，并补齐长程运行、统计估计、神经符号边界和图规模控制方面的关键缺口。

本版主要改动：

1. **Feedback Coupling 估计器修正**  
   将互信息公式降级为理想目标，运行时改用有限样本可计算的 **Interventional Feedback Shift, IFS**，避免在单轨迹场景中伪估计互信息。

2. **ExtractNecessity 神经符号化**  
   将 `ExtractNecessity` 从伪符号 Oracle 改为两阶段神经符号算子：确定性结构不变量提取 + 受约束 verbalization。

3. **Delayed Feedback Attribution**  
   新增延迟反馈归因机制，用 Causal Bridge Node 处理潜伏期 Bug、隐性 regression、配置污染、并发/性能类延迟失败。

4. **Non-Decidable Probe Degradation**  
   新增不可裁决探针退化策略，避免 Tie-Breaker Probe 在 `NaN / timeout / insufficient_signal` 中无限循环。

5. **Topological Condensation Invariant**  
   新增拓扑浓缩不变量，控制长程 FIG 的 active graph 规模，同时保留不可变事件流中的完整历史。

6. **CascadeRisk 完整化**  
   补全 \(c(a_j,b_i)\) 下游耦合分数定义，使 CascadeRisk 真正可计算。

7. **valid_while_structured 定义**  
   明确自然语言有效条件与运行时可检测结构条件的区别。

8. **Auditor 权重冷启动**  
   新增 uniform prior 与 Beta-Bernoulli 可信度更新，解决异构审计初期无历史数据问题。

9. **非对称 Evidence 激活边界修正**  
   将 \(R_i/S_i\) 调节项改为有界饱和函数，避免 hub belief 相关证据过多导致分数爆炸。

10. **Snapshot Isolation 与 Lazy Revision 协调**  
    新增 attribution phase 与 execution phase 状态机，明确 JIT regeneration 不发生在冻结归因周期内部。

11. **贡献边界收敛**  
    将论文贡献压缩为三项：问题定义、FIG + 双账本表示、证据媒介恢复运行时；其余机制作为系统组件。

---

## 1. 最终理论裁定

BAGEL 的核心命题是：

> **长程 Agent 的失败恢复，不应该被建模为盲目重试，而应被建模为：在外部可执行反馈媒介下，对可证伪信念进行信用分配、证据裁决与安全修正。**

最压缩的英文表达：

> **Credit assignment over falsifiable beliefs is the missing primitive for self-correcting long-horizon agents.**

中文表达：

> **对可证伪信念进行信用分配，是自修复长程 Agent 缺失的基础原语。**

BAGEL 的操作主义立场是：

> **Belief 不是模型内心真实状态，而是上下文中可行动、可证伪、可干预，并且在后验审计中能与外部反馈变化建立经验关系的行为控制变量。**

BAGEL 不研究模型“是否真的相信某句话”。BAGEL 研究的是：

> 修改某个结构化信念单元，是否能改变后续动作、探针选择、修正路径和外部反馈结果。

---

## 2. BAGEL 解决的根问题

当前 Coding Agent、多 Agent 软件开发系统、GUI Agent、游戏 Agent 和长期任务规划 Agent 都面临相似失败模式：

1. Agent 在早期形成某个显式或隐式假设；
2. 后续大量 action 都建立在该假设上；
3. 最终失败反馈通常稀疏、延迟、离散；
4. 系统无法判断是哪一个中间假设导致失败；
5. 只能全局重试、自然语言反思、多 Agent 辩论或扩大采样；
6. 这些方式容易导致 token 浪费、上下文污染、重复犯错和错误传播。

BAGEL 重新定义问题：

> **给定长程 Agent 执行轨迹与外部失败反馈，如何在有限预算下定位、证伪并修正最值得干预的信念集合，使最终交付成功率最大化？**

这不是普通 retry 问题，而是：

> **belief-state credit assignment under executable feedback**。

---

## 3. 非目标与边界声明

为避免过度宣称，BAGEL 明确不主张：

1. **不主张 verbalized belief 等于模型内部真实表征。**  
   BAGEL 只把 belief 视为可干预运行时变量。

2. **不主张能精确识别唯一真实原因。**  
   长程失败可能由多个信念集合共同导致，BAGEL 输出高价值候选修正集合。

3. **不主张多模型天然偏差正交。**  
   异构模型只是潜在偏差隔离来源，是否有效必须由 probe、历史可信度和外部反馈验证。

4. **不主张 BAGEL 在所有任务上优于 Best-of-N。**  
   BAGEL 主要适用于持久性信念错误、长程累积结构、局部可修正和反馈可裁决任务。

5. **不主张每次修正都会单调提升成功率。**  
   信念修正可能破坏偶然正确的下游 action，因此必须引入 Safe Revision 和 CascadeRisk。

6. **不把长期记忆作为第一篇论文核心承诺。**  
   Amortized Failure Memory 是扩展方向；第一阶段聚焦 FIG、双账本、证据裁决、探针归因和安全修正。

7. **不把 Popperian 作为完整哲学承诺。**  
   BAGEL 借用 Popperian 表示“优先构造反例实验”的工程原则，不声称完整复刻波普尔科学划界理论。

---

## 4. 核心对象：FIG — Falsifiable Intervention Graph

BAGEL 的核心数据结构是：

> **FIG：Falsifiable Intervention Graph，可证伪干预图。**

形式化：

\[
\mathcal{G}=(\mathcal{B},\mathcal{A},\mathcal{Y},\mathcal{H},\mathcal{C},\mathcal{E})
\]

其中：

- \(\mathcal{B}\)：Belief Nodes，可证伪信念节点；
- \(\mathcal{A}\)：Action Nodes，外部动作节点；
- \(\mathcal{Y}\)：Feedback Nodes，环境反馈节点；
- \(\mathcal{H}\)：Probe Nodes，归因探针节点；
- \(\mathcal{C}\)：Causal Bridge / Condensed Nodes，用于延迟反馈桥接和子图浓缩；
- \(\mathcal{E}\)：Typed Edges，带类型边。

### 4.1 Belief Node

Belief Node 是 BAGEL 的核心中间变量。

一个 Belief Node 至少包含：

```json
{
  "belief_id": "b_017",
  "lifecycle_state": "nominal | attributed | noise_disturbance | retired | stale | survived | challenged",
  "identity": {
    "target_object": "broadcast_shape behavior",
    "causal_role": "bug_localization_hypothesis",
    "supported_action_fingerprint": "intent_or_confirmed_fingerprint",
    "fingerprint_status": "provisional | confirmed | mismatch",
    "fingerprint_source": "intent | symbolic_anchor | ast | dataflow | hybrid"
  },
  "claim": "The failure is likely caused by incorrect broadcasting behavior for singleton dimensions.",
  "evidence_refs": ["stack_trace_001", "test_failure_003"],
  "dependencies": ["b_012", "b_014"],
  "supported_actions": ["a_021"],
  "falsification_condition": "If singleton and empty-dimension probes pass but dtype/device probes fail, downgrade this belief.",
  "valid_while": ["target function unchanged", "input contract unchanged"],
  "valid_while_structured": [],
  "invalidated_by": ["code_edit_on_target", "dependency_contract_change"],
  "version": 1
}
```

### 4.2 valid_while 与 valid_while_structured

`valid_while` 是人类可读有效条件；`valid_while_structured` 是 Runtime 可检测有效条件。

结构格式：

```json
{
  "kind": "file_hash_unchanged | ast_symbol_unchanged | function_signature_unchanged | dependency_version_unchanged | test_contract_unchanged | artifact_contract_unchanged",
  "target": "path_or_symbol_or_artifact_id",
  "expected": "hash_or_signature_or_version",
  "on_violation": "mark_stale | require_reaudit | retire"
}
```

示例：

```json
{
  "kind": "function_signature_unchanged",
  "target": "src/ops.py::broadcast",
  "expected": "broadcast(a: Tensor, b: Tensor) -> Tensor",
  "on_violation": "mark_stale"
}
```

原则：

```text
valid_while: report and human interpretation
valid_while_structured: runtime staleness detection
```

若结构化条件失效，该 Belief 必须进入 `stale`、`challenged` 或 `retired` 状态。

### 4.3 Action Node

Action Node 表示外部干预：代码修改、测试运行、命令执行、GUI 操作、游戏动作等。

```json
{
  "action_id": "a_021",
  "action_type": "code_edit | test_run | command | gui_action | probe_execution",
  "intent": "Patch broadcasting branch for singleton dimension handling.",
  "supported_by_beliefs": ["b_017"],
  "expected_effect": "The failing shape test should pass.",
  "risk": "May affect existing broadcasting semantics.",
  "status": "proposed | executed | failed | succeeded"
}
```

### 4.4 Feedback Node

Feedback Node 是环境返回的客观事实，不包含 LLM 解释。

```json
{
  "feedback_id": "y_009",
  "source": "pytest | compiler | static_analyzer | coverage | gui_detector | game_state | performance_monitor",
  "raw_output_ref": "logs/pytest_y009.txt",
  "result": "failed",
  "signal_quality": "valid_signal | noisy_signal | environment_error | insufficient_signal | timeout | flaky_signal",
  "observed_failure": "empty tensor case still fails",
  "timestamp": "..."
}
```

### 4.5 Probe Node

Probe Node 是用于证伪或区分候选 Belief 的外部实验。

```json
{
  "probe_id": "h_004",
  "target_beliefs": ["b_017", "b_019"],
  "target_invariant": "shape_broadcasting",
  "mutation_operator": "inject_empty_dimension",
  "expected_discrimination": "Distinguish shape-localization error from patch implementation error.",
  "sanity_status": "valid | rejected | unsafe | noisy_risk | non_decidable",
  "execution_result": "..."
}
```

### 4.6 Causal Bridge Node

Causal Bridge Node 用于处理延迟反馈、跨时间线归因和长程状态污染。

```json
{
  "bridge_id": "cb_003",
  "from_feedback": "y_040",
  "to_belief": "b_005",
  "bridge_type": "artifact_continuity | contract_continuity | state_continuity | regression_link | performance_link",
  "evidence": ["same_config_key", "same_modified_function", "regression_test_hits_patch"],
  "weight": 0.6
}
```

### 4.7 边类型

FIG 中边必须显式带类型：

```text
depends_on        belief -> belief
supports          belief -> action
uses              action -> belief / artifact
contradicts       feedback/probe -> belief
falsifies         probe_result -> belief
invalidates       action -> belief
revises           belief_version -> belief_version
stales            action/feedback -> belief
bridges           feedback -> belief
condensed_from    condensed_node -> subgraph
amortizes_to      failure_case -> failure_mode_memory
```

---

## 5. Belief 的严格定义与生命周期

### 5.1 操作主义定义

BAGEL 中的 Belief 是：

> **一个可行动、可证伪、可干预，并且在后验审计中可与外部反馈变化建立经验关系的结构化假设。**

BAGEL 区分两阶段：

```text
Nominal Belief:
  前向注册期。
  满足 action-relevance、falsifiability、intervenability-by-design。

Attributed Belief:
  反向审计期。
  经过 failure / probe / revision 后，确认该 belief 的干预与外部 feedback 变化存在经验关系。
```

### 5.2 Nominal Belief：前向注册条件

运行时在 Action 前无法观测反馈变化，因此不能用 feedback coupling 作为入图条件。

Nominal Belief 只要求：

1. **Action relevance**

\[
\exists a_j \in \mathcal{A}, \quad b_i \rightarrow a_j
\]

2. **Falsifiability**

\[
\exists h_k \in \mathcal{H}, \quad h_k \text{ can challenge } b_i
\]

3. **Intervenability-by-design**

修改该 claim 理论上会改变 action、probe 或 revision 的构成方式。

### 5.3 Attributed Belief：后验反馈关系

v1.1 使用互信息作为理想表达：

\[
I(\Delta P(A); \Delta Y \mid do(b_i \rightarrow b_i')) > \epsilon_Y
\]

v1.2 修正为：

> **互信息是理想目标，不作为运行时直接估计器。**

原因：真实长程任务通常只有单条失败轨迹和少量 probe，无法可靠估计互信息分布。

运行时采用有限样本代理：**Interventional Feedback Shift, IFS**。

定义失败反馈集合 \(\mathcal{F}\)，则：

\[
IFS(b_i)=\left|\hat{P}(Y \in \mathcal{F} \mid do(b_i'))-\hat{P}(Y \in \mathcal{F} \mid do(b_i))\right|
\]

其中 \(\hat{P}\) 来自有限 probe、regression check 或少量 rollout。

若只有单次 probe，则退化为：

\[
IFS(b_i)=\mathbb{I}[Y_{do(b_i')} \neq Y_{do(b_i)}] \cdot q(Y)
\]

其中 \(q(Y)\) 是 signal quality 权重。

也可以用总变差距离的离散形式：

\[
TVD_i = \frac{1}{2}\sum_y \left|\hat{P}(y \mid do(b_i'))-\hat{P}(y \mid do(b_i))\right|
\]

Attributed Belief 判定：

\[
Attributed(b_i)=\mathbb{I}[IFS(b_i)>\epsilon_{shift}]
\]

或在多反馈类别下：

\[
Attributed(b_i)=\mathbb{I}[TVD_i>\epsilon_{tvd}]
\]

### 5.4 解释

```text
前向：Nominal Belief 可以入图并驱动动作。
后向：只有被反馈 shift 支持的 Belief 才晋升为 Attributed。
未通过者：标记为 noise_disturbance，不进入长期 failure memory。
```

这解决了两个问题：

1. 前向无法计算 feedback coupling 的时序悖论；
2. 单轨迹下互信息不可估的统计悖论。

---

## 6. Belief Identity：同一性与版本图

Belief 的同一性不由文本完全决定，而由因果角色决定。

\[
Identity(b_i)=\langle target\_object, causal\_role, supported\_action\_fingerprint \rangle
\]

其中：

- `target_object`：外部对象或事实；
- `causal_role`：任务中的因果角色；
- `supported_action_fingerprint`：支持的 action 作用范围。

### 6.1 两阶段 Bootstrap

Belief 必须在 Action 前提交，因此 pre-commit 时没有真实 AST/dataflow 指纹。

#### Phase 1：Provisional Identity

```text
supported_action_fingerprint = intent_description
fingerprint_status = provisional
```

#### Phase 2：Confirmed Identity

Action materialization 后提取：

- AST 签名；
- 函数边界；
- patch diff fingerprint；
- 调用图；
- 数据流近似；
- 输入输出 contract。

更新为：

```text
fingerprint_status = confirmed
```

若 actual action 与 intent 差异过大：

```text
identity_mismatch_alert
```

此时该 Belief 不能直接用于高置信归因，必须进入审计。

### 6.2 Version DAG

若修正前后仍保持同一 Identity，则记为同一个 Belief 的新版本：

\[
b_i^{(t)} \xrightarrow{revises} b_i^{(t+1)}
\]

若 Identity 断裂，则旧 Belief retire，新建 Belief。

---

## 7. Counterfactual Intervention 与 Priming

对 Belief 的 do-干预可能造成上下文分布外退化。裸 JSON 替换可能导致模型语境断层、代码风格崩塌或无关漂移。

因此，BAGEL 在 Model Gateway 层使用 **Counterfactual Priming**：

> 当 Runtime 执行 \(do(b_i \leftarrow b_i')\) 时，不直接发送裸替换 JSON，而是使用标准少样本引导模板，明确当前正在执行假设对照变异，并要求模型保持上游拓扑、代码结构和无关假设连续。

示例约束：

```text
You are revising only hypothesis b_i.
Keep all unrelated upstream assumptions unchanged.
Regenerate only actions whose support depends on b_i.
Preserve code style, API contract, and unaffected tests.
```

这将反事实干预从粗暴 token 替换转化为局部语义平移。

---

## 8. Faulty Belief 与优化目标

BAGEL 不假设失败只由单个 Belief 导致。

候选集合：

\[
S \subseteq \mathcal{B}
\]

目标：

\[
S^*=\arg\max_{S\subseteq\mathcal{B}} \left[\mathbb{E}[\Delta Success(S)]-\lambda_1 Cost(S)-\lambda_2 Risk(S)-\lambda_3 Impact(S)\right]
\]

其中：

- \(\Delta Success(S)\)：修正该集合的预期成功率提升；
- \(Cost(S)\)：LLM、probe、测试、重写成本；
- \(Risk(S)\)：级联破坏风险；
- \(Impact(S)\)：拓扑影响范围。

工程中不求全局最优，而采用预算内近似：

```text
rank candidate beliefs
select top-k high-value revisions
validate with probes
apply safe or expanded revision
```

---

## 9. Evidence Matrix 与 Arbiter

### 9.1 最小定义

候选错误信念集合：

\[
\mathcal{B}_c=\{b_1,\dots,b_n\}
\]

外部信号集合：

\[
\mathcal{S}=\{s_1,\dots,s_m\}
\]

Evidence Matrix：

\[
M\in\mathbb{R}^{n\times m}
\]

离散取值：

\[
M_{ij}\in\{+1,0,-1,NaN\}
\]

含义：

| 值 | 含义 |
|---|---|
| \(+1\) | 信号支持 \(b_i\) 为 faulty，即与 claim 矛盾 |
| \(-1\) | 信号反对 \(b_i\) 为 faulty，即使其存活 |
| \(0\) | 信号无关 |
| \(NaN\) | 信号不可用 |

关键规则：

> 无关 passing tests 必须记为 \(0\)，不能记为 \(-1\)。

### 9.2 信号权重

\[
w_j=q(s_j)\cdot r(s_j)\cdot c(s_j)
\]

其中：

- \(q\)：signal quality；
- \(r\)：可靠性；
- \(c\)：定位强度或覆盖强度。

### 9.3 Auditor 权重与冷启动

多个 Auditor 输出：

\[
M^{(k)}_{ij}
\]

Auditor 权重：

\[
\rho_k(t)
\]

v1.2 补充冷启动策略。

若无历史数据：

\[
\rho_k(0)=\frac{1}{K}
\]

更稳健地，可用 Beta-Bernoulli 可信度模型：

\[
\rho_k=\frac{\alpha_k}{\alpha_k+\beta_k}
\]

初始化：

\[
\alpha_k=1,\quad \beta_k=1
\]

更新：

```text
confirmed attribution -> alpha_k += 1
rejected attribution  -> beta_k += 1
```

若样本数低于 \(n_{min}\)，权重需要 clip：

\[
\rho_k \in [\rho_{min},\rho_{max}]
\]

避免冷启动阶段过早信任或惩罚某个 Auditor。

合并证据：

\[
\bar{M}_{ij}=\sum_k \rho_k(t)M^{(k)}_{ij}
\]

### 9.4 多 Auditor 冲突与 Tie-Breaker Probe

定义冲突：

\[
Conflict(b_i)=\sum_{k<l}\rho_k\rho_l|score_k(b_i)-score_l(b_i)|
\]

若：

\[
Conflict(b_i)>\tau_{conflict}
\]

则程序 Arbiter 必须：

1. 暂停数字合流；
2. 触发 Tie-Breaker Probe；
3. 要求该 probe 区分冲突假设中的关键不变量；
4. 用外部执行结果更新矩阵。

原则：

> **模型分歧不靠语言辩论或数字平均解决，而靠可执行探针裁决。**

### 9.5 非对称因果激活

v1 中线性求和：

\[
score(b_i)=\sum_j w_j\bar{M}_{ij}
\]

会导致消极信号稀释。

v1.2 使用有界非对称激活。

定义：

\[
C_i=\max_j(w_j\cdot \mathbb{I}[M_{ij}=+1])
\]

\[
S_i=\sum_j w_j\cdot \mathbb{I}[M_{ij}=-1]
\]

\[
R_i=\sum_j w_j\cdot \mathbb{I}[M_{ij}\neq 0]
\]

最终得分：

\[
score(b_i)=C_i+\alpha\cdot \min\left(1,\frac{R_i}{\epsilon+S_i}\right)
\]

或使用平滑版本：

\[
score(b_i)=C_i+\alpha\cdot \tanh\left(\frac{R_i}{\epsilon+S_i}\right)
\]

其中：

- \(C_i\)：最强矛盾信号；
- \(S_i\)：相关存活信号；
- \(R_i\)：相关证据密度；
- \(\alpha\in[0,0.1]\)：有界微弱调节项。

核心原则：

> 一个强证伪信号具备近似一票激活权；大量弱存活信号不能淹没核心失败；相关证据密度只能微调，不能主导裁决。

### 9.6 归一化与熵

\[
p_i=\frac{\exp(score(b_i)/\tau)}{\sum_l\exp(score(b_l)/\tau)}
\]

该 \(p_i\) 只用于排序与熵估计，不声称绝对校准。

\[
H(B)=-\sum_i p_i\log p_i
\]

---

## 10. 不可裁决探针退化策略

Tie-Breaker Probe 可能返回：

```text
NaN
timeout
environment_error
insufficient_signal
flaky_result
```

不可裁决信号不能被当成证伪信号。

### 10.1 状态

```text
decidable
non_decidable_once
non_decidable_repeated
undecidable_cluster
requires_controlled_rollback
requires_human_review
```

### 10.2 Degradation Policy

当同一 conflict cluster 连续 \(M\) 次 probe 不可裁决：

```text
1. mark probe_family as undecidable
2. freeze current conflict cluster
3. downgrade confidence of competing auditor claims
4. choose highest-reversibility / lowest-impact action if available
5. if no safe action exists, controlled rollback
6. if rollback too costly, broader retry or human-review-needed
```

原则：

> **不可裁决 probe 只能降低证据可用性，不能直接证明某个 belief 错。**

### 10.3 为什么不直接 taboo belief

连续不可裁决可能是 probe 设计差、环境噪声、sandbox 不稳定或反馈不可观测导致。它不能逻辑推出 belief 错误。因此 BAGEL taboo 的应该是 probe family 或 conflict cluster，而不是直接 taboo belief 本身。

---

## 11. ExtractNecessity：神经符号遗漏信念提取

Omitted Belief 是一等公民，但不能靠 Critic 自由脑补。

v1.1 写作：

\[
\mathcal{B}_{omitted}=ExtractNecessity(A,Trace,AST,DataFlow)\setminus \mathcal{B}_{committed}
\]

v1.2 明确：`ExtractNecessity` 是神经符号混合算子。

### 11.1 两阶段定义

\[
ExtractNecessity=Verbalize_\phi\circ ExtractInvariant_{sym}
\]

第一阶段：确定性结构不变量提取。

\[
Z=ExtractInvariant_{sym}(A,Trace,AST,DataFlow)
\]

输出：

```json
{
  "anchor": "src/foo.py:L42",
  "symbol": "x.shape",
  "operator": "len",
  "constraint": "== 2",
  "source": "AST_condition"
}
```

第二阶段：受约束 verbalization。

\[
b_{omitted}=Verbalize_\phi(Z)
\]

输出：

```json
{
  "claim": "The patch assumes input tensor rank is exactly 2.",
  "trace_anchor": "src/foo.py:L42",
  "source_invariant": "len(x.shape) == 2"
}
```

### 11.2 约束

LLM 只能 verbalize 已提取的不变量，不能自由发明 omitted belief。

合法 omitted belief 必须引用：

```text
AST anchor
patch line anchor
dataflow anchor
trace anchor
runtime type anchor if available
```

因此 omitted belief 的客观性来自：

```text
symbolic anchor + constrained verbalization
```

不是纯符号 oracle，也不是自由 LLM 猜测。

### 11.3 ExtractNecessity 剪枝

为避免上下文爆炸，必要条件集合必须剪枝：

```text
1. 从 modified lines / symbols 出发。
2. 在 AST / call graph 上计算 graph-distance。
3. 默认只保留 D <= 2。
4. 单次 attribution cycle 最多新增 K_omit 个 omitted beliefs。
5. 高中心度全局依赖压缩为 black-box grouped axiom node。
```

---

## 12. Delayed Feedback Attribution：延迟反馈归因

长程任务中，某个 Action 当下通过测试，但在很晚才暴露失败。

示例：

```text
Action 05 修改连接池配置。
当时测试通过。
Action 40 高并发测试触发死锁。
```

如果只按时间近邻归因，系统会错怪 Action 40，而忽略 Action 05。

### 12.1 延迟反馈定义

若：

\[
time(Y_t)-time(b_i)>\Delta
\]

且反馈仍可能与早期 Belief 有 artifact / contract / state 关联，则称为 delayed feedback candidate。

### 12.2 Causal Bridge Node

用 Causal Bridge Node 将晚期反馈回连早期 Belief。

桥接类型：

```text
artifact_continuity: 同一文件/函数/patch artifact
contract_continuity: 同一 API/input-output contract
state_continuity: 同一 config/db/cache/env state
regression_link: regression test 命中早期 patch
performance_link: memory leak / timeout / concurrency pattern
```

### 12.3 LongRangeScore

不建议简单按时间衰减，因为延迟不等于因果弱。

定义：

\[
LongRangeScore(b_i,Y_t)=BridgeStrength(b_i,Y_t)\cdot Freshness(b_i)\cdot Reversibility(b_i)
\]

其中：

- \(BridgeStrength\)：artifact / contract / state 证据强度；
- \(Freshness\)：Belief 是否被后续修改 invalidated；
- \(Reversibility\)：回滚或局部修正代价。

桥接得分进入 Evidence Matrix 时作为额外权重项。

### 12.4 原则

> 延迟反馈不按最近时间归因，而按可解释桥接证据归因。

---

## 13. Probe 与 Popperian Falsification

BAGEL 中的 Popperian Probe 指：

> 在可执行环境中优先构造能推翻某个 Belief 的实验。

它不是完整哲学主张，而是工程化 falsification-oriented design。

Probe 生成应尽量由结构化 mutator 和 sandbox 执行，而不是让 LLM 自由写测试。

---

## 14. 双账本协议

### 14.1 Executor Ledger

记录：

- BeliefCommit；
- ActionProposal；
- executed command；
- patch diff；
- model id；
- prompt hash；
- output hash；
- snapshot id；
- timestamp。

规则：

> BeliefCommit 必须发生在 Action 之前。

### 14.2 Critic Ledger

记录：

- candidate faulty beliefs；
- omitted beliefs；
- alternative explanations；
- evidence matrix entries；
- proposed probes；
- probe sanity status。

Critic 优先读取 Shadow Fingerprint Graph，而非 Executor 长篇自然语言叙事。

---

## 15. Safe Revision 与 CascadeRisk

信念修正不是单调的。修正一个 Belief 可能破坏下游偶然正确的动作。

### 15.1 Affected Action Set

\[
Affected(b_i)=\{a_j\in\mathcal{A}\mid b_i\leadsto a_j\}
\]

### 15.2 CascadeRisk

\[
CascadeRisk(b_i)=affected\_ratio(b_i)\cdot coupling(b_i)\cdot (1-verification\_coverage(b_i))
\]

其中：

\[
affected\_ratio(b_i)=\frac{|Affected(b_i)|}{\max(1,|\mathcal{A}|)}
\]

\[
coupling(b_i)=\frac{1}{|Affected(b_i)|}\sum_{a_j\in Affected(b_i)}c(a_j,b_i)
\]

耦合分数定义：

\[
c(a_j,b_i)=
\begin{cases}
1.0, & a_j \text{ directly uses or is supported by } b_i \\
0.7, & a_j \text{ depends on an action directly supported by } b_i \\
0.5, & a_j \text{ transitively depends on } b_i \\
0.3, & a_j \text{ shares modified artifact or contract with } b_i \\
0, & a_j \text{ is independent of } b_i
\end{cases}
\]

验证覆盖率：

\[
verification\_coverage(b_i)=\frac{\#\text{downstream actions verified by independent probes/regression checks}}{\max(1,|Affected(b_i)|)}
\]

### 15.3 Safe Revision

\[
SafeRevision(b_i)=\mathbb{I}[CascadeRisk(b_i)<\kappa \land Impact(b_i)<K]
\]

协议：

```text
if SafeRevision(b_i):
    revise belief
    regenerate affected local actions
    run targeted probes
else:
    mark downstream stale
    estimate expanded revision cost
    expanded revision / controlled rollback / broader retry
```

---

## 16. Snapshot Isolation 与 Lazy Revision 状态机

v1.2 明确协调归因快照与 JIT Regeneration。

### 16.1 Attribution Cycle

```text
FIG snapshot frozen
Executor cannot execute new external action
Auditor and Arbiter work on frozen graph version
Arbiter may mark nodes stale
No JIT regeneration occurs inside the frozen cycle
```

### 16.2 Cycle Commit

归因结束后：

```text
ArbiterDecision committed
new graph version created
stale nodes written into active graph
revision plan recorded
```

### 16.3 Execution Phase

只有在新 execution phase 中，当 Executor 即将使用 stale action：

```text
Runtime triggers JIT regeneration
shadow worktree restored to parent commit
local action regenerated
probe/regression validated
verified diff merged back
```

原则：

> JIT Regeneration 不发生在冻结归因周期内部，而发生在归因提交后的新执行阶段。

---

## 17. Topological Condensation Invariant

长程 FIG 会增长。SQLite WAL 可保存完整事件流，但 active graph 若无限增长，会拖慢 CascadeRisk、impact analysis 和审计投影。

因此引入拓扑浓缩不变量。

### 17.1 可浓缩子图

子图 \(G_s\) 可浓缩，当且仅当：

1. 内部没有 active challenged belief；
2. 内部 Belief 状态属于：

```text
survived | attributed | retired | noise_disturbance
```

3. 子图对外只通过稳定接口交互；
4. 所有外部依赖可由接口替代。

### 17.2 Interface

\[
Interface(G_s)=\{inputs,outputs,modified\_artifacts,contracts,risk\_summary\}
\]

外部依赖条件：

\[
Dep(v,G_s)=Dep(v,Interface(G_s))
\]

### 17.3 Condensation

\[
G_s \rightarrow SuperBeliefNode(S)
\]

SuperBeliefNode 保留：

```text
interface contract
summary belief
survival evidence
risk summary
artifact fingerprints
expand pointer to event store
```

内部细节从 active graph 移除，但不可变事件流保留完整历史，可按需展开。

### 17.4 复杂度表述

BAGEL 不声称全局 \(O(1)\)。更准确地说：

> Condensation bounds active-graph traversal by the size of the uncondensed frontier, not the full historical event graph.

即：

\[
Cost(CascadeRisk)=O(|Frontier(\mathcal{G})|+|Affected_{active}|)
\]

而不是：

\[
O(|FullHistory|)
\]

---

## 18. Heterogeneous Evidence-Mediated Audit

多 Agent 在 BAGEL 中不是角色扮演，而是偏差隔离与证据审计。

角色：

| 角色 | 作用 |
|---|---|
| Executor | 生成 BeliefCommit 和 ActionProposal |
| Primary Auditor | 独立审计 FIG 快照 |
| Adversarial Auditor | 高不确定/冲突时挑战 Primary Auditor |
| Arbiter | 程序化合并证据，不做语言理解 |
| Environment Oracle | 测试、编译、probe、sandbox、GUI verifier |

原则：

```text
不假设跨厂商模型天然正交
异构性需要经验测量
分歧不靠投票解决
分歧必须转化为 probe 或降级策略
Auditor 权重由历史可信度更新
```

---

## 19. Best-of-N 理论边界

BAGEL 不声称永远优于 Best-of-N。

若任务长度为 \(T\)，单步盲采样正确率为 \(p\)：

\[
P_{single}\approx p^T
\]

Best-of-N：

\[
P_{BoN}=1-(1-p^T)^N
\]

BAGEL 优势成立条件：

1. Persistent Belief Error；
2. Long-Horizon Accumulation；
3. Local Revisability；
4. Executable Feedback Informative。

设：

- \(T\)：完整轨迹长度；
- \(T_{err}\)：错误信念污染的后续步骤数；
- \(T_{prefix}=T-T_{err}\)：可复用前缀；
- \(C_{attrib}\)：归因成本；
- \(C_{probe}\)：探针成本；
- \(C_{regen}\)：局部重生成成本。

Best-of-N 成本：

\[
Cost_{BoN}\approx N\cdot T
\]

BAGEL 恢复成本：

\[
Cost_{BAGEL}\approx T_{prefix}+C_{attrib}+C_{probe}+T_{err}
\]

失败后新增恢复成本：

\[
Cost_{recovery}\approx C_{attrib}+C_{probe}+T_{err}
\]

当：

\[
T_{err}\ll T
\]

且：

\[
C_{attrib}+C_{probe}\ll (N-1)T
\]

或更保守地：

\[
C_{attrib}+C_{probe}\ll (N-1)T_{err}
\]

BAGEL 具有 cost-to-success 优势。

---

## 20. Amortized Failure Memory 的定位

Amortized Failure Memory 是扩展方向，不作为第一阶段核心贡献。

它存储：

```text
task signature
high-risk belief type
common failure pattern
recommended probe policy
historical support
```

它不存具体修补方案。

---

## 21. 标准 Runtime 循环

```text
1. Task enters runtime.
2. Executor reads active FIG slice.
3. Executor emits Nominal BeliefCommit before high-impact action.
4. Runtime validates forward structural constraints.
5. Executor emits ActionProposal.
6. Runtime materializes action fingerprint and updates belief identity.
7. Runtime executes action in sandbox.
8. Environment emits raw Feedback.
9. Runtime labels signal_quality.
10. If success:
    update survival statistics;
    maybe condense stable subgraph.
11. If failure:
    freeze graph snapshot;
    sample attribution;
    compute entropy.
12. If high uncertainty:
    trigger heterogeneous audit.
13. Auditor receives Shadow Fingerprint Graph.
14. Auditor fills Evidence Matrix.
15. Arbiter checks conflict.
16. If conflict high:
    trigger Tie-Breaker Probe.
17. If probe non-decidable repeatedly:
    apply degradation policy.
18. Arbiter performs asymmetric bounded update.
19. Runtime marks beliefs:
    attributed / noise / revised / retired / stale / survived.
20. SafeRevision check.
21. Commit attribution decision and graph version.
22. Execution phase resumes.
23. If stale action needed:
    JIT regenerate in shadow worktree.
```

---

## 22. 实验协议

### 22.1 主 Benchmark

比较：

```text
BAGEL full
ReAct-style
Reflexion-style
Fixed multi-agent
Best-of-N + Verifier
可运行开源 agent
```

指标：

```text
resolved_rate
recovery_after_first_failure
cost_to_success
regression_breakage_rate
valid_probe_rate
entropy_reduction
```

### 22.2 消融

```text
no FIG
no pre-commit
no omitted belief
no adversarial probe
linear evidence aggregation
no safe revision
no delayed feedback bridge
no condensation
no counterfactual priming
```

### 22.3 机制实验

专门验证：

- delayed feedback bridge；
- non-decidable probe degradation；
- topological condensation；
- bounded asymmetric activation；
- neuro-symbolic omitted belief extraction。

---

## 23. 论文贡献边界

为避免贡献过宽，论文对外建议收敛为三项。

### Contribution 1：Problem Formulation

> Long-horizon agent recovery as falsifiable belief-state credit assignment under executable feedback.

### Contribution 2：Representation

> FIG + dual-ledger protocol represent long-horizon trajectories as auditable belief-action-feedback-probe graphs.

### Contribution 3：Recovery Runtime

> Evidence-mediated recovery runtime with bounded asymmetric arbitration, falsification probes, safe revision, delayed-feedback bridging, and active-graph condensation.

其他机制作为系统组件展开，不在贡献列表里逐项堆砌。

---

## 24. 适用边界

BAGEL 有优势的任务：

```text
long-horizon
sparse or delayed feedback
persistent belief error
local revisability
executable or semi-executable feedback
reusable intermediate structure
```

优势弱的任务：

```text
single-shot generation
pure creativity
no executable feedback
random sampling noise dominated
global all-or-nothing dependencies
```

---

## 25. 最终共识句

英文：

> **BAGEL makes agents recover by falsifying and revising the beliefs that caused their failures, rather than blindly retrying actions.**

中文：

> **BAGEL 让 Agent 通过证伪并修正导致失败的信念来恢复，而不是盲目重试动作。**

更学术的版本：

> **BAGEL formulates long-horizon agent recovery as evidence-mediated credit assignment over falsifiable intervention handles.**

中文：

> **BAGEL 将长程 Agent 的失败恢复形式化为：在外部证据媒介下，对可证伪干预点进行信用分配。**

---

## 26. 定稿结论

BAGEL v1.2 已经从“概念框架”进入“可长期运行的 Agent Runtime 理论”阶段。

它现在具备：

1. **操作定义**：Belief、Feedback、Probe、Evidence、Revision 均可工程化；
2. **统计诚实性**：不再伪估计互信息，而使用有限样本 feedback shift；
3. **神经符号边界清楚**：ExtractNecessity 不再假装纯符号 Oracle；
4. **长程鲁棒性**：补齐 delayed feedback、non-decidable probe、graph condensation；
5. **安全修正机制**：CascadeRisk、SafeRevision、JIT regeneration 明确；
6. **实验可证伪**：每个核心主张都有对应消融；
7. **论文贡献收敛**：避免堆机制，突出统一理论主线。

下一步不应继续无限扩展理论，而应进入：

```text
Mechanism Dev v2
BAGEL-Coder infrastructure completion
SWE-bench small subset
core ablation matrix
paper-grade case study
```

最终原则：

> **Theory should now be frozen enough to build; experiments should now be hard enough to break it.**

中文：

> **理论现在已经足够冻结，可以开工；实验现在必须足够困难，才能真正检验它。**

