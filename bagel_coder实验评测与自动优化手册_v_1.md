# BAGEL-Coder 实验评测与自动优化手册 v1.1

**用途**：本文件用于指导 BAGEL-Coder 工程落地完成后的系统化实验、benchmark 评测、论文数据分析与 Codex 自动迭代优化。  
**目标读者**：Codex / Claude Code / 实验执行者 / 论文作者。  
**核心目标**：用可量化实验验证 BAGEL 理论与工程系统的优越性，并建立自动诊断—改进—复测闭环，使系统最终收敛到高性能、高可靠、可复现的状态。

**v1.1 更新重点**：本版修复实验方法论中的关键风险：自动优化不得污染 Test Set；Experiment 8 改为分层验证而非循环论证；所有消融需控制随机性；指标按可观测性分层；新增 `task_beyond_model_capability` 失败类别；明确 prompt/config 冻结规则、resume 协议、budget exhaustion 处理、跨系统 first failure 统一定义、置信区间报告和 human-in-the-loop trace 审查制度。

---

## 0. 总原则

BAGEL-Coder 的实验目标不是“跑几个案例看起来能用”，而是建立一套足以支撑论文、开源项目和产品比较的严谨评测体系。

### 0.1 最重要的方法论红线：Dev/Test 隔离

自动优化循环只能使用 Dev Set / Validation Set，绝不能使用最终 Test Set 结果驱动系统改进。

```text
Development Loop:
  可使用 Dev Set / Validation Set 反馈
  可调整参数、prompt、probe 模板和工程代码
  不得把这些任务纳入最终 Test Set claim

Evaluation Loop:
  Test Set 必须在 config / prompt / code 冻结后运行
  Test Set 结果只报告，不得用于再优化后复测
  自动优化系统在 Test Set 阶段必须关闭
```

如果违反该规则，实验结论视为 benchmark overfitting，不可用于论文主结果。

核心实验命题：

> **在同一基座模型、同一预算、同一工具权限下，BAGEL-Coder 是否能比普通 ReAct / Reflexion / Fixed Multi-Agent / Best-of-N / 主流开源 coding agent scaffold 更高效地从失败中恢复，并获得更高最终交付成功率？**

实验必须同时证明四件事：

1. **能力强**：最终成功率高；
2. **恢复强**：初次失败后能修回来；
3. **效率高**：cost-to-success 低；
4. **理论有效**：FIG、Belief pre-commit、Evidence Matrix、Probe、Safe Revision 等模块不是摆设，而是真的贡献性能。

### 0.2 自动优化的真实定位

自动优化不是替代研究者理解系统。它主要负责：

```text
可以较可靠自动化：
  参数调优
  稳定性监控
  回归检测
  报告生成
  显而易见的工程 bug 修复

必须 human-in-the-loop：
  Executor belief 质量改进
  Auditor omitted belief 语义改进
  Evidence Matrix 语义填写策略
  核心理论机制修改
```

每隔 10–20 个任务，必须人工检查至少 5 个失败案例的完整 trace。不能让“自动优化循环”成为不看 trace 的借口。

---

## 1. 实验体系总览

BAGEL-Coder 的评测分为五层。

```text
Layer 1: Unit / Component Evaluation
Layer 2: Controlled Toy Tasks
Layer 3: Curated Mechanism Benchmarks
Layer 4: Public Coding Agent Benchmarks
Layer 5: Regression + Auto-Optimization Loop
```

每一层回答不同问题：

| 层级 | 回答的问题 |
|---|---|
| Layer 1 | 单个模块是否正确工作？ |
| Layer 2 | 完整闭环是否跑通？ |
| Layer 3 | BAGEL 理论机制是否有效？ |
| Layer 4 | 对外 benchmark 表现是否有竞争力？ |
| Layer 5 | 成绩不好时系统能否自动分析并改进？ |

---

## 2. 评测对象与 Baseline

### 2.1 BAGEL 变体

必须支持以下变体：

```text
bagel_full
bagel_no_fig
bagel_no_precommit
bagel_no_shadow_audit
bagel_no_omitted_belief
bagel_no_probe
bagel_random_probe
bagel_no_safe_revision
bagel_linear_evidence
bagel_no_heterogeneous_audit
bagel_no_counterfactual_priming
```

这些消融用于回答：每个理论模块是否真的有贡献。

### 2.2 内部 Baseline

必须实现：

