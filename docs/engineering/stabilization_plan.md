根据 2026-05-29 的工程汇报，BAGEL-Coder 当前已经不是原型，而是一个**核心运行时基本成型、理论对象高度落地、但论文级实验与顶级 CLI 产品化仍未闭环**的系统：现有 207 个源码文件、约 29,933 行源码、603 个测试全部通过，v2.1 smoke benchmark 中 `bagel_full` 为 6/6，明显强于 `single_pass`、`best_of_n` 和 `bagel_no_probe` 内部基线。 但真正用于 ICLR 的真实 LLM 大规模实验尚未产生，Phase 2 与 SWE-bench Pilot 目录仍为空，报告中也明确指出“论文所需的核心消融实验数据尚未产生”。

下面给出最终工程方案。它分成两条主线：**A. 理论实验与 ICLR 论文闭环**，**B. CLI/TUI Coding Agent 产品闭环**。这不是继续扩理论，而是把理论、实验、工程和产品全部压到可验收状态。

---

# 0. 最终总目标

BAGEL-Coder 的最终形态不是“又一个 coding agent”，而是：

> **一个以 belief-level attribution 为核心恢复原语、能在百万行代码库中自主审查—定位—修复—验证—交付，并能跨超长时间任务保持目标一致性的 CLI/TUI coding runtime。**

论文目标和产品目标要明确分离：

**论文目标：**

证明 BAGEL 的核心理论主张成立：

1. 长程 coding agent 的失败大量来自 persistent faulty belief；
2. 记录、证伪、归因并修正 belief，比盲目 retry / reflection / Best-of-N 更有效；
3. BAGEL 的收益不是来自“更多 token”或“更强 prompt”，而是来自 FIG + belief attribution + probe + safe revision 的结构性机制；
4. 这些机制在 attribution accuracy、repair success、cost-to-success、regression control 上有统计显著优势。

**产品目标：**

在同模型、同预算、同权限、同 benchmark 条件下，让 BAGEL-Coder 在 terminal coding agent 维度上超过 Claude Code、Codex CLI、OpenHands、SWE-agent、mini-SWE-agent、Aider/Cline 类系统。Codex CLI 官方定义为能在终端本地运行、读取/修改/运行代码的 coding agent；Claude Code 官方定义为能读取代码库、跨文件修改、运行测试并提交代码的 agentic coding system。([OpenAI 开发者][1]) ([Anthropic][2]) 所以 BAGEL 的竞争对象不是普通补全工具，而是完整 autonomous coding runtime。

---

# 1. 不可动摇的最终工程原则

## 1.1 以后不再改理论主干

理论已经冻结为：

```text
Problem: long-horizon agent recovery as falsifiable belief-level credit assignment
Representation: FIG + Dual Ledger + BNF
Runtime: evidence-mediated attribution + proxy intervention + safe revision + bounded termination
Evaluation: attribution / revision / repair 三层验证
```

不再新增理论机制。未来所有变化只允许发生在：

```text
thresholds
profiles
probe templates
bridge weights
routing policies
prompt templates
benchmark composition
UI layout
provider integration
```

也就是说，后续是**实验标定与工程强化**，不是理论重写。

## 1.2 产品优势不能只押 SWE-bench

SWE-bench 仍然必须跑。官方 SWE-bench 包含 Verified、Lite、Full、Multilingual、Multimodal 等分支，官方说明每个条目报告 `% Resolved`，并注明 Full 为 2294 个实例、Verified 为 500 个实例、Lite/Multilingual 为 300 个实例、Multimodal 为 517 个实例。([SWE-bench][3])

但 BAGEL 的最大优势不在单步 bugfix，而在：

```text
persistent belief error
delayed feedback
large-repo dependency reasoning
safe local recovery
long-horizon autonomous product execution
```

所以最终 benchmark 必须覆盖三类：

1. **标准公开榜单**：证明基础能力；
2. **belief attribution diagnostic benchmark**：证明理论机制；
3. **million-line / long-horizon product benchmark**：证明 BAGEL 独有行业价值。

Terminal-Bench 2.0 也必须纳入，因为它考察真实终端环境中的端到端任务；官方 leaderboard 说明结果由 Terminal-Bench 团队成员运行并验证。([Terminal-Bench][4]) 当前公开榜单中 Codex CLI 与 Claude Code 都有明确条目，因此 BAGEL 要进入这个对比维度，而不是只做内部 demo。([Terminal-Bench][4])

## 1.3 “超过 Claude Code / Codex”必须定义为 scaffold 胜利

不要声称 BAGEL 模型能力更强。正确表述是：

> **在相同底座模型、相同预算、相同权限、相同 benchmark 的条件下，BAGEL scaffold 的 recovery runtime 使 agent 更可靠、更省成本、更能完成长程任务。**

这要求实验分两类：

```text
Model-fixed comparison:
  same model + different scaffold
  BAGEL vs single_pass / best_of_n / ReAct / Reflexion / SWE-agent-style / OpenHands-style

Product comparison:
  official Claude Code / Codex CLI / Gemini CLI / OpenHands / SWE-agent
  run as shipped, with disclosed model, budget, permission and version
```

第一类证明论文机制，第二类证明产品竞争力。两者不能混淆。

---

# 2. 当前工程状态的精确裁决

## 2.1 已经足够强的部分

以下模块已经接近可用，不应大改：

```text
BagelRuntime 主循环
BeliefCommit / ActionProposal / Feedback capture
Belief Identity bootstrap
Shadow Fingerprint Graph
ExtractNecessity
Evidence Matrix
Programmatic Arbiter
Probe Engine
Safe Revision
Lazy stale marking + shadow worktree
ModelGateway 基础能力
PromptCompiler
CLI 主入口
REPL
Permission system
Security tool policy
Evaluation baseline skeleton
Statistics module
```

