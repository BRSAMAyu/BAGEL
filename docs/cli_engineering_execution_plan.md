# BAGEL CLI 与理论实验最终工程执行方案

日期：2026-05-31  
范围：SWE-agent/mini-swe-agent 理论实验验收，BAGEL CLI/CUI 工程差距，Claude Code / Codex / OpenCode / OpenHands 参考框架对比，生产级执行路线图。

## 0. 结论先行

BAGEL 的核心理论设计有明显优势：FIG、BeliefCommit、Evidence Matrix、Safe Revision、Genesis 长程任务理念，都是其他参考框架没有系统化表达的部分。但当前理论实验和 CLI 工程状态不能按 ICLR 严格标准验收，也不能按生产级 Agent 框架发布。

必须先承认四个硬阻塞：

1. SWE-bench 运行管线当前不可作为有效实验依据。`experiments/swebench/scripts/run_sweagent_pipeline.py` 和 `run_control_groups.py` 都错误调用 `get_model(model_config)`，mini-swe-agent 的真实签名需要 `get_model(config=...)`。同时 Docker 镜像命名没有使用官方 `get_swebench_docker_image_name(instance)`，会导致实例环境不可信。
2. BAGEL-mini SWE-agent 适配器会在 BeliefCommit 提取失败时制造 `"Heuristic fallback hypothesis"`。这会污染理论实验最关键的归因指标，使“belief tracking / attribution / revision”类结论不可审稿。
3. 控制组还不满足公平实验标准。ReAct、Reflexion、Best-of-N 适配层存在 action 解析、成本统计、测试选择、配置传参和多样性采样问题，不能支撑强结论。
4. CLI/CUI 有可用骨架，但离目标 Agent 框架还有系统性差距：主循环单体化、同步执行、无真正流式 Agent 事件、无上下文压缩体系、无熔断/fallback model、权限/trust 域未贯通、`/compact` 是占位实现、`/audit` 调用了不存在的 `build_matrix`。

因此，本方案的执行原则是：先修正实验可信度，再做 CLI 生产稳定性；先建立验收红线，再追求功能丰富度；先借鉴参考框架中已经被验证的工程机制，再保留 BAGEL 的理论独创性。

## 1. ICLR 级理论实验验收标准

理论实验必须从“能跑”升级为“结论可复现、对照公平、失败透明、指标不可被实现细节污染”。

### 1.1 不可妥协的红线

任何进入论文表格或主结论的实验必须满足：

- 使用官方 SWE-bench 实例字段、官方或等价环境镜像、官方评测 harness。
- 生成 prediction 与评测完全分离，prediction JSONL 不得由失败任务静默缺失。
- 每个任务必须有 run manifest：agent 版本、模型名、模型参数、git SHA、依赖版本、Docker image、实例 ID、随机种子、token、成本、墙钟时间、exit status。
- 每个失败任务必须有 failure record：失败阶段、异常类型、stderr 摘要、是否产出 patch、是否进入 harness。
- 所有控制组必须执行同一实例集合、同一 timeout、同一成本预算、同一镜像解析、同一评测入口。
- BAGEL 的 belief / evidence / revision 指标不得来自 fabricated belief。提取失败必须显式计为失败、缺失或降级路径。
- 统计报告必须包含 paired bootstrap CI、exact McNemar、win/loss/tie、effect size、multiple comparison 策略和完整原始结果。

### 1.2 验收输出

每一轮正式实验至少产出：

- `runs/<run_id>/manifest.json`
- `runs/<run_id>/predictions.jsonl`
- `runs/<run_id>/task_records.jsonl`
- `runs/<run_id>/failures.jsonl`
- `runs/<run_id>/costs.jsonl`
- `runs/<run_id>/fig_metrics.jsonl`
- `runs/<run_id>/harness_report.json`
- `runs/<run_id>/statistics.md`
- `runs/<run_id>/repro_command.sh`

这些文件要能让第三方在相同 commit 下复跑并重现核心表格。