```text
single_pass
react_style
reflexion_style
fixed_multi_agent
best_of_n_verifier
```

定义：

- `single_pass`：只生成一次 patch，不反思；
- `react_style`：常规 reasoning + tool use；
- `reflexion_style`：失败后自然语言反思，再重试；
- `fixed_multi_agent`：Coder/Reviewer/Tester 固定角色流程；
- `best_of_n_verifier`：同预算下生成 N 个候选 patch，由测试选择。

### 2.3 外部系统对比

若条件允许，选择以下外部系统作为参考：

```text
Claude Code
Codex / GPT-Codex style agent
OpenCode
OpenHands
OpenClaw / OpenClaw-like task agent
Aider
mini-SWE-agent
SWE-agent
```

注意：如果无法直接调用某个闭源系统，应分两类比较：

```text
Direct comparison: 能实际运行的系统
Leaderboard comparison: 使用公开榜单作为参考，不做强因果 claim
```

论文中必须诚实区分二者。

---

## 3. Benchmark 选择策略

### 3.1 第一优先级：SWE-bench Verified

用途：主流真实 GitHub issue 修复能力评估。

推荐阶段：

```text
先跑 20-task dev subset
再跑 100-task subset
最后冲完整 Verified
```

评估重点：

- resolved rate；
- cost-to-success；
- recovery-after-first-failure；
- patch correctness；
- regression breakage。

### 3.2 第二优先级：SWE-bench Lite / Full

用途：扩展规模与难度。

建议：

```text
Lite 用于中期系统调参
Full 用于最终论文或开源 leaderboard 级别展示
```

### 3.3 第三优先级：SWE-bench Live

用途：降低数据污染质疑。

它更适合最终论文补强：

```text
如果 BAGEL 在静态 benchmark 上表现好，必须尽快补跑 Live / recent tasks。
```

核心目标：证明 BAGEL 不是 benchmark overfitting，而是 runtime 机制有效。

### 3.4 Terminal-Bench

用途：评估长程命令行任务执行能力。

Terminal-Bench 更适合验证：

- tool orchestration；
- shell command planning；
- long-horizon recovery；
- sandbox execution；
- trace-based failure attribution。

### 3.5 Aider Polyglot Benchmark

用途：评估多语言代码编辑能力。

该 benchmark 更偏函数级或 exercise-style coding，不完全等同 repo-level repair，但可用于展示：

- 跨语言编辑能力；
- patch generation quality；
- cost performance。

### 3.6 OpenClaw / WildClawBench / Real-world Agent Tasks

用途：长程泛 agent 能力参考。

这类 benchmark 不一定聚焦 coding repair，但适合验证 BAGEL 的通用 runtime 思想：

- 工具使用；
- 文件操作；
- 多步骤任务；
- 安全与权限；
- end-to-end completion。

### 3.7 自建 BAGEL-Mechanism Benchmark

必须自建。公共 benchmark 无法精准验证 BAGEL 的理论机制。

自建 benchmark 应包含：

```text
shape_invariant_tasks
dtype_invariant_tasks
api_contract_tasks
environment_assumption_tasks
omitted_belief_tasks
safe_revision_tasks
probe_disambiguation_tasks
long_horizon_persistent_error_tasks
```

每类任务需要可控 ground truth：

- 哪个 belief 是错误的；
- 哪个 action 依赖它；
- 哪个 probe 可以证伪它；
- 局部修正是否安全；
- Best-of-N 为什么容易浪费。

---

## 4. 数据集分层设计与隔离规则

### 4.1 Dev Set

用途：快速迭代和自动优化。

规模：

```text
10–30 tasks
```

特点：

- 可快速运行；
- 覆盖核心 failure type；
- 每个任务都有人工分析笔记；
- 允许自动优化循环使用；
- 不能出现在最终 Test Set；
- 不用于最终论文主 claim。

### 4.2 Validation Set

用途：参数选择、机制稳定性和有限自动优化。

规模：

```text
50–150 tasks
```

要求：

- 不频繁人工干预；
- 可用于选择阈值、budget、probe 数量；
- 可用于少量自动优化，但所有优化记录必须保留；
- 不得与最终 Test Set 重叠；
- 若 prompt / code 基于 Validation 结果修改，必须重新跑相关消融。

### 4.3 Test Set

用途：最终论文结果。

规模：

```text
SWE-bench Verified full or official subset
SWE-bench Live recent tasks
Terminal-Bench selected subset
```

要求：