工程报告显示 CLI 命令集已经完整覆盖 `run-task`、`run-suite`、`run-benchmark`、`replay`、`inspect-run`、`inspect-graph`、`export-report`、`compare`、`doctor`、`history`、`create` 等命令，REPL 也已具备多轮对话、30+ slash 命令、权限模式、stash-based undo、heartbeat、graceful shutdown 和 Genesis 集成。

## 2.2 必须补齐的硬缺口

这些不是“优化项”，而是最终收敛前必须修复的阻断项：

```text
1. 真实大规模实验未运行
2. wasted_retry_ratio 永远为 0
3. patch_correctness 只检查 patch 非空
4. environment_error feedback shift 测试失败
5. Counterfactual Priming 模板存在但未接入 repair prompt
6. noise_disturbance lifecycle 未进入 runtime
7. graph condensation 未实现
8. ModelRouter 未接入 runtime
9. Optimizer PatchExecutor 只写 plan，不实际 patch
10. DockerSandbox 只是 LocalSandbox 包装，不是真 Docker isolation
11. TUI 仍是骨架级
12. EventStore 缺索引、UPSERT、migration、vacuum
13. FIGStore 无 remove / compaction，selective_slice 不携带边
14. Terminal-Bench / WebArena adapter 仍是骨架级
```

这些缺口在工程报告中已经被明确记录：Counterfactual Priming 仅 30% 对齐、`noise_disturbance` 只有 10%、图压缩为 0%、ModelRouter 为 0%、Optimizer 闭环仅 20%。 TUI 当前也被评为“骨架级”，虽然已有 Textual App、ChatScreen、SessionScreen 和若干 widget，但还不是 Claude Code / Codex 级别的交互产品。

---

# 3. 最终交付包结构

整个项目最终交付分成 6 个包：

```text
Package A: Research Experiment Engine
Package B: BAGEL Runtime Core
Package C: Million-line Repo Intelligence Engine
Package D: Genesis Long-Horizon Autonomy Engine
Package E: CLI/TUI Product Shell
Package F: Reproducibility + Leaderboard Submission Kit
```

每个包都有硬验收标准。

---

# 4. Package A：理论实验与 ICLR 闭环

## 4.1 论文主线压缩

论文只讲三件事：

```text
1. Problem:
   failed coding agents need belief-level credit assignment, not blind retry.

2. Representation:
   FIG records falsifiable beliefs, actions, artifacts, probes, feedback.

3. Runtime:
   executable evidence attributes faulty beliefs, probes resolve uncertainty,
   safe revision reuses correct prefix and avoids regression.
```

不要把所有工程机制都塞进贡献列表。早期理论文档已经明确建议贡献收敛为 Problem Formulation、Representation、Recovery Runtime 三项。 专家意见也明确指出，ICLR 叙事要避免机制过多，应把 SCM、BNF、ExtractNecessity、Condensation 放入方法细节或 appendix，不要抢主线。

最终论文标题建议：

```text
BAGEL: Falsifiable Belief Attribution for Self-Correcting Coding Agents
```

或：

```text
From Failed Actions to Faulty Beliefs:
Evidence-Mediated Recovery for Coding Agents
```

## 4.2 实验必须回答的 7 个审稿问题

ICLR 最严审稿人会问：

```text
Q1. BAGEL 是否真的能找到 faulty belief，而不只是修好代码？
Q2. BAGEL 的收益是否来自更多 token / 更多尝试？
Q3. BAGEL 是否只在你们定制任务上有效？
Q4. BAGEL 是否比 Best-of-N + verifier 更省成本？
Q5. BAGEL 是否能降低 regression？
Q6. BAGEL 是否能处理 delayed feedback / flaky probe / long horizon？
Q7. BAGEL 的 FIG overhead 是否抵消收益？
```

所以实验分成七层。

---

## 4.3 实验层 E1：Attribution Diagnostic Benchmark

目标：证明 BAGEL 能正确定位 faulty belief。

数据集：

```text
Tier A: Synthetic Diagnostic
  100 deterministic tasks
  每个任务 1 个 known faulty belief + N-1 个 innocent beliefs
  类型：index、shape、dtype、API contract、config、state、concurrency、boundary condition

Tier B: Prompt-Injected False Assumption
  100 tasks
  在 prompt 中植入错误结构假设
  测试 BeliefCommit 是否捕获隐式假设，以及后续是否归因正确

Tier C: JSON Replay Replacement
  50 traces
  在 ledger 中替换 belief
  只用于 robustness，不作为核心因果证明

Tier D: Negative Control
  100 non-belief-dominated failures
  包括 missing import、syntax typo、one-step local edit、no local revisability、global architecture mismatch
```

v2.1 已经明确要求 negative-control benchmark，因为只测 persistent belief error 会被质疑为给 BAGEL 定制任务。 也已有专家建议用 Synthetic、Prompt Injection、JSON Replay 三层 attribution benchmark，并报告 Top-1、Precision@k、Recall@k、Mean Faulty Rank、False Attribution Rate。

指标：

```text
Attribution Top-1 Hit
Precision@1 / @3 / @5
Recall@3 / @5
Mean Faulty Rank
False Attribution Rate@k
Attribution entropy reduction
Evidence diversity
Probe validity
Low-fidelity intervention rejection rate
```

验收门槛：

```text
Synthetic:
  Top-1 Hit >= 95%
  Recall@3 >= 99%
  False Attribution Rate@3 <= 10%

Prompt Injection:
  Belief capture rate >= 80%
  Attribution Top-1 >= 70%
  Recall@3 >= 90%

JSON Replay:
  Graph recovery success >= 90%
  Pollution containment >= 95%

Negative Control:
  BAGEL 不应显著优于 simple retry
  FIG overhead 必须低于收益
```