## 2. SWE-agent / mini-swe-agent 实验收尾方案

### 2.1 当前必须修复的问题

| 模块 | 现状 | 风险 | 验收要求 |
| --- | --- | --- | --- |
| mini-swe-agent runner | `get_model(model_config)` 调用错误 | 管线直接不可运行 | 改为 `get_model(config=model_config)` 并加回归测试 |
| SWE-bench Docker | 使用 `swebench/swebench-eval-{repo}:latest` | 镜像与实例不匹配 | 统一使用 mini-swe-agent 官方 `get_swebench_docker_image_name(instance)` |
| BAGELAgent belief | 提取失败后制造 heuristic belief | 污染理论指标 | 改为显式 `belief_extraction_failed`，不得进入 attribution 分母 |
| feedback 关联 | FeedbackNode 未稳定链接 actions | Evidence Matrix 解释力不足 | 每个 feedback 必须写入 `related_actions` 和 raw tool output hash |
| ReAct baseline | 无 tool call 时把 Action 文本当 shell command | 不公平且可能无效 | 只允许 schema 化 action；解析失败记为 parse failure |
| Reflexion baseline | 每轮 reset 成本，generic pytest 评分 | 成本与解题判断失真 | 累计 token/cost；使用实例级 FAIL_TO_PASS/PASS_TO_PASS |
| Best-of-N | 配置嵌套疑似错误，无温度多样性 | 可能未正确构造 agent | 修正 agent config；记录 N 个候选 patch 与评分证据 |
| full SWE-agent | 尚未看到完整 wired baseline | baseline 矩阵缺项 | 增加官方 SWE-agent CLI/container runner |

### 2.2 P0 修复任务

1. 重写 SWE-bench runner。
   - 目标文件：`experiments/swebench/scripts/run_sweagent_pipeline.py`
   - 不再手写环境命名逻辑。
   - 复用 `baselines/swebench_scaffold/mini-swe-agent-repo/src/minisweagent/run/benchmarks/swebench.py` 的官方实例准备函数。
   - 模型构造统一走 `get_model(config=config.get("model", {}))`。
   - runner 输出标准 `task_records.jsonl`，每条包含 `prediction`、`patch`、`exit_status`、`error`、`cost`、`tokens`。

2. 重写控制组 runner。
   - 目标文件：`experiments/swebench/scripts/run_control_groups.py`
   - 所有 baseline 共享同一个 `MiniSwebenchTaskRunner`。
   - baseline 只负责 agent policy 差异，不负责环境、评测、记录格式。
   - 明确 `agent_name`、`agent_config`、`model_config`、`sampling_config`。

3. 修正 BAGEL-mini agent。
   - 目标文件：`baselines/swebench_scaffold/bagel_agent.py`
   - 删除 heuristic fallback belief。
   - 增加 `BeliefExtractionStatus = ok | missing | invalid | model_extraction_failed`。
   - `missing/invalid` 不得生成 BeliefNode；可继续执行 vanilla action，但理论指标必须记为缺失。
   - Evidence Matrix 只对真实 BeliefCommit 计分。

4. 为每个修复加测试。
   - `tests/test_swebench_runner_contract.py`
   - `tests/test_bagel_sweagent_belief_contract.py`
   - `tests/test_baseline_fairness_contract.py`
   - 测试必须覆盖当前已确认的失败点：`get_model(dict)`、错误 Docker image、fabricated belief、Best-of-N config 嵌套。

### 2.3 P1 实验验证

P1 只做 20 题 pilot，不追求大规模：

- 5 个 repo，每个 repo 4 题。
- 包含简单 bugfix、跨文件 bugfix、API 行为修复、测试期望修复、边界条件修复。
- 每个 agent 至少跑：vanilla mini-swe-agent、BAGEL-mini、ReAct、Reflexion、Best-of-N、full SWE-agent。
- 先跑低成本模型验证管线，再跑主模型。
- pilot 通过标准：
  - prediction 数量等于实例数量。
  - failure record 数量与异常一致。
  - harness 能完整消费 predictions。
  - BAGEL 的 FIG 指标覆盖率、缺失率、revision 触发率可解释。
  - 统计脚本能生成完整 paired report。

