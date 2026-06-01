# BAGEL 工程交接文档：实现现状、实验管线与 CLI 工程路线

> 文档日期：2026-05-31
> 状态：工作文档，指导后续所有工程实现

---

## 第一部分：已完成工作汇报

### 1.1 实验基础设施修复（上一轮完成）

本轮对 Gemini 的两轮实现进行了 ICLR 审稿人级别的审查和修复，解决的核心问题：

| 模块 | 问题 | 修复 |
|------|------|------|
| `bagel_agent.py` | `zip(action_nodes, observation_messages)` 长度不匹配 | 改为合并所有 observation 内容为单一反馈事件 |
| `react_baseline/agent.py` | 仅追加 prompt 字符串，未改变控制流 | 重写：override `step()`，regex 解析 Thought/Action，注入 tool call |
| `reflexion_baseline/agent.py` | 方法名错误 `run_reflexion_pipeline`，仅在异常时反思 | 重写：标准 `run()` API，多轮尝试，测试失败触发反思 |
| `best_of_n_baseline/sampler.py` | 注入不存在的 config 结构 `model_kwargs.temperature` | 重写：移除温度注入，添加基于测试的评分（含部分得分） |
| `statistical_test.py` | `from scipy.stats import mcnemar` 不存在 | 重写：手动实现 McNemar exact test（二项分布） |
| `run_control_groups.py` | API 调用名不匹配 | 修正为 `agent.run(..., max_attempts=3)` |
| `diagnostic_tasks.json` | 仅 4 个任务 | 扩展至 21 个任务，覆盖所有 4 个 Tier |

### 1.2 实验管线当前状态

```
baselines/
├── swebench_scaffold/          # mini-swe-agent 集成 ✅
│   ├── agent.py                # VanillaMiniSWEAgent ✅
│   └── bagel_agent.py          # BAGEL 注入层 ✅ (已修复)
├── react_baseline/agent.py     # ReAct ✅ (已重写)
├── reflexion_baseline/agent.py # Reflexion ✅ (已重写)
└── best_of_n_baseline/sampler.py # Best-of-N ✅ (已重写)

experiments/
├── swebench/
│   ├── scripts/
│   │   ├── run_sweagent_pipeline.py  # 主管线 ✅
│   │   ├── run_control_groups.py     # 对照组 ✅ (已修复)
│   │   └── sample_instances.py       # 分层采样 ✅
│   └── analysis/
│       └── statistical_test.py       # 统计分析 ✅ (已重写)
├── diagnostic/tasks/
│   └── diagnostic_tasks.json         # 21 tasks ✅
└── ablation/configs/
    └── ablation_settings.yaml         # 13 项消融 ✅
```

### 1.3 待完成的实验工作

1. **Phase 0 基础验证**：安装 swebench，验证 Docker 环境，单个 task 端到端跑通
2. **Phase 1 试飞实验**：20 个 SWE-bench Verified task，4 个 baseline + BAGEL
3. **Phase 2 全量实验**：100+ task，完整统计检验
4. **Phase 3 诊断实验**：21 个诊断任务，验证 belief attribution 的因果优势
5. **Phase 4 消融实验**：13 项消融，确认每个 BAGEL 机制的贡献

---

## 第二部分：当前 BAGEL CLI 实现现状

### 2.1 代码规模与架构

```
bagel/                          # 核心包（36,973 行 Python）
├── aci/                        # 工具系统（12 个文件）
│   ├── navigation.py           # ViewFile, SearchDir, SearchFile, FindFile
│   ├── editing.py              # StrReplace, Insert（含语法校验 + 自动回滚）
│   ├── execution.py            # RunTests, RunCommand（白名单安全）
│   ├── repo_analysis.py        # RepoMap, GetDeps
│   ├── tool_augmented_executor.py  # 工具编排执行器
│   ├── context_manager.py      # 上下文预算管理
│   ├── execution_context.py    # 权限检查
│   ├── prompt_compiler.py      # P3/P4 编译
│   ├── semantic_search.py      # 语义搜索
│   ├── fault_localizer.py      # 错误定位
│   └── traceback_parser.py     # 堆栈解析
├── agents/                     # Agent 实现
│   ├── executor.py             # 确定性执行器
│   ├── auditor.py              # 主审计器
│   └── adversarial_auditor.py  # 对抗审计器
├── arbiter/                    # 仲裁系统
│   ├── evidence_matrix.py      # 证据矩阵
│   └── arbiter.py              # 程序化仲裁器
├── cli/                        # CLI（typer + textual TUI）
├── config/                     # 配置管理
├── event_store/                # SQLite WAL 事件源
├── genesis/                    # 自治 Agent 框架
├── graph/                      # FIG 图实现
├── memory/                     # 工作记忆
├── models/                     # 模型网关
│   ├── gateway.py              # 成本计算、角色隔离
│   ├── router.py               # 模型路由
│   └── providers/              # Claude, OpenAI, Ollama
├── probe/                      # 探针引擎
├── repo/                       # 仓库管理
├── runtime.py                  # 主运行时（2,800+ 行）
├── sandbox/                    # 沙箱系统
│   ├── docker_runner.py        # Docker 沙箱
│   └── command_runner.py       # 本地沙箱
├── schemas/                    # Pydantic schemas
├── security/                   # 安全工具
└── utils/                      # 工具函数
```

### 2.2 CLI 命令清单

```bash
bagel                        # 默认启动 chat UI
bagel chat                   # 交互式 REPL（build/plan/auto/bypass 模式）
bagel run-task               # 单任务执行
bagel run-suite              # 多 agent 实验套件
bagel run-benchmark          # Benchmark 执行
bagel bench                  # 内置 benchmark runner
bagel create                 # 创建 Genesis/Sentinel 任务
bagel doctor                 # 系统诊断
bagel replay                 # 重放事件流
bagel inspect-run            # 检查已完成运行
bagel config init/set/get    # 配置管理
```

### 2.3 已实现的能力矩阵

| 模块 | 实现程度 | 说明 |
|------|----------|------|
| 工具系统（ACI） | ★★★★☆ | 8 个工具，含安全校验、语法检查、自动回滚 |
| 沙箱系统 | ★★★★☆ | Docker + 本地，网络隔离、资源限制、信号处理 |
| 事件源 | ★★★★☆ | SQLite WAL，61 种事件类型，不可变事件流 |
| 模型网关 | ★★★☆☆ | 成本计算完善，但缺少流式传输、重试、缓存 |
| 证据矩阵 | ★★★★☆ | 不对称聚合、矛盾信号、熵解耦 |
| 探针引擎 | ★★★★☆ | 全部变异算子、类型画像、预检 |
| CLI/TUI | ★★★☆☆ | 基本功能完整，但缺少实时流式渲染 |
| 配置系统 | ★★★☆☆ | YAML 配置，缺少环境变量覆盖层 |
| 错误处理 | ★★☆☆☆ | 基础 try-catch，缺少指数退避、熔断器 |
| 并发能力 | ★☆☆☆☆ | 纯同步，无 async |
| 可观测性 | ★☆☆☆☆ | 基础 logging，无 metrics/tracing |

---

## 第三部分：参考框架分析

我们已拉取四个顶级 Agent 框架作为工程参考：

```
references/
├── OpenHands/                 # All-Hands-AI/OpenHands (Python)
├── OpenCode/                  # opencode-ai/opencode (Go)
├── Codex/                     # openai/codex (Rust, 110+ crate)
├── claude-code-sourcemap/     # ChinaSiro/claude-code-sourcemap (TypeScript)
├── claude-code-deobfuscation/ # ghuntley/claude-code-source-code-deobfuscation
└── claude-code-study/         # luyao618/Claude-Code-Source-Study
```

### 3.1 Claude Code 架构精华（最重要的参考）

