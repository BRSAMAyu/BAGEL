# BAGEL 实验总体方案：基于 SWE-agent 的官方评估 Pipeline

**版本**: v1.0  
**日期**: 2026-05-31  
**状态**: 方案待确认  
**目标**: ICLR / NeurIPS 级别实验设计与执行方案  

---

## 0. 问题诊断：当前实验体系的核心缺陷

### 0.1 现状评估

| 维度 | 当前状态 | 问题 |
|------|----------|------|
| 评估 Pipeline | 自研 `SWEBenchAdapter` + `subprocess.run("pytest")` | 无 Docker 隔离、无官方 harness、结果不可与 leaderboard 对比 |
| Baseline | 自研 prompt 模板模拟 ReAct/Reflexion/Codex/Claude | 不是真正的框架产出，审稿人一查即知 |
| Workspace | `shutil.copytree` + `git init` | 无环境安装、无依赖管理、跨任务不隔离 |
| 测试执行 | 宿主机直接跑 pytest | 环境不一致、可能污染、不可复现 |
| 消融实验 | 配置开关切 BAGEL 子模块 | 设计方向正确但缺少 baseline 对照消融 |
| 结果报告 | JSON + 自研 metrics | 缺少 per-repo 分解、cost 分析、statistical test |

### 0.2 核心原则

**公平性**: 所有 agent（BAGEL + baseline）必须在同一 scaffold、同一 Docker 环境、同一评估脚本下运行。唯一的变量是 BAGEL belief-attribution layer。

**可复现性**: 任何第三方拿到代码和数据后，能在一周内复现所有实验结果。

**诚实性**: Baseline 必须使用真实框架或官方 scaffold，不使用"模拟"版本。如果某个框架不开源，使用其论文报告的数据并标注。

---

## 1. 架构重组：项目结构清理

### 1.1 当前问题

```
BAGEL/                           ← 根目录混乱
├── bagel/                       ← 核心 library（OK）
├── tests/                       ← 测试（OK）
├── configs/                     ← 配置（混杂了实验/工程/CLI）
├── scripts/                     ← 脚本（混杂了准备/运行/分析）
├── benchmarks/                  ← 数据（混杂了多个 benchmark）
├── docs/                        ← 文档（混杂了多个 wave/phase）
├── runs/                        ← 运行输出
├── examples/                    ← 示例（混杂了 swebench_repos）
├── BAGEL_v2.1_theory_final.md   ← 理论文档（应在 docs/）
├── ENGINEERING.md               ← 工程文档
├── EXPERIMENTS.md               ← 实验文档
├── IMPLEMENTATION_STATUS.md     ← 状态文档
├── THEORY.md                    ← 理论文档
├── bagel_coder实验评测...md      ← 中文文档
├── bagel_理论定稿...md           ← 中文文档
├── bagel工程实践定稿...md        ← 中文文档
├── 工程收敛方案                  ← 目录
├── 长程复杂任务vision/           ← 目录
├── 长程vision执行意见/           ← 目录
└── ...更多散落文件
```

### 1.2 目标结构

```
BAGEL/
├── bagel/                           # 核心 Python 包
│   ├── core/                        # BAGEL 核心理论实现（belief, fig, evidence, arbiter, revision）
│   ├── runtime/                     # BAGEL Runtime（原 bagel/runtime.py + 相关模块）
│   ├── sandbox/                     # 沙箱执行
│   ├── schemas/                     # 数据模型
│   ├── models/                      # Model Gateway
│   ├── aci/                         # Agent-Computer Interface 工具
│   ├── config/                      # 配置加载
│   └── utils/                       # 通用工具
│
├── experiments/                     # 实验相关（新目录，替代散落各处的实验代码）
│   ├── README.md                    # 实验总览
│   ├── swebench/                    # SWE-bench 实验专用
│   │   ├── README.md                # SWE-bench 实验说明
│   │   ├── configs/                 # 实验配置（从 configs/benchmarks/ 迁入）
│   │   ├── scripts/                 # 运行脚本（从 scripts/ 迁入）
│   │   ├── analysis/                # 结果分析脚本
│   │   └── predictions/             # 模型预测输出（.jsonl）
│   ├── diagnostic/                  # Diagnostic benchmark 实验
│   │   ├── tasks/                   # 任务定义
│   │   └── configs/
│   └── ablation/                    # 消融实验
│       ├── configs/
│       └── analysis/
│
├── baselines/                       # Baseline 框架（新目录）
│   ├── README.md                    # Baseline 说明
│   ├── swebench_scaffold/           # mini-swe-agent scaffold（论文主线 baseline）
│   │   ├── agent.py                 # 基于 mini-swe-agent 的标准 scaffold
│   │   └── bagel_agent.py           # 注入 BAGEL layer 的 scaffold
│   ├── react_baseline/              # ReAct baseline（按 ReAct 论文原版实现）
│   ├── reflexion_baseline/          # Reflexion baseline（按 Reflexion 论文原版实现）
│   └── best_of_n_baseline/          # Best-of-N baseline
│
├── docs/                            # 所有文档
│   ├── theory/                      # 理论文档
│   │   └── BAGEL_v2.1_theory_final.md
│   ├── engineering/                 # 工程文档
│   ├── experiments/                 # 实验文档
│   │   ├── experiment_master_plan.md  # 本文件
│   │   ├── experiment_protocol.md
│   │   └── experiment_protocol_v4_final.md
│   ├── genesis/                     # Genesis 相关
│   └── archive/                     # 归档文档
│
├── configs/                         # 只保留运行时配置（非实验配置）
│   ├── pricing.yaml
│   ├── models/                      # 模型配置
│   └── profiles/                    # Runtime profiles
│
├── tests/                           # 测试（保持不变）
├── benchmarks/                      # Benchmark 数据文件（保持不变）
├── scripts/                         # 通用工具脚本
└── runs/                            # 运行输出
```