- 代码、config、prompt version 必须冻结；
- 自动优化系统必须关闭；
- 不允许根据 Test Set 结果改进后复测；
- 不允许针对单个任务手工调参；
- 所有失败都保留；
- 报告置信区间；
- 若发生运行中断，只能按 Resume 协议恢复，不允许选择性重跑成功或失败任务。

### 4.4 Prompt / Config 冻结规则

Prompt 是系统行为的一部分，不能随意修改。

```text
1. 每次 prompt 修改必须创建 prompt version tag。
2. 所有消融实验必须在相同 prompt version 下运行。
3. 如果自动优化修改了 prompt，必须重跑所有相关消融变体。
4. Test Set 运行时，prompt、config、code commit 必须冻结。
5. Experiment Report 必须记录 prompt hash、config hash、code commit hash。
```

自动优化允许：

```text
数值参数调整
probe 模板参数调整
非语义工程 bug 修复
日志和稳定性修复
```

需要人工确认：

```text
任何 LLM system prompt 修改
few-shot examples 修改
Executor / Auditor 核心行为定义修改
理论机制修改
```

绝对禁止：

```text
Test Set 开始后修改任何影响结果的代码、prompt 或配置。
```

---

## 5. 核心指标体系

### 5.1 任务成功指标

```text
resolved_rate
final_success_rate
patch_correctness
regression_pass_rate
hidden_test_pass_rate if available
```

### 5.2 恢复能力指标

```text
first_pass_success_rate
recovery_after_first_failure
recovery_after_second_failure
failure_to_recovery_steps
belief_revision_success_rate
```

其中：

```text
recovery_after_first_failure =
  # tasks that failed initially but eventually succeeded
  / # tasks that failed initially
```

这是 BAGEL 的核心指标。

### 5.3 成本指标

```text
token_in
token_out
total_tokens
model_cost_usd
tool_call_count
sandbox_execution_count
wall_clock_time
cost_to_success
```

其中：

```text
cost_to_success = total_cost / max(1, successful_tasks)
```

### 5.4 归因质量指标与可观测性分层

不同 benchmark 能计算的指标不同。Codex 必须按可观测性分层，不能在 SWE-bench 上强行计算需要 ground truth 的指标。

#### Layer A：SWE-bench 可直接测

```text
resolved_rate
recovery_after_first_failure
cost_to_success
valid_probe_rate
noisy_probe_rate
entropy_reduction
cascade_risk_mean
regression_breakage_rate
schema_validation_failure_rate
event_replay_success_rate
```

#### Layer B：SWE-bench 可用 proxy 近似测

```text
belief_revision_led_to_success
probe_confirmed_fault
arbiter_decision_led_to_recovery
safe_revision_led_to_success
```

这些指标不能称为 ground-truth attribution accuracy，只能称为 proxy。

#### Layer C：只能在自建 Mechanism Benchmark 上测

```text
faulty_belief_top1_accuracy
faulty_belief_top3_accuracy
omitted_belief_precision
omitted_belief_recall
arbiter_decision_accuracy
true_fault_localization_accuracy
```

这些指标需要已知错误信念 / 隐含假设标注，不能在普通 SWE-bench 上报告为准确率。

### 5.5 Probe 指标

```text
valid_probe_rate
noisy_probe_rate
environment_error_probe_rate
tie_breaker_probe_success_rate
probe_information_gain
probe_cost
probe_to_recovery_conversion_rate
```

### 5.6 Safe Revision 指标

```text
cascade_risk_mean
cascade_risk_false_negative
cascade_risk_false_positive
local_revision_success_rate
regression_breakage_rate
stale_action_reactivation_success
shadow_worktree_merge_conflict_rate
```

### 5.7 证据矩阵指标

```text
core_contradiction_count
survival_signal_count
ignored_signal_count
linear_vs_asymmetric_decision_diff
conflict_trigger_count
tie_breaker_needed_count
arbiter_decision_accuracy_proxy
```

### 5.8 系统稳定性指标

```text
schema_validation_failure_rate
model_json_retry_rate
event_replay_success_rate
sandbox_timeout_rate
workspace_restore_failure_rate
runtime_crash_rate
```

---

## 6. 论文实验设计

论文至少需要以下实验。

## Experiment 1：Main Benchmark Comparison

问题：BAGEL-Coder 在主流 coding benchmark 上是否强？

对比：

```text
BAGEL full
ReAct-style
Reflexion-style
Fixed multi-agent
Best-of-N + Verifier
可运行的开源 agent
```