Claude Code 是当前工程质量最高的 coding agent，其核心设计直接决定了我们的改进方向。

**工具系统设计**：

```typescript
// 30+ 方法的 Tool 接口，安全默认值为 fail-closed
interface Tool<Input, Output, P> {
  name: string
  inputSchema: ZodSchema
  call(args, context, canUseTool, parentMessage, onProgress?): Promise<ToolResult>
  checkPermissions(input, context): Promise<PermissionResult>
  isReadOnly(input): boolean          // 默认 false（假设写操作）
  isConcurrencySafe(input): boolean   // 默认 false（假设不安全）
  isEnabled(): boolean                // 默认 true
  // 6 个渲染方法用于终端 UI
  renderToolUseMessage(...)
  renderToolResultMessage(...)
  renderToolUseProgressMessage(...)
  renderToolUseRejectedMessage(...)
  renderToolUseErrorMessage(...)
  renderGroupedToolUse(...)
}

// buildTool() 用安全默认值包装
const TOOL_DEFAULTS = {
  isConcurrencySafe: () => false,  // 假设不安全
  isReadOnly: () => false,         // 假设写操作
  checkPermissions: () => Promise.resolve({ behavior: 'allow' }),
}
```

**核心 Agent 循环**（`query.ts`，1,729 行）：

```
消息处理管线（5 层压缩）:
1. Tool result budget trimming → 工具结果预算裁剪
2. snipCompactIfNeeded → 历史消息截断
3. microcompactMessages → 轻量 token 压缩
4. contextCollapse.applyCollapsesIfNeeded → 分段摘要
5. autoCompactIfNeeded → 完整 API 调用生成摘要

错误恢复（7 层防线）:
1. Fallback model switching — 连续 3 次 529 → 切换备用模型
2. Prompt-too-long recovery → context collapse → reactive compact
3. Max-output-tokens recovery → 升级到 64k → 注入恢复消息（最多 3 次）
4. Stop hook blocking — 用户/agent 可阻断完成
5. Token budget continuation — 预算未用完则继续
6. Tool execution after streaming — 正常下一轮
7. Streaming tool execution — API 流式传输期间执行工具
```

**重试策略**：

```typescript
const DEFAULT_MAX_RETRIES = 10
const BASE_DELAY_MS = 500
// 指数退避 + 抖动
delay = min(500 * 2^attempt, 32000) + random * 0.25 * base
// 前台 529 重试，后台 529 立即放弃（避免级联放大）
// 401 → 刷新 OAuth token 重试
// 上下文溢出 → 调整 max_tokens 重试
// 无值守模式：最大退避 5 分钟，6 小时重置
```

**权限系统**（多层次安全）：

```
权限决策管线:
Stage 1: 规则检查 (deny > ask > tool internal > safety)
Stage 2: 模式检查 (bypass > alwaysAllowed > ask)
Stage 3: AI 分类器（auto 模式用 LLM 判断是否允许）

权限模式:
- default    → 最低信任，确认一切
- plan       → 只读模式
- acceptEdits → 自动允许工作目录内的编辑
- bypassPermissions → 跳过大部分检查（保留安全检查）
- auto       → AI 分类器决定

工具并发安全:
- isConcurrencySafe() 标记的工具可批量并行执行
- 非安全工具必须串行
```

**状态持久化**：

```
JSONL 追加写入，乐观并发控制:
- 每条记录带 UUID
- PUT 请求带 Last-Uuid header
- 409 冲突时检查是否已写入
- 服务端返回 x-last-uuid 用于同步
```

### 3.2 OpenHands 架构精华

**沙箱系统**：

```python
# Docker 沙箱服务（557 行）
class DockerSandboxService:
    - 状态机: STARTING → RUNNING → PAUSED → ERROR → MISSING
    - 动态端口映射: AGENT_SERVER, VSCODE, WORKER_1, WORKER_2
    - 健康检查 + 启动宽限期（15 秒）
    - 资源限制: 最大沙箱数量，自动清理旧沙箱
    - 双网络模式: bridge（默认）和 host
    - 卷管理: 自动工作区卷 + 自定义挂载
```

**上下文压缩**（Condenser 系统）：

```toml
# 6 种压缩策略
[agent]
condenser = "llm"  # noop | observation_masking | recent | llm | amortized | llm_attention

[agent.condenser_config]
max_size = 100        # 最大历史大小
keep_first = 5        # 保留前 N 条消息
```

**Agent 启动流程**（多阶段）：

```
WORKING → WAITING_FOR_SANDBOX → PREPARING_REPOSITORY →
RUNNING_SETUP_SCRIPT → SETTING_UP_GIT_HOOKS →
SETTING_UP_SKILLS → STARTING_CONVERSATION → READY
```

**Skill 系统**：

```python
# 多源 Skill 加载（优先级从低到高）
sources = [
    "public_repository_skills",    # 公共仓库
    "user_directory_skills",       # 用户目录
    "organization_config_skills",  # 组织配置
    "project_specific_skills",     # 项目特定
]
# 后者覆盖前者（去重合并）
```

### 3.3 OpenCode 架构精华（Go 语言参考思路）

**工具接口**：

```go
type BaseTool interface {
    Info() ToolInfo                    // 名称、描述、参数 schema
    Run(ctx context.Context, params ToolCall) (ToolResponse, error)
}

type ToolInfo struct {
    Name        string
    Description string
    Parameters  map[string]any         // JSON Schema
    Required    []string
}
```

**Provider 抽象**：

```go
type Provider interface {
    SendMessages(ctx, messages, tools) (*ProviderResponse, error)
    StreamResponse(ctx, messages, tools) <-chan ProviderEvent
    Model() models.Model
}

type Model struct {
    ID                    ModelID
    CostPer1MIn/Out       float64
    CostPer1MIn/OutCached float64
    ContextWindow         int64
    DefaultMaxTokens      int64
    CanReason             bool
    SupportsAttachments   bool
}
```

**PubSub 事件驱动**：

```go
// 用 channel 实现的发布-订阅模式
type Broker[T any] struct {
    subscribers map[string]chan T
}
// Agent 通过 Broker 发布事件，UI 订阅并实时更新
// 所有组件解耦，只通过事件通信
```

**Auto-Compact 机制**：

```
监控 token 使用 → 95% 阈值触发 →
调用摘要 agent → 生成摘要 →
创建新 session 并注入摘要 → 保持对话连续性
```

### 3.4 OpenAI Codex CLI 架构精华（Rust，最深的沙箱参考）

Codex CLI 原本是 TypeScript，但现在已完全用 Rust 重写（`codex-rs/`），包含 **110+ 个 crate**，是工程最精细的 coding agent 之一。TypeScript `codex-cli/` 现在只是一个薄的 npm 安装封装。

**核心 crate 架构**：

```
codex-rs/
├── core/                  # 业务逻辑：会话、回合、工具编排、压缩、守护者
├── cli/                   # 多工具 CLI 入口
├── exec/                  # 无头/非交互模式
├── tui/                   # Ratatui 全屏 TUI
├── protocol/              # 客户端-代理协议类型
├── config/                # TOML 分层配置
├── tools/                 # 工具定义、JSON Schema
├── sandboxing/            # 跨平台沙箱抽象
├── linux-sandbox/         # Bubblewrap + Landlock + seccomp
├── apply-patch/           # 统一 diff 补丁解析和应用
├── execpolicy/            # 基于前缀的命令允许/拒绝策略引擎
├── guardian/              # 基于模型的命令风险评估
├── model-provider/        # 模型提供商抽象
├── codex-api/             # Responses API 的 HTTP/WebSocket 客户端
├── hooks/                 # 生命周期钩子
├── rollout/               # 会话 JSONL 持久化
├── app-server/            # IDE 集成 JSON-RPC 服务器
└── ...                    # 其他 100+ crate
```