### 1.3 清理步骤

1. 创建 `docs/theory/`，移入 `BAGEL_v2.1_theory_final.md`、`THEORY.md`、`bagel_理论定稿_v_1 (1).md`
2. 创建 `docs/engineering/`，移入 `ENGINEERING.md`、`IMPLEMENTATION_STATUS.md`、`bagel工程实践定稿_v_1 (1).md`
3. 创建 `docs/experiments/`，移入 `EXPERIMENTS.md`、`bagel_coder实验评测与自动优化手册_v_1.md`、`docs/` 下的实验相关文件
4. 创建 `docs/archive/`，移入过时的 wave/phase 文档
5. 创建 `experiments/` 目录，将实验代码从 `bagel/evaluation/` 和 `scripts/` 中分离
6. 创建 `baselines/` 目录
7. 根目录只保留 `README.md`、`CONTRIBUTING.md`、`SECURITY.md`、`REPRODUCIBILITY.md`

---

## 2. 评估 Pipeline：基于 SWE-agent 官方工具

### 2.1 评估架构

```
┌─────────────────────────────────────────────────────────────────┐
│                    BAGEL 实验评估 Pipeline                        │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────┐      │
│  │ mini-swe-agent│    │ BAGEL Agent  │    │  Baselines   │      │
│  │  (标准 scaffold)│    │ (BAGEL注入)  │    │ (ReAct等)    │      │
│  └──────┬───────┘    └──────┬───────┘    └──────┬───────┘      │
│         │                   │                   │               │
│         └───────────────────┼───────────────────┘               │
│                             ▼                                   │
│                   ┌──────────────────┐                          │
│                   │  统一 Scaffold   │ ← mini-swe-agent v2      │
│                   │  (Docker 沙箱)   │    或 SWE-agent 完整版    │
│                   └────────┬─────────┘                          │
│                            │                                    │
│                            ▼                                    │
│                   ┌──────────────────┐                          │
│                   │  SWE-bench 官方  │                          │
│                   │  Evaluation      │                          │
│                   │  Harness (Docker)│                          │
│                   └────────┬─────────┘                          │
│                            │                                    │
│                            ▼                                    │
│                   ┌──────────────────┐                          │
│                   │  predictions.jsonl│ ← 统一格式输出           │
│                   │  instance_id     │                          │
│                   │  model_patch     │                          │
│                   │  model_name_or_path│                        │
│                   └──────────────────┘                          │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

### 2.2 关键设计决策

#### Scaffold 选择：mini-swe-agent v2 vs SWE-agent 完整版

**主实验用 mini-swe-agent v2 scaffold。** 理由：

1. mini-swe-agent v2 是 SWE-bench 官方 leaderboard 的标准 scaffold
2. 使用它消除了 scaffold confound — 审稿人无法质疑框架差异
3. BAGEL 的注入点明确：在 agent loop 的 `step()` 函数中拦截 LLM 输出，注入 belief tracking
4. mini-swe-agent 约 100 行代码，BAGEL 的修改清晰可审计

**消融实验可选 SWE-agent 完整版。** 用于展示 BAGEL 在不同 scaffold 下的泛化性。

#### 评估脚本

使用 SWE-bench 官方评估工具：

```bash
# 安装官方评估包
pip install swebench

# 运行评估（Docker 容器内）
python -m swebench.harness.run_evaluation \
    --predictions_path experiments/swebench/predictions/bagel_predictions.jsonl \
    --swe_bench_tasks_path princeton-nlp/SWE-bench_Verified \
    --log_level 1 \
    --num_workers 4