Benchmark：

```text
SWE-bench Verified
SWE-bench Lite subset
SWE-bench Live if feasible
Terminal-Bench subset
```

必须报告：

```text
resolved_rate
cost_to_success
wall_clock_time
recovery_after_first_failure
```

## Experiment 2：Recovery Advantage

问题：BAGEL 是否真的更擅长失败后恢复？

方法：

- 只统计初次失败的任务；
- 比较各系统后续恢复率；
- 记录恢复所需成本。

核心图表：

```text
x-axis: recovery budget used
y-axis: cumulative recovered tasks
```

BAGEL 理想结果：

```text
同预算下恢复曲线更陡，平台期更晚。
```

## Experiment 3：Ablation Study

问题：各模块是否必要？

消融：

```text
Full BAGEL
- FIG
- Pre-commit
- Shadow Audit
- Omitted Belief
- Probe
- Safe Revision
- Heterogeneous Audit
- Asymmetric Arbiter
```

`Counterfactual Priming` 若尚未作为独立可开关模块实现，则不得进入第一阶段消融；若实现，则定义为：在 belief revision / do-intervention 时关闭 Model Gateway 的 counterfactual few-shot wrapper，只做裸 JSON 替换。

必须报告：

```text
final_success_rate
recovery_after_first_failure
cost_to_success
regression_breakage_rate
```

### Ablation 随机性控制标准

```text
1. 所有消融变体在完全相同任务集上运行。
2. 使用相同 base model、temperature、tool budget、time budget。
3. Dev/Validation 阶段每个任务每个变体建议运行 3 次。
4. 论文 Test Set 若成本限制只能运行 1 次，必须固定 seed 并如实说明。
5. 使用 paired comparison，而不是只看 aggregate average。
6. 报告 win/loss/tie：Full 在多少任务上赢、平、输。
7. 报告均值、标准差或 bootstrap CI。
```

## Experiment 4：Evidence Matrix Aggregation

问题：非对称证据聚合是否必要？

对比：

```text
linear sum arbiter
asymmetric causal activation arbiter
LLM arbiter
random arbiter
```

构造任务：

```text
大量无关 passing tests + 一个核心 failing probe
```

预期：

```text
linear sum 放过错误 belief
asymmetric arbiter 成功触发修正
```

## Experiment 5：Probe Information Gain

问题：伪证探针是否真的减少归因不确定性？

对比：

```text
no probe
random probe
executor-generated probe
auditor-generated probe
deterministic mutator probe
tie-breaker probe
```

指标：

```text
entropy_reduction
valid_signal_rate
recovery_conversion_rate
```

## Experiment 6：Safe Revision vs Blind Retry

问题：局部修正是否比全局重试更有效？

对比：

```text
local safe revision
lazy stale revision
full retry
best-of-n retry
```

指标：

```text
cost_to_recovery
regression_breakage_rate
stale_action_success
merge_conflict_rate
```

## Experiment 7：Omitted Belief Detection

问题：Trace-Anchored Omitted Belief 是否有效？

任务设计：

- patch 隐含 shape/rank/dtype/API 假设；
- Executor 没显式声明；
- AST/dataflow 能提取 necessity candidate。

指标：

```text
omitted_belief_precision
omitted_belief_recall
false_hallucinated_omitted_beliefs
recovery_improvement
```

## Experiment 8：Best-of-N Efficiency Boundary

问题：BAGEL 在什么任务结构上优于 Best-of-N？

该实验不能预设条件成立再“证明”条件成立。正确做法是分层验证。

### Step 1：测量任务变量

对每个任务记录：

```text
T: 总轨迹步数
T_err: 错误信念影响的步骤数
T_err / T
C_attrib: 实际归因成本
C_probe: 实际探针成本
C_regen: 实际局部重生成成本
N_needed_by_Best_of_N: 使 Best-of-N 达到 BAGEL 成功水平所需候选数
```

### Step 2：判定理论条件

对每个任务标记四个条件是否成立：

```text
persistent_belief_error
long_horizon_accumulation
local_revisability
informative_feedback
```

这些标签可来自 mechanism benchmark 的 ground truth，或真实任务中的人工 case review / proxy。

### Step 3：分层报告

```text
Subset A: 四个条件基本成立
Subset B: 条件部分成立
Subset C: 条件不成立
```

分别报告 BAGEL vs Best-of-N 的：