### 2.4 P2 正式实验

正式实验最小矩阵：

| 组别 | 目的 | 必跑 |
| --- | --- | --- |
| Vanilla mini-swe-agent | 基础对照 | 是 |
| BAGEL-mini | 证明理论模块增益 | 是 |
| Full SWE-agent | 强 baseline | 是 |
| ReAct | 推理格式对照 | 是 |
| Reflexion | 自反思对照 | 是 |
| Best-of-N | 采样预算对照 | 是 |
| BAGEL ablations | 解释增益来源 | 是 |
| OpenHands/Codex-like external | 工程参考对照 | 可选但建议 |

正式报告不得只写 resolved rate。必须同时报告：

- resolved rate
- patch generated rate
- harness valid rate
- timeout rate
- parse failure rate
- cost per resolved
- wall time per resolved
- belief extraction success rate
- evidence coverage
- safe revision trigger precision
- harmful revision prevention rate
- FIG graph growth and pruning cost

## 3. BAGEL CLI/CUI 目标形态

下文统一称 CLI/CUI。CLI 是命令入口，CUI/TUI 是交互界面；二者共享同一运行时和事件协议。

### 3.1 产品定位

BAGEL CLI 的目标不是复制 Claude Code、Codex、OpenCode 或 OpenHands，而是成为更适合长程复杂任务的 Agent 框架：

- 能从一个愿景开始，持续工作数十小时。
- 能把模糊目标拆成可验证产品阶段。
- 能在恢复、压缩、证据追踪、失败诊断上比主流框架更强。
- 能把 FIG 作为 long-horizon memory，而不是普通 conversation summary。
- 能把理论实验中的 attribution 和 safe revision 转化为生产稳定性能力。

### 3.2 最终命令布局

当前命令很多，但需要重新分组，形成稳定心智模型：

```text
bagel chat [--mode plan|build|auto|bypass] [--model MODEL] [--resume SESSION]
bagel run <task-or-file> [--mode MODE] [--budget BUDGET] [--checkpoint-every N]
bagel genesis start <vision-file> [--hours N] [--milestone FILE]
bagel session list|show|resume|export|archive
bagel bench swebench --agent AGENT --split SPLIT --instances FILE
bagel eval swebench --predictions FILE --instances FILE
bagel replay <run-id> [--from-turn N]
bagel inspect run|graph|cost|evidence <run-id>
bagel config get|set|profile|doctor
bagel sandbox doctor|shell|policy
bagel model doctor|price|fallbacks
bagel dev experiment-readiness
```

保留现有命令能力，但把面向用户的主路径压缩为 `chat`、`run`、`genesis`、`session`、`bench`、`eval`、`inspect`、`config`、`sandbox`、`model`。

### 3.3 交互模式语义

| 模式 | 允许行为 | 生产规则 |
| --- | --- | --- |
| `plan` | 读文件、搜索、分析、写计划草稿 | 禁止写代码、执行 mutating shell、安装依赖 |
| `build` | 写文件、跑测试、执行必要命令 | 写文件和危险命令默认 ask |
| `auto` | 自动执行大部分工程任务 | 仍受 trust domain、sandbox、protected paths 约束 |
| `bypass` | 用户明确承担风险 | 仍禁止破坏 `.git`、密钥、系统目录和 BAGEL 元数据 |

`bypass` 不能等价于无保护。参考 Codex 的 protected metadata 与 sandbox policy，BAGEL 至少要保护 `.git`、`.bagel`、`.env*`、密钥文件、用户 home 敏感目录。

## 4. 参考框架可直接借鉴的工程精华

### 4.1 Claude Code

重点参考：