```

输出标准 SWE-bench 评分：resolved、FAIL_TO_PASS、PASS_TO_PASS。

### 2.3 输出格式

所有 agent 的预测必须输出为标准 JSONL：

```json
{
  "instance_id": "django__django-16379",
  "model_patch": "diff --git a/django/db/models/sql/compiler.py ...",
  "model_name_or_path": "bagel-claude-sonnet-4-6"
}
```

这个格式与 SWE-bench 官方完全兼容，可以直接提交到 leaderboard。

---

## 3. BAGEL Agent：基于 mini-swe-agent 的注入设计

### 3.1 mini-swe-agent 核心 Loop

mini-swe-agent 的核心逻辑约 100 行：

```python
# mini-swe-agent 简化结构
class Agent:
    def run(self, env, problem_statement):
        history = []
        while not done:
            response = model.query(system_prompt, history + [problem_statement])
            action = parse_action(response)
            observation = env.execute(action)
            history.append((action, observation))
            if action == "submit":
                done = True
        return extract_patch(env)
```

### 3.2 BAGEL 注入点

BAGEL 作为中间层注入到 agent loop 中，**不修改 scaffold 的任何基础设施**（Docker、工具、patch 提取）：

```python
class BAGELAgent:
    """BAGEL belief-attribution layer injected into mini-swe-agent scaffold."""
    
    def run(self, env, problem_statement):
        history = []
        fig = FIG()                    # ← BAGEL: 初始化 FIG
        belief_engine = BeliefEngine()  # ← BAGEL: belief 管理
        
        while not done:
            # ── 标准 scaffold 部分 ──
            response = model.query(system_prompt, history + [problem_statement])
            action = parse_action(response)
            
            # ── BAGEL 注入：Action 前置 ──
            # 1. 在高影响 action 前提取 belief
            if is_high_impact(action):
                belief = belief_engine.extract_belief(action, fig)
                fig.register_belief(belief)
                fig.link_belief_to_action(belief.belief_id, action)
            
            # ── 标准 scaffold 部分 ──
            observation = env.execute(action)
            
            # ── BAGEL 注入：Observation 后置 ──
            # 2. 从 feedback 提取证据
            evidence = evidence_evaluator.evaluate(observation, fig)
            fig.register_feedback(observation, evidence)
            
            # 3. 如果 evidence 触发 belief 质疑
            if evidence.triggers_revision():
                # 3a. Arbiter 裁决
                decision = arbiter.decide(fig, evidence)
                
                if decision == "attribute_and_revise":
                    # 3b. Proxy intervention
                    revision = safe_revision.compute(evidence, fig)
                    if revision.is_safe():
                        fig.apply_revision(revision)
                        # 3c. 用修正后的 belief 重新生成 action
                        response = model.query(
                            system_prompt_with_revised_belief(fig),
                            history + [problem_statement]
                        )
                        action = parse_action(response)
                        observation = env.execute(action)
            
            # 4. Probe engine：生成验证 probe
            if should_probe(fig, evidence):
                probe = probe_engine.generate(fig, evidence)
                probe_result = env.execute(probe.command)
                fig.register_probe(probe, probe_result)
            
            history.append((action, observation))
            if action == "submit":
                done = True
        
        return extract_patch(env)
```

### 3.3 关键约束

1. **不修改 Docker 环境** — 使用标准 mini-swe-agent 的 Docker 配置
2. **不修改工具集** — 使用标准 ACI 工具（view, edit, search, submit）
3. **不修改 patch 提取** — 使用标准 `git diff` + submit
4. **只注入 belief tracking 逻辑** — 在 action 前和 observation 后

这意味着 BAGEL 的贡献完全体现在推理层，而非基础设施层。

### 3.4 BAGEL Core Library 设计

BAGEL Core 必须是框架无关的纯 Python 库：

```
bagel_core/
├── __init__.py
├── belief.py          # BeliefCommit, BNF, split/merge
├── fig.py             # FIG graph 维护
├── evidence.py        # Evidence evaluation, topology-aware shift
├── arbiter.py         # Threshold-gated fusion, Arbiter decisions
├── probe.py           # Probe generation and evaluation
├── revision.py        # Safe Revision gate
├── audit.py           # Audit committee
├── schemas.py         # Shared data models
└── metrics.py         # Attribution/Revision/Repair 三层指标
```

这个 library 被 mini-swe-agent scaffold 和（未来的）其他框架共同引用。

---

## 4. Baseline 设计：真实框架对照

### 4.1 核心原则

**每个 baseline 必须使用其原论文的官方实现或官方推荐的方式运行 SWE-bench。**

不使用自研模拟版本。如果某框架有官方 repo，fork 它并按其 README 跑。如果只有论文数据，引用论文报告的数据并标注来源。

### 4.2 Baseline 矩阵

| Baseline | 来源 | 实现方式 | 论文引用 |
|----------|------|----------|----------|
| **Vanilla mini-swe-agent** | SWE-bench 官方 scaffold | 直接运行 mini-swe-agent v2 | SWE-bench 原始论文 |
| **ReAct** | Yao et al., 2023 (ICLR) | 官方 ReAct prompt + mini-swe-agent scaffold | ReAct 论文 |
| **Reflexion** | Shinn et al., 2023 (NeurIPS) | 官方 Reflexion 实现 + mini-swe-agent scaffold | Reflexion 论文 |
| **Agentless** | Xia et al., 2024 (arXiv) | 官方 Agentless repo | Agentless 论文 |
| **SWE-agent (full)** | Yang et al., 2024 (SWE-agent 论文) | 官方 SWE-agent v1.1 | SWE-agent 论文 |
| **Aider** | Gauthier, 2024 | Aider 官方 repo | aider.chat leaderboard |
| **Best-of-N** | 标准多采样 | 同 scaffold + N 次采样取最优 | — |
| **OpenHands** | Wang et al., 2024 | 官方 OpenHands 评估 (如果可复现) | OpenHands 论文 |

### 4.3 每个 Baseline 的具体实施方案

#### 4.3.1 Vanilla mini-swe-agent（主 Baseline）

这是最重要的 baseline — BAGEL 的最小对比对象。

```bash
# 使用 mini-swe-agent 官方 scaffold
git clone https://github.com/SWE-agent/mini-swe-agent
# 配置模型
# 运行 SWE-bench Verified
python run.py --model claude-sonnet-4-6 \
    --instances princeton-nlp/SWE-bench_Verified \
    --output predictions/vanilla_predictions.jsonl