#### 3.4.1 沙箱系统（Codex 最核心的亮点）

Codex 拥有所有 coding agent 中**最完善的沙箱系统**，三个平台各自实现：

**macOS Seatbelt** (`sandboxing/src/seatbelt.rs`)：
- 使用 macOS 原生 `/usr/bin/sandbox-exec` + SBPL 策略语言
- 默认 `(deny default)` 白名单模式——只允许显式许可的操作
- 按每个根目录动态管理文件系统读写访问
- 独立的网络策略文件 (`seatbelt_network_policy.sbpl`)，动态注入代理端口
- **受保护的元数据路径**：即使在可写根目录中，`.codex/`、`.git/` 等目录仍被保护
- Unix 域套接字可按每个套接字范围限定

**Linux** (`linux-sandbox/`)：
- **三层隔离**：Bubblewrap 命名空间 + Landlock LSM 内核级文件系统限制 + Seccomp BPF 系统调用过滤
- 自动检测系统 bwrap 或使用捆绑的回退方案
- 代理流量的网络命名空间路由 (`proxy_routing.rs`)
- WSL1 检测并优雅降级

**Windows**：
- 受限令牌级别用于进程隔离

**沙箱管理器抽象** (`sandboxing/src/manager.rs`)：

```rust
// 统一的沙箱接口，将权限 profile 转换为平台特定命令
enum SandboxType {
    None,
    MacosSeatbelt,
    LinuxSeccomp,
    WindowsRestrictedToken,
}

// 权限 profile 转换为文件系统 + 网络策略
impl SandboxManager {
    fn transform(cmd: RawCommand, profile: &PermissionProfile) -> SandboxExecutionRequest {
        // 1. 根据 SandboxType 选择平台实现
        // 2. 将 PermissionProfile 转换为具体策略
        // 3. 基础权限 + 每工具附加权限合并
        // 4. 保护元数据目录 (.git, .codex 等)
        // 5. 生成沙箱执行命令
    }
}
```

**对 BAGEL 的借鉴**：
- `SandboxManager::transform()` 模式——高级权限 profile → 平台特定命令的清晰抽象
- 受保护元数据路径——即使在可写目录中 `.git/` 也被保护，防止 agent 破坏版本控制
- 基础权限 + 每工具附加权限的分层合并 (`policy_transforms.rs`)

#### 3.4.2 Guardian 守护者系统（AI 安全审查）

Codex 的 `guardian/` 是一个独特的设计——用辅助模型在执行前审查高风险命令：

```rust
// codex-rs/core/src/guardian/
// Guardian 在执行前审查拟议的命令，使用辅助模型评估风险
// 返回 GuardianAssessmentOutcome: Allow | Deny | NeedUserInput

// 审查流程:
// 1. 构建审批请求 (approval_request.rs)
// 2. 审查拟议命令 (review.rs)
// 3. 多轮审查对话 (review_session.rs)
// 4. 返回风险评估结果
```

**对 BAGEL 的借鉴**：
- 可以在 BAGEL 的 auditor 角色中引入类似机制——在工具执行前用轻量模型评估风险
- 不需要完全照搬，但"执行前 AI 审查"的概念非常适合 BAGEL 的 belief attribution 层

#### 3.4.3 Agent 循环与流式传输

**回合循环** (`core/src/session/turn.rs`)：

```
loop:
  1. 预采样压缩 — 如果 token 接近限制则压缩
  2. 流式请求 — 发送到 Responses API
  3. 响应处理 — 解析工具调用、助手消息
  4. 工具执行 — 通过 ToolRouter 分发，支持并行
  5. 循环 — 工具输出反馈到下一请求
  6. 回合完成 — 模型发送非工具响应时结束
```

**双传输机制** (`core/src/client.rs`)：
- **WebSocket（首选）**：长连接，增量请求，粘性路由
- **HTTP SSE（回退）**：标准服务器发送事件
- WebSocket 失败时自动回退到 HTTP（会话范围内永久切换）
- 懒连接建立 + 连接预热（`generate=false` 初始请求）
- 增量 WebSocket 请求——只发送与前一请求的差异
- `mpsc` 通道（容量 1600 事件）+ `CancellationToken` 消费者丢弃检测

**对 BAGEL 的借鉴**：
- 双传输 + 自动回退是生产级质量的标准做法
- 增量请求可以大幅减少重复 token 的发送
- 我们可以直接用 Anthropic 的 HTTP streaming API，但需要实现类似的传输回退

#### 3.4.4 上下文压缩

**压缩系统** (`core/src/compact.rs`)：
- 两种策略：**本地压缩**（内联总结）和**远程压缩**（服务器端 `/responses/compact`）
- `CompactionReason`：`AutoPreTurn`（回合前自动）、`AutoMidTurn`（回合中自动）、`Manual`
- 注入压缩提示 (`compact/prompt.md`)
- 将旧历史替换为压缩摘要 + 最近 N 条消息

**上下文注入片段** (`core/src/context/`)：
- `environment_context.rs` — 注入 shell 信息、OS、工作目录
- `user_instructions.rs` — `AGENTS.md` / `CODEX.md` 项目指令
- `permissions_instructions.rs` — 当前权限 profile 描述
- `skill_instructions.rs` / `plugin_instructions.rs` — 可用技能/插件
- `fragment.rs` — 可组合的上下文片段构建器

**对 BAGEL 的借鉴**：
- 上下文片段构建器模式——每个上下文来源独立构建，最后组合
- 回合前 vs 回合中两种压缩触发时机值得区分

#### 3.4.5 审批/自主模式

```rust
enum AskForApproval {
    UnlessTrusted,    // "suggest" 模式 — 只自动批准安全读命令
    OnFailure,        // [已弃用]
    OnRequest,        // "auto-edit" 模式 — 模型决定何时询问（默认）
    Granular(...),    // 细粒度 — 按类别单独控制（shell/文件/MCP/补丁）
    Never,            // "full-auto" — 永不询问，非交互
}
```

**执行策略引擎** (`execpolicy/`)：
- 基于前缀的命令允许/拒绝规则
- 按程序名映射规则列表
- 网络规则：按域/协议控制出站访问
- 从 TOML 配置加载
- `Decision::Allow` / `Decision::Deny` 二元决策

**对 BAGEL 的借鉴**：
- `Granular` 模式的细粒度控制比 Claude Code 的 5 种模式更灵活
- 执行策略引擎的前缀匹配 + 网络域过滤可以直接移植到 Python
- `OnRequest` 模式（让模型决定何时询问）是一个很好的默认值

#### 3.4.6 工具系统

**15+ 工具** (`core/src/tools/handlers/`)：

| 工具 | 说明 |
|------|------|
| `shell` | 在沙箱中执行 shell 命令 |
| `apply_patch` | 统一 diff 补丁应用 |
| `multi_agents` | 生成子 agent 协作 |
| `multi_agents_v2` | 新型 agent 间消息系统 |
| `agent_jobs` | 批量生成 agent 作业 |
| `mcp` | MCP 工具调用 |
| `tool_search` | 发现可用工具 |
| `request_user_input` | 向用户请求输入 |
| `request_permissions` | 请求提升权限 |
| `goal` | 目标跟踪系统 |
| `plan` | 计划管理 |
| `dynamic` | 运行时工具注册 |

**并行工具执行** (`core/src/tools/parallel.rs`)：
- 工具路由器 (`router.rs`) 支持每个工具的执行器调度
- 并行工具执行运行时——多个独立工具可同时运行

#### 3.4.7 配置系统

**TOML 分层配置** (`config/`)：