```text
resolved_rate
cost_to_success
recovery_after_first_failure
```

### Step 4：允许局限性出现

理想结论不是“BAGEL 永远赢”，而是：

```text
在满足 persistent belief error + local revisability 的任务上，
BAGEL 的 cost-to-success 显著低于 Best-of-N。

在不满足条件的任务上，
BAGEL 的优势减弱、持平或略差。
```

这比循环论证更有说服力。

---

## 7. 自动优化闭环：只用于 Dev / Validation，不用于 Test

工程落地后，Codex 不应只是“跑 benchmark，然后告诉我结果不好”。它可以自动进行以下闭环，但**仅限 Dev Set / Validation Set**。Test Set 阶段自动优化必须关闭。

```text
Run benchmark
→ Collect metrics
→ Detect weakness
→ Attribute failure to module
→ Propose code/config improvement
→ Apply patch
→ Re-run targeted tests
→ Re-run benchmark subset
→ Accept or rollback improvement
```

这就是 BAGEL-Coder 的自我优化流程。

### 7.1 自动优化权限边界

自动优化允许：

```text
参数调优：theta, eta, alpha_survival, probe budget
稳定性修复：schema validation, retry, logging
确定性算法 bug 修复
probe template 的非语义参数调整
benchmark runner bug 修复
```

自动优化需要人工确认：

```text
system prompt 修改
few-shot example 修改
Executor / Auditor 行为定义修改
Evidence Matrix 语义规则修改
Safe Revision 核心公式修改
```

自动优化禁止：

```text
使用 Test Set 结果驱动改进
修改 benchmark success criteria
删除困难任务
在最终评测中选择性重跑
```

---

## 8. 自动优化系统架构

新增一个 `optimizer/` 模块。

```text
bagel/optimizer/
├── benchmark_runner.py
├── metrics_analyzer.py
├── failure_clusterer.py
├── module_attributor.py
├── improvement_planner.py
├── patch_executor.py
├── regression_guard.py
└── optimization_report.py
```

### 8.1 BenchmarkRunner

职责：

```python
run_benchmark_suite(config)
run_targeted_subset(task_ids)
run_ablation_matrix()
resume_failed_runs()
```

### 8.2 MetricsAnalyzer

职责：

```python
load_metrics()
compute_confidence_intervals()
compare_to_baselines()
detect_regressions()
rank_failure_modes()
```

### 8.3 FailureClusterer

将失败任务聚类：

```text
schema_failure
executor_bad_belief
missing_belief
bad_audit
bad_evidence_matrix
probe_invalid
probe_noisy
arbiter_wrong_decision
safe_revision_too_conservative
safe_revision_too_aggressive
sandbox_environment_issue
workspace_merge_conflict
model_json_failure
task_beyond_model_capability
budget_exhausted
benchmark_environment_flaky
```

`task_beyond_model_capability` 是关键类别，表示失败主要来自 base model 能力上限，而不是 BAGEL runtime。

### 8.4 task_beyond_model_capability 判定

不能轻易把失败归为模型能力问题。建议同时满足以下条件才标记为疑似：

```text
1. best_of_n_verifier 在同预算下 resolved_rate 很低，例如 < 20%。
2. 同一任务在 10+ 次尝试或多个 scaffold 下均未解决。
3. 多次 probe 后 attribution entropy 仍不下降。
4. 多个 BAGEL 变体失败模式不一致且无稳定 runtime bottleneck。
5. 人工检查认为任务需要 base model 缺乏的领域知识或推理能力。
```

该类别必须单独报告，不应简单混入 bad_audit 或 arbiter_wrong_decision。

### 8.5 ModuleAttributor

将失败归因到模块：

```text
ModelGateway
Executor
ShadowGraphProjector
Auditor
EvidenceMatrixBuilder
Arbiter
ProbeEngine
SafeRevisionManager
WorkspaceManager
Sandbox
EvaluationHarness
```

### 8.6 ImprovementPlanner

根据失败类型提出改进建议。

示例规则：

```text
if valid_probe_rate low:
    inspect ProbeSanityChecker and TypeProfiler
    improve mutation operator templates

if omitted_belief_recall low:
    improve ExtractNecessity anchors
    adjust graph-distance threshold in AST/call graph extraction
    # graph-distance = shortest path distance from modified lines/symbols
    # to candidate necessity nodes in AST/call graph, default D <= 2

if recovery_after_first_failure low but attribution entropy high:
    lower heterogeneous audit trigger threshold

if arbiter false survival high:
    increase core_contradiction weight or reduce alpha_survival

if regression_breakage high:
    tighten CascadeRisk threshold
    require more regression probes

if cost too high:
    reduce max probes per failure
    increase local attribution threshold
```