```

**公平性保证**：BAGEL agent 使用完全相同的 scaffold、相同的模型、相同的 Docker 环境。唯一区别是 BAGEL 注入了 belief tracking layer。

#### 4.3.2 ReAct Baseline

ReAct (Yao et al., ICLR 2023) 的核心是 Thought → Action → Observation 循环。

**实现方式**：在 mini-swe-agent scaffold 中替换 system prompt 为 ReAct 格式。

```python
REACT_SYSTEM_PROMPT = """
You are a ReAct-style coding agent. For each step:
1. Thought: Analyze the current state and plan your next action.
2. Action: Execute one of the available tools (view, edit, search, submit).
3. Observation: Receive the tool output.

Continue until the task is resolved, then submit.
"""
```

**关键**：使用与原论文一致的 prompt 模板，不是我们自己的简化版。参考 ReAct 论文 Appendix 中的完整 prompt。

#### 4.3.3 Reflexion Baseline

Reflexion (Shinn et al., NeurIPS 2023) 的核心是失败后生成 verbal reflection，注入到下次尝试中。

**实现方式**：在 mini-swe-agent scaffold 中添加 reflection 机制。

```python
# Reflexion 的关键差异：
# 1. 失败后生成 reflection
# 2. reflection 注入到后续 attempts 的 context 中
# 3. 累积 reflections 形成经验

def reflect_on_failure(task, trajectory, error):
    reflection = model.query(
        "Reflect on why the attempt failed and what to try differently.",
        trajectory
    )
    return reflection

# 注意：Reflexion 原论文使用 multi-attempt 模式
# 每个 attempt 是一次完整的 agent run
# reflections 跨 attempts 累积
```

#### 4.3.4 Agentless Baseline

Agentless (Xia et al., 2024) 是非交互式的三阶段 pipeline：Localization → Repair → Validation。

**实现方式**：直接使用官方 repo（OpenAutoCoder/Agentless）。

```bash
git clone https://github.com/OpenAutoCoder/Agentless
# 按 Agentless 论文的设置运行
# 输出标准 predictions.jsonl
# 直接用 SWE-bench harness 评估
```

**注意**：Agentless 不是交互式 agent，没有 agent loop。BAGEL 与它的对比需要说明这是不同范式（interactive vs non-interactive）。引用 Agentless 论文报告的 SWE-bench 数据即可，不需要自己跑。

#### 4.3.5 SWE-agent (Full)

SWE-agent 完整版使用更复杂的 ACI 工具集（windowed edit, linting 等）。

**实现方式**：

```bash
pip install sweagent
sweagent run-batch \
    --config config/default.yaml \
    --agent.model.name claude-sonnet-4-6 \
    --instances.type swe_bench \
    --instances.subset verified \
    --output-dir predictions/swe_agent_full/
```

#### 4.3.6 Aider

Aider 是开源的 AI pair programming 工具。

**实现方式**：参考 Aider 官方 SWE-bench 评估（aider.chat leaderboard）。

由于 Aider 有自己的运行方式（不是基于 SWE-agent scaffold），我们有两个选择：
1. 直接引用 Aider 官方报告的 SWE-bench 数据
2. 使用 Aider 的 SWE-bench 模式自行运行

推荐选择 1，因为 Aider 的评估方式已经过社区验证。

#### 4.3.7 Best-of-N

同一 scaffold，同一模型，N 次独立运行，取最优结果。

```python
# Best-of-N: N 次独立运行
for i in range(N):
    prediction = run_agent(task, model, scaffold, temperature=0.7)
    predictions.append(prediction)