```rust
// 多层配置，优先级从低到高
ConfigLayerStack {
    defaults,       // 内置默认值
    user,           // ~/.codex/config.toml
    project,        // .codex/config.toml
    profile,        // profile 覆盖
    cli_overrides,  // -c key=value
}

// 内置权限 profile
":read-only"           // 只读
":workspace-write"     // 工作区可写
":danger-full-access"  // 完全访问
```

#### 3.4.8 Codex 对 BAGEL 的核心借鉴总结

| Codex 模式 | BAGEL 借鉴方向 | 优先级 |
|-----------|---------------|--------|
| `SandboxManager::transform()` — 高级权限→平台命令 | 升级 BAGEL Docker sandbox，添加 macOS Seatbelt 支持 | P0 |
| 受保护元数据路径 — `.git` 在可写目录中仍受保护 | BAGEL sandbox 已有 `.git` 排除，需加强 | P0 |
| Guardian 守护者 — 执行前 AI 风险评估 | 可与 BAGEL auditor 角色融合 | P1 |
| 执行策略引擎 — 前缀匹配 + 网络域过滤 | 替换 BAGEL 当前白名单为更灵活的策略 | P1 |
| 双传输 + 自动回退 — WebSocket/HTTP | BAGEL 需要为 Anthropic API 实现类似机制 | P1 |
| 增量上下文请求 — 只发差异 | Prompt cache 优化方向 | P2 |
| 上下文片段构建器 — 可组合注入 | 升级 BAGEL prompt_compiler | P2 |
| 回合前 vs 回合中压缩 | 区分压缩触发时机 | P2 |
| `Granular` 审批模式 — 按类别控制 | 扩展 BAGEL 权限系统 | P2 |
| `multi_agents` — 子 agent 生成 | BAGEL Genesis 框架可参考 | P3 |

---

## 第四部分：差距分析与模块级改进计划

### 4.1 核心差距总览

| 差距领域 | BAGEL 现状 | Claude Code 水平 | OpenHands 水平 | Codex 水平 | 优先级 |
|----------|-----------|-----------------|---------------|-----------|--------|
| **Agent 循环** | 单层循环 | 5 层压缩 + 7 层恢复 | 多阶段启动 | 预采样压缩 + 回合循环 | P0 |
| **重试/恢复** | 无重试 | 指数退避+抖动+熔断 | 健康检查+宽限期 | 双传输回退+Auth 恢复 | P0 |
| **权限系统** | 基础白名单 | 5 种模式+AI 分类器 | 确认模式 | 5 种模式+Granular+Guardian | P0 |
| **流式输出** | 无 | AsyncGenerator 实时流 | AsyncGenerator | WebSocket+HTTP 双传输 | P0 |
| **沙箱系统** | Docker+本地 | AST 安全分析 | Docker 多状态 | Seatbelt/Bubblewrap/Landlock/seccomp | P1 |
| **上下文管理** | 80KB 阈值压缩 | 5 种压缩策略 | 6 种 Condenser | 本地+远程双策略压缩 | P1 |
| **工具并发** | 串行 | 安全分组并行 | - | 并行工具执行运行时 | P1 |
| **执行策略** | 白名单/黑名单 | - | - | 前缀匹配+网络域过滤 | P1 |
| **状态持久化** | SQLite 事件源 | JSONL 乐观并发 | 事件抽象+多后端 | JSONL rollout | P1 |
| **可观测性** | logging | 内建 analytics | 事件回调 | 生命周期钩子 | P2 |
| **配置系统** | YAML 静态 | 环境变量+用户设置 | TOML+多环境 | TOML 分层+profile | P2 |
| **并发模型** | 同步 | AsyncGenerator | 全 async | tokio async | P2 |

### 4.2 模块级改进详细方案

---

#### 模块 1: Agent 循环重构 (P0)

**当前问题**：
- `runtime.py` 是 2,800 行的单文件，混杂编排、工具调用、压缩、恢复逻辑
- 循环只有一层：模型调用 → 工具执行 → 下一步
- 错误时直接 raise 或返回失败，无恢复机制

**目标架构**（借鉴 Claude Code `query.ts`）：

```python
# bagel/runtime/agent_loop.py — 核心循环（~500 行）
class AgentLoop:
    """分离的 Agent 循环，借鉴 Claude Code 的多层恢复架构。"""

    async def run(self, task: CodingTask, workspace: Path) -> RunResult:
        messages = self._init_messages(task)
        terminal = Terminal.CONTINUE

        while terminal == Terminal.CONTINUE:
            # 1. 上下文压缩管线（5 层）
            messages = await self._compress_pipeline(messages)

            # 2. 模型调用（带重试）
            response = await self._call_model_with_retry(messages)

            # 3. 错误恢复层
            terminal = await self._handle_response(response, messages)

            # 4. 工具执行（并发安全分组）
            if response.has_tool_calls:
                results = await self._execute_tools(response.tool_calls)
                messages.extend(results)

        return self._build_result(messages)

    async def _compress_pipeline(self, messages: list) -> list:
        """5 层压缩管线，借鉴 Claude Code。"""
        messages = self._trim_tool_results(messages)       # 1. 工具结果裁剪
        messages = self._snip_compact(messages)             # 2. 历史截断
        messages = self._micro_compact(messages)            # 3. 轻量压缩
        messages = self._context_collapse(messages)         # 4. 分段摘要
        messages = await self._auto_compact(messages)       # 5. 完整摘要（API 调用）
        return messages

    async def _call_model_with_retry(self, messages: list) -> ModelResponse:
        """带指数退避的重试，借鉴 Claude Code withRetry。"""
        for attempt in range(self.max_retries):
            try:
                return await self.gateway.complete(messages)
            except RateLimitError as e:
                if attempt >= 3 and self._has_fallback_model():
                    return await self.gateway.complete(messages, model=self.fallback_model)
                delay = self._backoff_delay(attempt, e.retry_after)
                yield RetryEvent(attempt, delay)
                await asyncio.sleep(delay)
            except ContextOverflowError:
                messages = await self._reactive_compact(messages)
                continue
            except MaxTokensError:
                if self._can_escalate_tokens():
                    self._escalate_max_tokens()
                    continue
                raise

    async def _execute_tools(self, tool_calls: list) -> list:
        """并发安全分组执行，借鉴 Claude Code partitionToolCalls。"""
        batches = self._partition_by_safety(tool_calls)
        results = []
        for batch in batches:
            if batch.is_concurrency_safe:
                batch_results = await asyncio.gather(*[
                    self._execute_single(tc) for tc in batch.calls
                ])
            else:
                batch_results = [await self._execute_single(tc) for tc in batch.calls]
            results.extend(batch_results)
        return results
```

**参考文件**：
- Claude Code: `references/claude-code-sourcemap/restored-src/query.ts`
- Claude Code: `references/claude-code-sourcemap/restored-src/QueryEngine.ts`
- OpenCode: `references/OpenCode/internal/llm/agent/agent.go`

---

#### 模块 2: 重试与恢复系统 (P0)

**当前问题**：
- 无重试逻辑，API 调用失败直接崩溃
- 无 fallback model 机制
- 无上下文溢出恢复

**目标设计**（直接借鉴 Claude Code）：