- `references/claude-code-sourcemap/restored-src/src/query.ts`
- `references/claude-code-sourcemap/restored-src/src/Tool.ts`
- `references/claude-code-sourcemap/restored-src/src/services/tools/StreamingToolExecutor.ts`
- `references/claude-code-sourcemap/restored-src/src/services/tools/toolOrchestration.ts`

可借鉴：

- Agent 主循环是 async generator，能持续产出 UI/event，不阻塞交互层。
- 工具接口包含 `isReadOnly`、`isConcurrencySafe`、`checkPermissions` 等生产属性。
- tool orchestration 会把 concurrency-safe 工具并行，把非安全工具串行。
- 上下文压缩不是单一 summary，而是多级策略：snip、microcompact、context collapse、auto compact、hard token guard。
- 失败恢复包含 fallback model、max output recovery、context recovery、工具错误恢复。

BAGEL 要超越的地方：

- Claude Code 的压缩主要服务上下文预算，BAGEL 应把 FIG frontier、Evidence Matrix 和 MPD 状态纳入压缩对象。
- Claude Code 的工具权限强，但理论 attribution 弱；BAGEL 应让每个工具结果都能追溯到 belief/action/feedback。

### 4.2 Codex

重点参考：

- `references/Codex/codex-rs/core/src/session/turn.rs`
- `references/Codex/codex-rs/core/src/responses_retry.rs`
- `references/Codex/codex-rs/core/src/client.rs`
- `references/Codex/codex-rs/sandboxing/src/manager.rs`
- `references/Codex/codex-rs/core/src/tools/orchestrator.rs`
- `references/Codex/codex-rs/execpolicy/`

可借鉴：

- turn-level pre-sampling compact，把压缩放在采样之前，而不是等模型报错。
- Responses stream retry 与 transport fallback，把网络不稳定视为常态。
- unauthorized retry、WebSocket/HTTP fallback、stream error recovery 都是生产必需。
- sandbox manager 把 permission profile 转换成平台 sandbox，而不是散落在 shell 调用里。
- exec policy 和 guardian 思路可直接用于 BAGEL `auto` 模式。

BAGEL 要超越的地方：

- Codex 偏 turn/session 工程闭环，BAGEL 应增加 long-horizon milestone、阶段验收和 self-audit。
- Codex 的 context compact 不理解 FIG 结构，BAGEL 应做到结构化压缩和证据保真。

### 4.3 OpenCode

重点参考：

- `references/OpenCode/internal/llm/agent/agent.go`
- `references/OpenCode/internal/pubsub/broker.go`
- `references/OpenCode/internal/permission/permission.go`
- `references/OpenCode/internal/llm/tools/tools.go`
- `references/OpenCode/internal/llm/provider/provider.go`

可借鉴：

- session busy guard，防止同一 session 并发 turn 互相污染。
- pubsub broker 简洁有效，适合作为 CLI/TUI 事件总线基础。
- provider 抽象有 `SendMessages` 与 `StreamResponse` 双路径。
- cancellation map 和 session summary 是交互产品必须品。
- agent-tool/subagent 思路适合 BAGEL 的长程任务分工。

BAGEL 要超越的地方：

- OpenCode 工具接口简洁，但缺少强权限类型和证据归因。
- BAGEL 应把 subagent 产出纳入 FIG，而不是只做 conversation summary。

### 4.4 OpenHands

重点参考：

- `references/OpenHands/openhands/app_server/sandbox/docker_sandbox_service.py`
- `references/OpenHands/openhands/runtime/`
- `references/OpenHands/openhands/events/`
- `references/OpenHands/openhands/app_server/session_auth.py`

可借鉴：

- Docker sandbox 生命周期管理：STARTING/RUNNING/PAUSED/ERROR/MISSING。
- sandbox startup grace、health check、pause/resume、max sandbox cleanup。
- 远程 sandbox 与 session key 绑定，避免陈旧会话继续操作。
- event stream 和 runtime 分离，适合前后端、多会话、远程执行。