这里的关键是：**Negative Control 不是为了赢，而是为了证明边界诚实**。

---

## 4.4 实验层 E2：Revision Diagnostic Benchmark

目标：区分“归因正确”和“修复成功”。

必须实现三层指标：

```text
Attribution Success:
  找到正确 faulty belief

Revision Success:
  生成合理 revised belief / action plan

Repair Success:
  最终 patch 通过测试
```

这个分层非常重要，因为可能出现“BAGEL 找到了正确 belief，但底层模型写不出正确 patch”的情况。如果只看 resolved_rate，会错误否定 attribution 机制。专家意见也明确建议在理论和实验中区分 Attribution / Revision / Repair 三层成功指标。

新增指标：

```text
valid_revision_rate
fidelity_pass_rate
Improve-positive-rate
revision_regression_rate
repair_attempts_per_success
model_capability_suspected_rate
```

验收门槛：

```text
Valid Revision Rate >= 80%
Fidelity Pass Rate >= 85%
Improve-positive-rate >= 65%
Regression introduction <= baseline retry
```

---

## 4.5 实验层 E3：Mechanism Ablation Matrix

必须跑以下 ablation：

```text
bagel_full
bagel_no_belief_precommit
bagel_no_fig
bagel_no_probe
bagel_no_safe_revision
bagel_no_delayed_bridge
bagel_no_omitted_belief
bagel_no_counterfactual_priming
bagel_no_adversarial_auditor
bagel_linear_evidence
bagel_random_probe
bagel_no_condensation
bagel_no_lazy_evaluation
bagel_direct_local_retry
bagel_best_of_n_same_budget
```

特别注意：`direct_local_retry` 必须作为强 baseline。早期专家已经指出，若不对比“无归因的直接局部 retry”，无法证明 belief-level attribution 的增量价值。

每个 ablation 必须报告：

```text
resolved_rate
recovery_after_first_failure
cost_to_success_tokens
cost_to_success_wall_time
LLM_calls_to_success
tool_calls_to_success
regression_breakage_rate
wasted_retry_ratio
valid_probe_rate
attribution_top1_hit
fig_overhead_ratio
```

统计方法：

```text
Paired McNemar test for solve/fail
Bootstrap 95% CI for cost and continuous metrics
Holm-Bonferroni correction across ablations
Effect size: Cohen's d / paired win-rate
Per-task paired win/loss/tie table
```

你们已有 bootstrap CI、McNemar、Cohen’s d、power analysis、Holm-Bonferroni 等统计模块，所以这里重点不是新增统计理论，而是把它们接入真实实验报告。

---

## 4.6 实验层 E4：Standard Coding Benchmarks

必须跑：

```text
SWE-bench Lite
SWE-bench Verified
SWE-bench Full sample
SWE-bench Multilingual
SWE-bench Multimodal
Terminal-Bench 2.0
DevBench
RealBench
```

SWE-bench Verified 是标准，但不能只跑 Verified，因为污染和过拟合风险越来越高。官方页面已经支持不同分支与 `% Resolved` 指标，所以 BAGEL 应该至少报告 Verified、Lite、Full sample、Multilingual、Multimodal。([SWE-bench][3])

Terminal-Bench 2.0 是必跑，因为它更接近真实终端工作流；官方 leaderboard 当前显示 Codex CLI、Claude Code 等都有结果，且榜单说明由 Terminal-Bench 团队运行并验证。([Terminal-Bench][4]) BAGEL 需要提交到官方或完全复现官方 harness。

对外主表：

```text
Benchmark | Agent | Model | Budget | Resolved | Cost | Wall-clock | Regressions | Human actions
```

内部机制表：

```text
Benchmark | Attribution@3 | Valid Probe Rate | Safe Revision Pass | FIG Overhead | Wasted Retry Ratio
```

---

## 4.7 实验层 E5：Same-Model Scaffold Benchmark

这是证明超过 Claude Code / Codex 逻辑的核心。

对比方式：

```text
same_model:
  GPT / Claude / open-weight model 固定

same_budget:
  identical max tokens
  identical max wall-clock
  identical max tool calls
  identical max test runs

same_permissions:
  read/write/network/command policy 相同

same_environment:
  same docker image
  same repo snapshot
  same tests
  same hidden evaluation
```

比较对象：

```text
BAGEL full
BAGEL no-belief
Codex-like sandbox-and-retry scaffold
Claude-like plan-act-test scaffold
OpenHands-style agent loop
SWE-agent-style loop
Aider-style edit loop
Best-of-N + same verifier
```

产品级比较再单独跑：

```text
Claude Code as shipped
Codex CLI as shipped
Gemini CLI as shipped
OpenHands
SWE-agent / mini-SWE-agent
Aider
Cline / Roo-style
```

但产品级比较不能用于证明理论机制，因为底层模型、隐藏策略和权限不同。它只用于市场定位。

---

## 4.8 实验层 E6：Million-Line Codebase Benchmark

这是你们的第一大产品护城河。

构建 `MegaRepoBench`：

```text
Repo class A:
  1M+ LOC Python / JS / Go / Java / mixed monorepos

Repo class B:
  500k-1M LOC medium-large repos

Repo class C:
  synthetic monorepo generated from real package structures
```

任务类型：

```text
1. full autonomous audit
2. seeded bug discovery
3. dependency-sensitive bug repair
4. public API compatibility preservation
5. security-sensitive review
6. performance regression localization
7. stale config / migration / schema issue
8. cross-module refactor
9. test impact selection
10. CI failure triage
```

核心指标：

```text
audit_coverage_by_module
seeded_bug_recall
false_positive_rate
patch_landing_rate
review_precision
test_selection_recall
repo_index_build_time
incremental_index_latency
symbol_query_p95_latency
cost_per_kloc_reviewed
human_interventions_per_100kloc
```