```python
# bagel/runtime/retry.py — 通用重试基础设施
class RetryPolicy:
    """可配置的重试策略。"""
    max_retries: int = 10
    base_delay_ms: float = 500
    max_delay_ms: float = 32_000
    jitter_factor: float = 0.25

    def delay(self, attempt: int, retry_after: float | None = None) -> float:
        if retry_after:
            return retry_after * 1000
        base = min(self.base_delay_ms * (2 ** attempt), self.max_delay_ms)
        jitter = random.random() * self.jitter_factor * base
        return (base + jitter) / 1000

class PersistentRetryPolicy(RetryPolicy):
    """无值守模式的重试策略，借鉴 Claude Code。"""
    max_backoff_ms: float = 5 * 60 * 1000     # 5 分钟
    reset_cap_ms: float = 6 * 60 * 60 * 1000   # 6 小时重置
    heartbeat_interval_ms: float = 30_000       # 30 秒心跳


class CircuitBreaker:
    """熔断器 — 连续 N 次失败后暂停调用。"""
    failure_threshold: int = 5
    recovery_timeout_s: float = 60.0

    def record_success(self): ...
    def record_failure(self): ...
    def allow_request(self) -> bool: ...


async def with_retry[T](
    operation: Callable[[], Awaitable[T]],
    policy: RetryPolicy,
    should_retry: Callable[[Exception], bool],
    on_retry: Callable[[int, float], None] | None = None,
) -> AsyncGenerator[RetryEvent, T]:
    """AsyncGenerator 重试模式，借鉴 Claude Code withRetry。

    使用方式:
    async for retry_event in with_retry(op, policy, should_retry):
        # yield 重试事件给调用者（可用于 UI 展示进度）
        ...
    """
```

**具体借鉴**：
- 指数退避 + 抖动：Claude Code `query.ts` 的 `getRetryDelay`
- 前台/后台不同策略：前台重试，后台立即放弃
- 熔断器模式：OpenHands `docker_sandbox_service.py` 的健康检查
- 持久重试：Claude Code 的 `PERSISTENT_MAX_BACKOFF_MS`

---

#### 模块 3: 权限系统 (P0)

**当前问题**：
- `execution_context.py` 有基础白名单，但只有 allow/deny 二元判断
- 无用户交互式确认
- 无模式切换（plan/auto/bypass）

**目标设计**（借鉴 Claude Code 的 3 阶段决策管线）：

```python
# bagel/security/permissions.py
class PermissionMode(Enum):
    DEFAULT = "default"           # 最低信任，确认一切
    PLAN = "plan"                 # 只读模式
    ACCEPT_EDITS = "accept_edits" # 自动允许工作目录内的编辑
    AUTO = "auto"                 # AI 分类器决定
    BYPASS = "bypass"             # 跳过检查（保留安全底线）

class PermissionDecision(Enum):
    ALLOW = "allow"
    DENY = "deny"
    ASK = "ask"

@dataclass
class PermissionRule:
    """单条权限规则。"""
    tool_name: str | None         # None = 所有工具
    pattern: str | None           # 文件/命令 glob 匹配
    decision: PermissionDecision

class PermissionEngine:
    """权限决策引擎，3 阶段管线。"""

    def __init__(self, mode: PermissionMode, rules: list[PermissionRule]):
        self.mode = mode
        self.deny_rules = [r for r in rules if r.decision == DENY]
        self.ask_rules = [r for r in rules if r.decision == ASK]
        self.allow_rules = [r for r in rules if r.decision == ALLOW]

    async def check(self, tool: Tool, input: dict, context: Context) -> PermissionDecision:
        """3 阶段决策管线。"""
        # Stage 1: 规则匹配 (deny > ask > tool internal > safety)
        for rule in self.deny_rules:
            if self._matches(rule, tool, input):
                return DENY
        for rule in self.ask_rules:
            if self._matches(rule, tool, input):
                return ASK

        # Stage 2: 工具自身权限检查
        tool_result = await tool.check_permissions(input, context)
        if tool_result == DENY:
            return DENY

        # Stage 3: 模式检查
        if self.mode == BYPASS:
            return ALLOW
        if self.mode == PLAN and not tool.is_read_only(input):
            return DENY
        if self.mode == AUTO:
            return await self._ai_classify(tool, input, context)

        # 默认: 对写操作 ask，读操作 allow
        return ASK if not tool.is_read_only(input) else ALLOW

    async def _ai_classify(self, tool, input, context) -> PermissionDecision:
        """AI 分类器 — 用轻量模型判断操作是否安全。"""
        prompt = self._build_classification_prompt(tool, input, context)
        response = await self.classifier_model.complete(prompt)
        return self._parse_classification(response)
```

**配置文件**（借鉴 Claude Code `.claude/settings.json` + OpenHands TOML）：

```yaml
# ~/.bagel/settings.yaml
permissions:
  mode: default  # default | plan | auto | bypass

  rules:
    - tool: bash
      pattern: "rm *"
      decision: deny
    - tool: file_edit
      pattern: "*.env"
      decision: ask
    - tool: file_read
      decision: allow

  auto_mode:
    classifier_model: claude-haiku-4-5-20251001
    whitelist_tools: [file_read, search_dir, glob]
```

---

#### 模块 4: 流式输出系统 (P0)

**当前问题**：
- 模型调用是阻塞式的，用户等待时无任何反馈
- 无 streaming response 处理

**目标设计**（借鉴 Claude Code AsyncGenerator + OpenCode channel）：

```python
# bagel/runtime/streaming.py
from enum import Enum
from typing import AsyncGenerator
from dataclasses import dataclass

class StreamEventType(Enum):
    THINKING = "thinking"               # 模型在思考
    TEXT_DELTA = "text_delta"           # 文本增量
    TOOL_USE_START = "tool_use_start"   # 工具开始执行
    TOOL_USE_PROGRESS = "tool_use_progress"  # 工具执行进度
    TOOL_USE_RESULT = "tool_use_result"      # 工具执行结果
    TOOL_USE_ERROR = "tool_use_error"        # 工具执行错误
    RETRY = "retry"                     # 重试事件
    COMPRESSION = "compression"         # 上下文压缩事件
    ERROR = "error"                     # 错误事件
    COMPLETE = "complete"               # 完成

@dataclass
class StreamEvent:
    type: StreamEventType
    data: dict

class StreamEmitter:
    """事件发射器，连接 Agent 循环和 UI。"""

    def __init__(self):
        self._queue: asyncio.Queue[StreamEvent] = asyncio.Queue()

    async def emit(self, event: StreamEvent):
        await self._queue.put(event)

    async def listen(self) -> AsyncGenerator[StreamEvent, None]:
        while True:
            event = await self._queue.get()
            yield event
            if event.type == StreamEventType.COMPLETE:
                break


# bagel/models/providers/anthropic_streaming.py
class AnthropicStreamingProvider:
    """流式 Anthropic API 调用。"""

    async def complete_stream(
        self, messages: list, tools: list, emitter: StreamEmitter
    ) -> ModelResponse:
        accumulated = []
        async with self.client.messages.stream(
            model=self.model_id,
            messages=messages,
            tools=tools,
        ) as stream:
            async for event in stream:
                if event.type == "content_block_delta":
                    if event.delta.type == "thinking_delta":
                        await emitter.emit(StreamEvent(THINKING, {"text": event.delta.thinking}))
                    elif event.delta.type == "text_delta":
                        await emitter.emit(StreamEvent(TEXT_DELTA, {"text": event.delta.text}))
                elif event.type == "content_block_start":
                    if event.content_block.type == "tool_use":
                        await emitter.emit(StreamEvent(TOOL_USE_START, {
                            "tool": event.content_block.name,
                            "id": event.content_block.id,
                        }))

        return self._accumulate_response(accumulated)
```

**终端渲染**（借鉴 Claude Code 的 Ink 组件）：

```python
# bagel/cli/renderers/streaming_renderer.py
class StreamingRenderer:
    """实时流式渲染到终端。"""

    async def render(self, events: AsyncGenerator[StreamEvent, None]):
        async for event in events:
            if event.type == THINKING:
                self._show_thinking_spinner(event.data["text"])
            elif event.type == TEXT_DELTA:
                self._append_text(event.data["text"])
            elif event.type == TOOL_USE_START:
                self._show_tool_start(event.data["tool"])
            elif event.type == TOOL_USE_PROGRESS:
                self._update_tool_progress(event.data)
            elif event.type == TOOL_USE_RESULT:
                self._show_tool_result(event.data)
            elif event.type == COMPLETE:
                self._show_completion()
```

