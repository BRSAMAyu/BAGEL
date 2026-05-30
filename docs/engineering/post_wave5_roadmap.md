# BAGEL-Coder Wave 5 之后的全景完善路线图

> 本文档基于代码审计（100 个 Python 文件, 13,467 行源码 + 3,194 行测试）、
> 竞品逆向（Claude Code / OpenCode / SWE-agent / OpenHands / Aider）、
> 以及当前架构瓶颈分析，梳理 Wave 5 完成后仍需完善的七大领域。

---

## 0. 当前项目状态摘要

| 指标 | 数值 |
|------|------|
| 源码文件 | ~100 个 .py |
| 源码行数 | 13,467 行 |
| 测试文件 | 27 个 |
| 测试行数 | 3,194 行 |
| 测试用例 | ~228 个（核心全通过） |
| CLI 测试 | 3 个文件 import 失败（未完全实现） |
| TODO/FIXME | 0 个显式标记 |
| NotImplementedError | 1 处（mutators.py 基类，设计如此） |
| `pass` 空实现 | ~20 处（baselines 中的 fallback 路径） |
| 并发/异步 | 无 |
| 结构化日志 | 无 |
| Docker 支持 | 有骨架（docker_runner.py, 50 行） |
| 信号处理 | 无 SIGTERM/SIGINT graceful shutdown |

---

## 1. 工程健壮性（Critical — 影响一切）

### 1.1 结构化日志系统

**现状**：整个项目没有任何 logging。错误通过 print 或 RuntimeError 传播。

**问题**：生产运行时无法调试。50 task benchmark 中某个 task 失败，无法回溯原因。

**需要做的**：
```
bagel/
  core/
    logging.py          # NEW: structured logging configuration
```

- 使用 Python 标准 `logging` 模块
- 结构化格式（JSON lines，与 event_store 兼容）
- 分级：DEBUG / INFO / WARNING / ERROR
- 每条 log 带 run_id, iteration, role, module
- 可配置输出：stderr + file + event_store
- CLI 的 `-v` / `--verbose` 控制级别

**规模**：~150 行新代码 + 30+ 文件插入 logger 调用。

### 1.2 Graceful Shutdown

**现状**：Ctrl+C 导致 RuntimeError 或数据丢失。没有 signal handler。

**问题**：长时间 benchmark 运行被中断后，event_store 不完整，workspace 状态不一致。

**需要做的**：
- SIGINT handler：完成当前 iteration → 保存状态 → 退出
- SIGTERM handler：同上
- Context manager 包裹 runtime loop
- CLI 层拦截 KeyboardInterrupt → 优雅退出
- 保存最终 report（即使是 partial）

**规模**：~100 行修改 `runtime.py` + `cli/main.py`。

### 1.3 错误恢复与断点续跑

**现状**：`WorkspaceManager` 有 `commit_snapshot` 和 `restore_checkpoint`，但 runtime 不使用它们做自动恢复。

**需要做的**：
- 每个 iteration 结束时自动 commit checkpoint
- 启动时检测上次未完成的 run → 提示恢复
- `bagel run --resume <run_id>` 恢复到指定 iteration
- event_store 记录 recovery point
- benchmark runner 支持从中断点继续（不重跑已完成的 task×agent）

**规模**：~200 行修改。

### 1.4 性能优化

**现状**：
- `RepoMapper.build()` 每次全量扫描（O(n) files）
- `project_fig_slice_for_executor()` 每次遍历整个 graph
- `shadow_projector` 遍历所有 belief 做 strip
- 无缓存、无增量更新

**需要做的**：
- Repo map 增量索引（只在文件变更时重新索引）
- FIG slice 缓存（graph version 不变时复用）
- Shadow projection 增量计算
- Probe 执行并发化（多个 probe 可以并行运行）
- Workspace snapshot 异步化

**预期效果**：长任务（15+ iterations）总时间减少 30-50%。

**规模**：~500 行修改/新增。

---