验收门槛：

```text
1M LOC index:
  initial index succeeds without OOM
  incremental update succeeds after local edit
  repo map query p95 < 2s
  relevant symbol recall@20 >= 90%

Autonomous audit:
  seeded bug recall@50 >= 80%
  false positive rate <= 25%
  no destructive command without approval
  all findings have evidence anchors
```

BAGEL 的核心差异是：**大型代码库中，不应把所有文件塞进上下文，而应把 artifact anchors 作为 belief attribution 的证据锚点。** 这也回应了“BAGEL 是否只是 fault localization 套壳”的审稿风险：传统 fault localization 输出代码位置，BAGEL 输出导致错误行动的 belief；代码 artifact 只是证据锚点，不是最终归因对象。

---

## 4.9 实验层 E7：Vision-to-Product Long-Horizon Benchmark

这是你们的第二大产品护城河。

构建 `GenesisBench`：

```text
20 product-building tasks
```

任务示例：

```text
1. 从自然语言愿景构建一个小型 SaaS 产品
2. 增加 auth + billing + dashboard + API + tests
3. 将旧 CLI 改造成 TUI + plugin system
4. 从 issue list 自动规划一个 release
5. 从 design doc 生成完整 backend + frontend + CI
6. 执行跨模块架构迁移
7. 完成一个真实 repo 的 feature request + tests + docs
8. 迁移数据库 schema 并保持 backward compatibility
9. 自动修复 CI + lint + typecheck + docs drift
10. 从 bug reports 聚类、定位、修复、发 PR
```

每个任务必须有：

```text
initial product vision
acceptance spec
hidden functional tests
visible integration tests
security checks
documentation requirements
usability checks
budget cap
human intervention cap
```

指标：

```text
vision_completion_rate
spec_satisfaction
hidden_test_pass_rate
multi-session_resume_success
task_graph_completion
requirement_drift_rate
self_correction_count
rollback_count
cost_to_product
human_interventions
final_code_quality_score
```

验收门槛：

```text
Small product tasks:
  hidden tests pass >= 70%
  spec satisfaction >= 80%
  human interventions <= 3

Medium product tasks:
  hidden tests pass >= 50%
  successful resume after context compaction >= 90%
  no critical security violation

Long-horizon:
  task graph remains consistent after >= 100 tool/action steps
  no mission drift without explicit user amendment
```

---

# 5. Package B：BAGEL Runtime Core 收敛任务

下面是 coding agent 可以直接执行的任务清单。

## B0：修复当前指标与测试硬 bug

```text
B0.1 Fix noisy feedback shift
  问题：environment_error feedback shift 返回 1.0 而不是 0.0
  修改：estimate_interventional_feedback_shift 对 environment_error / timeout / insufficient_signal 返回 0 或 q(Y)=0
  验收：test_noisy_feedback_damps_feedback_shift 通过

B0.2 Implement wasted_retry_ratio
  定义：
    wasted_retry = retry action that neither reduces failing tests nor changes attribution entropy
    wasted_retry_ratio = wasted_retry_count / total_retry_count
  验收：
    unit test: pure repeated failing repair increments wasted_retry
    integration: metrics report nonzero when repeated useless retries occur

B0.3 Replace patch_correctness
  当前：bool(final_patch.strip())
  新定义：
    patch applies cleanly
    target tests pass
    regression tests pass
    hidden/eval tests pass when available
    no forbidden files changed
    diff size within profile or justified
  验收：
    empty patch false
    syntax-only patch false if tests fail
    passing patch true
    hidden regression false

B0.4 Wire noise_disturbance lifecycle
  当 attribution evidence insufficient 或 probe family non-decidable：
    mark belief = noise_disturbance 或 survived/challenged
  验收：
    no unresolved failed probe directly promotes faulty belief
```

## B1：接入 Counterfactual Priming

当前模板存在但 repair prompt 未接入，这是理论与实现之间的关键断点。

```text
B1.1 Add ProxyInterventionContract to propose_repair_action prompt
  include:
    target belief
    mutated belief
    frozen context
    allowed change scope
    diff budget
    preservation checks
    target tests
    unrelated tests

B1.2 Enforce fidelity checks after generation
  compute:
    unrelated_diff_rate
    frozen_context_violation
    action_scope_excess
    unrelated_test_regression
    style/API drift
  if fidelity < threshold:
    mark low_fidelity_counterfactual
    do not enter high-confidence attribution

B1.3 Add control arm mode
  run no-belief-change regeneration on sample tasks
  estimate prompt drift baseline
```

验收：

```text
counterfactual repair prompt contains contract
low fidelity mutation cannot trigger hard attribution
control arm reported in metrics
```

## B2：FIGStore 完整化

```text
B2.1 selective_slice must preserve edges
  当前：切片不带边
  修改：include all typed edges among selected nodes + boundary stubs
  验收：downstream traversal in slice works

B2.2 Add remove/retire/compact operations
  remove_node forbidden for event history
  active graph supports retire_node / hide_condensed / expand_condensed
  event store remains immutable

B2.3 TypeAdapter caching
  cache Pydantic TypeAdapter statically

B2.4 Implement affected_subgraph or delete dead code
  if retained:
    use in SafeRevision and TUI graph view

B2.5 Implement Conservative Condensation
  condense survived/noise/retired subgraphs
  keep artifact->belief index
  support expansion triggers
```

验收：

```text
long run with 1000 actions:
  active graph size bounded by frontier policy
  event replay reconstructs full graph
  delayed bridge can expand condensed node
```

## B3：EventStore 生产化