---

#### 模块 5: 上下文管理系统 (P1)

**当前问题**：
- 仅有一个 80KB 字符阈值触发 `summarize_history`
- 无分层压缩策略
- 无 prompt cache 利用

**目标设计**（融合 Claude Code 5 层压缩 + OpenHands 6 种 Condenser）：

```python
# bagel/runtime/compaction.py
class CompactionPipeline:
    """5 层压缩管线。"""

    def __init__(self, gateway: ModelGateway, budget: TokenBudget):
        self.gateway = gateway
        self.budget = budget

    async def compact(self, messages: list[Message]) -> list[Message]:
        """按需压缩，从轻到重。"""
        usage = self._token_usage(messages)

        # 层 1: 工具结果裁剪 — 始终执行
        messages = self._trim_tool_results(messages, max_chars=5000)

        # 层 2: 历史截断 — 超过 80% 预算时
        if usage > self.budget.soft_limit * 0.8:
            messages = self._snip_compact(messages, keep_recent=10)

        # 层 3: 轻量压缩 — 超过 90% 时
        if usage > self.budget.soft_limit * 0.9:
            messages = self._micro_compact(messages)

        # 层 4: 分段摘要 — 超过 95% 时
        if usage > self.budget.soft_limit * 0.95:
            messages = await self._context_collapse(messages, segment_size=20)

        # 层 5: 完整摘要 — 溢出时
        if self._token_usage(messages) > self.budget.hard_limit:
            messages = await self._auto_compact(messages)

        return messages

    def _trim_tool_results(self, messages: list, max_chars: int) -> list:
        """裁剪过长的工具结果，保留首尾。"""
        result = []
        for msg in messages:
            if msg.role == "tool" and len(msg.content) > max_chars:
                half = max_chars // 2
                msg.content = msg.content[:half] + "\n...[truncated]...\n" + msg.content[-half:]
            result.append(msg)
        return result

    async def _context_collapse(self, messages: list, segment_size: int) -> list:
        """分段摘要 — 将历史分为多段，每段独立压缩。"""
        if len(messages) <= segment_size:
            return messages

        # 保留系统消息 + 最近 N 条
        system_msgs = [m for m in messages if m.role == "system"]
        recent = messages[-segment_size:]
        older = messages[len(system_msgs):-segment_size]

        # 分段压缩
        segments = [older[i:i+segment_size] for i in range(0, len(older), segment_size)]
        summaries = []
        for seg in segments:
            summary = await self._summarize_segment(seg)
            summaries.append(Message(role="system", content=f"[历史摘要] {summary}"))

        return system_msgs + summaries + recent

    async def _auto_compact(self, messages: list) -> list:
        """完整摘要 — 用一次 API 调用压缩整个对话。"""
        system_msgs = [m for m in messages if m.role == "system"]
        conversation = [m for m in messages if m.role != "system"]

        summary_prompt = "请用简洁的要点总结以下对话的关键决策、发现和当前状态：\n"
        for msg in conversation[-50:]:
            summary_prompt += f"[{msg.role}] {msg.content[:200]}\n"

        summary = await self.gateway.complete(
            messages=[{"role": "user", "content": summary_prompt}],
            model="claude-haiku-4-5-20251001",  # 用便宜模型做摘要
        )

        return system_msgs + [Message(role="system", content=f"[对话摘要]\n{summary}")]
```

**Prompt Cache 利用**（借鉴 Claude Code）：

```python
# bagel/runtime/cache_strategy.py
class PromptCacheStrategy:
    """优化 prompt cache 命中率。"""

    def organize_messages(self, messages: list) -> list:
        """按 cache 友好顺序排列消息。

        借鉴 Claude Code 的策略：
        - 系统提示放在最前面（cache 前缀稳定）
        - 内置工具定义放在 MCP 工具之前（保持 cache 边界）
        - 用户上下文放在前面，系统上下文放在后面
        """
        system = [m for m in messages if m.role == "system"]
        user_context = [m for m in messages if m.role == "user" and m.is_context]
        conversation = [m for m in messages if m.role not in ("system",) and not m.is_context]

        # 系统提示 + 工具定义 = cache 前缀
        # 用户上下文 + 对话 = cache 后缀
        return system + user_context + conversation
```

---

#### 模块 6: 工具系统升级 (P1)

**当前问题**：
- 工具缺少 `is_read_only`、`is_concurrency_safe` 标记
- 无渲染方法（终端显示依赖 print）
- 无工具进度回调

**目标设计**（借鉴 Claude Code 的 Tool 接口）：

```python
# bagel/aci/tool_protocol.py — 升级后的工具协议
from typing import Protocol, Any, Callable, Awaitable
from dataclasses import dataclass

@dataclass
class ToolInfo:
    name: str
    description: str
    parameters: dict  # JSON Schema
    required: list[str]

@dataclass
class ToolResult:
    success: bool
    output: str
    error: str | None = None
    metadata: dict[str, Any] | None = None

class Tool(Protocol):
    """BAGEL 工具协议 — 安全默认值 + 渲染接口。"""

    # ── 标识 ──
    @property
    def info(self) -> ToolInfo: ...

    # ── 安全标记（fail-closed 默认值）──
    def is_read_only(self, input: dict) -> bool:
        """默认 False — 假设写操作。"""
        return False

    def is_concurrency_safe(self, input: dict) -> bool:
        """默认 False — 假设不安全。"""
        return False

    def is_enabled(self) -> bool:
        """默认 True。"""
        return True

    # ── 权限检查 ──
    async def check_permissions(self, input: dict, context: Any) -> PermissionDecision:
        """默认 allow。"""
        return PermissionDecision.ALLOW

    # ── 执行 ──
    async def run(self, input: dict, context: Any,
                  on_progress: Callable[[dict], Awaitable[None]] | None = None) -> ToolResult: ...

    # ── 渲染（终端 UI）──
    def render_start(self, input: dict) -> str:
        """工具开始时的终端显示。"""
        return f"  {self.info.name}({self._summarize_input(input)})"

    def render_result(self, result: ToolResult) -> str:
        """工具完成时的终端显示。"""
        status = "✓" if result.success else "✗"
        return f"  {status} {self.info.name}: {result.output[:200]}"

    def render_error(self, error: str) -> str:
        """工具出错时的终端显示。"""
        return f"  ✗ {self.info.name}: {error}"

    def render_progress(self, data: dict) -> str:
        """工具进度时的终端显示。"""
        return f"  ... {self.info.name}: {data.get('message', '')}"

    def _summarize_input(self, input: dict) -> str:
        """简短输入摘要。"""
        return ", ".join(f"{k}={str(v)[:50]}" for k, v in input.items())
```

**具体工具升级示例**：

```python
# bagel/aci/navigation.py — 升级 ViewFileTool
class ViewFileTool:
    """读取文件内容，安全默认值。"""

    @property
    def info(self) -> ToolInfo:
        return ToolInfo(
            name="view_file",
            description="读取文件内容，支持行号范围",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "文件路径"},
                    "start_line": {"type": "integer", "description": "起始行号"},
                    "end_line": {"type": "integer", "description": "结束行号"},
                },
                "required": ["path"],
            },
        )

    def is_read_only(self, input: dict) -> bool:
        return True  # 读取文件是只读的

    def is_concurrency_safe(self, input: dict) -> bool:
        return True  # 并发读取安全

    async def check_permissions(self, input: dict, context: Any) -> PermissionDecision:
        path = Path(input["path"])
        # 拒绝读取 .env、credentials 等敏感文件
        if path.name in SENSITIVE_FILES:
            return PermissionDecision.ASK
        return PermissionDecision.ALLOW

    async def run(self, input: dict, context: Any, on_progress=None) -> ToolResult:
        path = validate_path_in_workspace(context.workspace, input["path"])
        if path is None:
            return ToolResult(False, "", f"路径超出工作区: {input['path']}")

        content = self._read_windowed(path, input.get("start_line"), input.get("end_line"))
        return ToolResult(True, content, metadata={"path": str(path), "total_lines": ...})

    def render_start(self, input: dict) -> str:
        return f"  📄 Reading {input['path']}" + (f":{input['start_line']}-{input['end_line']}" if "start_line" in input else "")
```