### 8.7 PatchExecutor

允许 Codex 自动修改配置或代码，但必须受限：

```text
Allowed:
  config changes
  prompt template changes
  scoring parameter changes
  probe template improvements
  schema validation fixes
  logging improvements
  deterministic algorithm fixes

Requires human review:
  changing theory-level definitions
  deleting major modules
  altering benchmark data
  changing success criteria
```

### 8.8 RegressionGuard

任何自动改进必须通过：

```text
unit tests
integration tests
toy repair test
small benchmark subset
no worse than previous on core metrics
```

如果失败，自动 rollback。

---

## 9. 自动优化决策规则

### 9.1 接受改进的条件

一个改进 patch 被接受，当且仅当：

```text
primary_metric improves
AND no critical regression
AND reproducibility tests pass
```

其中 primary_metric 可按阶段不同：

```text
Phase early: event_replay_success_rate, e2e_completion
Phase middle: recovery_after_first_failure
Phase benchmark: resolved_rate and cost_to_success
```

### 9.2 拒绝改进的条件

自动拒绝：

```text
runtime crash rate increases
schema validation failure increases
event replay fails
cost increases > threshold without success gain
regression_breakage increases
benchmark result not statistically meaningful
```

### 9.3 统计显著性

小样本阶段不要过度依赖 p-value。使用：

```text
bootstrap confidence interval
paired task comparison
win/loss/tie table
cost-normalized success
```

最终论文阶段再做更严格统计。

所有核心报告表必须包含 95% bootstrap confidence interval，例如：

```text
resolved_rate = 0.52 (95% CI: 0.46, 0.58)
recovery_after_first_failure = 0.61 (95% CI: 0.54, 0.68)
```

没有 CI 的表格不得作为最终论文主表。

---

## 10. 失败归因表：成绩不好时 Codex 怎么修

| 现象 | 可能原因 | 优先检查 | 自动改进方向 |
|---|---|---|---|
| first-pass 低 | Executor belief/action 质量差 | prompts, model choice | improve Executor prompt / context slice |
| recovery 低 | attribution/probe/revision 链路差 | Evidence Matrix, Probe, Arbiter | tune arbiter / improve probes |
| probe noisy 高 | probe 与类型不匹配 | TypeProfiler, Sandbox logs | add pre-flight profiling templates |
| omitted recall 低 | ExtractNecessity 太弱 | AST anchors | increase D threshold or add lexical anchors |
| omitted hallucination 高 | Auditor 太自由 | anchor validation | require stricter trace anchors |
| arbiter 放过错误 | 消极稀释或权重低 | evidence cells | increase contradiction priority |
| arbiter 误杀 belief | survival 信号不足 | related tests | require tie-breaker probe |
| safe revision 太保守 | CascadeRisk 阈值过低 | risk components | tune threshold / improve coverage |
| safe revision 太激进 | cascade risk 低估 | regression breakage | increase coupling penalty |
| 成本过高 | probe/audit 触发过多 | trigger logs | raise entropy threshold |
| Best-of-N 赢 | BAGEL overhead 过高或任务不适合 | T_err/T, C_probe | classify task suitability / reduce overhead |
| 多数系统都失败 | base model 能力不足 | best_of_n, human review | mark task_beyond_model_capability, switch stronger base model |
| benchmark 波动大 | flaky env | sandbox logs | retry env / quarantine flaky tasks |

---

## 11. 实验结果分析模板

Codex 每次跑完 suite 必须生成：

```markdown
# Experiment Report

## 1. Setup
- commit hash
- config hash
- prompt version hash
- model ids
- benchmark version
- task count
- budget
- seed policy
- dev/validation/test split

## 2. Main Results
| agent | resolved (95% CI) | recovery (95% CI) | cost | tokens | time |

## 3. Ablation Results
| variant | resolved | delta vs full | key regression |

## 4. Failure Clusters
| cluster | count | representative tasks | suspected module |

## 5. Probe Analysis
| probe type | valid rate | entropy reduction | conversion |

## 6. Arbiter Analysis
| decision type | count | success after decision |

## 7. Safe Revision Analysis
| local revision | success | regression | cascade risk avg |

## 8. Recommendations
- config changes
- code changes
- prompt changes
- benchmark follow-up

## 9. Auto-Optimization Plan
- proposed patch 1
- proposed patch 2
- expected metric movement
- rollback condition
```