```text
B3.1 Add SQLite indexes
  events(run_id, timestamp)
  nodes(run_id, node_id)
  edges(run_id, src, dst, type)
  snapshots(run_id, version)

B3.2 Change persist_node to UPSERT
  avoid IntegrityError on repeated materialization

B3.3 Add schema_version + migrations
  migration table
  forward-only migration scripts

B3.4 Add vacuum/compaction command
  bagel db vacuum
  bagel db stats

B3.5 Add integrity checker
  event count
  orphan nodes
  dangling edges
  snapshot consistency
```

验收：

```text
replay 10k events < target latency
no duplicate-node crash
migration from old DB succeeds
```

## B4：ModelRouter 接入 runtime

```text
B4.1 Define role-based routing
  Executor:
    fast / cheap model for local edits
  Auditor:
    high-reasoning model
  Adversarial Auditor:
    different provider/model if available
  Probe generator:
    deterministic small model or symbolic
  Summarizer:
    cheap long-context model
  Reviewer:
    strongest model

B4.2 Add routing policies
  cost_min
  quality_max
  latency_min
  adversarial_diversity
  budget_aware
  fallback_on_schema_failure

B4.3 Runtime integration
  replace fixed role config with router
  log selected model and rationale
```

验收：

```text
routing decision appears in ledger
budget guard can downgrade model
schema failures trigger fallback
same experiment can pin exact model for reproducibility
```

## B5：Lazy Evaluation Hierarchy 落地

目标是把 `gamma_FIG` 压住，避免 FIG 维护成本超过收益。专家意见已指出 FIG overhead 是理论防线，也是最危险的成本口。

实现层级：

```text
Tier 0 Passive Ledger:
  always on
  no LLM
  record action/feedback/artifact fingerprints

Tier 1 Structural Validation:
  deterministic
  BNF check, valid_while, fingerprint

Tier 2 Local Attribution:
  only on failure or significant feedback shift
  no multi-auditor unless uncertainty high

Tier 3 High-Conflict Audit:
  adversarial auditor + tie-breaker probe
  triggered by entropy/conflict threshold

Tier 4 Expensive Recovery:
  broader retry, expanded revision, large context, multiple rollouts
```

验收：

```text
successful first-pass task:
  no expensive attribution
  FIG overhead below configured cap

failed task:
  attribution tier escalates only when needed

report:
  gamma_FIG by phase
  tier activation count
```

---

# 6. Package C：Million-Line Repo Intelligence Engine

当前 repo 模块和 Shadow Graph 已有基础，但百万行代码库能力需要专门工程化。

## C1：RepoBrain 多层索引

实现：

```text
Layer 1: File inventory
  path, language, size, hash, ownership hints

Layer 2: Symbol index
  tree-sitter / AST / LSP
  function/class/method/import/export

Layer 3: Dependency graph
  import graph
  call graph approximation
  package graph
  config dependency graph

Layer 4: Test impact map
  test -> files/symbols
  coverage if available
  historical failure map

Layer 5: Semantic retrieval
  embeddings for docstrings, comments, issues, README, API docs
  hybrid BM25 + vector + symbol search

Layer 6: Artifact risk map
  criticality, blast radius, churn, test coverage, security sensitivity
```

命令：

```text
bagel index build
bagel index update
bagel index query
bagel repo map
bagel repo impact <file_or_symbol>
bagel repo explain <symbol>
```

验收：

```text
1M LOC repo:
  index build completes
  incremental update after file edit works
  symbol query recall@20 >= 90%
  import graph available
  test impact map available for covered languages
```

## C2：Large-Repo Context Planner

不要把百万行 repo 交给模型。要让 Context Planner 做最小充分上下文。

```text
Input:
  task
  current failure
  candidate belief
  repo index
  token budget

Output:
  context bundle:
    relevant files
    relevant symbols
    compressed module summaries
    failing tests
    dependency slice
    constraints
    excluded files
```

策略：

```text
1. Start from failure units / stack trace / target symbols
2. Expand by dependency graph up to radius R
3. Add tests by impact map
4. Add API contracts and config
5. Add only summaries for high-degree hub modules
6. Reserve budget for current diff and evidence
```

验收：

```text
context bundle includes GT target in >=95% diagnostic tasks
average context size bounded
large hub modules summarized, not dumped
```

## C3：Autonomous Audit Mode

命令：

```text
bagel audit --scope repo --budget X --mode safe
bagel audit --scope module:path --seeded-eval
bagel audit --security
bagel audit --performance
bagel audit --migration
```

输出必须是 evidence-backed findings：

```json
{
  "finding_id": "...",
  "severity": "low|medium|high|critical",
  "belief": "...",
  "artifact_anchors": [],
  "evidence": [],
  "probe": [],
  "suggested_patch": "...",
  "confidence": 0.0,
  "risk": 0.0
}
```

规则：

```text
no evidence anchor -> no finding
no executable check -> max confidence capped
high severity -> requires independent verification
```

验收：

```text
seeded vulnerability / seeded bug benchmark:
  recall@50 >= 80%
  false positive <= 25%
  all high severity findings have anchors and reproduction
```

---

# 7. Package D：Genesis Long-Horizon Autonomy Engine

当前 `bagel/genesis/` 是最大模块之一，说明你们已经押注长程自治。 现在要把它变成真正的 “vision to product” engine。

## D1：Mission Plan Document

每个长程任务生成并维护：

```text
Mission:
  vision
  non-goals
  constraints
  success criteria
  user acceptance tests

Architecture:
  modules
  data model
  APIs
  UI flows
  security assumptions

Task DAG:
  milestones
  subtasks
  dependencies
  owners/agents
  status
  rollback points

Quality Gates:
  unit tests
  integration tests
  e2e tests
  lint/typecheck
  security scan
  docs
  performance budget

Belief Ledger:
  major design assumptions
  risk beliefs
  invalidation conditions
```

命令：