---

#### 模块 7: 状态持久化升级 (P1)

**当前问题**：
- SQLite 事件源可工作但缺少跨 run 查询
- 无会话恢复能力
- 无对话导出

**目标设计**（借鉴 Claude Code JSONL + OpenHands 多后端）：

```python
# bagel/persistence/session.py
class SessionStore:
    """会话持久化，JSONL 追加 + SQLite 索引。"""

    async def append(self, session_id: str, entry: dict) -> bool:
        """JSONL 追加写入，乐观并发控制。"""
        entry["uuid"] = str(uuid4())
        entry["timestamp"] = datetime.utcnow().isoformat()

        line = json.dumps(entry, ensure_ascii=False) + "\n"
        path = self._session_path(session_id)

        async with self._lock:
            # 原子写入：先写临时文件，再 rename
            tmp = path.with_suffix(".tmp")
            tmp.write_text(line, append=True)
            os.replace(str(tmp), str(path))

        # 更新 SQLite 索引
        await self._index_entry(session_id, entry)
        return True

    async def load(self, session_id: str) -> list[dict]:
        """加载完整会话。"""
        path = self._session_path(session_id)
        if not path.exists():
            return []
        entries = []
        for line in path.read_text().strip().split("\n"):
            if line.strip():
                entries.append(json.loads(line))
        return entries

    async def resume(self, session_id: str) -> "Session | None":
        """恢复之前的会话。"""
        entries = await self.load(session_id)
        if not entries:
            return None
        return Session.from_entries(entries)
```

---

#### 模块 8: 模型网关完善 (P2)

**当前问题**：
- 有成本计算但无实际 API 调用实现
- 无流式支持
- 无缓存利用率跟踪

**目标设计**（借鉴 OpenCode Provider 接口）：

```python
# bagel/models/provider_protocol.py
class ModelProvider(Protocol):
    """统一的模型提供者接口。"""

    async def complete(self, request: ModelRequest) -> ModelResponse: ...
    async def complete_stream(self, request: ModelRequest) -> AsyncGenerator[StreamChunk, None]: ...
    def model_info(self) -> ModelInfo: ...

@dataclass
class ModelInfo:
    id: str
    context_window: int
    max_output_tokens: int
    supports_tool_use: bool
    supports_streaming: bool
    supports_thinking: bool
    supports_vision: bool
    cost_per_1m_input: float
    cost_per_1m_output: float
    cost_per_1m_cached_input: float  # 缓存输入成本

@dataclass
class ModelRequest:
    messages: list[dict]
    model: str
    tools: list[dict] | None = None
    max_tokens: int | None = None
    temperature: float = 0.0
    stream: bool = False
    system: str | None = None
    cache_control: list[dict] | None = None  # Anthropic cache control

@dataclass
class ModelResponse:
    content: str
    tool_calls: list[ToolCall]
    usage: TokenUsage
    cost: float
    cached: bool  # 是否命中缓存

@dataclass
class TokenUsage:
    input_tokens: int
    output_tokens: int
    cache_read_tokens: int = 0   # Anthropic prompt cache
    cache_write_tokens: int = 0
```

---

#### 模块 9: 配置系统升级 (P2)

**当前问题**：
- 仅 YAML 静态配置
- 无环境变量覆盖
- 无用户级 vs 项目级配置

**目标设计**（借鉴 OpenHands TOML + Claude Code settings）：

```python
# bagel/config/layered.py
class LayeredConfig:
    """分层配置系统。"""

    # 优先级从低到高:
    # 1. 内置默认值
    # 2. ~/.bagel/config.yaml（用户级）
    # 3. .bagel/config.yaml（项目级）
    # 4. 环境变量 BAGEL_*
    # 5. 命令行参数

    def __init__(self):
        self._layers: list[dict] = []
        self._load_defaults()
        self._load_user_config()
        self._load_project_config()
        self._load_env_vars()

    def get(self, key: str, default: Any = None) -> Any:
        """从高优先级到低优先级查找。"""
        for layer in reversed(self._layers):
            if key in layer:
                return layer[key]
        return default

    def _load_env_vars(self):
        """加载 BAGEL_ 前缀的环境变量。"""
        env_config = {}
        for key, value in os.environ.items():
            if key.startswith("BAGEL_"):
                config_key = key[6:].lower()
                env_config[config_key] = self._parse_env_value(value)
        self._layers.append(env_config)
```

---

#### 模块 10: 可观测性 (P2)

**当前问题**：
- 仅 `logging.basicConfig`
- 无结构化日志
- 无性能指标
- 无追踪

**目标设计**（借鉴 OpenHands 事件回调 + Claude Code analytics）：

```python
# bagel/observability/tracing.py
@dataclass
class Span:
    operation: str          # "model_call", "tool_execute", "compaction"
    start_time: float
    end_time: float | None = None
    metadata: dict = field(default_factory=dict)
    status: str = "ok"      # "ok" | "error" | "timeout"
    children: list["Span"] = field(default_factory=list)

class Tracer:
    """轻量级追踪器，输出 JSONL 供分析。"""

    def start_span(self, operation: str, **metadata) -> Span: ...
    def end_span(self, span: Span, status: str = "ok"): ...

    def write_trace(self, path: Path):
        """导出 trace 为 JSONL。"""
        for span in self._spans:
            record = {
                "operation": span.operation,
                "duration_ms": (span.end_time - span.start_time) * 1000,
                "status": span.status,
                "metadata": span.metadata,
            }
            path.write_text(json.dumps(record) + "\n", append=True)
```

---

## 第五部分：工程实施路线图

### Phase 0: 基础设施准备（1 周）

**目标**：让 BAGEL 能在单个 SWE-bench task 上端到端运行

```
□ 安装 swebench Python 包
□ 验证 Docker 环境（pull swebench 镜像）
□ 配置 Anthropic API key
□ 运行 1 个 vanilla baseline task 端到端
□ 运行 1 个 BAGEL agent task 端到端
□ 确认 JSONL 输出格式正确
```

### Phase 1: 核心循环重构（2-3 周）

**目标**：Agent 循环达到 Claude Code 的工程质量

```
□ 拆分 runtime.py（2,800 行 → 多个模块）
  ├── bagel/runtime/agent_loop.py     # 核心循环
  ├── bagel/runtime/compaction.py     # 压缩管线
  ├── bagel/runtime/retry.py          # 重试系统
  ├── bagel/runtime/streaming.py      # 流式输出
  └── bagel/runtime/types.py          # 共享类型

□ 实现 RetryPolicy + CircuitBreaker
□ 实现 5 层压缩管线
□ 实现 AsyncGenerator 流式输出
□ 重构工具系统 — 添加安全标记和渲染方法
□ 实现权限系统 3 阶段决策管线
□ 工具并发安全分组执行

验证标准：
- 单个 SWE-bench task 成功运行
- API 错误时自动重试，不崩溃
- 终端实时显示工具执行进度
- 上下文溢出时自动压缩
```

### Phase 2: 生产化（2 周）

**目标**：达到可日常使用的 CLI 工具质量

```
□ 模型网关完善 — 流式 API 调用
□ Prompt cache 利用率优化
□ 分层配置系统（用户级 + 项目级 + 环境变量）
□ 会话持久化与恢复
□ 可观测性基础（结构化 trace）
□ 错误信息人性化（不再显示 traceback）
□ 进度条和状态指示器

验证标准：
- 可以日常用于真实的 coding 任务
- 中断后可以恢复
- API 调用成本可追踪
```