---

## 12. 可视化图表要求

论文和开源 README 至少需要：

### 12.1 Main Benchmark Table

```text
Agent / Resolved Rate / Recovery / Cost / Tokens / Time
```

### 12.2 Recovery Curve

```text
x-axis: budget consumed
y-axis: cumulative recovered tasks
```

### 12.3 Ablation Bar Chart

展示每个模块移除后的性能下降。

### 12.4 Probe Entropy Reduction Plot

展示 probe 前后归因熵下降。

### 12.5 Cost-to-Success Plot

展示 BAGEL 是否比 Best-of-N 更省。

### 12.6 Failure Analysis Visualization

不要默认使用线性 Sankey，因为 BAGEL 失败可能是非线性的。优先使用：

```text
1. Failure cluster bar chart:
   X = failure category
   Y = task count

2. Phase recovery accumulation chart:
   每个 phase 后有多少任务从 failed 转为 recovered

3. Optional Sankey:
   只在失败路径确实可线性归类时使用
```

若使用 Sankey，必须说明它是简化视图，不代表完整因果链。

### 12.7 Case Study Timeline

展示一个任务从 BeliefCommit 到 final patch 的完整链路。

---

## 13. Benchmark 运行策略

### 13.1 阶段 1：本地 Toy + Mechanism

先不要直接冲大 benchmark。

目标：

```text
确保机制正确
确保 trace 可读
确保失败能诊断
```

任务数：

```text
10–30
```

### 13.2 阶段 2：Small Real Repo Subset

从真实 repo 选 10–20 个任务。

目标：

```text
验证 sandbox / workspace / patch / test pipeline
```

### 13.3 阶段 3：SWE-bench Verified Dev Subset

选择 20–50 个代表性任务。

目标：

```text
调参和消融
```

### 13.4 阶段 4：Full Benchmark Run

配置、prompt、代码冻结后跑完整结果。

目标：

```text
论文表格和开源报告
```

### 13.5 Resume 与 Budget Exhaustion 协议

每个 suite run 和 task run 必须有状态：

```text
pending
running
completed
failed
interrupted
abandoned
budget_exhausted
```

Resume 规则：

```text
1. completed task 不重跑。
2. interrupted suite 从最后 completed task 后继续。
3. crash 时 status=running 的任务标记 abandoned，并重新运行。
4. 所有 resume 操作写 RunResumed 事件。
5. 最终 metrics 只基于 completed / failed / budget_exhausted 的明确定义集合。
```

Budget exhaustion：

```text
如果任务中途耗尽 token/time/tool budget，标记为 budget_exhausted。
主表中单独报告 budget_exhausted_rate。
默认不计入 resolved；是否计入 failed 需在 setup 中明示。
论文中必须报告：X% tasks hit budget limit。
```

### 13.6 阶段 5：Live / Recent Tasks

最后补跑污染风险更低的新任务。

目标：

```text
证明不是过拟合静态 benchmark
```

---

## 14. 与 Claude Code / Codex / OpenCode / OpenClaw 的比较策略

### 14.1 跨系统 first failure 统一定义

不同 agent 有不同内部循环，因此必须统一 first failure：

```text
first failure = 第一次 test execution 产生 non-zero exit code 或明确 failing signal。
```

具体：

```text
BAGEL:
  first failure = 第一次 sandbox test execution 的 failure signal
  recovery = attribution + revision 后最终通过

Reflexion:
  first failure = 第一个 reflection cycle 开始前的 test result

Best-of-N:
  first failure = 第一个 candidate patch 的 test result
  recovery = 后续 candidates 中至少一个通过

SWE-agent / OpenHands / other agents:
  first failure = 其过程中的第一次 test execution failure
```

所有 baseline 必须使用相同测试命令和 success checker。

### 14.2 直接比较

若可以实际运行：

```text
same task set
same model if configurable
same budget
same environment
same success checker
```

### 14.3 间接比较

若无法运行闭源系统：

```text
引用公开 leaderboard / public reports
明确说明不是同环境直接比较
只作为外部参考
```

### 14.4 我们真正要证明的 claim

不要写：

```text
BAGEL 全面超过 Claude Code / Codex。
```

应写：

