# BAGEL 理论定稿 v2.1

**项目代号**：BAGEL — *Belief Attribution Graphs for Executable-feedback Learning*  
**副标题**：From Failed Actions to Falsifiable Belief Revision  
**版本定位**：面向 Coding Agent 的可证伪信念归因、自修复与安全运行时理论  
**目标论文定位**：ICLR / NeurIPS / OOPSLA 风格 agent-runtime / systems-for-ML 理论基石  
**当前版本**：v2.1 Final Theory Freeze Candidate  

---

## 摘要

长程 Coding Agent 的失败经常不是某一步动作的孤立随机错误，而是早期形成的错误假设持续污染后续代码修改、测试选择、调试路径和修复方向。现有恢复方法通常依赖盲目重试、自然语言反思、多 Agent 辩论、树搜索、代码级故障定位或 provenance logging；这些方法要么缺少对中间推理假设的可审计记录，要么难以复用已完成的正确前缀，要么无法解释为什么某个局部修复路径值得尝试。

BAGEL 将长程 Coding Agent 的失败恢复形式化为：**在外部可执行反馈媒介下，对显式注册、可证伪、可干预的运行时信念进行信用分配、证据裁决与安全修正**。BAGEL 不声称识别 LLM 内部真实信念，不声称完成 Pearl 意义上的无偏因果估计，也不声称对模型隐空间做可识别干预。BAGEL 只把 runtime-registered belief 作为外部可控的行为中介变量：如果一个 belief 支持了某些 action，并且在受约束上下文漂移下修改它会改变后续 action、probe、revision 或 executable feedback，那么它就是一个可审计的 intervention handle。

v2.1 是 v2.0 的最后理论清洁补丁，而不是继续扩展机制。它完成五个关键收口：第一，将 “do-intervention” 降调为 **Context-Bounded Proxy Intervention**，避免伪因果承诺；第二，将 feedback shift 从等权 Jaccard 升级为 **topology-aware weighted shift**，避免测试独立性伪假设；第三，将绝对字典序裁决升级为 **threshold-gated fusion**，避免边界噪声一票覆盖高密度证据；第四，将 Safe Revision 从硬性保守 max 判定升级为 **verification-adjusted residual risk**，避免大型代码库中的保守主义死锁；第五，引入 **Lazy Evaluation Hierarchy**，限制 FIG active frontier 与高阶归因触发频率，防止 \(\gamma_{FIG}\) 失控。

v2.1 的冻结原则是：**理论核心冻结，实验阈值不冻结；运行时对象冻结，实现 profile 不冻结；归因语义冻结，具体 probe generator 不冻结。** 后续工作应转入 Mechanism Dev、BAGEL-Coder runtime、diagnostic benchmark、case study 与实证消融，而不是继续堆叠理论组件。

---

## 0. v2.1 相对 v2.0 的最后修订

| 编号 | v2.0 风险 | v2.1 裁决与修订 |
|---|---|---|
| R1 | SCM 容易被误读为 Pearl-style 因果识别 | 改名为 Runtime-Level Intervention Semantics；明确只定义运行时注册 belief 的操作语义 |
| R2 | Prompt 改写会造成全局 latent drift，不能声称严格 `do` | 引入 Context-Bounded Proxy Intervention；只追求 executable feedback 层的 empirical relevance |
| R3 | \(P^*\) 与 TVD fidelity 不可观测 | 删除可估计承诺；只保留 conceptual discrepancy 与 observable fidelity proxy gate |
| R4 | SCM 方程遗漏 LLM 随机性且存在同一步循环 | 修正为 \(B_t,A_t,H_t\) 分别含 \(U_{llm}^B,U_{llm}^A,U_{llm}^H\)，且 \(H_t\) 只依赖 \(Y_{<t}\) |
| R5 | Jaccard Shift 暗含测试独立、等权假设 | 改为 topology-aware weighted Jaccard；使用 failure-unit 权重、调用图距离、断言类型和 cascade-flunk suppression |
| R6 | 绝对 lexsort 对边界噪声敏感 | 改为 threshold-gated fusion：强证伪跨高阈值才优先；模糊区间软融合 |
| R7 | CascadeRisk 的 max 可能导致核心模块无法修 | 引入 verification-adjusted residual risk；高 blast radius 可被高覆盖回归验证部分对冲 |
| R8 | \(\gamma_{FIG}\) 可能逼近 1 | 引入 Lazy Evaluation Hierarchy 与 active frontier budget；高阶 audit 只在显著反馈差分时触发 |
| R9 | Attribution 与 Repair 排序可能混合风险项 | 明确 AttributionRank 不含 CascadeRisk；RepairPriority 才考虑 risk/cost/reversibility |
| R10 | Evidence direction 过粗 | 增加 evidence subtype，区分 claim_falsifying、action_effect_falsifying、implementation_ambiguous 等 |
| R11 | BNF 对交互型 bug 过硬 | 允许 Composite Belief，但必须是 minimal interaction cluster 且有单一 interaction falsification handle |
| R12 | MutateBelief 同时承担归因与修复 | 拆分 MutateForAttribution 与 MutateForRepair |
| R13 | Probe expected direction 要求过强 | 分 Confirmatory / Discriminative / Exploratory Probe；exploratory 不能直接进入 Hard Falsification |
| R14 | Auditor 更新延迟未处理 | 增加 pending / confirmed / rejected / inconclusive 状态 |
| R15 | 只看 resolved_rate 会掩盖归因成功但 patch 失败 | 增加 Attribution / Revision / Repair 三层成功指标 |
| R16 | Benchmark 可能为 BAGEL 定制 | 增加 Non-belief-dominated negative-control Tier D |
| R17 | 理论组件过多，论文主线可能淹没 | 明确定义 Minimal BAGEL Core 与 Hardened Runtime Components |
| R18 | 模型能力不足退出含糊 | 区分 suspected_model_capability_limit 与 human-confirmed final label |
| R19 | 代码 artifact 可能被误解为主归因目标 | 明确 code artifacts are evidence anchors and intervention scopes, not primary attribution targets |
| R20 | Bridge 权重、risk profile 像理论常数 | 声明为工程先验，必须 sensitivity-tested，不属于冻结理论核心 |

---

## 1. 核心命题

BAGEL 的中心命题是：

> **长程 Coding Agent 的失败恢复，不应被建模为盲目重试或自然语言反思，而应被建模为：对驱动动作的可证伪运行时信念进行信用分配，并在外部可执行反馈下安全修正这些信念。**

英文论文表达：

> **Credit assignment over falsifiable runtime beliefs is the missing primitive for self-correcting long-horizon coding agents.**

更完整的学术表达：

> **BAGEL formulates long-horizon coding-agent recovery as evidence-mediated credit assignment over falsifiable runtime intervention handles.**

BAGEL 的独特位置是：

```text
Existing methods retry actions, reflect in language, search over trajectories, or localize code artifacts.
BAGEL localizes and revises the falsifiable beliefs that mediate reasoning and action.
```

中文：

```text
现有方法修动作、修回答、修代码或重采样轨迹；
BAGEL 修的是驱动动作的可证伪信念中介层。
```

BAGEL 的最小恢复闭环是：

```text
BeliefCommit -> Action -> Executable Feedback -> Evidence Attribution -> Proxy Intervention -> Safe Revision
```

---

## 2. 适用范围、非目标与能力边界

### 2.1 第一篇论文的适用范围

v2.1 的主张范围明确收缩到 **Coding Agent**，尤其是具备如下特征的任务：

```text
long-horizon repository editing
executable tests or compiler feedback
persistent belief errors
local or semi-local revisability
observable artifacts: code diff, AST, stack trace, coverage, test outcomes
recoverable intermediate state through version control or shadow workspace
```

第一篇论文不主张 BAGEL 已经一般性适用于 GUI Agent、游戏 Agent、机器人规划或开放世界网页任务。那些领域需要重新定义 symbolic anchor、feedback structure、state continuity 和 probe semantics。

### 2.2 非目标声明

BAGEL 明确不主张：

1. **不识别 LLM 内部真实信念。**  
   BAGEL 中的 belief 是运行时注册的结构化控制变量，不是模型权重内部的心理状态。

2. **不主张完成 Pearl-style 因果识别。**  
   BAGEL 的 intervention semantics 只定义 registered belief 的运行时替换、约束重生成和可执行反馈比较，不证明 LLM latent mechanism 的可识别性。

3. **不声称 Context-Bounded Proxy Intervention 是严格 `do` 介入。**  
   改变 prompt 中的 belief 会改变 token 条件分布。BAGEL 只把这种操作视为受约束上下文漂移下的 proxy intervention，并用 fidelity gate 限制其证据等级。

4. **不主张能找到唯一真实原因。**  
   长程失败可能由多个 belief 集合共同导致。BAGEL 输出预算内高价值候选归因集合。

5. **不主张每次 revision 单调提升成功率。**  
   修正一个 belief 可能引入 regression，因此必须区分 `Shift` 与 `Improve`，并执行 Safe Revision。

6. **不主张总是优于 Best-of-N。**  
   BAGEL 的优势条件是 persistent belief error、long-horizon accumulation、local revisability 和 informative executable feedback。

7. **不把多模型异构性视为天然正交。**  
   Auditor 的可靠性必须由 probe、history 和 external feedback 更新。

8. **不把长期记忆作为首篇核心贡献。**  
   Failure memory 可作为后续扩展；v2.1 只关注单任务或短期任务族内的恢复。

9. **不把代码 artifact 当作主归因目标。**  
   Code artifacts are evidence anchors and intervention scopes, not the primary attribution target. BAGEL 定位的是驱动 artifact 修改的 runtime belief。

### 2.3 模型能力下限

BAGEL 假设底层 Executor / Auditor 至少具备如下能力：

```text
1. 按结构化 schema 输出 BeliefCommit 和 ActionProposal；
2. 在给定 frozen context 与 intervention contract 时局部重生成相关 action；
3. 读取测试、trace、diff、coverage 的结构化摘要；
4. 生成或评估候选 probe，但 probe 的有效性由 runtime 检查；
5. 在 greedy 或低温解码下具有可接受输出稳定性。
```

若模型无法满足这些最低能力，BAGEL 不应直接标记为最终模型能力不足，而应先进入：

```text
suspected_model_capability_limit
```

触发条件包括：

```text
schema repair fails more than N_schema times;
local regeneration violates fidelity more than N_fid times;
valid_probe_rate below threshold over K cycles;
repeated action_scope_excess;
cannot parse structured feedback summaries;
Best-of-N high-budget baseline also fails on same task family.
```

只有在人类或离线分析器确认缺失必要 domain capability 时，才标记：

```text
model_capability_insufficient_final
```

否则应使用更保守的 exit state，如 `broader_retry_required`、`human_review_required` 或 `environment_unstable`。

---

## 3. Minimal BAGEL Core 与 Hardened Runtime Components