# 选择最优 patch
best_patch = select_best(predictions, test_results)
```

**关键公平性约束**：N 的选择使得 total cost 与 BAGEL 的 total cost 大致相等。例如，如果 BAGEL 平均每个任务花费 $3，而 vanilla scaffold 花费 $1，则 Best-of-N 的 N = 3。

### 4.4 Baseline 对比表设计

论文中的主结果表必须包含：

| Agent | Model | Scaffold | SWE-bench Verified %resolved | FAIL_TO_PASS % | PASS_TO_PASS % | Avg Cost ($/instance) | Source |
|-------|-------|----------|------|------|------|------|------|
| Vanilla mini-swe-agent | Claude Sonnet 4 | mini-swe-agent v2 | — | — | — | — | Our run |
| BAGEL (ours) | Claude Sonnet 4 | mini-swe-agent v2 + BAGEL | — | — | — | — | Our run |
| ReAct | Claude Sonnet 4 | mini-swe-agent v2 | — | — | — | — | Our run |
| Reflexion | Claude Sonnet 4 | mini-swe-agent v2 | — | — | — | — | Our run |
| Best-of-3 | Claude Sonnet 4 | mini-swe-agent v2 | — | — | — | — | Our run |
| SWE-agent (full) | Claude Sonnet 4 | SWE-agent v1.1 | — | — | — | — | Our run |
| Agentless | Claude Sonnet 3.5 | Agentless pipeline | ~30.7% | — | — | — | Xia et al. |
| Aider | Claude Sonnet 3.5 | Aider | ~26-30% | — | — | — | aider.chat |

---

## 5. 消融实验设计

### 5.1 消融矩阵

基于 v2.1 理论文档 §19.7 的消融列表，设计如下消融实验。每个消融移除一个 BAGEL 核心组件。

| 编号 | 消融名 | 移除的组件 | 预期效果 |
|------|--------|-----------|----------|
| A1 | no_fig | 整个 FIG 图结构 | 无信念记录，退化为 vanilla scaffold |
| A2 | no_belief_precommit | 移除 action 前的 BeliefCommit 要求 | 无法做归因，退化为 ReAct |
| A3 | no_bnf | 移除 Belief Normal Form 检查 | 信念粒度失控，归因噪声增大 |
| A4 | no_intervention_contract | 移除 Proxy Intervention 的上下文约束 | 修改信念时上下文漂移不可控 |
| A5 | no_fidelity_gate | 移除 FidelityProxy 检查 | 低置信 proxy intervention 被当作高置信证据 |
| A6 | unweighted_shift | 用等权 Jaccard 替代 topology-aware weighted shift | cascade flunk 时归因失准 |
| A7 | no_threshold_gating | 用绝对字典序替代 threshold-gated fusion | 边界噪声一票覆盖高密度证据 |
| A8 | no_probe | 移除 Probe Engine | 无法主动验证信念，只能依赖被动 feedback |
| A9 | no_safe_revision | 移除 Safe Revision gate | 可能引入 regression |
| A10 | no_delayed_bridge | 移除 Delayed Bridge | 无法处理延迟反馈的归因 |
| A11 | no_omitted_belief | 移除 ExtractNecessity | 无法发现遗漏的必要信念 |
| A12 | no_counterfactual_priming | 移除反事实 priming | 信念修正时缺乏结构化引导 |
| A13 | linear_evidence | 用线性证据融合替代 threshold-gated fusion | 退化为简单证据累积 |

### 5.2 消融实验执行方式

每个消融在 **同一 scaffold、同一模型、同一 SWE-bench 子集** 上运行。

```bash
# 消融实验统一配置
MODEL=claude-sonnet-4-6
BENCHMARK=swebench_verified_subset_100  # 100 个代表性任务
Scaffold=mini-swe-agent-v2

# 每个 ablation 是一个独立的 predictions.jsonl
for ablation in no_fig no_bnf no_probe no_safe_revision ...; do
    python run_ablation.py \
        --model $MODEL \
        --ablation $ablation \
        --benchmark $BENCHMARK \
        --output predictions/ablation_${ablation}.jsonl
done

# 统一评估
for pred in predictions/ablation_*.jsonl; do
    python -m swebench.harness.run_evaluation \
        --predictions_path $pred \
        --swe_bench_tasks_path princeton-nlp/SWE-bench_Verified \
        --num_workers 4