```text
Under the same base model and budget, BAGEL's runtime scaffold improves recovery and cost-to-success over retry/reflection/multi-agent baselines.
```

如果官方 benchmark 排名也强，再单独展示。

---

## 15. 自动迭代优化循环详细流程

Codex 应按如下流程自动优化：

```text
1. Run selected benchmark subset.
2. Generate experiment report.
3. Identify weakest metric.
4. Cluster failed tasks.
5. Map clusters to suspected modules.
6. Propose minimal improvement patch.
7. Apply patch in branch.
8. Run unit + integration tests.
9. Run targeted benchmark subset.
10. Compare against previous result.
11. Accept if improvement passes guard.
12. Rollback if regression.
13. Repeat until convergence or budget exhausted.
```

### 15.1 自动优化停止条件

```text
no improvement for 3 consecutive iterations
or cost exceeds budget
or primary metric reaches target
or human review marks current bottleneck as theory-level
```

不要让 Codex 自动以“模型能力不足”为由停止优化。它必须生成报告，由人工确认。

### 15.2 ModelCapabilityLimitReport

当疑似模型能力上限主导失败时，Codex 只生成报告，不自动停止：

```text
ModelCapabilityLimitReport:
  suspected_tasks
  evidence from best_of_n
  evidence from repeated attempts
  entropy trend
  human review notes placeholder
  recommendation: switch base model / exclude from recovery metric / keep as hard task
```

人工决定是否停止该方向优化、切换模型或保留为 hard subset。

### 15.3 目标阈值示例

早期：

```text
E2E completion > 90% on toy tasks
Event replay success = 100%
```

中期：

```text
Recovery-after-first-failure improves over Reflexion by > 10% relative
Valid probe rate > 70%
Noisy probe rate < 20%
```

后期：

```text
Cost-to-success lower than Best-of-N
Resolved rate competitive with open-source agent baselines
```

---

## 16. 论文结果组织建议

论文实验部分建议结构：

```text
5. Experiments
  5.1 Setup
  5.2 Main Results on SWE-bench / Terminal-Bench
  5.3 Recovery Analysis
  5.4 Ablation Study
  5.5 Probe and Attribution Analysis
  5.6 Cost Efficiency vs Best-of-N
  5.7 Case Study: Tensor Broadcasting Mismatch
  5.8 Failure Analysis and Limitations
```

### 16.1 必须写的 Limitations

诚实承认：

```text
BAGEL 不适合无可执行反馈任务
BAGEL 在纯随机失败上不一定优于 Best-of-N
BAGEL 有 runtime overhead
异构审计成本较高，只适合高不确定或高影响任务
```

这会提高论文可信度。

---

## 17. 最终目标状态

BAGEL-Coder 最终实验状态应满足：

```text
1. 有 public benchmark 成绩。
2. 有同预算 baseline 对比。
3. 有完整消融。
4. 有机制验证 benchmark。
5. 有至少一个高质量 case study。
6. 有自动优化报告。
7. 有失败分析。
8. 有可复现 artifact。
```

---

## 18. 给 Codex 的最终执行指令

Codex 在工程完成后，应立即执行：

```text
Step 1: Build mechanism toy suite.
Step 2: Run BAGEL full and all core ablations.
Step 3: Generate first experiment report.
Step 4: Identify weakest module.
Step 5: Patch and rerun.
Step 6: Move to SWE-bench Verified small subset.
Step 7: Run baselines.
Step 8: Optimize only on Dev/Validation until recovery and cost metrics improve.
Step 9: Freeze code, config, prompt versions, and seed policy.
Step 10: Disable auto-optimization.
Step 11: Run final Test Set once under frozen setup.
Step 12: Export paper-ready tables with confidence intervals.
```

不要在没有实验反馈的情况下继续堆功能。

---

## 19. 最终原则

> **If BAGEL fails, do not guess. Attribute the failure of the attribution system itself.**

中文：

> **如果 BAGEL 失败，不要猜。要对 BAGEL 自己的失败进行归因。**

但还要补充一条更重要的实验伦理原则：

> **Do not optimize on the test set. Do not let automation hide benchmark overfitting.**

中文：

> **不要在测试集上优化。不要让自动化掩盖 benchmark 过拟合。**

这份文档的核心目的就是让 BAGEL-Coder 不只是被评测，而是能在 Dev/Validation 中持续自我诊断、自我修正，并在冻结配置后接受 Test Set 的一次性、可信、可复现检验。