v2.1 将 BAGEL 分为不可再削的理论核心与工程强化组件，避免论文主线被庞大 runtime 规范淹没。

### 3.1 Minimal BAGEL Core

Minimal BAGEL Core 是论文必须证明的核心：

```text
1. BeliefCommit before high-impact action；
2. Typed FIG: Belief / Action / Artifact / Feedback / Probe；
3. Belief Normal Form；
4. Evidence attribution with relevance R_ij and direction D_ij；
5. Shift / Improve split；
6. Context-Bounded Proxy Intervention Contract；
7. Threshold-gated evidence fusion；
8. Safe Revision gate；
9. Attribution / Revision / Repair 三层指标。
```

### 3.2 Hardened Runtime Components

Hardened Runtime Components 是让系统长期稳定运行的必要工程守卫，但不应全部写成论文贡献：

```text
1. Multi-Auditor reliability；
2. Delayed Feedback Bridge；
3. ExtractNecessity for omitted beliefs；
4. Conservative Reversible Condensation；
5. Budget-bounded termination；
6. Environment Watchdog；
7. Probe degradation；
8. FIG overhead accounting；
9. Lazy Evaluation Hierarchy；
10. safe_mode / performance_mode runtime profiles。
```

论文摘要和贡献列表只强调 Core。Hardened components 在方法细节、系统设计或 appendix 展开。

---

## 4. Runtime-Level Intervention Semantics

### 4.1 为什么需要形式化，但必须降调

BAGEL 需要定义 `intervene on registered belief` 的运行时含义，但不应把它包装成完整因果识别论文。因此 v2.1 使用：

> **Runtime-Level Intervention Semantics**

而不是过强地声称：

> strict Pearl-style causal intervention over LLM latent states.

该语义的作用是：

```text
1. 规定哪些运行时变量可观察；
2. 规定 registered belief 如何被替换或删除；
3. 规定 proxy intervention 的上下文边界；
4. 规定 feedback shift 的证据等级；
5. 使 FIG 成为 runtime trajectory 的 typed projection。
```

### 4.2 动态随机运行时模型

令一个 Coding Agent 的执行轨迹由离散 step \(t=0,1,\ldots,T\) 组成。定义运行时模型：

\[
\mathcal{M}=\langle \mathcal{U},\mathcal{V},\mathcal{F},P(\mathcal{U})\rangle
\]

#### 外生变量

\[
\mathcal{U}=\{U_{task},U_{env},U_{llm}^{B},U_{llm}^{A},U_{llm}^{H}\}
\]

其中：

- \(U_{task}\)：任务规格、仓库初始状态、用户目标；
- \(U_{env}\)：测试环境噪声、sandbox 资源波动、flaky infrastructure；
- \(U_{llm}^{B}\)：BeliefCommit 生成中的模型随机性；
- \(U_{llm}^{A}\)：ActionProposal / patch generation 中的模型随机性；
- \(U_{llm}^{H}\)：Probe 生成或 Auditor 审计中的模型随机性。

#### 内生变量

每个 step \(t\) 有：

\[
\mathcal{V}_t=\{B_t,A_t,C_t,H_t,Y_t\}
\]

其中：

- \(B_t\)：active FIG 中已注册的 belief set；
- \(A_t\)：本 step 生成或执行的 action；
- \(C_t\)：代码工作区状态，包括文件、AST、依赖、测试配置；
- \(H_t\)：probe set，包括 falsification probe、tie-breaker probe、regression probe；
- \(Y_t\)：外部 feedback vector，包括测试、编译、静态分析、coverage、runtime trace。

#### 结构方程

v2.1 修正 v2.0 中的同一步循环，要求 probe 不能依赖尚未产生的 \(Y_t\)：

\[
B_t := f_B(B_{t-1}, C_{t-1}, Y_{<t}, U_{task}, U_{llm}^{B})
\]

\[
A_t := f_A(B_t, C_{t-1}, U_{llm}^{A})
\]

\[
C_t := f_C(C_{t-1}, A_t)
\]

\[
H_t := f_H(B_t, C_t, Y_{<t}, U_{llm}^{H})
\]

\[
Y_t := f_Y(C_t, H_t, U_{env})
\]

\[
B_{t+1} := f_{update}(B_t, A_t, C_t, H_t, Y_t)
\]

这只是一种运行时操作模型。BAGEL 不估计完整 \(P(\mathcal{U})\)，不证明结构方程可学习，也不把该模型解释为 LLM 内部因果机制。

### 4.3 Context-Bounded Proxy Intervention

对已注册 belief \(b_i\in B_t\) 的干预不再被称为严格 `do`，而定义为：

\[
ProxyInt(b_i\leftarrow b_i')
\]

其运行时含义是：在 frozen context 下，用 \(b_i'\) 替换 active belief set 中的 \(b_i\)，并只允许依赖 \(b_i\) 的 action/probe/revision 子图重生成：

\[
B_t'=B_t\setminus\{b_i\}\cup\{b_i'\}
\]

\[
A_t' := f_A(B_t', C_{t-1}, U_{llm}^{A,fixed}; \mathcal{I}_i)
\]

其中 \(\mathcal{I}_i\) 是 Intervention Contract，规定 frozen context、allowed scope、decoding policy 与 fidelity checks。

关键声明：

> ProxyInt 不保证只切断一条 Pearl SCM 因果边。它只是在运行时可观察层面约束上下文漂移，并评估 belief mutation 与 executable feedback 之间的经验相关性。

### 4.4 不估计不可观测的 \(P^*\)

可以概念性地说，存在一个理想的“只改变 \(b_i\)”的反事实分布 \(P^*\)。但 v2.1 不估计：

\[
D_{TV}(P^*,P_\phi)
\]

该量只用于说明为什么需要 fidelity checks，不作为实验指标、理论定理或运行时可测量对象。BAGEL 不引入 fidelity bounding theorem，因为目前没有可证明的上界。

### 4.5 Observable Fidelity Proxy

运行时只计算 observable fidelity proxy：

\[
FidelityProxy_i=1-clip(\lambda_1 u_i+\lambda_2 f_i+\lambda_3 s_i+\lambda_4 r_i+\lambda_5 e_i,0,1)
\]

其中：

| 符号 | 含义 |
|---|---|
| \(u_i\) | unrelated_diff_rate |
| \(f_i\) | frozen_context_violation |
| \(s_i\) | style_or_structure_drift |
| \(r_i\) | unrelated_test_regression |
| \(e_i\) | action_scope_excess |

定义：

\[
HighFidelity(i)=\mathbb{I}[FidelityProxy_i\ge \theta_{fid}]
\]

证据等级规则：

```text
if HighFidelity(i):
  proxy intervention result may enter high-confidence attribution.
else:
  record as low_fidelity_counterfactual;
  may inform exploratory analysis but not Hard Falsification.
```

---

## 5. FIG：Falsifiable Intervention Graph 的类型系统

### 5.1 定义

BAGEL 的核心表示是：

\[
\mathcal{G}=(\mathcal{V},\mathcal{E},\tau,\sigma)
\]

其中：

- \(\mathcal{V}\)：typed nodes；
- \(\mathcal{E}\)：typed directed edges；
- \(\tau(v)\)：node timestamp / epoch；
- \(\sigma(v)\)：node lifecycle state。

节点类型：

\[
NodeType ::= Belief \mid Action \mid Artifact \mid Feedback \mid Probe \mid Bridge \mid Condensed
\]

### 5.2 Node Types

#### Belief Node

```json
{
  "belief_id": "b_017",
  "state": "nominal | attributed | challenged | stale | survived | retired | noise_disturbance",
  "identity": {
    "target_object": "src/ops.py::broadcast",
    "causal_role": "bug_localization_hypothesis",
    "supported_action_fingerprint": "diff_fingerprint_or_intent",
    "fingerprint_status": "provisional | confirmed | mismatch"
  },
  "claim": "The failure is caused by assuming rank-2 input tensors.",
  "expected_failure_mode": "empty-dimension tensor fails",
  "falsification_handle": "rank-1/rank-3/empty-dimension tests",
  "valid_while_structured": [],
  "supported_actions": ["a_021"],
  "version": 1
}
```

#### Action Node

```json
{
  "action_id": "a_021",
  "action_type": "code_edit | test_run | command | probe_execution",
  "intent": "Patch broadcast rank handling.",
  "supported_by_beliefs": ["b_017"],
  "artifact_scope": ["src/ops.py::broadcast"],
  "expected_effect": "rank-variant tests pass",
  "status": "proposed | executed | failed | succeeded | retired"
}
```

#### Artifact Node

Artifact 是代码世界中的证据锚点与 intervention scope，不是主归因对象。

```json
{
  "artifact_id": "art_042",
  "artifact_type": "file | function | class | symbol | test | config | dependency | coverage_region",
  "locator": "src/ops.py::broadcast",
  "fingerprint": "hash_or_ast_signature",
  "version": "git_commit_or_snapshot"
}
```

#### Feedback Node

```json
{
  "feedback_id": "y_009",
  "source": "pytest | compiler | static_analyzer | coverage | runtime_trace | registered_extension",
  "raw_output_ref": "logs/pytest_y009.txt",
  "signal_quality": "valid_signal | flaky_signal | timeout_sut | timeout_infra | environment_error | insufficient_signal",
  "failure_units": ["tests/test_ops.py::test_empty_dim"],
  "timestamp": "..."
}
```

`source(y)` 属于开放注册表：

```text
source(y) in RegisteredFeedbackSources
standard_sources include pytest, compiler, static_analyzer, coverage, runtime_trace, linter, type_checker, benchmark_harness
```

#### Probe Node

```json
{
  "probe_id": "h_004",
  "probe_type": "confirmatory | discriminative | exploratory | regression | bridge",
  "target_beliefs": ["b_017", "b_019"],
  "target_invariant": "input tensor rank assumption",
  "expected_observable": "rank-3 tensor branch fails or passes",
  "expected_direction": "optional unless confirmatory/discriminative",
  "sanity_status": "valid | rejected | unsafe | noisy_risk | non_decidable"
}
```

#### Bridge Node

```json
{
  "bridge_id": "cb_003",
  "from_feedback": "y_040",
  "to_belief_or_artifact": "b_005 | art_021",
  "bridge_type": "artifact_continuity | contract_continuity | state_continuity | regression_link | performance_link",
  "features": {},
  "bridge_score": 0.6
}
```

#### Condensed Node

```json
{
  "condensed_id": "S_010",
  "interface": {
    "artifacts": [],
    "contracts": [],
    "risk_summary": {},
    "belief_index": {},
    "expand_pointer": "event_store_offset"
  },
  "state": "condensed | partially_expanded | expanded"
}
```

### 5.3 Edge Types and Signatures