BAGEL 要超越的地方：

- OpenHands 强在运行环境，弱在理论解释。
- BAGEL 应把 sandbox health、tool outputs、test evidence 和 safe revision 统一进 Evidence Matrix。

## 5. BAGEL 应保留并强化的独特设计

这些不是参考框架能替代的部分：

- FIG：作为 long-horizon agent 的结构化认知状态，而不是日志装饰。
- BeliefCommit：让每次关键行动都有可审计的假设来源。
- Evidence Matrix：把测试、工具输出、用户反馈、代码事实统一成证据结构。
- Safe Revision：把“反思”从自由文本升级为可验证修正。
- Genesis Mode：从愿景到完整产品的长程执行模型。
- MPD：多阶段产品定义、计划、交付状态的持久化核心。

工程实现必须围绕这些优势收敛。不要为了模仿参考项目，把 BAGEL 降级成普通 coding assistant。

## 6. 生产级架构改造方案

### 6.1 Agent Loop

当前问题：

- `bagel/runtime.py` 过大，主循环、工具执行、FIG、repair、事件回调高度耦合。
- 同步执行，不适合 TUI 流式交互、取消、恢复和后台长任务。
- 失败恢复散落，缺少统一 recovery policy。

目标设计：

```text
bagel/runtime/
  agent_loop.py        # async generator 主循环
  turn.py              # turn state 与 lifecycle
  events.py            # BagelEvent 协议
  recovery.py          # retry/fallback/context/tool recovery
  compaction.py        # 多层上下文压缩
  checkpoints.py       # 恢复点与 run manifest
  reducers.py          # event -> state projection
```

验收：

- CLI/TUI 通过同一事件流渲染。
- 任意 turn 可取消，取消后 checkpoint 一致。
- event callback 异常不得影响 agent loop。
- 同一 session 同时只能有一个 active turn。

### 6.2 Model Gateway

当前已有优势：

- `bagel/models/gateway.py` 已有 provider registry、pricing、cost guard、HTTP retry、structured validation retry。

差距：

- 无 streaming。
- 无 circuit breaker。
- 无 fallback model routing。
- 无 context-too-long 自动恢复。
- 无 auth refresh / unauthorized recovery。
- 无 transport fallback。
- 缓存和重放能力不足。

目标设计：

```text
ModelGateway.complete(...)
ModelGateway.stream(...)
ModelGateway.complete_structured(...)
ModelGateway.with_policy(role, fallback_chain, budget)

RecoveryPolicy:
  retryable_status = [429, 500, 502, 503, 504]
  auth_recovery = refresh_once
  context_recovery = compact_then_retry
  max_output_recovery = reduce_output_budget_then_retry
  fallback_chain = role_config.fallback_models
  circuit_breaker = per_provider_error_window
```

验收：

- 429/5xx 指数退避 + jitter。
- provider 连续失败后熔断，自动切到 fallback model。
- context overflow 自动触发 pre-sampling compact 后重试。
- stream 断开可记录 partial event，并按策略恢复。
- 每次 fallback 都写入 cost ledger 和 run event。

### 6.3 Context 与 Compression

BAGEL 应实现 5 层压缩，而不是单个 `/compact` 文本占位：

1. Tool output trim：大输出保留 hash、前后文、结构摘要、文件引用。
2. History snip：删除低价值对话噪声，保留用户约束、决策、失败原因。
3. Microcompact：对局部高频工具调用做短摘要。
4. FIG frontier collapse：把稳定 belief/action/feedback 子图压缩成 frontier summary。
5. MPD/product state compact：把长程愿景、阶段目标、验收状态压缩成可恢复的项目状态。

验收：

- 压缩前后必须通过 `context_integrity_check`。
- 用户明确约束、open todos、pending permissions、dirty files、test failures 不得丢失。
- FIG 压缩必须保留 node id 映射，允许 inspect/replay。
- `/compact` 必须真实改变 context，并输出压缩率和保留摘要。