done
```

### 5.3 消融结果报告格式

| Ablation | %resolved | Δ vs BAGEL | Attribution Top-1 Hit | Fidelity Pass Rate | Avg Cost |
|----------|-----------|-----------|----------------------|--------------------|----------|
| Full BAGEL | — | baseline | — | — | — |
| no_fig | — | -X.X% | N/A | N/A | — |
| no_bnf | — | -X.X% | — | — | — |
| no_probe | — | -X.X% | — | — | — |
| ... | ... | ... | ... | ... | ... |

### 5.4 消融任务集选择

SWE-bench Verified 500 个任务全跑消融成本太高。方案：

1. **主消融集**：从 SWE-bench Verified 中选 **100 个代表性任务**（按 repo 分层抽样，覆盖不同难度）
2. **关键消融验证**：对最重要的 3-5 个消融（no_fig, no_probe, no_safe_revision），在 **完整 500 任务** 上验证

---

## 6. 实验执行计划

### 6.1 Phase 0：基础设施搭建（1 周）

**目标**：搭建官方评估 pipeline，跑通一个任务。

| 步骤 | 任务 | 产出 |
|------|------|------|
| 0.1 | 安装 SWE-bench 评估工具和 Docker 环境 | `swebench` package 可用 |
| 0.2 | Clone mini-swe-agent，跑通 vanilla 模式，验证评估流程 | 1 个任务的完整评估结果 |
| 0.3 | 抽离 BAGEL Core Library（框架无关） | `bagel_core/` Python package |
| 0.4 | 在 mini-swe-agent scaffold 中注入 BAGEL layer | BAGEL agent 可运行 |
| 0.5 | 验证 BAGEL agent 输出标准 predictions.jsonl | 格式正确的输出文件 |
| 0.6 | 用 SWE-bench 官方 harness 评估 BAGEL agent 的输出 | 1 个任务的 resolved 判定 |

### 6.2 Phase 1：Pilot 实验（1 周）

**目标**：在 20 个任务上验证 pipeline 正确性。

| 步骤 | 任务 | 产出 |
|------|------|------|
| 1.1 | 从 SWE-bench Verified 中选 20 个代表性任务 | pilot task list |
| 1.2 | 运行 vanilla mini-swe-agent（20 tasks × 1 model） | baseline predictions |
| 1.3 | 运行 BAGEL agent（20 tasks × 1 model） | BAGEL predictions |
| 1.4 | 运行 Best-of-3（20 tasks × 3 runs） | Bo3 predictions |
| 1.5 | 运行 ReAct baseline（20 tasks） | ReAct predictions |
| 1.6 | 运行 Reflexion baseline（20 tasks） | Reflexion predictions |
| 1.7 | 用官方 harness 评估所有 predictions | resolved rates |
| 1.8 | 分析 pilot 结果，确认 pipeline 无问题 | pilot report |

**Pilot 选择的 20 个任务应满足**：
- 覆盖 5+ 个不同 repo（django, flask, requests, sympy, scikit-learn, matplotlib）
- 覆盖不同难度（easy/medium/hard，按 FAIL_TO_PASS 数量判断）
- 包含已知 BAGEL 优势条件（persistent belief error, local revisability）和不利条件

### 6.3 Phase 2：完整实验（2-3 周）

**目标**：在 SWE-bench Verified 完整集上运行所有 agent。

| 步骤 | 任务 | 产出 |
|------|------|------|
| 2.1 | 运行 vanilla mini-swe-agent（500 tasks） | 完整 baseline |
| 2.2 | 运行 BAGEL agent（500 tasks） | 完整 BAGEL 结果 |
| 2.3 | 运行 Best-of-N baseline（500 tasks × N） | 成本匹配的 BoN 结果 |
| 2.4 | 运行 ReAct baseline（500 tasks） | ReAct 结果 |
| 2.5 | 运行 Reflexion baseline（500 tasks） | Reflexion 结果 |
| 2.6 | 消融实验（100 任务子集 × 13 ablation） | 消融结果矩阵 |
| 2.7 | 关键消融在完整集验证（3-5 ablation × 500 tasks） | 关键消融完整结果 |

**成本估算**（以 Claude Sonnet 4 为例）：

| Agent | 单任务成本 | 500 任务总成本 |
|-------|-----------|---------------|
| Vanilla | ~$1-2 | ~$500-1000 |
| BAGEL | ~$2-4 | ~$1000-2000 |
| Best-of-3 | ~$3-6 | ~$1500-3000 |
| ReAct | ~$1-2 | ~$500-1000 |
| Reflexion | ~$2-3 | ~$1000-1500 |
| 消融 (13 × 100) | ~$2-3 | ~$2600-3900 |
| **总计** | | **~$7000-12000** |

**注意**：如果使用更便宜的模型（如 MiniMax），成本可降至 1/5-1/10。

### 6.4 Phase 3：分析与论文（1-2 周）

| 步骤 | 任务 | 产出 |
|------|------|------|
| 3.1 | Per-repository 分解分析 | per-repo 表 |
| 3.2 | 统计检验（Bootstrap CI, McNemar test） | significance 报告 |
| 3.3 | Cost-vs-performance 分析 | scatter plot |
| 3.4 | Trajectory 分析（BAGEL vs vanilla 的行为差异） | case studies |
| 3.5 | Ablation 瀑布图 | ablation 图 |
| 3.6 | Attribution 指标分析（diagnostic benchmark） | attribution 表 |
| 3.7 | 撰写实验部分 | 论文 §Experiments |

---

## 7. 模型选择策略

### 7.1 主实验模型

论文主实验应使用**同一模型**跑所有 agent，以隔离 scaffold 效应。

推荐选择：

| 优先级 | 模型 | 理由 |
|--------|------|------|
| 首选 | Claude Sonnet 4 | 性能强、SWE-bench 数据最多、社区公认 |
| 备选 | GPT-4o | 覆盖 OpenAI 用户群、SWE-bench baseline 多 |
| 补充 | DeepSeek-V3 或 GLM-4 | 国内模型、成本极低、可跑大规模消融 |

### 7.2 跨模型验证

在 2-3 个模型上重复主实验，验证 BAGEL 的模型无关性：

```
Model × Agent 矩阵：
                Claude Sonnet 4  |  GPT-4o  |  DeepSeek-V3