```text
bagel create "product vision"
bagel genesis plan
bagel genesis run
bagel genesis status
bagel genesis review
bagel genesis amend
bagel genesis resume
bagel genesis ship
```

## D2：Anti-Drift Protocol

长程任务最大问题不是不会写代码，而是会偏离愿景。

每个 action 前后检查：

```text
requirement_alignment
architecture_alignment
test_alignment
diff_scope
unplanned_feature_drift
user_constraint_violation
```

如果 drift：

```text
pause
record drift belief
ask for amendment only if required
otherwise rollback local branch
```

验收：

```text
100+ action task:
  mission spec remains unchanged unless explicit amend
  no silent requirement deletion
  no untracked architecture rewrite
```

## D3：Autonomous Product Loop

标准循环：

```text
1. parse vision
2. write acceptance spec
3. generate architecture
4. create task DAG
5. implement slice
6. run tests
7. attribute failures
8. revise belief/action
9. update docs
10. self-review
11. produce release report
```

每个 milestone 必须有：

```text
artifact
tests
evidence
diff
known risks
next actions
```

---

# 8. Package E：CLI/TUI 产品闭环

## E1：CLI 必须成为第一等产品

当前 CLI 命令已经很完整，重点不是再加命令，而是统一体验。

最终 CLI 信息架构：

```text
bagel chat
bagel run
bagel review
bagel audit
bagel repair
bagel benchmark
bagel genesis
bagel repo
bagel index
bagel eval
bagel replay
bagel doctor
bagel config
```

每个命令统一支持：

```text
--model
--budget
--mode plan|build|auto|bypass
--sandbox local|docker|remote
--json
--run-id
--resume
--dry-run
--profile safe|balanced|performance
```

验收：

```text
all commands have --help
all commands support machine-readable JSON where relevant
all modifying commands respect permission mode
all long-running commands support resume/cancel
```

## E2：TUI 从骨架升级为 Mission Control

当前 TUI 只有基础结构和 widgets。 最终 TUI 要成为 BAGEL 的关键差异点，而不是聊天窗口。

必须实现 8 个 screen：

```text
1. Chat Screen
  user-agent interaction
  streaming messages
  tool call bubbles

2. Plan Screen
  mission plan
  task DAG
  milestone status
  amendments

3. Graph Screen
  FIG slice
  belief/action/feedback/probe nodes
  evidence edges
  stale/challenged/attributed states

4. Diff Screen
  current patch
  staged patches
  patch risk
  affected tests

5. Test Screen
  test runs
  failing tests
  probe runs
  flakiness
  coverage

6. Evidence Screen
  evidence matrix
  candidate beliefs
  attribution rank
  probe validity

7. Cost Screen
  token spend
  wall-clock
  model routing
  gamma_FIG
  budget remaining

8. Review / Ship Screen
  final summary
  unresolved risks
  generated PR text
  release checklist
```

交互能力：

```text
keyboard-first
command palette
clickable belief -> evidence -> diff -> test chain
cancel running action
approve/deny tool call
switch mode
resume old run
open replay at any step
```

验收：

```text
TUI can run full task without leaving interface
TUI can inspect attribution decision
TUI can replay a failed run
TUI can approve safe revision
TUI can produce PR summary
```

## E3：Codex / Claude 对齐功能清单

为了超过 Codex CLI / Claude Code，不能只在理论上强。功能面要至少对齐：

Codex CLI 官方能力包括本地终端运行、读取/修改/运行代码、交互 TUI、模型切换、subagents、web search、cloud tasks、MCP、approval modes 等。([OpenAI 开发者][1]) Claude Code 官方强调读取代码库、跨文件修改、运行测试、处理 CI failure、提交代码，并具备权限控制。([Anthropic][2])

BAGEL 最终必须具备：

```text
Interactive terminal UI
Repo-wide code understanding
Multi-file editing
Test execution and retry
CI failure repair
Git workflow
Plan mode
Approval modes
Subagents
MCP integration
Session resume
Context compaction
Code review
Security audit
Cost accounting
Replay
Benchmark mode
```

差异化必须是：

```text
Belief graph
Evidence matrix
Probe-driven attribution
Safe revision
Million-line audit
Long-horizon Genesis
```

---

# 9. Package F：Sandbox / Security / Enterprise Hardening

## F1：Real DockerSandbox

当前 DockerSandbox 只是 LocalSandbox 包装，且没有 argv-style docker execution、`--network=none`、CPU/memory/pids limit。 这是产品级和 benchmark 级都不能接受的。

实现：

```text
DockerSandbox:
  docker run with argv list, no shell
  --network=none by default
  --cpus
  --memory
  --pids-limit
  readonly mounts for repo baseline
  writable workdir overlay
  tmpfs for temp
  env whitelist
  secret redaction
  timeout SIGTERM -> SIGKILL
  output cap
  artifact export
```

模式：

```text
safe:
  no network
  no host mounts except workspace overlay

balanced:
  package install allowed through controlled proxy/cache

benchmark:
  exact benchmark docker image

trusted:
  user-approved network and commands
```

验收：

```text
malicious command cannot access home directory
network blocked in safe mode
resource limits enforced
C-extension socket bypass tested
all commands logged
```

## F2：Policy Engine 扩展

当前 Tool Policy 已有链式命令分割、Python `-c` 检测、声明式配置。 下一步：

```text
AST shell parser where possible
command risk classification
policy explain
enterprise policy inheritance
per-repo policy
per-task policy
approval reason log
```

验收：

```text
dangerous command blocked with explanation
approved dangerous command logged
policy tests cover shell injection
```

---

# 10. Optimizer 闭环

当前 Optimizer 框架存在，但 PatchExecutor 只写 plan，不实际执行 patch。 必须让它闭环。

## O1：PatchExecutor 真执行