## 2. Runtime 深度完善（Core Theory → Practice）

### 2.1 `noise_disturbance` Belief 生命周期状态

**现状**：`belief.py` 定义了 `noise_disturbance` 状态，但 runtime 从未使用它。

**应该做的**：当 `signal_quality == "noisy_signal"` 且 volatility > 阈值时，将相关 belief 标记为 `noise_disturbance`。这是理论文档中"噪声干扰"概念的实现缺口。

**规模**：~30 行修改 `runtime.py`。

### 2.2 Counterfactual Priming 的完整集成

**现状**：`ModelGateway` 有 `format_counterfactual_prompt` 和 `counterfactual_priming_prompt`，但 `ModelBackedExecutor.propose_repair_action` 只用了一个简单的 JSON prompt，没有调用 counterfactual priming template。

**应该做的**：当 belief 被 revised 时，用 `COUNTERFACTUAL_PRIMING_TEMPLATE` 构造 system prompt，注入到 repair 请求中。这是理论中 do(b_i → b_i') 干预操作的核心实现。

**规模**：~50 行修改 `model_executor.py`。

### 2.3 Belief Identity Bootstrap 两阶段完善

**现状**：`backfill_belief_identity` 只在 executor 中定义，但 runtime 没有在 action 执行后调用它。

**应该做的**：在 patch 应用后、测试执行前，调用 `backfill_belief_identity` 将 provisional fingerprint 升级为 confirmed/mismatch。

**规模**：~20 行修改 `runtime.py`。

### 2.4 Feedback Volatility Index 的运行时使用

**现状**：`FeedbackVolatilityIndex` schema 已定义，runtime 中有 volatility re-execution 逻辑，但 VolatilityIndex 对象本身没有被持久化到 FIG 中，也没有跨 iteration 累积。

**应该做的**：
- 将 VolatilityIndex 作为 feedback node 的属性存入 FIG
- 跨 iteration 累积 volatility 历史
- 当累积 volatility > 阈值时自动标记 feedback 为 unreliable

**规模**：~80 行修改。

### 2.5 Optimizer 的实际可用性

**现状**：`optimizer/` 目录有完整的模块（loop.py, patch_executor.py, regression_guard.py, etc.），但：
- `PatchExecutor` 只写 plan 文件，不实际应用 patch
- `ImprovementPlanner` 用简单的阈值逻辑，不理解 FIG 拓扑
- `RegressionGuard` 只检查 metric 是否下降，不检查 semantic equivalence

**应该做的**：
- 让 optimizer 在 Dev split 上真正跑并自动改进参数
- ImprovementPlanner 应该理解 module attribution（哪些 module 对哪类 failure 负责）
- RegressionGuard 应该运行 test suite 验证

**规模**：~300 行重写。

---

## 3. 多模型策略与 Provider 扩展（Scaling）

### 3.1 更多 Model Provider

**现状**：只有 MiniMax 和 GLM 两个 provider。

**建议增加**：

| Provider | 模型 | 用途 | 成本 |
|----------|------|------|------|
| Anthropic | claude-sonnet-4-6 | 高质量 patch 生成（如果预算允许） | $3/$15 per M |
| OpenAI | gpt-4o-mini | 低成本辅助任务 | $0.15/$0.60 per M |
| DeepSeek | deepseek-chat | 低成本推理 | $0.14/$0.28 per M |
| Ollama | 本地模型 | 离线使用 | $0 |

**架构**：已有 `ModelProvider` Protocol，只需实现新的 `chat()` 方法。

**规模**：每个 provider ~80 行。

### 3.2 智能 Model Router

**现状**：所有角色用同一个 model config。

**应该做的**：
```python
class ModelRouter:
    """根据任务特征选择最优 model。"""

    def select_model(self, phase: str, complexity: str, budget_remaining: float) -> ModelRoleConfig:
        """
        phase: localization | belief | repair | audit | summarize
        complexity: trivial | medium | hard
        budget_remaining: 剩余 token budget

        策略：
        - localization: 最便宜的 model（只需要 grep/read）
        - belief: 中等 model（需要推理）
        - repair: 最强 model（patch 质量直接决定成败）
        - audit: 中等 model
        - budget < 20% 时降级所有角色到最便宜 model
        """
```

**规模**：~150 行新代码。

### 3.3 Streaming 响应

**现状**：所有 model 调用都是同步阻塞的。用户在 CLI 中等待时看不到任何输出。

**应该做的**：
- Provider 支持 SSE streaming
- CLI 中流式显示 model 输出（像 ChatGPT 一样逐字显示）
- 中途可以 Ctrl+C 打断

**规模**：~300 行（provider 修改 + CLI 集成）。

---

## 4. 多语言与真实 Repo 适配（Benchmark 实战）

### 4.1 非 Python 语言支持

**现状**：
- RepoMapper 只解析 Python AST
- TestDiscovery 只支持 pytest
- StaticAnalysis 只分析 Python
- 11 个 mutator 中 8 个假设 numpy/tensor 输入
- ProbeEngine 生成的测试代码全部是 Python

**SWE-bench 实际情况**：虽然 SWE-bench Verified 主要是 Python，但：
- Terminal-Bench 涉及 shell/JS/Go
- Aider Polyglot 明确测试多语言
- 真实用户可能有 TypeScript/Go/Rust 项目

**最小可行扩展**：
1. JavaScript/TypeScript：AST 解析（用 tree-sitter 或简单 regex）、jest/vitest test discovery、node --check 语法验证
2. 通用文件编辑：str_replace 不依赖语言，已可用
3. Test discovery 扩展：识别 jest, vitest, go test, cargo test

**规模**：~400 行（JS/TS adapter + test discovery 扩展）。

### 4.2 大型 Repo 处理

**现状**：`RepoMapper.build()` 扫描所有文件。对于 Django 级别的 repo（10,000+ 文件），这需要几秒到几十秒。

**应该做的**：
- 增量索引：只在文件变更时重新索引
- 懒加载：先返回文件列表，符号按需解析
- 预过滤：基于 gitignore 排除 vendor/node_modules/etc
- 缓存：repo map 缓存到 `.bagel/repo_map.json`

**规模**：~200 行修改。

### 4.3 Dependency Installation 稳定性

**现状**：`WorkspaceManager.install_dependencies()` 有基本的 pip/poetry/uv 支持，但没有：
- 超时重试
- 依赖冲突检测
- 虚拟环境隔离
- Docker 容器化安装

**SWE-bench 痛点**：30%+ 的 task 失败是因为依赖安装失败。

**应该做的**：
- 安装前检测 Python 版本兼容性
- 安装失败时自动降级（pip install --no-deps）
- 可选 Docker 容器化安装
- 安装超时 5 分钟 + 重试 1 次

**规模**：~200 行修改。

---

## 5. 评测体系完善（Research Credibility）

### 5.1 Patch Correctness 验证

**现状**：`metrics.py` 中的 `patch_correctness` 只检查 patch 是否存在。

**问题**：SWE-bench 中约 6.2% 的 "passing" patch 实际上是错误的（UTBoost 论文发现 345 个错误 patch）。

**应该做的**：
- Patch 语义等价性检查（AST diff，不只是文本 diff）
- 反向测试：检查 patch 是否过于宽泛（把正确的代码也改了）
- Patch 最小性评分：patch 越小越好（LOC changed / LOC in file）

**规模**：~200 行新代码。

### 5.2 Statistical Rigor

**现状**：`statistics.py` 有 bootstrap CI 和 McNemar test，但：
- 没有效应量（Cohen's d）计算
- 没有力分析（power analysis）
- 没有 multiple comparison 校正（跑 9 个 agent 比较，需要 Bonferroni 或 FDR）

**应该做的**：
- Cohen's d 报告效应量
- 多重比较校正（Holm-Bonferroni）
- Power analysis 确定最小样本量
- 贝叶斯分析（可选，作为补充）

**规模**：~100 行新代码。

### 5.3 Cost-Normalized Comparison

**现状**：有 `cost_to_success` 指标，但没有成本归一化的比较框架。

**应该做的**：
- Cost-efficiency frontier：绘制 (cost, success_rate) 曲线
- Pareto optimal analysis：哪个 agent 在给定成本下最优
- Dollar-per-resolved-task 指标

**规模**：~100 行新代码。

---

## 6. 开源与社区准备（Publication Readiness）

### 6.1 Packaging 与发布

**现状**：`pyproject.toml` 存在但：
- 版本号是 0.1.0（硬编码）
- 没有 `rich` 和 `textual` 依赖（Wave 5 需要）
- 没有 CLI entry point 配置（已有 `bagel = "bagel.cli:app"`）
- 没有 `__version__` 动态获取

**应该做的**：
- 动态版本号（从 git tag 或 `__init__.py` 读取）
- 完善依赖声明
- `pip install -e .` 能一键安装
- PyPI 发布准备

**规模**：~50 行修改。

### 6.2 文档

**现状**：有 README.md, THEORY.md, ENGINEERING.md, EXPERIMENTS.md 等，但：
- 没有 API 文档
- 没有 CLI 使用手册
- 没有 architecture overview（面向新贡献者）
- 没有 quickstart guide

**应该做的**：
- API 文档（sphinx 或 mkdocs）
- CLI 用户手册
- Architecture guide（带图表）
- Quickstart tutorial
- CONTRIBUTING.md 完善

**规模**：~2,000 行文档。

### 6.3 CI/CD

**现状**：无。

**应该做的**：
- GitHub Actions：lint + test on push
- Pre-commit hooks（ruff, mypy）
- 自动发布到 PyPI on tag
- 代码覆盖率报告

**规模**：~200 行 YAML。

### 6.4 可复现性

**现状**：Event store 记录了所有事件，但：
- 没有完整的 Docker image
- 没有冻结的依赖版本（no requirements.lock）
- 没有一键复现脚本

**应该做的**：
- Dockerfile（包含所有依赖 + BAGEL）
- `requirements.lock` / `uv.lock`
- `reproduce.sh` 脚本：给定 config + seed → 完整复现
- SWE-bench 评测脚本（与官方 eval harness 对接）

**规模**：~300 行。

---

## 7. 论文与成果输出

### 7.1 论文结构

```
Abstract
1. Introduction
2. Related Work
3. BAGEL Theory
   3.1 Falsifiable Intervention Graph (FIG)
   3.2 Belief Attribution with Evidence Matrix
   3.3 Shadow Fingerprint Graph
   3.4 Safe Revision with CascadeRisk
   3.5 Probe Engine and Signal Quality
4. Implementation
   4.1 System Architecture
   4.2 Agent-Computer Interface Design
   4.3 Model Integration
5. Experimental Setup
   5.1 Mechanism Dev v2 + Validation v1
   5.2 Baselines and Ablations
   5.3 Fairness Controls
6. Results
   6.1 Mechanism Task Results (Table 2)
   6.2 SWE-bench Results (Table 1)
   6.3 Ablation Study (Table 3)
   6.4 Cost Efficiency (Table 4)
7. Analysis
   7.1 When Does BAGEL Help Most?
   7.2 Failure Mode Analysis
   7.3 Comparison with State-of-the-Art
8. Limitations and Future Work
9. Conclusion
```

### 7.2 论文需要补的实验

| 实验 | 数据 | 状态 |
|------|------|------|
| Mechanism Dev v2 全矩阵 | 24 tasks × 16 agents | 需要 Wave 1 结果 |
| Mechanism Validation v1 | 60 tasks × 11 agents × 3 repeats | 需要 Wave 2 结果 |
| SWE-bench Verified | 50-100 tasks × 9 agents | 需要 Wave 4 结果 |
| Cost comparison | 所有 agents 的 dollar-per-resolved | 从 run 数据计算 |
| Recovery analysis | recovery_after_first_failure 对比 | 从 run 数据计算 |
| Entropy analysis | decoupled vs softmax entropy | 从 arbiter 日志提取 |
| Human evaluation | patch 质量 human review | 需要额外实验 |

### 7.3 消融实验矩阵

| 消融 | 去掉什么 | 预期影响 |
|------|---------|---------|
| no_fig | 整个 FIG（no belief tracking） | 成功率大幅下降 |
| no_probe | Probe engine | 对需要 probe 的任务下降 |
| no_safe_revision | Safe revision + cascade risk | 回归增加 |
| linear_evidence | 非对称聚合 → 线性求和 | evidence dilution 任务下降 |
| no_shadow_audit | Shadow graph projection | 归因准确率下降 |
| no_omitted_belief | Trace-anchored omitted belief | 隐藏假设任务下降 |
| no_counterfactual_priming | 修正时的 do() 操作 | 修正质量下降 |
| no_heterogeneous_audit | 对抗性审计 | 归因多样性下降 |

---

## 8. 优先级排序

| 优先级 | 领域 | 工作量 | 影响 |
|--------|------|--------|------|
| **P0** | 结构化日志 | 1-2 天 | 没有它，无法调试 |
| **P0** | Graceful shutdown | 1 天 | 没有它，benchmark 会丢数据 |
| **P0** | 断点续跑 | 2-3 天 | 没有它，长 benchmark 不能中断 |
| **P1** | Counterfactual priming 集成 | 1 天 | 理论核心机制的实现缺口 |
| **P1** | Belief identity backfill 接入 | 0.5 天 | 理论核心机制的实现缺口 |
| **P1** | noise_disturbance 状态接入 | 0.5 天 | 理论完整度 |
| **P1** | Model router | 3 天 | 成本效率 + patch 质量 |
| **P1** | Streaming 响应 | 2 天 | CLI UX 核心 |
| **P2** | 性能优化 | 3-5 天 | 长任务 30-50% 加速 |
| **P2** | Dependency 安装稳定性 | 2 天 | SWE-bench 成功率 |
| **P2** | Patch correctness 验证 | 2 天 | 评测可信度 |
| **P2** | Statistical rigor 补全 | 1 天 | 论文可信度 |
| **P2** | 更多 provider | 每个 1 天 | 用户选择自由度 |
| **P3** | 多语言支持 | 5 天 | Terminal-Bench/Aider |
| **P3** | Optimizer 可用性 | 3 天 | 自动改进 |
| **P3** | 大型 repo 优化 | 2 天 | 真实世界适用性 |
| **P3** | CI/CD | 1 天 | 开发效率 |
| **P3** | 文档 | 5 天 | 开源准备 |
| **P4** | Docker 打包 | 2 天 | 可复现性 |
| **P4** | 论文写作 | 20 天 | 最终输出 |
| **P4** | 可复现性脚本 | 2 天 | 论文投稿要求 |

---

## 9. 代码审计发现的关键 Bug（必须立即修复）

审计 agent 在逐文件扫描中发现以下具体问题，按严重程度排序：

### 9.1 Critical Bugs

| Bug | 位置 | 影响 | 修复 |
|-----|------|------|------|
| **Shadow graph edge type mismatch** | `shadow_projector.py:129` 检查 `"observes"` 但 `fig_store.py:37` 定义的是 `"observed"` | observation 边从 shadow graph 中被静默丢弃，auditor 看不到观察关系 | 改为 `"observed"` |
| **`wasted_retry_ratio` 永远为 0** | `runtime.py:93` 初始化为 0.0 但从未更新 | 报告中该指标无意义 | 在 `_retry_repair` 中计算实际 wasted ratio |
| **`cascade_failure_rate` / `regression_breakage_rate` 永远为 0** | `runtime.py:100-101` 初始化但从未计算 | 报告中这两个指标无意义 | 在 safe revision 检查后计算 |
| **`omitted_belief_precision/recall` 永远为 None** | `runtime.py:98-99` | 无法评估 omitted belief 检测效果 | 在 omitted belief 检测后计算 |

### 9.2 Schema / Lifecycle Gaps

| 问题 | 位置 | 影响 |
|------|------|------|
| `noise_disturbance` 生命周期状态从未使用 | `belief.py:26` 定义，runtime 从不设置 | 理论文档中的噪声干扰概念未实现 |
| `revised` 生命周期状态从未使用 | `belief.py:31` 定义，runtime 用 `attributed` 代替 | 无法区分"已归因"和"已修正" |
| `version` 字段从不递增 | `belief.py:59` 有 version 字段但 `model_copy` 不更新它 | 无法追踪 belief 被修订了多少次 |
| `valid_while_structured` 和 `invalidated_by` 从不使用 | `belief.py:52-53` | 理论文档中的结构化有效期和失效条件未实现 |
| 无 lifecycle 状态机强制 | `belief.py` 任意状态可跳到任意状态 | 可能出现 `survived → nominal` 等非法转换 |
| `condensed_survivor` 和 `failure_mode` 节点类型未使用 | `fig_store.py:25-26` | FIG 没有图压缩/凝结机制 |

### 9.3 FIG Store 缺陷

| 问题 | 影响 |
|------|------|
| `selective_slice` 不携带边 | 切片后的子图没有边，下游遍历会断裂 |
| 没有 `remove_*` 方法 | stale/retired 节点永远留在图中，图只增不减 |
| `TypeAdapter` 每次调用重新创建 | `active_beliefs()` / `actions()` 性能浪费 |
| `affected_subgraph` 从未被调用 | 死代码 |

### 9.4 Event Store 缺陷

| 问题 | 影响 |
|------|------|
| 无索引 | `run_id` 查询做全表扫描 |
| `persist_node` 用 INSERT 不是 UPSERT | 重复插入会 IntegrityError |
| `export_jsonl` 全量读入内存 | 大 run 会 OOM |
| 无 migration 策略 | 加列需要手动处理 |
| 无 vacuum/compaction | 数据库无限增长 |

### 9.5 Test Coverage 严重不足

| 模块 | 测试数量 | 风险 |
|------|---------|------|
| `runtime.py` (727 行) | 1 个测试 | 核心循环几乎没有集成测试 |
| `shadow_projector.py` (248 行) | 0 个测试 | 完全未测试 |
| `fig_store.py` (185 行) | 2 个测试 | slice/downstream 未测试 |
| `event_store.py` (346 行) | 3 个测试 | rebuild/export/completeness 未测试 |
| `baselines.py` 中的 9 个 `pass` | 异常被静默吞掉 | baseline 失败时无法诊断 |

### 9.6 Safe Revision 缺陷

| 问题 | 影响 |
|------|------|
| 硬编码二级阈值 0.9 | 不从 config 读取 |
| 无跨 iteration 记忆 | 同一 belief 反复修正无记忆 |
| 无自动回滚 | safe revision 导致回归时不能自动回滚 |

---

## 10. Wave 6 建议路线图

如果 Wave 5 之后还要一个正式的 Wave 6，建议聚焦 **"Production Polish + Paper Ready"**：

```
Week 1:   P0 工程健壮性（logging, shutdown, checkpoint）
Week 2:   P1 理论机制补全（counterfactual, identity, noise_disturbance）
Week 3:   P1 Model router + streaming
Week 4:   P2 性能优化 + dependency 稳定性
Week 5:   P2 评测可信度（patch correctness, statistics rigor）
Week 6:   P3 文档 + CI/CD + packaging
Week 7-8: P4 论文写作 + 可复现性打包
```

**Wave 6 完成后的里程碑**：BAGEL-Coder 从 "研究原型" 变为 "可发表的开源系统"。