Vanilla             ✗               |    ✗     |    ✗
BAGEL               ✗               |    ✗     |    ✗
Best-of-N           ✗               |    ✗     |    ✗
```

至少 2 个模型有完整数据，第 3 个模型可以只跑 pilot (50 tasks)。

---

## 8. 统计分析与报告

### 8.1 必须报告的统计量

| 统计量 | 用途 | 方法 |
|--------|------|------|
| Bootstrap 95% CI | 成功率的置信区间 | 1000 次 bootstrap resampling |
| McNemar test | BAGEL vs baseline 的显著性 | paired contingency table |
| Paired Win/Loss/Tie | 逐任务对比 | 每个任务的 binary outcome 对比 |
| Cohen's d | 效应量 | 标准化差异 |

### 8.2 必须包含的分析

1. **主结果表**: resolved rate + cost per agent
2. **Per-repo 分解**: 每个 repo 的 resolved rate（展示 BAGEL 在哪些类型的项目上更强）
3. **Cost-performance scatter**: x 轴 cost/instance, y 轴 resolved rate
4. **Ablation waterfall**: 每个消融的 resolved rate 变化
5. **Trajectory 分析**: 3-5 个 case study 展示 BAGEL 如何归因和修复
6. **Negative control**: 在非 persistent-belief-error 任务上，BAGEL 不显著优于 retry

### 8.3 审稿人可信度清单

以下 10 点必须在论文中明确回答：

| # | 检查项 | 如何满足 |
|---|--------|----------|
| 1 | 是否使用官方 SWE-bench harness 评估？ | 是，`swebench.harness.run_evaluation` |
| 2 | predictions 是否公开？ | 是，上传到 HuggingFace / Zenodo |
| 3 | Scaffold 是否透明声明？ | 是，mini-swe-agent v2，代码公开 |
| 4 | 是否报告 cost？ | 是，每 agent 的 avg cost/instance |
| 5 | 是否有 ablation study？ | 是，13 个消融 + 关键消融完整验证 |
| 6 | 是否有 baseline 对比？ | 是，7 个 baseline |
| 7 | 是否有 per-repo 分析？ | 是 |
| 8 | Patch 是否经过 correctness 验证？ | 是，FAIL_TO_PASS + PASS_TO_PASS 双重验证 |
| 9 | 是否讨论数据污染？ | 是，使用 SWE-bench Verified 官方数据 |
| 10 | 是否完全可复现？ | 是，代码 + 数据 + 配置 + Docker images 全部公开 |

---

## 9. Diagnostic Benchmark：归因能力验证

### 9.1 目的

SWE-bench 只能验证 Repair Success（最终 patch 是否通过测试）。要验证 BAGEL 的 Attribution Success（是否找到正确的 faulty belief），需要 ground-truth 标注的 diagnostic tasks。

### 9.2 任务设计（基于 v2.1 §19.4）

#### Tier A：Synthetic Diagnostic Tasks（30 tasks）

- 已知 faulty belief 的合成任务
- 包含 distractor beliefs（非故障信念）
- 验证 BAGEL 的 Top-1 Hit 和 Precision@k

#### Tier B：Prompt-Injected False Assumptions（30 tasks）

- 在任务 prompt 中注入错误的结构性假设
- 验证 BeliefCommit 是否能捕获隐含假设

#### Tier C：JSON Replay Replacement（10-15 traces）

- 在已知正确的轨迹中替换某个 belief 为错误版本
- 验证 BAGEL 是否能检测并归因到被替换的 belief

#### Tier D：Negative Controls

- 语法错误、缺失 import、随机 API 拼写错误
- BAGEL 不应显著优于简单 retry
- 验证边界诚实性

### 9.3 归因指标

| 指标 | 定义 | 目标 |
|------|------|------|
| Top-1 Hit | ground-truth faulty belief 排名第一的比例 | > 60% |
| Precision@3 | Top-3 候选中包含 ground-truth 的比例 | > 80% |
| Mean Faulty Rank | ground-truth belief 的平均排名 | < 2.0 |
| False Attribution Rate@3 | Top-3 中非 ground-truth 的比例 | < 20% |

---

## 10. 时间线总览

```
Week 1-2: Phase 0 — 基础设施搭建
  ├── 安装 SWE-bench + Docker + mini-swe-agent
  ├── 抽离 BAGEL Core Library
  ├── 注入 BAGEL 到 mini-swe-agent scaffold
  └── 跑通 1 个完整评估流程