### 6.4 Tool System

当前 BAGEL 工具层可用，但缺少统一生产元数据。

目标接口：

```python
class ToolSpec:
    name: str
    description: str
    input_schema: dict
    output_schema: dict | None
    read_only: bool
    concurrency_safe: bool
    idempotent: bool
    requires_network: bool
    modifies_files: bool
    permission_scope: str
    timeout_s: int

class Tool:
    spec: ToolSpec
    async def check_permissions(self, input, ctx) -> PermissionDecision: ...
    async def run(self, input, ctx) -> ToolResult: ...
    def render_result_for_model(self, result) -> str: ...
    def evidence_edges(self, result) -> list[EvidenceEdge]: ...
```

验收：

- read-only/concurrency-safe 工具可并行。
- mutating 工具串行执行并写 checkpoint。
- 每个 ToolResult 都有 stable id、hash、stdout/stderr 摘要、artifact refs。
- 工具执行自动生成 FIG action/feedback/evidence edges。

### 6.5 Permission 与 Trust Domain

当前问题：

- `PermissionManager` 有模式概念，但 `auto` 与 `bypass` 过宽。
- `TrustDomain` 设计存在，但未贯通 runtime、tools、sandbox。
- `ask` 决策没有完整交互闭环。

目标策略：

```text
Decision order:
  explicit deny rules
  protected paths
  trust domain policy
  tool-specific check_permissions
  mode default
  user approval cache
```

模式默认值：

- plan：read-only allow，write/exec deny。
- build：read allow，write ask，network ask，dangerous exec deny/ask。
- auto：read/write allow for trusted workspace，network/domain ask，dangerous exec ask。
- bypass：多数 allow，但 protected paths 和 secrets 永远 deny 或 hard ask。

验收：

- `bagel chat --mode plan` 不能写文件或执行 mutating shell。
- `auto` 模式不能修改 `.git`、密钥和配置凭据。
- permission decision 必须写入 event log。
- 用户一次批准可限定 command/path/session/time。

### 6.6 Sandbox

当前已有 LocalSandbox 和 DockerSandbox，但离生产级还差平台隔离和生命周期管理。

目标：

- 借鉴 Codex sandbox manager：根据平台和权限 profile 选择 macOS Seatbelt、Linux Landlock/seccomp/bwrap、Docker 或 none。
- 借鉴 OpenHands：sandbox status、health check、startup grace、pause/resume、cleanup。
- BAGEL 增加 protected metadata policy。

验收：

- `bagel sandbox doctor` 输出平台能力矩阵。
- Docker sandbox 有 RUNNING/PAUSED/ERROR/MISSING 状态。
- shell command 默认在最小权限 profile 下执行。
- network policy 可按 domain allowlist。
- 所有 sandbox escape / permission denied 都变成结构化 ToolError。

### 6.7 Event Store 与 Recovery

目标事件：

```text
RunStarted
TurnStarted
ModelStreamDelta
ToolQueued
ToolStarted
ToolFinished
PermissionRequested
PermissionResolved
ContextCompacted
CheckpointWritten
RecoveryAttempted
FallbackModelUsed
EvidenceUpdated
SafeRevisionTriggered
RunFinished
RunFailed
```

存储：

- JSONL 作为 append-only log。
- SQLite 作为 query/index 层。
- artifacts 目录保存 patch、screenshots、large outputs、reports。

验收：

- 任意 run 可 replay。
- crash 后能从最近 checkpoint 恢复。
- event schema 有版本号和 migration。
- run 失败不得丢失已完成工具结果和成本信息。

### 6.8 TUI/REPL

当前问题：

- TUI 有基础屏幕和 dashboard，但 runtime 不是原生事件驱动。
- cancellation 更像 UI 通知，不是 runtime cancellation token。
- `/audit` 调用了不存在的 `build_matrix`。
- `/compact` 是固定文案。