### Phase 3: 高级特性（2 周）

**目标**：差异化竞争力

```
□ BAGEL belief attribution 集成到新循环
□ 多 agent 并行（executor + auditor 并发）
□ LSP 集成（借鉴 OpenCode）
□ MCP server 模式（借鉴 Claude Code）
□ Skill/插件系统（借鉴 OpenHands）
□ 自动测试发现与执行
□ Git 集成（自动 commit，PR 创建）

验证标准：
- BAGEL agent 在 SWE-bench 上优于 vanilla baseline
- 可以作为 MCP server 被其他工具调用
- LSP 提供代码智能
```

### Phase 4: SWE-bench 正式实验（2 周）

**目标**：产出论文级别的实验结果

```
□ Phase 0 试飞：20 task × 5 agent
□ Phase 1 全量：100+ task × 5 agent
□ Phase 2 诊断：21 task × 4 tier
□ Phase 3 消融：13 项消融实验
□ 统计分析：Bootstrap CI + McNemar + Cohen's d
□ 生成论文图表和表格
```

---

## 第六部分：关键参考文件索引

### 需要深入研读的文件

| 参考来源 | 文件路径 | 学习重点 |
|----------|---------|---------|
| Claude Code | `references/claude-code-sourcemap/restored-src/query.ts` | Agent 循环、5 层压缩、7 层恢复 |
| Claude Code | `references/claude-code-sourcemap/restored-src/Tool.ts` | Tool 接口、buildTool 安全默认值 |
| Claude Code | `references/claude-code-sourcemap/restored-src/QueryEngine.ts` | Session 管理、SDK 转换 |
| Claude Code | `references/claude-code-sourcemap/restored-src/tools/` | 40+ 工具实现 |
| Claude Code | `references/claude-code-deobfuscation/claude-code/` | 去混淆版源码 |
| Claude Code | `references/claude-code-study/docs/` | 中文架构分析文档（37 篇） |
| OpenHands | `references/OpenHands/openhands/app_server/sandbox/` | Docker 沙箱服务 |
| OpenHands | `references/OpenHands/config.template.toml` | 配置系统模板 |
| OpenHands | `references/OpenHands/openhands/app_server/app_conversation/` | 对话管理 |
| OpenCode | `references/OpenCode/internal/llm/agent/` | Agent 循环 |
| OpenCode | `references/OpenCode/internal/llm/tools/` | 工具实现 |
| OpenCode | `references/OpenCode/internal/llm/provider/` | Provider 抽象 |
| OpenCode | `references/OpenCode/internal/tui/` | Bubble Tea TUI |
| **Codex** | `references/Codex/codex-rs/sandboxing/src/` | **跨平台沙箱系统（Seatbelt/Bubblewrap/Landlock）** |
| **Codex** | `references/Codex/codex-rs/sandboxing/src/manager.rs` | **SandboxManager 权限→平台命令转换** |
| **Codex** | `references/Codex/codex-rs/core/src/guardian/` | **AI 安全审查守护者** |
| **Codex** | `references/Codex/codex-rs/core/src/session/turn.rs` | **回合循环、预采样压缩** |
| **Codex** | `references/Codex/codex-rs/core/src/client.rs` | **双传输（WebSocket/HTTP）+ 自动回退** |
| **Codex** | `references/Codex/codex-rs/core/src/compact.rs` | **本地/远程双策略压缩** |
| **Codex** | `references/Codex/codex-rs/execpolicy/` | **执行策略引擎（前缀匹配 + 网络过滤）** |
| **Codex** | `references/Codex/codex-rs/config/src/` | **TOML 分层配置系统** |
| **Codex** | `references/Codex/codex-rs/core/src/tools/handlers/` | **15+ 工具实现（含 multi_agents）** |
| **Codex** | `references/Codex/codex-rs/protocol/src/protocol.rs` | **审批模式定义（5 种）** |

### BAGEL 需要修改的文件

| 文件 | 改动类型 | 说明 |
|------|---------|------|
| `bagel/runtime.py` | 拆分 | 2,800 行拆分为 runtime/ 包 |
| `bagel/aci/*.py` | 升级 | 添加安全标记、渲染方法 |
| `bagel/models/gateway.py` | 扩展 | 添加流式、重试、缓存 |
| `bagel/sandbox/*.py` | 小改 | 添加 volume 验证、容器监控 |
| `bagel/cli/main.py` | 扩展 | 流式渲染、权限交互 |
| `bagel/event_store/` | 扩展 | 会话恢复、跨 run 查询 |
| 新增 `bagel/runtime/` | 新建 | 核心循环拆分 |
| 新增 `bagel/security/permissions.py` | 新建 | 权限决策引擎 |
| 新增 `bagel/runtime/streaming.py` | 新建 | 流式输出系统 |
| 新增 `bagel/runtime/compaction.py` | 新建 | 5 层压缩管线 |
| 新增 `bagel/runtime/retry.py` | 新建 | 重试基础设施 |
| 新增 `bagel/observability/` | 新建 | 追踪和指标 |

---

## 第七部分：设计原则

### 工程原则

1. **安全默认值 (Fail-Closed Defaults)**：工具默认假设不安全、写操作、不可并发，只有显式标记才能覆盖
2. **分层恢复 (Layered Recovery)**：错误恢复不是一层 try-catch，而是 5-7 层防线
3. **渐进压缩 (Progressive Compaction)**：从轻量截断到完整摘要，按需升级
4. **事件驱动 (Event-Driven)**：所有状态变化通过事件流，支持重放和审计
5. **流式优先 (Streaming-First)**：从第一天起就支持流式输出和进度展示
6. **配置分层 (Layered Config)**：默认值 < 用户配置 < 项目配置 < 环境变量 < 命令行

### 借鉴原则

- **不照抄代码**，而是理解设计模式后用 Python 原生方式实现
- **每个借鉴都要记录来源**，方便将来追溯和理解设计意图
- **保持 BAGEL 的核心差异**（belief attribution layer），不因借鉴而丢失特色
- **优先解决 blocking 问题**：先让东西跑起来，再优化体验

---

## 附录：术语对照

| 英文 | 中文 | 说明 |
|------|------|------|
| Agent Loop | Agent 循环 | 模型调用→工具执行→下一步的主循环 |
| Compaction | 压缩 | 上下文窗口管理，减少 token 消耗 |
| Fail-Closed | 安全默认值 | 默认拒绝，需要显式允许 |
| Prompt Cache | 提示缓存 | Anthropic 的 prompt caching，减少重复输入成本 |
| Permission Mode | 权限模式 | 用户可选择的信任级别 |
| Circuit Breaker | 熔断器 | 连续失败后暂停调用，防止级联故障 |
| Condenser | 压缩器 | OpenHands 的上下文压缩策略 |
| PubSub | 发布订阅 | 事件驱动的组件通信模式 |
| Seatbelt | macOS 沙箱机制 | macOS 原生 sandbox-exec + SBPL 策略语言 |
| Bubblewrap | Linux 命名空间隔离 | Flatpak 团队的 Linux 容器沙箱工具 |
| Landlock | Linux LSM | Linux 内核级文件系统访问控制 |
| Seccomp BPF | 系统调用过滤 | 限制进程可用的系统调用 |
| Guardian | 守护者 | Codex 的 AI 风险评估系统，执行前审查命令 |
| Exec Policy | 执行策略 | 基于前缀的命令允许/拒绝规则引擎 |
| Rollout | 会话转储 | Codex 的 JSONL 会话持久化格式 |
| Granular Approval | 细粒度审批 | 按类别（shell/文件/MCP/补丁）分别控制审批 |