Week 3: Phase 1 — Pilot 实验
  ├── 20 个任务 × 5 agents
  ├── 验证 pipeline 正确性
  └── 调整配置（成本、超时、temperature）

Week 4-6: Phase 2 — 完整实验
  ├── 500 tasks × agents（主实验）
  ├── 100 tasks × 13 ablations（消融）
  └── 关键消融在完整集验证

Week 7-8: Phase 3 — 分析与论文
  ├── 统计分析
  ├── 可视化
  ├── Case study 撰写
  └── 论文实验部分
```

---

## 11. 交付物清单

| 交付物 | 位置 | 说明 |
|--------|------|------|
| BAGEL Core Library | `bagel_core/` | 框架无关的信念归因 Python 包 |
| BAGEL + mini-swe-agent 集成 | `baselines/swebench_scaffold/bagel_agent.py` | BAGEL 注入版 scaffold |
| Vanilla baseline | `baselines/swebench_scaffold/` | 标准 mini-swe-agent |
| ReAct baseline | `baselines/react_baseline/` | ReACT prompt + scaffold |
| Reflexion baseline | `baselines/reflexion_baseline/` | Reflexion + scaffold |
| Best-of-N baseline | `baselines/best_of_n_baseline/` | 多采样取最优 |
| 所有 predictions | `experiments/swebench/predictions/` | 标准 JSONL 格式 |
| 评估结果 | `experiments/swebench/results/` | SWE-bench harness 输出 |
| 分析脚本 | `experiments/swebench/analysis/` | 统计检验、可视化 |
| 实验报告 | `experiments/swebench/REPORT.md` | 完整实验报告 |

---

## 12. 风险与缓解

| 风险 | 概率 | 影响 | 缓解措施 |
|------|------|------|----------|
| 模型 API 成本过高 | 中 | 可能无法完成完整实验 | 使用 DeepSeek/GLM 等低成本模型先跑 pilot，确认 pipeline 正确后再用 Claude |
| Docker 环境不兼容 | 低 | 部分任务无法评估 | 使用 SWE-bench 官方预构建 Docker images |
| BAGEL 注入导致 scaffold 崩溃 | 低 | 无法收集 BAGEL 结果 | BAGEL Core 设计为纯 Python library，不修改 scaffold 基础设施 |
| Baseline 性能优于 BAGEL | 中 | 论文贡献减弱 | 强调 Attribution Success 而非仅 Repair Success；展示 cost-efficiency |
| 审稿人质疑 scaffold 选择 | 低 | 需要补充实验 | 准备 SWE-agent full 版的交叉验证结果 |

---

## 附录 A：SWE-bench 评估脚本参考

```bash
# 1. 安装依赖
pip install swebench
docker pull swebench/swebench.eval:x86_64_venv

# 2. 运行评估
python -m swebench.harness.run_evaluation \
    --predictions_path predictions/bagel_predictions.jsonl \
    --swe_bench_tasks_path princeton-nlp/SWE-bench_Verified \
    --log_level 1 \
    --num_workers 8

# 3. 收集结果
python -m swebench.metrics.get_resolved_tasks \
    --predictions_path predictions/bagel_predictions.jsonl \
    --swe_bench_tasks_path princeton-nlp/SWE-bench_Verified \
    --output results/bagel_resolved.json
```

## 附录 B：mini-swe-agent 快速参考

```bash
# 克隆
git clone https://github.com/SWE-agent/mini-swe-agent
cd mini-swe-agent

# 运行单任务
python run.py \
    --model.name claude-sonnet-4-6 \
    --instance.instance_id "django__django-16379" \
    --instance.repo_path "https://github.com/django/django" \

# 批量运行
python run.py \
    --model.name claude-sonnet-4-6 \
    --instances.type swe_bench \
    --instances.subset verified \
    --output predictions/vanilla.jsonl
```

## 附录 C：公平比较准则

所有 agent 的比较必须满足以下条件：

1. **同一模型** — 不同 agent 使用同一 LLM（同一 model ID、同一 temperature）
2. **同一 scaffold** — 使用 mini-swe-agent v2 作为统一 scaffold（除 Agentless 等非 scaffold 框架）
3. **同一评估** — 使用 `swebench.harness.run_evaluation` 官方 Docker 评估
4. **同一任务集** — SWE-bench Verified 完整 500 任务
5. **成本透明** — 报告每个 agent 的 total cost 和 per-instance cost
6. **随机性控制** — temperature=0 或固定 seed；多次运行取平均
7. **超参公平** — BAGEL 的 probe budget 应与 Best-of-N 的 retry budget 在 cost 上对齐