目标：

- REPL/TUI 只消费 `BagelEvent`，不直接窥探 runtime 内部。
- 取消通过 cancellation token 进入 agent loop 和 tool executor。
- `/audit` 基于真实 FIG snapshot 和 EvidenceMatrixBuilder。
- `/compact` 调用真实 compaction pipeline。
- `/resume` 能恢复 event store、context、pending permissions、dirty files。

验收：

- 连续 2 小时交互不丢事件。
- 取消长命令后 session 可继续。
- `/audit`、`/evidence`、`/compact`、`/status` 有回归测试。

### 6.9 Observability

必须把生产稳定性做成可量化指标：

- p50/p95/p99 model latency
- provider error rate
- retry count by reason
- fallback model rate
- circuit breaker open time
- tool success/failure rate
- sandbox startup time
- context compaction rate
- token/cost per successful task
- user approval wait time
- harmful action prevented count
- run recovery success rate

验收：

- `bagel inspect cost <run-id>` 可解释每一分钱。
- `bagel inspect run <run-id>` 可定位每次失败恢复。
- CI 中有 synthetic reliability tests。

### 6.10 Genesis 长程任务

Genesis 是 BAGEL 最大产品差异点，必须单独建模：

```text
Vision
  -> Product Thesis
  -> Milestone Plan
  -> Work Packages
  -> Execution Runs
  -> Verification Gates
  -> Release Candidate
```

关键机制：

- 每个 milestone 有验收标准。
- 每 30-60 分钟自动 checkpoint。
- 每个阶段结束做 self-audit。
- 长任务允许 subagent 分工，但主 FIG 统一归档证据。
- 支持“睡眠/恢复”：恢复时重建 MPD、open risks、dirty state、next actions。

验收：

- 从一个 vision 文件启动 8 小时模拟任务，中途 kill 进程后可恢复。
- 恢复后不重复已完成工作，不丢失用户约束。
- 最终产物包含 release checklist 和 evidence report。

## 7. Phase 执行路线图

### Phase 0：实验可信度止血（48-72 小时）

目标：阻断所有会污染实验结论的问题。

任务：

- 修复 mini-swe-agent runner 的 `get_model(config=...)`。
- 使用官方 SWE-bench Docker image resolver。
- 删除 fabricated belief。
- 修复 `/audit` 调用不存在方法。
- 把 `/compact` 改成明确 “not implemented” 或接入真实最小压缩，不得假成功。
- 增加 runner contract tests。

验收：

- 1 个 SWE-bench 实例可完整生成 prediction 并进入 harness。
- fabricated belief 测试失败用例已覆盖。
- `bagel chat` 的 `/audit` 不崩溃。
- 统计脚本能读取 pilot 输出格式。

### Phase 1：ICLR pilot（1 周）

目标：跑通 20 题 pilot，并生成可审计报告。

任务：

- 完成 vanilla mini、BAGEL-mini、ReAct、Reflexion、Best-of-N、full SWE-agent。
- 统一 manifest、task_records、failures、costs。
- 增加 FIG metrics adapter。
- 完成 pilot statistics report。

验收：

- 20 题 x 6 agent 全部有 task record。
- 失败透明，无 silent missing prediction。
- 统计报告含 CI 和 paired tests。
- 能指出 BAGEL 增益来自哪些机制，而不是只给 resolved rate。

### Phase 2：生产稳定性核心（2-3 周）

目标：让 BAGEL CLI 进入可长期使用状态。

任务：

- 拆分 `bagel/runtime.py`。
- 引入 async event stream。
- 实现 stream model gateway。
- 增加 fallback model、circuit breaker、context overflow recovery。
- 建立 event store + checkpoint。
- 接入真实 permission/trust domain。
- 完成 sandbox doctor 和 protected paths。

验收：

- 长任务 4 小时 soak test。
- provider 429/5xx synthetic failure 能恢复。
- session crash 后可从 checkpoint 恢复。
- plan/build/auto/bypass 权限测试通过。