```text
Input:
  repair plan
  target files
  allowed scope
  expected tests

Steps:
  create branch / shadow worktree
  apply patch
  run format/lint
  run targeted tests
  run regression tests
  compute diff risk
  commit or rollback
```

验收：

```text
valid patch applied
invalid patch rolled back
diff summary recorded
tests recorded
```

## O2：Improvement Planner

```text
cluster failures
map to beliefs
choose next repair
avoid repeated failed mutation
retire belief after R_max
escalate model/router if capability suspected
```

## O3：Regression Guard

```text
test impact selection
API contract check
backward compatibility check
snapshot comparison
hidden negative tests if available
```

---

# 11. 最终 Benchmark Runner 规范

## 11.1 Run Manifest

每一次实验必须生成：

```yaml
run_id:
git_commit:
bagel_version:
model_provider:
model_name:
model_temperature:
seed:
benchmark:
task_id:
agent_kind:
budget:
permission_profile:
sandbox:
docker_image:
start_time:
end_time:
success:
patch_hash:
event_store_path:
fig_snapshot_path:
cost:
```

## 11.2 Reproducibility

必须支持：

```text
bagel replay <run_id>
bagel inspect-run <run_id>
bagel inspect-graph <run_id>
bagel export-jsonl <run_id>
bagel export-report <run_id>
bagel compare <suite_id>
```

这些命令已有基础，最终要让它们成为论文 artifact 的核心入口。

## 11.3 Public Artifact

论文提交时必须准备：

```text
Docker images
benchmark configs
run manifests
raw event logs
patches
statistical scripts
ablation table generator
case study viewer
replay instructions
```

ICLR 审稿人不应只能看表格，而要能复现一个完整 BAGEL run。

---

# 12. 论文级 Case Studies

必须做 6 个高质量 case study，每个带 FIG 可视化、belief attribution、probe、safe revision、patch、测试结果。

```text
Case 1: Wrong API assumption
  belief -> action -> failure -> probe -> revised belief -> patch

Case 2: Shape/dtype bug
  ExtractNecessity + probe mutator 展示价值

Case 3: Delayed feedback
  early config belief, late integration failure, bridge attribution

Case 4: Non-decidable probe
  flaky/timeout, degradation policy prevents false attribution

Case 5: Large repo audit
  million-line repo, evidence anchored finding, safe patch

Case 6: Vision-to-product
  multi-session Genesis task, requirements preserved, final product delivered
```

每个 case study 输出：

```text
initial faulty belief
supporting action
feedback
candidate beliefs
evidence matrix
probe
attribution decision
repair plan
safe revision check
final patch
test results
cost comparison vs baseline
```

---

# 13. 最终验收门槛

## 13.1 Research Gate

```text
R-Gate-1:
  All diagnostic attribution benchmarks implemented and passing.

R-Gate-2:
  Main ablation matrix complete with statistical significance.

R-Gate-3:
  SWE-bench Lite + Verified pilot complete.

R-Gate-4:
  Terminal-Bench 2.0 run complete or official submission prepared.

R-Gate-5:
  cost-to-success report includes gamma_FIG and same-budget Best-of-N.

R-Gate-6:
  no single metric claim depends only on BAGEL-internal metric.

R-Gate-7:
  at least 6 case studies with replayable event logs.
```

## 13.2 Product Gate

```text
P-Gate-1:
  Real DockerSandbox enabled by default for benchmark and auto mode.

P-Gate-2:
  TUI supports complete task lifecycle.

P-Gate-3:
  RepoBrain handles 1M LOC repo.

P-Gate-4:
  Genesis can complete multi-milestone product task with resume.

P-Gate-5:
  ModelRouter active and logged.

P-Gate-6:
  Optimizer applies and verifies patches, not just plans.

P-Gate-7:
  all destructive actions require policy approval or safe sandbox.

P-Gate-8:
  replay works for every shipped benchmark result.
```

---

# 14. 直接交给 Coding Agent 的执行顺序

## Stage 0：冻结与防回归

```text
0.1 Create branch: hardening/final-convergence
0.2 Add CI matrix:
    unit
    integration
    sandbox
    benchmark-smoke
    replay
    db-migration
0.3 Add release profile configs:
    research
    product-safe
    product-performance
0.4 Add regression lock:
    all existing 603 tests must pass
    add tests for every bug fixed below
```

## Stage 1：修复阻断 bug

```text
1.1 Fix environment_error feedback shift
1.2 Implement wasted_retry_ratio
1.3 Replace patch_correctness
1.4 Wire Counterfactual Priming into repair prompt
1.5 Wire noise_disturbance lifecycle
1.6 Add fidelity checks
1.7 Add model_capability_suspected exit condition
```

## Stage 2：图与数据库硬化

```text
2.1 FIG selective_slice carries edges
2.2 Add retire / condense / expand APIs
2.3 Implement conservative condensation
2.4 EventStore indexes
2.5 EventStore UPSERT
2.6 Migration system
2.7 DB integrity checker
```

## Stage 3：真实 sandbox

```text
3.1 Implement DockerSandbox with real docker exec
3.2 Add network/resource/mount isolation
3.3 Add benchmark image mode
3.4 Add malicious command tests
3.5 Add artifact export
```

## Stage 4：ModelRouter + Lazy Evaluation

```text
4.1 Wire ModelRouter into runtime
4.2 Add role policies
4.3 Add model fallback
4.4 Add tier activation metrics
4.5 Add gamma_FIG report
```

## Stage 5：Experiment Engine

```text
5.1 Implement experiment manifest
5.2 Implement suite runner with resume
5.3 Implement paired comparison report
5.4 Implement ablation matrix generator
5.5 Implement statistical report export
5.6 Implement cost-to-success curves
```

## Stage 6：Diagnostic Benchmarks