| Edge Type | Signature | Meaning |
|---|---|---|
| `depends_on` | Belief -> Belief | belief dependency |
| `supports` | Belief -> Action | belief supports action |
| `touches` | Action -> Artifact | action modifies/uses artifact |
| `observes` | Probe -> Artifact | probe reads artifact/behavior |
| `emits` | Action/Probe -> Feedback | execution produces feedback |
| `contradicts` | Feedback/Probe -> Belief | evidence challenges belief |
| `falsifies` | ProbeResult -> Belief | valid probe falsifies claim |
| `survives` | Feedback/Probe -> Belief | relevant evidence supports survival |
| `revises` | Belief/Action -> Belief/Action | version transition |
| `stales` | Action/Feedback -> Belief/Action | validity violation |
| `bridges` | Feedback -> Belief/Artifact | delayed link |
| `condensed_from` | Condensed -> SubgraphPointer | reversible compression |

### 5.4 Legal FIG Invariants

A FIG is legal iff:

```text
1. BeliefCommit-before-Action:
   every high-impact Action must have at least one prior supporting Belief.

2. Temporal acyclicity:
   causal edges cannot point backward in the time-unrolled graph.

3. Version DAG:
   revises edges form a DAG per belief identity.

4. Artifact anchoring:
   high-confidence evidence must be linked to at least one Artifact, Feedback, Probe, or Bridge anchor.

5. Probe read-only invariant:
   probes cannot mutate the main workspace; mutating probes require isolated rollback.

6. Condensation reversibility:
   every Condensed node must store an expand pointer and artifact-to-belief index.

7. Attribution evidence requirement:
   Attributed belief requires executable evidence, valid probe result, bridge evidence, or high-fidelity proxy intervention result.

8. No high-confidence attribution from low-fidelity proxy alone.
```

### 5.5 FIG as Runtime Trajectory Projection

The FIG is a typed projection of the runtime model:

| Runtime variable | FIG projection |
|---|---|
| \(B_t\) | Belief nodes and revises edges |
| \(A_t\) | Action nodes and supports/touches edges |
| \(C_t\) | Artifact nodes and snapshots |
| \(H_t\) | Probe nodes and observes edges |
| \(Y_t\) | Feedback nodes and contradicts/survives/falsifies edges |
| \(f_{update}\) | state transitions and ledger commits |

This projection is not a complete causal graph of the LLM; it is a machine-auditable runtime record over registered beliefs and external artifacts.

---

## 6. Belief 的严格定义与 Belief Normal Form

### 6.1 操作主义定义

BAGEL 中的 belief 是：

> **一个可行动、可证伪、可干预，并且在后验审计中能与外部反馈变化建立经验关系的结构化假设。**

该定义分为两个阶段。

#### Nominal Belief

前向注册阶段，满足：

```text
action relevance
falsification handle
intervenability-by-design
soft Belief Normal Form check
```

#### Attributed Belief

后验审计阶段，满足：

```text
external feedback / probe / bridge / high-fidelity proxy evidence shows empirical relation with failure or recovery
hard Belief Normal Form check passed or composite exception accepted
```

### 6.2 Belief Normal Form

为控制粒度，v2.1 要求进入 high-confidence attribution 的 belief 满足 Belief Normal Form：

```text
BNF(b):
  one target_object_or_minimal_contract_cluster
  one causal_role
  one expected failure_mode
  one falsification_handle family
  bounded action support
  explicit validity condition
```

数学表达：

\[
BNF(b) \iff |Role(b)|=1
\land |FailureMode(b)|=1
\land |FalsificationFamily(b)|=1
\land |SupportActions(b)|\le K_{support}
\]

其中 target 可以是单一对象，也可以是 minimal interaction cluster。

默认 \(K_{support}=5\)，可按任务长度调整。

### 6.3 Composite Belief 例外

真实代码 bug 可能是交互型，例如：

```text
shape normalization × dtype promotion
parser contract × downstream validator
config default × connection pool behavior
cache state × concurrency lock
```

Composite Belief 只在以下条件下允许：

```text
1. all target artifacts form a minimal interaction or contract cluster;
2. the belief describes exactly one interaction invariant;
3. the falsification handle explicitly tests the interaction term;
4. splitting would destroy the causal mechanism being tested;
5. action support remains bounded and traceable.
```

示例：

```text
Valid composite belief:
  "float16 empty tensors fail because dtype promotion occurs before shape normalization."
  falsification handle: tests crossing dtype=float16 and empty-dimension inputs.

Invalid composite belief:
  "The bug may be in dtype, shape, backend, or cache."
```

### 6.4 BNF 检查时机

```text
At Nominal registration:
  soft check;
  violations trigger split advisory or weak_note fallback.

Before Attribution Gate:
  hard check;
  violations block high-confidence attribution unless composite exception passes.
```

### 6.5 Split 规则

若 belief 违反 BNF，runtime 必须尝试 split。

```text
split belief if:
  1. it contains multiple independent target_objects;
  2. it supports multiple independent action families;
  3. it has multiple unrelated falsification handles;
  4. probe results partially falsify it;
  5. downstream actions have low artifact overlap and low causal coupling;
  6. its supported action set exceeds K_support and no shared invariant explains them.
```

Split 后每个子 belief 必须重新满足 `WF_nom`。

### 6.6 Merge 与 Dedup 规则

```text
merge beliefs if:
  same or equivalent target_object or minimal interaction cluster;
  same causal_role;
  same failure_mode;
  same falsification family;
  high action fingerprint overlap;
  no conflicting valid_while_structured condition.
```

相似度：

\[
Sim(b_i,b_j)=\lambda_t Sim_{target}+\lambda_r Sim_{role}+\lambda_f Sim_{failure}+\lambda_a Jaccard(Actions_i,Actions_j)
\]

若 \(Sim(b_i,b_j)>\theta_{merge}\)，且二者无冲突 evidence，则合并为 canonical belief version。

### 6.7 BeliefCommit 失败与 degraded mode

若模型输出的 BeliefCommit 不满足 WF 条件：

```text
1. runtime requests one repair attempt for the BeliefCommit schema;
2. if still invalid, action may continue only if low-impact;
3. invalid belief is stored as weak_note, not belief node;
4. action is marked ungrounded_degraded;
5. ungrounded_degraded action cannot support high-confidence attribution;
6. if action is high-impact, execution is blocked or escalated.
```

---

## 7. Context-Bounded Proxy Intervention Contract

### 7.1 为什么需要 Contract

在真实运行时，修改一个 belief 可能同时改变 prompt framing、generated patch、probe selection、downstream order 和 model sampling path。若不加约束，feedback shift 不能归因于 belief claim 本身。

因此，v2.1 要求每次 belief proxy intervention 都必须记录 Intervention Contract。

### 7.2 Contract Schema

```json
{
  "contract_id": "ic_017_1",
  "intervention_type": "proxy_intervention",
  "intervention_target": "belief_claim_only | belief_condition | action_support | belief_deletion",
  "original_belief": "b_017",
  "mutated_belief": "b_017_prime",
  "mutation_purpose": "attribution | repair",
  "mutation_operator": "predicate_negation | constraint_weakening | evidence_substitution | deletion | omitted_alternative | contract_refinement",
  "frozen_context": {
    "upstream_beliefs": ["b_012", "b_014"],
    "unrelated_actions": ["a_010", "a_011"],
    "api_contracts": ["src/ops.py::broadcast signature"],
    "dependency_lock_hash": "...",
    "workspace_snapshot": "git_commit_hash"
  },
  "allowed_change_scope": {
    "files": ["src/ops.py"],
    "symbols": ["broadcast"],
    "max_lines_changed": 40,
    "allow_test_changes": false
  },
  "semantic_preservation_checks": [
    "api_signature_unchanged",
    "unrelated_tests_pass",
    "style_drift_below_threshold",
    "no_dependency_change",
    "no_unrelated_artifact_touch"
  ],
  "control_arm": "optional_original_regeneration",
  "decoding_policy": {
    "temperature": 0,
    "seed": "fixed_if_available"
  }
}
```

### 7.3 MutateForAttribution

MutateForAttribution 用于判断 belief 是否与失败相关，不要求生成最终修复方向。

```text
1. structural predicate negation
   Example: "rank == 2" -> "rank != 2"

2. belief deletion / ablation
   Remove b_i as support and regenerate dependent action without it.

3. minimal contrastive alternative
   Replace the smallest falsifiable predicate while preserving target_object.
```

输出主要用于 `Shift`，而不是直接用于 patch commit。

### 7.4 MutateForRepair

MutateForRepair 用于生成候选修复方向。

```text
1. evidence-guided substitution
   Example: stack trace shows dtype mismatch -> replace shape hypothesis with dtype hypothesis.

2. constraint refinement
   Example: "input is rank-2" -> "input rank may be 1,2,or 3; normalize before broadcast".

3. omitted alternative
   Use ExtractNecessity anchored invariant as replacement candidate.

4. contract-consistent rewrite
   Generate a revised belief/action plan that preserves public API and valid_while constraints.
```

输出主要用于 `Improve` 与 RepairPriority。

### 7.5 Sanity Check