### Phase 3：正式实验与 ablation（2 周）

目标：产出论文级实验结果。

任务：

- 跑 SWE-bench Lite 或选定正式子集。
- 跑完整 ablation matrix。
- 跑成本、时间、可靠性分析。
- 写实验 appendix 与 reproducibility checklist。

验收：

- 所有表格可从 artifacts 自动生成。
- 每个 agent 的失败案例有分类分析。
- ablation 能解释 BAGEL 机制贡献。
- 第三方按 `repro_command.sh` 可复跑。

### Phase 4：长程 Agent 产品化（2-3 周）

目标：把 BAGEL 的理念做成差异化产品能力。

任务：

- `bagel genesis start`。
- MPD 持久化与恢复。
- milestone gate 与 self-audit。
- subagent event merge。
- release report generation。

验收：

- 8 小时愿景到产品模拟任务通过。
- 中途 kill/restart 不丢状态。
- 产物包含代码、测试、文档、验收报告。

### Phase 5：发布硬化（1 周）

目标：把工程质量提升到可发布水平。

任务：

- 安装、配置、doctor 文档。
- 端到端 demo scripts。
- 性能和资源限制测试。
- 安全审查。
- 命令帮助与错误消息统一。

验收：

- 新用户 10 分钟内能跑通 `bagel chat` 和 `bagel bench` smoke。
- CI 覆盖 unit、contract、integration、soak smoke。
- release checklist 全绿。

## 8. 立即执行清单

按优先级排序：

1. 修 `experiments/swebench/scripts/run_sweagent_pipeline.py` 和 `run_control_groups.py` 的 mini-swe-agent API 与 Docker image。
2. 修 `baselines/swebench_scaffold/bagel_agent.py`，删除 heuristic belief fallback。
3. 修 `bagel/cli/chat/repl.py` 的 `/audit` 与 `/evidence` 调用。
4. 把 `/compact` 从假成功改为真实最小实现或明确未实现。
5. 新增 SWE-bench runner contract tests。
6. 新增 belief extraction contract tests。
7. 新增 baseline fairness tests。
8. 增加 full SWE-agent baseline runner。
9. 设计并实现 `BagelEvent` schema。
10. 开始拆分 `bagel/runtime.py`。

## 9. Stop-ship Gate

任何一个条件不满足，都不能声称 BAGEL 达到生产级或论文级：

- SWE-bench prediction 数量与实例数量不一致。
- 有任务失败但没有 failure record。
- BAGEL 仍会制造 heuristic belief。
- `/audit`、`/evidence`、`/compact` 中任一命令假成功或崩溃。
- `plan` 模式可以写文件或执行 mutating shell。
- provider 连续 5xx 只会失败，不会重试/熔断/fallback。
- context overflow 只会报错，不会触发压缩恢复。
- 长任务 crash 后无法恢复。
- 成本统计不能追溯到每个 turn/model/tool。
- ablation 未实际接入 runner，却进入论文结论。

## 10. 最终判断

BAGEL 当前最有价值的不是 CLI 命令数量，而是理论结构：FIG、BeliefCommit、Evidence Matrix、Safe Revision 和 Genesis。参考框架应当被当作生产工程样板直接学习：Claude Code 学 Agent loop 和 tool orchestration，Codex 学 sandbox/retry/turn recovery，OpenCode 学 event/pubsub/session，OpenHands 学 sandbox 生命周期。

但 BAGEL 不能停留在“借鉴”。最终版本必须把这些工程机制全部接到自己的理论核心上：每次工具调用都有 belief 来源，每次失败恢复都有 evidence 记录，每次上下文压缩都保留 FIG 可解释性，每个长程任务都能从愿景恢复到产品状态。

只有达到这个状态，BAGEL 才能同时满足两个目标：论文上经得起 ICLR 审稿人的细查，工程上比现有 Agent 框架更适合真实长程复杂任务。