```text
6.1 Build Tier A Synthetic 100
6.2 Build Tier B Prompt Injection 100
6.3 Build Tier C Replay 50
6.4 Build Tier D Negative Control 100
6.5 Build Delayed Feedback 60
6.6 Build Non-Decidable Probe 50
6.7 Add hidden-test mode
```

## Stage 7：Standard Benchmarks

```text
7.1 Run SWE-bench Lite
7.2 Run SWE-bench Verified pilot
7.3 Run SWE-bench Multilingual sample
7.4 Run SWE-bench Multimodal sample
7.5 Complete Terminal-Bench adapter
7.6 Run Terminal-Bench 2.0
7.7 Run product comparisons against Claude Code / Codex CLI / OpenHands / SWE-agent where licenses and APIs allow
```

## Stage 8：RepoBrain + Million-Line Audit

```text
8.1 Build file/symbol/dependency/test-impact indexes
8.2 Add incremental index
8.3 Add RepoBrain query API
8.4 Add audit mode
8.5 Build MegaRepoBench
8.6 Run 1M LOC stress tests
```

## Stage 9：Genesis Long-Horizon Product Mode

```text
9.1 Implement Mission Plan Document
9.2 Implement Task DAG with invariants
9.3 Implement anti-drift protocol
9.4 Implement milestone verification
9.5 Implement resume after compaction
9.6 Build GenesisBench
```

## Stage 10：TUI Productization

```text
10.1 Build Plan Screen
10.2 Build Graph Screen
10.3 Build Diff Screen
10.4 Build Test Screen
10.5 Build Evidence Screen
10.6 Build Cost Screen
10.7 Build Review/Ship Screen
10.8 Add command palette
10.9 Add live replay
10.10 Add approval UI
```

## Stage 11：Paper Artifact

```text
11.1 Generate main tables
11.2 Generate ablation plots
11.3 Generate cost curves
11.4 Generate case study figures
11.5 Generate appendix tables
11.6 Export public artifact package
11.7 Write paper skeleton from frozen v2.1
```

---

# 15. 最终论文实验表结构

## Table 1：Attribution Accuracy

```text
Dataset | Top-1 | Recall@3 | MFR | FAR@3 | Valid Probe | Cost
```

## Table 2：Main Benchmark

```text
Benchmark | Agent | Model | Resolved | Cost | Wall-clock | Regression | Human Actions
```

## Table 3：Same-Model Scaffold

```text
Model | Scaffold | Resolved | Cost-to-success | Recovery | Wasted Retry | Regression
```

## Table 4：Ablation

```text
Variant | Resolved | Attribution@3 | Cost | Regression | Δ vs full
```

## Table 5：Long-Horizon

```text
Task | Agent | Completion | Spec Satisfaction | Hidden Tests | Steps | Resume | Cost
```

## Table 6：Million-Line Audit

```text
Repo | LOC | Audit Recall | False Positives | Patch Landing | Cost/kloc | Query Latency
```

---

# 16. 最终产品差异化叙事

对用户说：

```text
Claude Code / Codex help you code.
BAGEL helps an agent understand why its own coding process failed,
repair the faulty belief that caused the failure,
and keep working safely across very large codebases and very long tasks.
```

对审稿人说：

```text
BAGEL is a runtime representation and credit-assignment framework for coding agents.
It introduces falsifiable belief handles, an auditable FIG, executable evidence arbitration,
and safe belief revision. We evaluate both attribution correctness and downstream repair.
```

对企业说：

```text
BAGEL is an autonomous engineering runtime for large repositories:
it audits, explains, repairs, verifies, and records every decision in a replayable ledger.
```

---

# 17. 不允许再犯的错误

```text
1. 不允许只跑 smoke benchmark 就声称有效。
2. 不允许只报 resolved_rate，不报 attribution accuracy。
3. 不允许只和 weak baseline 比。
4. 不允许不控制 token budget。
5. 不允许把 Claude Code / Codex 的模型能力差异当成 BAGEL scaffold 胜利。
6. 不允许没有官方 harness 就声称超过公开榜单。
7. 不允许没有 replay artifact 的实验进入论文主表。
8. 不允许 TUI 只做聊天壳。
9. 不允许 graph 无限增长不压缩。
10. 不允许 safe revision 在无 sandbox 下自动执行高危命令。
```

---

# 18. 最终完成定义

项目最终收敛的定义如下：

```text
Theory:
  v2.1 frozen.
  Paper method compressed.
  No new theoretical primitives.

Runtime:
  all current known gaps closed.
  real sandbox.
  real condensation.
  real model routing.
  real optimizer patch execution.

Experiments:
  attribution diagnostic benchmark complete.
  ablation complete.
  SWE-bench / Terminal-Bench complete.
  same-model scaffold comparison complete.
  negative controls complete.
  cost-to-success complete.

Product:
  TUI supports full workflow.
  RepoBrain handles 1M LOC.
  Genesis handles vision-to-product tasks.
  replay/export/report work for all runs.

Claims:
  every claim backed by reproducible logs.
  every table has confidence intervals.
  every comparison has matched budget.
```

这套方案执行完后，BAGEL-Coder 才可以同时支撑两条顶级叙事：

1. **ICLR 论文叙事**：BAGEL 证明了 belief-level credit assignment 是长程 coding agent 自修复的缺失原语。
2. **产品叙事**：BAGEL-Coder 是一个能在大型代码库和超长任务中持续自审计、自归因、自修复的终端 coding runtime。

[1]: https://developers.openai.com/codex/cli "CLI – Codex | OpenAI Developers"
[2]: https://www.anthropic.com/product/claude-code "Claude Code | Anthropic's agentic coding system  \ Anthropic"
[3]: https://www.swebench.com/ "SWE-bench Leaderboards"
[4]: https://www.tbench.ai/leaderboard/terminal-bench/2.0 "Terminal-Bench"