生成的 \(b_i'\) 必须满足：

```text
1. WF_nom(b_i') is true;
2. BNF(b_i') is true or composite exception accepted;
3. b_i' does not contradict immutable artifact facts;
4. b_i' keeps target_object or explicitly records identity break;
5. b_i' has a falsification_handle;
6. b_i' is compatible with frozen_context;
7. intervention can be executed within diff_budget;
8. fidelity proxy is measurable after regeneration.
```

若连续 \(N_{mutate}=2\) 次失败：

```text
skip this belief for proxy intervention;
mark mutation_status = failed;
continue to next candidate or trigger human_review if no candidate remains.
```

---

## 8. Feedback Shift：Topology-Aware Shift 与 Improve

### 8.1 Feedback Units

在 Coding Agent 中，feedback 通常不是单一 pass/fail，而是测试集合、编译输出、静态分析、coverage、runtime trace 的组合。

定义 failure units：

\[
F(Y)=\{\text{test, diagnostic, assertion, rule, or performance unit that fails under feedback }Y\}
\]

若 feedback 是编译错误，可把每个 compiler diagnostic 映射为 failure unit；若 feedback 是静态分析，可把每个 violated rule 映射为 failure unit。

### 8.2 为什么普通 Jaccard 不够

等权 Jaccard：

\[
1-\frac{|F_0\cap F_1|}{|F_0\cup F_1|}
\]

隐含两个不可靠假设：

```text
1. every test unit is equally informative;
2. test failures are independent symptoms of causal fault.
```

软件工程中这两个假设经常不成立。若一个底层基类、数据库初始化、日志模块或全局配置被破坏，可能导致 100 个测试同时失败。普通 Jaccard 会给出极高 shift，但它可能只是 cascade flunk，而不是精准的 belief-level causal evidence。

### 8.3 Failure Unit 权重

定义每个 failure unit \(u\) 的权重：

\[
w_F(u;b_i)=q(u)\cdot r(u)\cdot loc(u,b_i)\cdot spec(u)\cdot antiCascade(u)
\]

其中：

| 项 | 含义 |
|---|---|
| \(q(u)\) | signal quality |
| \(r(u)\) | feedback source reliability |
| \(loc(u,b_i)\) | failure unit 与 belief target 的调用图/coverage/trace 距离定位强度 |
| \(spec(u)\) | assertion specificity；越具体越高 |
| \(antiCascade(u)\) | cascade-flunk 抑制项 |

#### Topological localization

令 \(d(u,b_i)\) 为 failure unit 覆盖路径或 stack trace 到 belief target artifact 的最短图距离：

\[
loc(u,b_i)=\exp(-\alpha_d d(u,b_i))
\]

若无法建立 artifact path，则 \(loc\) 降为低置信先验。

#### Assertion specificity

```text
specific edge assertion / focused unit test: high
integration test with precise stack trace: medium-high
large end-to-end suite without localization: medium-low
mass failure after import / setup / base class error: low
```

#### Cascade-flunk suppression

令 \(fanoutCause(u)\) 表示 failure 是否来自高 fan-out 基础模块崩溃、import failure、fixture failure 或 global setup error：

\[
antiCascade(u)=\frac{1}{1+\log(1+AffectedTestsBySameRoot(u))}
\]

对于 compiler syntax error、missing import 或 global init failure，可进一步设置：

```text
cascade_suspected = true
hard_falsification_allowed = false unless target artifact is directly the broken base artifact
```

### 8.4 Weighted Jaccard Shift

令：

\[
F_0=F(Y_{ProxyInt(b_i)})
\]

\[
F_1=F(Y_{ProxyInt(b_i')})
\]

加权集合质量：

\[
W(S;b_i)=\sum_{u\in S}w_F(u;b_i)
\]

定义 topology-aware weighted shift：

\[
Shift(b_i)=
\begin{cases}
0, & F_0=\emptyset \land F_1=\emptyset\\
q(Y), & F_0=\emptyset \oplus F_1=\emptyset\\
\left(1-\frac{W(F_0\cap F_1;b_i)}{W(F_0\cup F_1;b_i)+\epsilon}\right)q(Y), & otherwise
\end{cases}
\]

该式回答：

> 在考虑测试拓扑、定位强度、断言 specificity 和 cascade-flunk 抑制后，改变 belief 是否改变了相关反馈结构？

### 8.5 Repair Direction / Improve

Shift 高只说明 belief 相关，不说明修复方向正确。定义：

\[
Improve(b_i)=\frac{W(F_0\setminus F_1;b_i)-\lambda_{reg}W(F_1\setminus F_0;b_i)}{W(F_0;b_i)+\epsilon}
\]

其中：

- \(F_0\setminus F_1\)：原来失败、proxy intervention 后修复的 failure units；
- \(F_1\setminus F_0\)：proxy intervention 后新增 regression failures；
- \(\lambda_{reg}\ge 1.5\)：regression 惩罚；
- \(W(\cdot;b_i)\)：topology-aware failure mass。

解释：

```text
Shift high, Improve high:
  belief likely relevant, and current mutation direction is useful.

Shift high, Improve low or negative:
  belief may be relevant, but current mutation direction is unsafe or wrong.

Shift low, Improve near zero:
  current evidence does not support this belief as a useful intervention handle.
```

### 8.6 Signal Quality 映射

\[
q(Y)\in[0,1]
\]

默认映射：

| signal_quality | q(Y) | 说明 |
|---|---:|---|
| `valid_signal` | 1.0 | 可复现、环境正常 |
| `flaky_signal` | 0.4 | 重复执行不稳定 |
| `noisy_signal` | 0.3 | 有可用信息但含噪 |
| `insufficient_signal` | 0.1 | 信息不足，只能弱更新 |
| `timeout_sut` | 0.7 | 被测系统自身超时，若可复现可视为性能失败 |
| `timeout_infra` | 0.0 | 基础设施超时，不作为归因证据 |
| `environment_error` | 0.0 | 环境错误，不作为归因证据 |

### 8.7 多类别反馈与重复 rollout

当 feedback 是多类别分布或重复 rollout 时，可用加权总变差距离：

\[
TVD_i^W=\frac{1}{2}\sum_y \omega_y |\hat P(y\mid ProxyInt(b_i'))-\hat P(y\mid ProxyInt(b_i))|
\]

在少样本设置下，BAGEL 不把该估计解释为精确概率，只作为有限预算下的 ranking proxy，并报告样本数与 bootstrap 区间。

---

## 9. Evidence Matrix 与 Threshold-Gated Fusion

### 9.1 相关性、方向与证据子类型必须分离

BAGEL v2.1 定义：

\[
R_{ij}\in[0,1]
\]

表示 signal \(s_j\) 与 belief \(b_i\) 的相关性。

\[
D_{ij}\in\{+1,-1,0,NaN\}
\]

表示证据方向。

但方向还不够，必须记录 evidence subtype：

```text
evidence_subtype:
  claim_falsifying
  action_effect_falsifying
  implementation_ambiguous
  survival_supporting
  relevance_only
```

含义：

| subtype | 能否进入 Hard Falsification | 含义 |
|---|---|---|
| `claim_falsifying` | 是 | 直接反驳 belief claim |
| `action_effect_falsifying` | 否，除非另有 claim probe | 说明 belief-supported action 没达到 expected effect |
| `implementation_ambiguous` | 否 | 可能是 patch 写坏，不直接说明 belief false |
| `survival_supporting` | 否 | 相关路径通过，支持 belief survival |
| `relevance_only` | 否 | 只说明相关，不给方向 |

这样避免把“action 实现错误”误判成“belief claim 错误”。

### 9.2 信号权重

\[
w_j=q(s_j)\cdot r(s_j)\cdot \ell(s_j)\cdot cov(s_j)
\]

其中：

- \(q\)：signal quality；
- \(r\)：历史可靠性；
- \(\ell\)：定位强度，来自 stack trace、coverage、artifact distance；
- \(cov\)：覆盖强度，来自 target artifact coverage 与 assertion specificity。

### 9.3 Channel A：Hard Falsification

只有满足以下条件的信号才能进入 Channel A：

```text
D_ij = +1
subtype = claim_falsifying
signal_quality permits attribution
probe validity passed
fidelity proxy high if evidence came from proxy intervention
cascade_suspected = false or target artifact is directly implicated
```

定义：

\[
C_i=\max_j w_j R_{ij}\mathbb{I}[HardEligible(s_j,b_i)]
\]

### 9.4 Channel B：Aggregate Evidence

聚合证据密度：

\[
L_i=\sum_j w_j\tilde M_{ij}
\]

其中：

\[
\tilde M_{ij}=\begin{cases}
+R_{ij}, & D_{ij}=+1 \land subtype\in\{claim\_falsifying,action\_effect\_falsifying\}\\
+\rho_{amb}R_{ij}, & subtype=implementation\_ambiguous\\
-\mu_{surv}R_{ij}, & subtype=survival\_supporting\\
0, & subtype=relevance\_only \text{ or } D_{ij}\in\{0,NaN\}
\end{cases}
\]

默认 \(\rho_{amb}=0.3\)，\(\mu_{surv}=0.3\)。

### 9.5 为什么放弃绝对 lexsort

绝对字典序在形式上清晰，但对边界噪声敏感。若 \(C_{noise}=0.80\)、\(C_{true}=0.79\)，lexsort 会让单个噪声硬信号覆盖大量高密度证据。v2.1 使用 threshold-gated fusion。

### 9.6 Threshold-Gated Fusion

设 \(\theta_{low}<\theta_{high}\)。

定义 gate：

\[
g_i=\begin{cases}
0, & C_i<\theta_{low}\\
\frac{C_i-\theta_{low}}{\theta_{high}-\theta_{low}}, & \theta_{low}\le C_i<\theta_{high}\\
1, & C_i\ge\theta_{high}
\end{cases}
\]

也可使用平滑版本：

\[
g_i=\sigma\left(\frac{C_i-\theta_{mid}}{\sigma_C}\right)
\]

归因融合分数：

\[
SoftEvidence_i=clip(\lambda_L norm(L_i)+\lambda_S Shift_i+\lambda_B BridgeScore_i+\lambda_D Diversity_i,0,1)
\]

\[
AttributionScore_i=g_i C_i+(1-g_i)SoftEvidence_i
\]

解释：

```text
C_i >= theta_high:
  hard falsification dominates.

theta_low <= C_i < theta_high:
  ambiguous zone; C_i and aggregate evidence are fused.

C_i < theta_low:
  no hard falsification; rely on aggregate evidence, shift, bridge, and diversity.
```

### 9.7 AttributionRank 与 RepairPriority 分离

归因排序只回答：

> 这个 belief 是否可能导致失败？

\[
AttributionRank(b_i)=sort\_desc(AttributionScore_i)
\]

或在同分时使用：

\[
tiebreak=(C_i,L_i,Shift_i,BridgeScore_i,EvidenceDiversity_i)
\]

注意：**CascadeRisk 不进入 AttributionRank**，因为 risk 是“是否值得修”的决策变量，不是“是否导致失败”的认识论证据。

RepairPriority 只对通过 Attribution Gate 的候选计算：

\[
\mathcal{B}_{cand}=\{b_i\mid AttributionScore_i\ge\theta_{attr}\}
\]

\[
RepairPriority(b_i)=\lambda_A AttributionScore_i+\lambda_I max(0,Improve_i)+\lambda_R Reversibility_i-\lambda_C Cost_i-\lambda_K ResidualCascadeRisk_i
\]

这不是 calibrated probability，而是 bounded utility proxy。所有项必须归一化到 \([0,1]\) 或明确报告量纲。

### 9.8 熵与不确定性

为了估计 attribution uncertainty，可构造非校准 logits：

\[
z_i=\lambda_A AttributionScore_i+\lambda_S Shift_i+\lambda_B BridgeScore_i
\]

\[
p_i=\frac{\exp(z_i/\tau)}{\sum_k\exp(z_k/\tau)}
\]

\[
H(B)=-\sum_i p_i\log p_i
\]

该 \(p_i\) 只用于 entropy reduction、probe selection 和 termination monitoring，不声称是校准后验概率。

---

## 10. 多 Auditor 审计与可靠性更新

### 10.1 Auditor 输出格式

每个 Auditor \(k\) 输出：

```json
{
  "auditor_id": "auditor_k",
  "belief_id": "b_017",
  "signal_id": "s_003",
  "relevance": 0.8,
  "direction": "+1 | -1 | 0 | NaN",
  "evidence_subtype": "claim_falsifying | action_effect_falsifying | implementation_ambiguous | survival_supporting | relevance_only",
  "rationale_ref": "trace_or_diff_anchor",
  "confidence": 0.7,
  "proposed_probe": "h_004"
}
```

Arbiter 不接受无 anchor 的纯自然语言判断作为高权重 evidence。

### 10.2 冲突检测先于合并

每个 Auditor 有独立证据：

\[
M^{(k)}_{ij}=R^{(k)}_{ij}\cdot D^{(k)}_{ij}
\]

在合并前计算冲突：

\[
Conflict(b_i)=\sum_{k<l}\rho_k\rho_l\cdot dist(M_i^{(k)},M_i^{(l)})
\]

若：

\[
Conflict(b_i)>\tau_{conflict}
\]

则 Arbiter 不直接平均，而是触发 Discriminative Probe 或进入 non-decidable degradation。

### 10.3 Auditor Claim 状态

Auditor claim 不是立即更新权重，而是进入状态机：

```text
pending
confirmed
rejected
inconclusive
```

规则：

```text
pending:
  no alpha/beta update yet.

confirmed:
  independent executable evidence supports the claim.

rejected:
  independent valid evidence contradicts the claim.

inconclusive:
  flaky / environment_error / timeout_infra / low_fidelity_counterfactual / non-discriminative probe.
```

### 10.4 Beta-Bernoulli 更新

默认全局可靠性：

\[
\rho_k=\frac{\alpha_k}{\alpha_k+\beta_k}
\]

冷启动：

\[
\alpha_k=1,\quad \beta_k=1
\]

并裁剪：

\[
\rho_k\in[\rho_{min},\rho_{max}]
\]

更新：

\[
confirmed: \alpha_k \leftarrow \alpha_k + w_{audit}
\]

\[
rejected: \beta_k \leftarrow \beta_k + w_{audit}
\]

\[
inconclusive: \alpha_k \leftarrow \alpha_k + \eta_{inc},\quad \beta_k \leftarrow \beta_k + \eta_{inc}
\]

其中 \(\eta_{inc}\ll 1\)，默认 0.05。这样不会改变均值，但会缓慢收缩不确定区间。

### 10.5 条件化可靠性是扩展而非首篇核心

长期系统中，Auditor 可靠性应条件化：

\[
\rho_k(domain,signal\_type,failure\_type)
\]

第一篇论文可实现全局 Beta-Bernoulli，并在 appendix 报告 conditional reliability 作为扩展。

---

## 11. Probe 语义与有效性协议

### 11.1 Probe 类型

| 类型 | 目的 | expected direction 要求 |
|---|---|---|
| `confirmatory_probe` | 证实或证伪特定 belief | 必须有 |
| `discriminative_probe` / `tie_breaker_probe` | 区分冲突 belief | 必须对 competing beliefs 有不同 expected outcomes |
| `exploratory_probe` | 收集可观测信号、降低不确定性 | 只需 expected observable，不能直接进入 Hard Falsification |
| `regression_probe` | 检查 revision 是否破坏无关行为 | 需明确 protected behavior |
| `bridge_probe` | 验证 delayed feedback 与早期 artifact 的桥接 | 需明确 bridge feature |
| `omitted_belief_probe` | 验证 ExtractNecessity 生成的 omitted belief | 需 anchored invariant |

### 11.2 Level 1：强制 Probe Validity

一个 probe 若要进入 Evidence Matrix，必须满足：

```text
1. targets a specific invariant or expected observable;
2. maps to one or more target beliefs or artifacts;
3. is executable in sandbox;
4. is read-only or has isolated rollback;
5. produces machine-readable feedback;
6. declares whether it is confirmatory, discriminative, exploratory, regression, or bridge;
7. does not modify system under test unless explicitly declared and isolated.
```

### 11.3 Confirmatory / Discriminative 要求

Confirmatory Probe：

```text
requires expected direction for target belief.
```

Discriminative Probe：

```text
requires different expected outcomes for competing beliefs.
```

定义区分度：

\[
Discrimination(h;\mathcal{B}_c)=1-\frac{\max_y |\{b_i:Expected(h,b_i)=y\}|}{|\mathcal{B}_c|}
\]

若 \(Discrimination=0\)，不能称为 tie-breaker probe。

### 11.4 Exploratory Probe 限制

Exploratory Probe 可以降低不确定性，但不能直接进入 Hard Falsification。它必须转化为 confirmatory 或 discriminative evidence 后，才可用于高置信归因。

### 11.5 Level 2：高冲突场景建议项

当 conflict cluster 高、revision risk 高或 claim 进入论文 case study 时，建议增加：

```text
1. negative/control case;
2. repeated run for flaky detection;
3. coverage confirmation;
4. unrelated regression subset;
5. probe family diversity.
```

Level 2 不作为所有 probe 的强制要求，否则成本过高。

### 11.6 不可裁决 Probe 退化

Probe 可能返回：

```text
NaN
insufficient_signal
timeout_infra
timeout_sut
flaky_signal
environment_error
```

状态机：

```text
decidable
non_decidable_once
non_decidable_repeated
undecidable_cluster
requires_controlled_rollback
requires_human_review
```

退化策略：

```text
if same probe family non-decidable >= M:
  mark probe_family as undecidable
  freeze current conflict cluster
  reduce evidence confidence from this probe family
  do not penalize auditor reliability unless invalid probe design is independently confirmed
  choose lowest-risk action only if SafeRevision passes
  otherwise controlled_rollback or broader_retry
```

原则：

> 不可裁决 probe 降低证据可用性，不直接证明任何 belief 错，也不自动惩罚 Auditor。

---

## 12. Omitted Belief 与 ExtractNecessity

### 12.1 Omitted Belief 是一等对象，但不能自由脑补

Omitted Belief 指 action 实际依赖但未被 Executor 显式提交的假设。v2.1 继续采用神经符号两阶段：

\[
ExtractNecessity=Verbalize_\phi\circ ExtractInvariant_{sym}
\]

### 12.2 Coding Domain Anchors

合法 omitted belief 必须引用至少一个 anchor：

```text
AST node
patch diff line
stack trace line
coverage region
runtime type / shape trace
dataflow edge
function signature
config key
dependency version
```

第一阶段输出结构不变量：

```json
{
  "anchor": "src/foo.py:L42",
  "symbol": "x.shape",
  "operator": "len",
  "constraint": "== 2",
  "source": "AST_condition"
}
```

第二阶段只允许 verbalize：

```json
{
  "claim": "The patch assumes input tensor rank is exactly 2.",
  "trace_anchor": "src/foo.py:L42",
  "source_invariant": "len(x.shape) == 2"
}
```

### 12.3 Omitted Belief 剪枝

```text
1. 从 modified lines / failing stack trace / coverage diff 出发；
2. 在 AST / call graph / dataflow 上计算距离；
3. 默认 D <= 2；
4. 单 attribution cycle 最多新增 K_omit 个 omitted beliefs；
5. 高中心度全局依赖压缩为 grouped axiom node；
6. omitted belief 必须通过 BNF，否则 split 或拒绝。
```

---

## 13. Delayed Feedback Attribution

### 13.1 延迟反馈定义

若：

\[
time(Y_t)-time(b_i)>\Delta
\]

且反馈仍可能与早期 belief 有 artifact / contract / state 关联，则称为 delayed feedback candidate。

\(\Delta\) 的单位优先使用 agent step，而不是 wall-clock time。默认也可按 action count、test run count 或 graph epoch 标定。\(\Delta\) 不是理论常数，应在实验中 sensitivity-tested。

### 13.2 BridgeScore 只回答归因，不回答修复效用

v2.1 保持认识论与决策分离：

\[
BridgeScore(b_i,Y_t)=BridgeStrength(b_i,Y_t)\cdot Freshness(b_i)\cdot SignalQuality(Y_t)
\]

`Reversibility` 不进入 BridgeScore，而进入 RepairPriority。

### 13.3 BridgeStrength

Bridge features：

```text
artifact_overlap
contract_overlap
state_key_overlap
coverage_intersection
call_graph_proximity
regression_test_link
performance_signature_match
```

默认 noisy-OR：

\[
BridgeStrength=1-\prod_m(1-\omega_m e_m)
\]

或保守 max：

\[
BridgeStrength=max_m(\omega_m e_m)
\]

重要边界：

```text
Bridge feature weights are conservative engineering priors in v2.1.
They must be reported and sensitivity-tested.
They are not part of the frozen theoretical claim.
```

### 13.4 Freshness

Freshness 不使用简单时间衰减。延迟不等于因果弱。定义：

\[
Freshness(b_i)=\mathbb{I}[valid\_while\_structured(b_i)\text{ not violated}]
\cdot stale\_penalty(b_i)
\]

若 target artifact 被后续 action 修改且未重新验证，则 Freshness 降低或归零。

### 13.5 Bridge Precision 实验要求

Delayed Bridge 必须在机制实验中报告：

```text
bridge_precision
bridge_recall
delayed_attribution_hit_rate
false_bridge_rate
expansion_cost
```

---

## 14. Safe Revision 与 Verification-Adjusted CascadeRisk

### 14.1 Affected Action Set

\[
Affected(b_i)=\{a_j\in\mathcal{A}: b_i\leadsto a_j\}
\]

其中 \(\leadsto\) 包括 supports、depends_on、uses、shared artifact、contract overlap。

### 14.2 Raw Impact Factors

#### Affected Ratio

\[
AR_i=\frac{|Affected(b_i)|}{\max(1,|\mathcal{A}|)}
\]

#### Criticality

\[
CR_i=
\begin{cases}
1.0, & core API / public interface / DB schema / auth / security / concurrency primitive\\
0.7, & widely used internal module or configuration\\
0.4, & local module with limited callers\\
0.2, & test helper or isolated utility
\end{cases}
\]

#### Irreversibility

\[
IR_i=
\begin{cases}
1.0, & external side effect, DB migration, persistent state mutation\\
0.6, & dependency or configuration change\\
0.3, & code edit with clean git rollback\\
0.1, & pure local computation or test-only change
\end{cases}
\]

#### Blast Radius

令 \(G_{call}\) 是仓库调用图，\(v_i\) 是 target artifact：

\[
BR_i=\min\left(1,\frac{outdegree(v_i)}{max\_outdegree(G_{call})+\epsilon}\right)
\]

### 14.3 Raw ImpactSeverity

安全模式下：

\[
ImpactRaw_i=max(AR_i,CR_i,IR_i,BR_i)
\]

该值不直接作为最终死刑判定，而是进入 verification-adjusted residual risk。

### 14.4 Verification Coverage 与 Verification Quality

v2.1 区分覆盖率与覆盖质量：

\[
verification\_coverage_i=\frac{\#\text{affected actions covered by independent probes/regression checks}}{\max(1,|Affected(b_i)|)}
\]

\[
verification\_quality_i=clip(q_{tests}\cdot assertion\_diversity\cdot path\_coverage\cdot independence,0,1)
\]

定义：

\[
V_i=verification\_coverage_i\cdot verification\_quality_i
\]

### 14.5 Residual Cascade Risk

为了避免大型代码库中 “只要 core module 就永远不能修” 的保守主义死锁，v2.1 使用 residual risk：

\[
ResidualImpact_i=ImpactRaw_i\cdot (1-V_i)^{\nu}+CriticalUncovered_i
\]

其中 \(\nu\in[1,2]\)，`CriticalUncovered` 表示高危区域中未被任何独立测试覆盖的部分：

\[
CriticalUncovered_i=\lambda_{crit}\cdot CR_i\cdot (1-V_{critical,i})
\]

coupling 使用 max 防止单个高危 action 被稀释：

\[
coupling(b_i)=\max_{a_j\in Affected(b_i)}c(a_j,b_i)
\]

\[
c(a_j,b_i)=
\begin{cases}
1.0, & a_j \text{ directly uses or is supported by } b_i\\
0.7, & a_j \text{ depends on an action directly supported by } b_i\\
0.5, & a_j \text{ transitively depends on } b_i\\
0.3, & a_j \text{ shares modified artifact or contract with } b_i\\
0, & independent
\end{cases}
\]

最终：

\[
ResidualCascadeRisk_i=ResidualImpact_i\cdot coupling(b_i)
\]

### 14.6 SafeRevision

\[
SafeRevision(b_i)=\mathbb{I}[ResidualCascadeRisk_i<\kappa \land Improve_i>-\theta_{reg} \land FidelityProxy_i\ge\theta_{fid}]
\]

若 SafeRevision 失败：

```text
mark downstream stale
estimate expanded revision cost
try controlled rollback
or broader retry
or human review if irreversible risk is high
```

### 14.7 Runtime Profiles

v2.1 定义两个 profile：

```text
safe_mode:
  ImpactRaw = max(AR, CR, IR, BR)
  stronger CriticalUncovered penalty
  used for paper main results and production default

performance_mode:
  ImpactRaw = weighted_max_or_quantile_blend(AR, CR, IR, BR)
  lower CriticalUncovered penalty
  may be reported as ablation only
```

Profile 是实验/产品策略，不是理论核心差异。

---

## 15. Runtime 状态机、Snapshot Isolation 与终止性

### 15.1 两阶段状态机

#### Attribution Cycle

```text
freeze FIG snapshot
freeze workspace snapshot
Executor cannot execute new external action
Auditor and Arbiter work on frozen graph version
Tie-Breaker Probe may run only in isolated sandbox
No JIT regeneration occurs inside frozen attribution cycle
```

#### Cycle Commit

```text
ArbiterDecision committed
new graph version created
stale nodes written into active graph
revision plan recorded
termination checks executed
```

#### Execution Phase

```text
Executor resumes on new graph version
when stale action is about to be used:
  trigger LazyRegenerate in shadow workspace
  validate diff under Intervention Contract
  run targeted probes/regression
  merge only if SafeRevision passes
```

### 15.2 Environment Watchdog

归因期间环境可能变化，因此 v2.1 增加 watchdog：

```text
monitor:
  dependency lock hash
  workspace git head
  test environment version
  valid_while_structured conditions
  external file modifications
  sandbox health
```

若违反：

```text
abort current attribution cycle
mark snapshot invalid
re-snapshot current state
restart attribution or exit environment_unstable
```

### 15.3 Budget-Bounded Termination

定义累计恢复成本：

\[
C_{recovery}(t)=\sum_{k=1}^t(C_{attrib}^{(k)}+C_{probe}^{(k)}+C_{regen}^{(k)})
\]

若：

\[
C_{recovery}(t)>B_{max}
\]

立即退出：

```text
status = budget_exhausted
restore last stable workspace or output best_candidate_so_far
```

### 15.4 熵停滞

在窗口 \(K_{window}\) 内：

\[
\Delta H=H(B_{t-K_{window}})-H(B_t)
\]

若：

\[
\Delta H<\delta_{entropy}
\]

则：

```text
status = stagnation_detected
escalate to broader_retry or human_review
```

### 15.5 Belief Revision Loop Bound

若同一 belief 的 version 超过：

\[
version(b_i)>R_{max}
\]

则：

```text
retire b_i
mark downstream stale
force alternative hypothesis
```

### 15.6 Regression Bound

若累计新增 regression 超过：

\[
NewRegressionMass>R_{reg\_max}
\]

则停止局部修复，进入 controlled rollback。

### 15.7 标准退出状态

```text
success
recovered_with_local_revision
budget_exhausted
stagnation_detected
broader_retry_required
controlled_rollback_completed
unsafe_to_revise
human_review_required
environment_unstable
suspected_model_capability_limit
model_capability_insufficient_final
```

---

## 16. Conservative Reversible Condensation

### 16.1 不主张无损证明，只主张保守可逆剪枝

v2.1 的 condensation 声明是：

> **Condensation is conservative, reversible active-graph pruning, not a proof of lossless semantic compression.**

### 16.2 可浓缩条件

子图 \(G_s\) 可浓缩，当且仅当：

```text
1. no active challenged belief inside;
2. all internal beliefs are survived / attributed / retired / noise_disturbance;
3. external edges pass through explicit artifact or contract interface;
4. SuperNode stores artifact-to-belief index;
5. event store can reconstruct full subgraph;
6. delayed bridge expansion triggers are registered.
```

### 16.3 Interface

\[
Interface(S)=\{Artifacts,Contracts,RiskSummary,SurvivalEvidence,BeliefIndex,ExpandPointer\}
\]

其中 `BeliefIndex` 是关键：

```json
{
  "src/ops.py::broadcast": ["b_017", "b_019"],
  "tests/test_broadcast.py::test_empty_dim": ["b_017"],
  "config:pool_size": ["b_031"]
}
```

### 16.4 Expansion Triggers

若出现以下任一情况，必须展开：

```text
1. delayed feedback bridges to artifact inside condensed node;
2. downstream probe fails unexpectedly;
3. interface contract becomes stale;
4. new omitted belief anchor falls inside historical subgraph;
5. new action modifies artifact indexed by condensed node;
6. regression contradicts survival evidence.
```

### 16.5 分层展开

```text
Level 0: keep supernode, update only risk summary
Level 1: expose interface-level beliefs
Level 2: expose artifact-linked internal beliefs
Level 3: full subgraph reconstruction from event store
```

若内部 belief 被重新激活：

```text
b.state = challenged
supernode.state = partially_expanded
siblings remain survived but require revalidation if sharing artifact/contract
```

### 16.6 复杂度声明

BAGEL 不声称全局复杂度永远有界。准确声明为：

\[
Cost(CascadeRisk)=O(|Frontier(\mathcal{G})|+|Affected_{active}|)
\]

在 frontier 持续增长的最坏情况下，复杂度可退化。因此 runtime 必须报告：

```text
active_node_count
frontier_size
condensed_node_count
expansion_count
graph_query_latency
```

---

## 17. FIG 维护成本、Lazy Evaluation Hierarchy 与 Best-of-N 边界

### 17.1 为什么必须计入 FIG overhead

BAGEL 的收益来自局部归因和局部恢复，但代价是前向持续记录 BeliefCommit、fingerprint、ledger 和 graph update。若不计入该成本，和 Best-of-N 的比较不公平。

### 17.2 完整成本模型

令 \(T\) 为 baseline agent 完成一次轨迹的 action step 数，\(Cost(A_{base})\) 为一步标准 agent action 的等效成本。

定义 FIG overhead factor：

\[
\gamma_{FIG}=\frac{Cost(BeliefCommit)+Cost(Validation)+Cost(FingerprintExtraction)+Cost(GraphUpdate)+Cost(LazyAudit)}{Cost(A_{base})}
\]

BAGEL 总成本：

\[
Cost_{BAGEL}=(1+\gamma_{FIG})T\cdot Cost(A_{base})+C_{attrib}+C_{probe}+C_{regen}
\]

### 17.3 Lazy Evaluation Hierarchy

为防止 \(\gamma_{FIG}\) 逼近或超过 1，BAGEL 不在每一步启动全量审计。

```text
Tier 0: Passive Ledger
  record minimal BeliefCommit, ActionProposal, Artifact fingerprint.
  no auditor call.

Tier 1: Structural Validation
  schema validation, BNF soft check, fingerprint confirmation.
  deterministic or cheap static checks.

Tier 2: Local Attribution
  triggered by significant feedback delta, failed tests, compile errors, or stale valid_while.
  one primary auditor, local evidence matrix.

Tier 3: High-Conflict Audit
  triggered by high entropy, auditor conflict, repeated failure, delayed feedback.
  multiple auditors, discriminative probes.

Tier 4: Expensive Recovery
  triggered by persistent unresolved failure.
  counterfactual proxy intervention, JIT regeneration, rollback planning, condensation expansion.
```

### 17.4 Trigger Rules

High-order attribution only triggers when：

\[
FeedbackDelta(Y_t,Y_{t-1})>\theta_{fb}
\]

or:

```text
new failure unit appears;
previous failure persists after supported action;
valid_while_structured violated;
entropy remains high after local evidence;
delayed bridge candidate detected;
regression mass exceeds threshold.
```

### 17.5 Active Frontier Budget

Runtime maintains：

```text
max_active_beliefs
max_active_actions
max_frontier_size
max_auditor_calls_per_cycle
max_probe_budget_per_failure
```

若 frontier 超过预算：

```text
1. condense stable subgraphs;
2. retire noise_disturbance beliefs;
3. group low-risk survived beliefs into supernode;
4. defer low-impact attribution;
5. escalate only if failure persists.
```

### 17.6 Break-Even Condition

Best-of-N with same verifier/probe budget costs approximately：

\[
Cost_{BoN}=N\cdot T\cdot Cost(A_{base})+C_{verify/probe}^{same}
\]

BAGEL has a cost advantage when：

\[
\gamma_{FIG}T+C_{attrib}+C_{probe}+C_{regen}< (N-1)T\cdot Cost(A_{base})
\]

更保守地，对于失败后恢复阶段：

\[
C_{attrib}+C_{probe}+C_{regen}< (N-1)T_{err}\cdot Cost(A_{base})
\]

v2.1 要求实验报告：

```text
gamma_FIG
belief_commit_tokens
belief_commit_latency
belief_validation_failure_rate
fig_update_latency
graph_query_latency
auditor_call_count
probe_call_count
C_FIG / C_total
```

---

## 18. 标准 BAGEL Runtime 循环

### Algorithm 1：BAGEL Recovery Cycle

```text
Input:
  task specification, repository snapshot, model, budget B_max

Output:
  patch, recovered workspace, or explicit exit state

1. Initialize FIG and dual ledger.
2. For each high-impact action:
     Executor emits BeliefCommit.
     Runtime performs soft BNF and WF checks.
     Executor emits ActionProposal.
     Runtime materializes action fingerprint and artifact scope.
3. Execute action in sandbox or workspace.
4. Record Feedback Node with failure units and signal quality.
5. If feedback indicates success:
     update survival statistics;
     maybe condense stable subgraph;
     continue or finish.
6. If feedback indicates failure:
     freeze FIG and workspace snapshot.
7. Build candidate beliefs from:
     supported actions, touched artifacts, omitted belief anchors, delayed bridges.
8. Construct Evidence Matrix with R_ij, D_ij, and evidence_subtype.
9. Compute C_i, L_i, Shift_i, BridgeScore_i.
10. Apply threshold-gated fusion to obtain AttributionScore_i.
11. If uncertainty or conflict is high:
      generate confirmatory or discriminative probes;
      apply probe validity protocol;
      update evidence.
12. Rank candidates by AttributionRank.
13. For top candidates:
      construct MutateForAttribution or MutateForRepair under Intervention Contract;
      run high-fidelity proxy intervention if budget allows;
      compute Shift and Improve.
14. Compute ResidualCascadeRisk and RepairPriority.
15. If SafeRevision passes:
      regenerate local affected action in shadow workspace;
      validate targeted probes and regression checks;
      commit patch if Improve positive and regression bounded.
16. If SafeRevision fails:
      mark downstream stale;
      try controlled rollback, broader retry, or human review.
17. Run termination checks:
      budget, entropy stagnation, revision loop, regression bound, environment watchdog.
18. Return patch or explicit exit state.
```

---

## 19. 实验协议

### 19.1 实验问题

BAGEL 的实验必须回答五个问题：

| 问题 | 指标 |
|---|---|
| 是否能提高任务恢复？ | resolved_rate, recovery_after_first_failure |
| 是否能正确归因？ | Top-1 Hit, Precision@k, Recall@k, Mean Faulty Rank |
| 是否比重试更省成本？ | cost_to_success, FIG_overhead_ratio |
| 是否安全？ | regression_breakage_rate, unsafe_revision_rate |
| 是否机制有效？ | ablation, valid_probe_rate, entropy_reduction |

### 19.2 三层成功指标

| 层级 | 含义 | 指标 |
|---|---|---|
| Attribution Success | 是否找到正确 faulty belief | Top-1 Hit, Precision@k, Recall@k, Mean Faulty Rank, FAR@k |
| Revision Success | 是否生成合理 revised belief/action plan | valid_revision_rate, fidelity_pass_rate, Improve-positive-rate |
| Repair Success | 最终是否通过测试 | resolved_rate, recovery_after_first_failure, regression_breakage_rate |

### 19.3 主 Benchmark

第一篇论文建议使用四类任务：

```text
A. Standard repository repair
   SWE-bench Lite or equivalent repository-level tasks
   pytest-based open-source repo repair

B. HumanEvalFix-style controlled tasks
   small deterministic tasks with known failure mode

C. BAGEL diagnostic benchmark
   persistent belief error, delayed feedback, non-decidable probe, local revisability

D. Negative-control benchmark
   non-belief-dominated failures where BAGEL should not significantly outperform retry
```

### 19.4 Ground-Truth Attribution Benchmark

#### Tier A：Synthetic Diagnostic Tasks

```text
30+ deterministic tasks
exactly known faulty belief
controlled non-faulty distractor beliefs
used for mechanism validation
```

#### Tier B：Prompt-Injected False Assumptions

```text
30+ tasks
inject false structural assumption in task prompt
evaluate whether BeliefCommit captures it and attribution ranks it high
used for implicit assumption capture validation
```

#### Tier C：JSON Replay Replacement

```text
10-15 traces
replace a ledger belief with faulty assertion during replay
used only for robustness, not core causal evidence
requires manual causal-chain validation
```

#### Tier D：Non-belief-dominated Negative Controls

```text
pure syntax typo
missing import
random API slip
one-step local edit error
global architecture mismatch
no local revisability
```

预期：

```text
BAGEL should not significantly outperform simple retry on non-persistent-belief failures.
```

这证明边界诚实，而不是削弱方法。

### 19.5 Attribution Metrics

\[
Precision@k=\frac{|TopK\cap GT|}{k}
\]

\[
Recall@k=\frac{|TopK\cap GT|}{|GT|}
\]

\[
Top1Hit=\mathbb{I}[rank(GT)=1]
\]

\[
FalseAttributionRate@k=\frac{|TopK\setminus GT|}{k}
\]

\[
MeanFaultyRank=\frac{1}{|GT|}\sum_{b\in GT}rank(b)
\]

### 19.6 Baselines

必须包含：

```text
1. Base coding agent without BAGEL
2. Local retry without belief attribution
3. ReAct-style agent
4. Reflexion-style agent
5. Best-of-N + same verifier/probe budget
6. Tree-search or planning-based agent baseline if available
7. Strong public coding-agent baseline available at evaluation time
```

关键公平性条件：

```text
BAGEL vs Best-of-N + same verifier/probe budget
```

### 19.7 Ablations

```text
no FIG
no pre-commit
no Belief Normal Form
no Intervention Contract
no fidelity proxy gate
unweighted Jaccard Shift
absolute lexsort instead of threshold-gated fusion
single-score double-tanh aggregation
no omitted belief
no probe validity protocol
no delayed bridge
no safe revision
raw max risk without verification adjustment
mean coupling instead of max coupling
no condensation
no lazy evaluation hierarchy
no termination safeguards
no FIG overhead accounting
```

### 19.8 Mechanism Experiments

```text
1. Proxy intervention fidelity:
   unrelated_diff_rate, frozen_context_violation, style_drift, unrelated_test_regression

2. Probe quality:
   valid_probe_rate, discriminative_probe_rate, non_decidable_rate

3. Weighted Shift:
   compare unweighted Jaccard vs topology-aware weighted shift under cascade flunk

4. Threshold-gated fusion:
   boundary-noise robustness vs absolute lexsort

5. Delayed bridge:
   delayed attribution hit rate, bridge precision, expansion cost

6. Condensation:
   active graph size, frontier size, query latency, expansion frequency

7. Safe revision:
   regression_breakage_rate, rollback rate, unsafe_revision_prevention

8. FIG overhead:
   gamma_FIG, C_FIG / C_total, break-even with Best-of-N
```

---

## 20. Related Work 定位

BAGEL 与相关方向的操作层区别：

| 方向 | 典型机制 | BAGEL 区别 |
|---|---|---|
| Self-Reflection / Self-Refine | 自然语言总结失败并重试 | BAGEL 记录结构化 belief-action-feedback graph，并用 executable probe 裁决 |
| Reflexion-style memory | 生成文本经验用于下次尝试 | BAGEL 不把 memory 作为首篇核心，先做单任务内可证伪归因 |
| Tree Search / Best-of-N | 多轨迹采样与 verifier 选择 | BAGEL 复用正确前缀，对 belief-level failure 做局部修正 |
| Multi-Agent Debate | 多模型语言辩论 | BAGEL 的分歧必须转化为 probe 或降级，不靠辩论胜负 |
| Program Repair / Fault Localization | 定位代码行、函数或 patch | BAGEL 定位驱动 patch 的 runtime belief，代码 artifact 是证据锚点 |
| Provenance Graph | 记录执行来源 | FIG 支持 proxy intervention、revision 和 safe regeneration |
| RL Credit Assignment | 奖励信号分配到状态/动作 | BAGEL 分配到显式注册、可证伪、可干预的 belief handles |
| Causal Debugging | 变量或程序事件因果定位 | BAGEL 的因果单位是 agent runtime belief，不是传统程序变量 |

一句话定位：

> BAGEL is not merely better reflection or finer code localization; it introduces a falsifiable belief layer between reasoning and action, and makes that layer executable, auditable, and revisable.

---

## 21. 超参数与实验标定边界

v2.1 将理论核心与实验标定项分离。下列默认值是工程先验，不是理论常数。

| 参数 | 默认值 | 说明 |
|---|---:|---|
| \(\epsilon\) | 0.1 | 分母平滑，避免稀疏证据爆炸 |
| \(\mu_{surv}\) | 0.3 | 存活证据抑制因子 |
| \(\rho_{amb}\) | 0.3 | implementation ambiguous evidence 权重 |
| \(\theta_{low}\) | 0.6 | hard falsification 模糊区下界 |
| \(\theta_{high}\) | 0.85 | hard falsification 强信号阈值 |
| \(\theta_{attr}\) | 0.5 | attribution gate 阈值 |
| \(\theta_{shift}\) | 0.5 | weighted feedback shift 阈值 |
| \(\theta_{bridge}\) | 0.6 | delayed bridge 阈值 |
| \(\theta_{fid}\) | 0.7 | fidelity proxy 通过阈值 |
| \(\tau_{conflict}\) | 0.8 | Auditor 冲突阈值，需 sensitivity analysis |
| \(\kappa\) | 0.5 | ResidualCascadeRisk safe revision 阈值，需 sensitivity analysis |
| \(K_{support}\) | 5 | 单 belief 最大 action support |
| \(K_{omit}\) | 5 | 单周期最大 omitted beliefs |
| \(D\) | 2 | ExtractNecessity 图距离 |
| \(M\) | 3 | 连续不可裁决 probe 阈值 |
| \(R_{max}\) | 3 | 单 belief 最大 revision 次数 |
| \(\rho_{min},\rho_{max}\) | 0.1, 0.9 | Auditor 权重裁剪 |
| \(\eta_{inc}\) | 0.05 | inconclusive reliability update |
| \(\lambda_{reg}\) | 1.5 | 新 regression 惩罚 |
| \(\nu\) | 1.5 | verification-adjusted residual risk 指数 |
| \(B_{max}\) | task-dependent | 总恢复预算 |
| \(\omega_m\) | reported priors | Bridge feature 权重，必须报告和敏感性分析 |

论文中必须报告对以下项的敏感性：

```text
theta_high / theta_low
theta_shift
theta_fid
kappa
mu_surv
lambda_reg
gamma_FIG
bridge weights omega_m
risk profile safe_mode vs performance_mode
```

---

## 22. 论文贡献边界

最终对外贡献建议只写三项。

### Contribution 1：Problem Formulation

> **Long-horizon coding-agent recovery as belief-level credit assignment under executable feedback.**

将长程 Coding Agent 失败恢复从动作重试、语言反思或代码定位，重构为对可证伪运行时 belief 的信用分配问题。

### Contribution 2：Representation

> **FIG, a typed belief-action-artifact-feedback-probe graph with dual ledger and Belief Normal Form.**

提出 FIG 类型系统、双账本协议、Belief Normal Form 和运行时干预句柄，使 agent 轨迹成为可审计、可证伪、可局部修正的图结构。

### Contribution 3：Evidence-Mediated Recovery Runtime

> **An evidence-mediated runtime for attribution, probe-based arbitration, context-bounded proxy intervention, and bounded safe revision.**

通过 relevance/direction 分离、threshold-gated evidence fusion、topology-aware Shift/Improve、Intervention Contract、Safe Revision、Delayed Bridge、Conservative Condensation、Lazy Evaluation 和 Budget-Bounded Termination，实现可消融的恢复闭环。

实验不是贡献本身，而是验证上述贡献。

---

## 23. Claim Ladder

BAGEL 的论文主张必须按强度分层，避免过度宣称。

### Claim A：Representation Claim

> Runtime-registered beliefs can be represented as falsifiable intervention handles linked to actions, artifacts, feedback, and probes.

验证：FIG construction validity、BeliefCommit coverage、schema validity、BNF pass rate。

### Claim B：Attribution Claim

> Evidence-mediated attribution over FIG ranks ground-truth faulty beliefs higher than trace-only or reflection-only baselines on diagnostic tasks.

验证：Top-1 Hit、Precision@k、Recall@k、Mean Faulty Rank、FAR@k。

### Claim C：Recovery Claim

> Under persistent belief error and local revisability, BAGEL improves recovery-after-first-failure or cost-to-success over retry/reflection baselines under comparable verifier/probe budgets.

验证：recovery_after_first_failure、cost_to_success、Best-of-N + same probe budget。

### Claim D：Safety Claim

> Safe Revision and residual cascade risk reduce regression breakage relative to naive local regeneration.

验证：regression_breakage_rate、rollback_rate、unsafe_revision_prevention。

### Claim E：Boundary Claim

> On non-belief-dominated failures, BAGEL should not claim large gains over retry; its advantage is conditional, not universal.

验证：Negative-control Tier D。

---

## 24. Theory Freeze Boundary

v2.1 后建议冻结以下理论核心。

### 24.1 冻结的理论核心

```text
1. Problem formulation:
   long-horizon coding-agent recovery as belief-level credit assignment under executable feedback.

2. Runtime-registered belief:
   belief is an explicit, falsifiable, intervenable control variable, not an internal mental state.

3. Coding Agent scope:
   first paper focuses on code artifacts, tests, compiler/static feedback, traces, coverage, and repository state.

4. Typed FIG:
   Belief / Action / Artifact / Feedback / Probe / Bridge / Condensed nodes and typed edges.

5. Belief pre-commit:
   high-impact action must be supported by prior BeliefCommit.

6. Belief Normal Form:
   belief granularity constrained by target/role/failure/falsification/action support, with composite interaction exception.

7. Context-Bounded Proxy Intervention:
   intervention is scoped prompt/context mutation with fidelity checks, not strict latent do-intervention.

8. Evidence-mediated attribution:
   relevance, direction, and evidence subtype are separated.

9. Shift / Improve split:
   attribution relevance and repair direction are distinct.

10. Threshold-gated fusion:
   hard evidence dominates only past high threshold; ambiguous zone uses soft evidence fusion.

11. AttributionRank / RepairPriority separation:
   causal attribution does not include risk; repair decision includes cost/risk/reversibility.

12. Safe Revision:
   revision requires residual risk, fidelity, improvement, and regression control.

13. Termination:
   runtime must be budget-bounded and have explicit exit states.

14. Cost honesty:
   gamma_FIG and same-probe-budget baselines must be reported.

15. Evaluation split:
   attribution success, revision success, and repair success are separate metrics.
```

### 24.2 不冻结的实验/工程项

```text
all numerical thresholds;
bridge feature weights;
risk profile safe_mode vs performance_mode;
auditor reliability update granularity;
probe generator implementation;
exact benchmark task composition;
SCM notation strength in paper presentation;
fusion weights and smoothing constants;
frontier size budget;
model-specific prompt templates.
```

这些应由 experiments、sensitivity analysis 和 implementation constraints 决定，而不是继续修改理论主干。

---

## 25. 最终理论裁定

BAGEL v2.1 的核心不是“让模型反思得更好”，而是把长程 Coding Agent 的失败恢复变成一个可运行的证据系统：

```text
registered belief
  -> supported action
  -> executable feedback
  -> evidence attribution
  -> context-bounded proxy intervention
  -> safe local revision
```

它的理论承诺是有限而明确的：

```text
1. 只讨论 Coding Agent；
2. 只干预 runtime-registered belief，不声称访问 LLM 内部真实信念；
3. 只把 proxy intervention 当作受控上下文漂移，不声称严格因果介入；
4. 只在有 executable feedback 和 local revisability 的任务上主张优势；
5. 用 ground-truth attribution benchmark 证明归因能力；
6. 用 Best-of-N + same probe budget 比较恢复效率；
7. 用 FIG overhead cost model 证明恢复效率不是免费假设；
8. 用 termination protocol 保证 runtime 不会无限自修复；
9. 用 negative-control benchmark 证明边界诚实。
```

最终英文共识句：

> **BAGEL makes coding agents recover by attributing failures to falsifiable runtime beliefs, testing those attributions with executable evidence, and revising only when the resulting intervention is scoped, verified, and safe.**

中文：

> **BAGEL 让 Coding Agent 通过可执行证据归因失败信念，并只在干预有边界、可验证且安全时进行局部修正。**

v2.1 之后，理论不应再通过增加新机制来提升。下一阶段应进入：

```text
Mechanism Dev v2.1
BAGEL-Coder runtime implementation
Tier A/B/C/D attribution benchmark
Best-of-N + same probe budget experiments
SWE-bench Lite / repo repair evaluation
3-5 个强 case study
FIG overhead and sensitivity analysis
```

原则：

> **The theory is now frozen enough to build; the experiments must now be hard enough to break it.**

中文：

> **理论现在应足够冻结，可以开工；实验必须足够困难，才能真正检验它。**

---

## Appendix A：核心操作语义草案

### A.1 CommitBelief

Precondition：

```text
WF_nom(b) true or repairable
b has target_object, claim, falsification_handle, supported_action intent
```

Transition：

```text
add Belief node
state = nominal
write Executor Ledger
```

Postcondition：

```text
high-impact action may reference b
```

Failure：

```text
invalid schema -> repair once -> weak_note or block high-impact action
```

### A.2 ExecuteAction

Precondition：

```text
action has supporting belief unless low-impact exempt
workspace snapshot valid
```

Transition：

```text
materialize diff or command
extract artifact fingerprint
add Action and Artifact edges
execute in sandbox or controlled workspace
```

Postcondition：

```text
Feedback node emitted
```

### A.3 AttributeBelief

Precondition：

```text
failure feedback exists
candidate beliefs selected
Evidence Matrix constructed
```

Transition：

```text
compute R, D, subtype, C, L, Shift, BridgeScore
apply threshold-gated fusion
update candidate ranking
```

Postcondition：

```text
belief may become attributed / challenged / survived / noise_disturbance
```

### A.4 ProxyIntervene

Precondition：

```text
b_i in candidates
Intervention Contract valid
mutation passes sanity check
budget available
```

Transition：

```text
replace b_i with b_i'
regenerate dependent action in shadow workspace
compute FidelityProxy
execute targeted feedback
```

Postcondition：

```text
Shift and Improve updated
low-fidelity results cannot enter Hard Falsification
```

### A.5 SafeRevise

Precondition：

```text
attribution candidate passes gate
RepairPriority computed
ResidualCascadeRisk below threshold
FidelityProxy high
```

Transition：

```text
JIT regenerate affected action
run targeted probes and regression
commit or rollback
```

Postcondition：

```text
patch merged only if regression bounded and Improve non-negative
```

### A.6 CondenseSubgraph

Precondition：

```text
no active challenged belief inside
interface and BeliefIndex available
event store expansion pointer valid
```

Transition：

```text
replace subgraph with Condensed node
move internal nodes out of active graph
```

Postcondition：

```text
active frontier reduced
subgraph remains recoverable by expansion protocol
```

---

## Appendix B：最小 JSON Message Protocol

### B.1 BeliefCommit

```json
{
  "type": "BeliefCommit",
  "belief_id": "b_017",
  "claim": "The bug is caused by rank-2 tensor assumption.",
  "target_object": "src/ops.py::broadcast",
  "causal_role": "bug_localization_hypothesis",
  "expected_failure_mode": "empty dimension fails",
  "falsification_handle": "rank-varied tensor tests",
  "valid_while_structured": [
    {
      "kind": "function_signature_unchanged",
      "target": "src/ops.py::broadcast",
      "expected": "broadcast(a,b)",
      "on_violation": "mark_stale"
    }
  ],
  "supported_action_intent": "patch rank handling branch"
}
```

### B.2 EvidenceEntry

```json
{
  "type": "EvidenceEntry",
  "belief_id": "b_017",
  "signal_id": "y_009",
  "relevance": 0.84,
  "direction": "+1",
  "evidence_subtype": "claim_falsifying",
  "signal_weight": 0.72,
  "anchor": "tests/test_ops.py::test_empty_dim -> src/ops.py::broadcast",
  "quality": "valid_signal"
}
```

### B.3 ProxyInterventionResult

```json
{
  "type": "ProxyInterventionResult",
  "contract_id": "ic_017_1",
  "belief_id": "b_017",
  "mutated_belief_id": "b_017_prime",
  "fidelity_proxy": 0.83,
  "shift": 0.62,
  "improve": 0.41,
  "new_regressions": [],
  "status": "high_fidelity_valid_signal"
}
```

### B.4 ArbiterDecision

```json
{
  "type": "ArbiterDecision",
  "cycle_id": "cycle_008",
  "top_attribution_candidates": ["b_017", "b_019"],
  "selected_repair_candidate": "b_017",
  "attribution_score": 0.81,
  "repair_priority": 0.54,
  "residual_cascade_risk": 0.22,
  "safe_revision": true,
  "decision": "jit_regenerate_local_action"
}
```

---

## Appendix C：Paper Compression Guide

论文正文建议压缩为五节：

```text
1. Problem Formulation
2. FIG and Falsifiable Runtime Beliefs
3. Evidence-Mediated Attribution
4. Context-Bounded Proxy Intervention and Safe Revision
5. Experiments and Diagnostics
```

以下内容可放 appendix：

```text
SCM notation details
full JSON protocol
all hyperparameters
conditional auditor reliability
condensation expansion details
Lazy Evaluation Hierarchy implementation
bridge feature weights
risk profiles
```

摘要、贡献列表和 introduction 不应堆叠所有机制。主线只讲：

```text
belief pre-commit
FIG representation
evidence attribution
proxy intervention
safe revision
```

---

## Appendix D：v2.1 之后不再理论扩张的边界声明

以下内容未来若变化，属于实现或实验层，不应触发理论版本大改：

```text
prompt template
probe generator
specific auditor model
exact default thresholds
specific benchmark task list
bridge feature weights
risk profile tuning
frontier budget
storage backend
coverage tool
static analyzer
LLM provider
```

以下内容若被推翻，才需要理论版本升级：

```text
runtime belief cannot be made falsifiable in practice;
BeliefCommit overhead dominates under all realistic lazy strategies;
ground-truth attribution benchmark shows no attribution advantage over trace-only baseline;
proxy intervention fidelity is systematically too low to produce usable evidence;
Safe Revision cannot reduce regression risk compared with naive local retry;
negative-control benchmark shows BAGEL gains come only from extra compute, not belief attribution.
```

这就是 v2.1 的冻结条件：理论不靠继续加概念自保，而必须允许实验真正击穿它。
