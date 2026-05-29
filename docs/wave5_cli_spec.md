# BAGEL-Coder Wave 5: CLI 详细执行规格

> 目标：构建一个与 Claude Code / OpenCode 同水准的终端交互界面。
> 本文档是 coding agent 可直接执行的完整实现规格，不是概念设计。

---

## 1. 竞品 UI/UX 核心标准（必须达到的 baseline）

### 1.1 Claude Code 的核心 UX 特征

| 特征 | 实现方式 | 用户体验 |
|------|---------|---------|
| **双缓冲渲染** | front/back frame buffer，dirty-cell blit | 无闪烁，60fps |
| **结构化 diff** | 6 色差分 token（line-bg + word-highlight） | 精确看到改了什么 |
| **流式 markdown** | 增量 lexer + lazy syntax highlight | 实时看到输出，无卡顿 |
| **权限对话框** | 独立 bordered dialog，Yes/No/Never | 用户能控制每一步 |
| **会话恢复** | `--continue` / `--resume` + session picker | 不丢失上下文 |
| **外部编辑器** | Ctrl+G 打开 $EDITOR | 复杂输入不痛苦 |
| **Vim 模式** | NORMAL/INSERT/VISUAL + motions | Vim 用户的肌肉记忆 |
| **自动补全** | `/` commands, `@` files, `!` shell | 快速操作 |
| **紧凑显示** | MCP calls 折叠为 "Called slack 3 times" | 不浪费屏幕空间 |
| **token 统计** | 实时显示 token/cost/使用率 | 用户知道花多少钱 |

### 1.2 OpenCode 的核心 UX 特征

| 特征 | 实现方式 | 用户体验 |
|------|---------|---------|
| **Agent 切换** | Tab 键切换 Build/Plan/Custom agents | 一键切换工作模式 |
| **Leader key** | Ctrl+X 前缀 + 后续按键 | 全键盘操作 |
| **会话时间线** | Parent/child fork 树状可视化 | 查看对话分支历史 |
| **完整主题系统** | JSON theme + 12+ diff color tokens | 可定制外观 |
| **@file 引用** | `@filename` fuzzy search 并包含文件内容 | 直接引用代码 |
| **!shell 模式** | `!command` 直接执行 shell | 无需切换终端 |
| **侧问 (/btw)** | 不影响历史记录的临时提问 | 随时问小问题 |
| **桌面通知** | 完成时弹通知 + 声音 | 长任务不用盯着看 |

---

## 2. BAGEL CLI 完整规格

### 2.1 入口命令系统

```bash
# 交互模式
bagel                          # 在当前目录启动交互式 TUI
bagel chat                     # 同上（显式子命令）
bagel chat --model glm-5.1     # 指定模型
bagel chat --mode auto         # 指定权限模式

# 单次任务模式
bagel run "Fix the broadcasting bug in parser.py"
bagel run --task task.json
bagel run --diff               # 完成后输出 diff

# Benchmark 模式
bagel bench --config configs/swebench_50.yaml
bagel bench --config configs/mechanism_dev_v2.yaml --parallel 4

# 历史与报告
bagel history                  # 列出最近 20 个 run
bagel history --all            # 列出所有 run
bagel show <run_id>            # 查看某个 run 的详细报告
bagel export <run_id> --format json
bagel export <run_id> --format markdown

# 配置
bagel config init              # 交互式配置向导
bagel config set models.executor.model glm-5.1
bagel config get models.executor.model
bagel config list              # 显示当前所有配置
bagel config path              # 显示配置文件路径

# 诊断
bagel doctor                   # 检查环境、模型连通性、依赖
bagel version                  # 版本信息
```

### 2.2 项目结构

```
bagel/
  cli/
    __init__.py
    main.py                # Typer 入口：所有子命令注册
    chat/
      __init__.py
      session.py           # 会话管理（创建、恢复、持久化）
      repl.py              # 主 REPL 循环（input → agent → output）
      input_handler.py     # 输入处理（补全、历史、多行、vim）
      permissions.py       # 权限检查与确认对话框
      commands.py          # /slash 命令注册与分发
    tui/
      __init__.py
      app.py               # Textual App 主类
      screens/
        __init__.py
        chat_screen.py     # 主聊天界面
        session_screen.py  # 会话选择器
        belief_screen.py   # Belief 可视化
        audit_screen.py    # Audit 结果展示
        config_screen.py   # 配置编辑器
        help_screen.py     # 帮助页面
      widgets/
        __init__.py
        message_list.py    # 消息列表（自动滚动）
        message_bubble.py  # 单条消息渲染
        tool_call.py       # 工具调用展示（可折叠）
        diff_view.py       # Diff 渲染（side-by-side / stacked）
        belief_card.py     # Belief 状态卡片
        evidence_table.py  # Evidence Matrix 表格
        spinner.py         # 加载动画
        status_bar.py      # 底部状态栏
        input_box.py       # 输入框（支持补全、历史、多行）
        permission_dialog.py  # 权限确认对话框
        token_meter.py     # Token 使用率指示器
      render/
        __init__.py
        markdown.py        # Markdown → Rich 渲染
        syntax.py          # 代码语法高亮
        diff.py            # Diff 着色与格式化
        theme.py           # 主题系统
    display/
      __init__.py
      belief_display.py    # Belief 格式化输出
      audit_display.py     # Audit 结果格式化
      metrics_display.py   # Metrics/Report 格式化
    config/
      __init__.py
      settings.py          # 配置加载/保存/合并
      wizard.py            # 配置向导
    themes/
      __init__.py
      default_dark.py      # 内置暗色主题
      default_light.py     # 内置亮色主题
      bagel_dark.py        # BAGEL 品牌暗色主题
      bagel_light.py       # BAGEL 品牌亮色主题
configs/
  bagel.yaml               # 全局配置
```

### 2.3 TUI 框架选择：Textual

**选择理由**：

| 框架 | 语言 | 优势 | 劣势 |
|------|------|------|------|
| **Textual** (Python) | Python | 原生 Python（与 BAGEL 同语言），组件化，CSS 布局，Rich 集成 | 性能略低于 Go |
| Bubble Tea (Go) | Go | 极致性能 | 需重写全部 BAGEL 逻辑 |
| Ink (JS/React) | JS | React 模型 | 需完全不同技术栈 |

**Textual 的关键优势**：
- Python 原生，与 BAGEL runtime 零摩擦集成
- 内置 CSS 布局引擎（类似 Web 开发）
- Rich 库集成（已有 markdown, syntax highlighting, table 支持）
- 组件化开发（Widget, Screen, App 三层）
- 事件驱动架构（on_key, on_click, on_mount）
- 响应式属性（reactive attributes 自动重渲染）
- 支持 mouse, scroll, focus 导航

**Textual 性能优化**：
- `_compositor` 脏区域标记（只重绘变化部分）
- `lazy` 属性延迟加载 off-screen widgets
- `Worker` 线程池执行耗时操作
- `Timer` 定时器避免 busy-wait

### 2.4 主界面布局

```
┌─ BAGEL-Coder ─ glm-5.1 ─ ~/code/myapp ─ [Build] ── Iter 2/15 ──┐
│                                                                    │
│  ╭─ You ────────────────────────────────────────────────────╮     │
│  │ Fix the broadcasting error in batch_processor.py         │     │
│  ╰──────────────────────────────────────────────────────────╯     │
│                                                                    │
│  ╭─ BAGEL ──── 🟡 Thinking ────────────────────────────────╮     │
│  │                                                           │     │
│  │  🔍 Exploring codebase...                                │     │
│  │     repo_map: 23 files indexed (1.8s)                     │     │
│  │     fault_localizer: batch_processor.py:42 (conf: 0.82)  │     │
│  │                                                           │     │
│  │  📋 Belief proposed:                                      │     │
│  │  ┌─ BELIEF_001 [explicit_driver] ─── ● NOMINAL ──────┐   │     │
│  │  │ "Row-level batch assumes uniform length"           │   │     │
│  │  │ Type: shape_invariant │ Risk: medium               │   │     │
│  │  │ Falsification: row-length probe → downgrade        │   │     │
│  │  └────────────────────────────────────────────────────┘   │     │
│  │                                                           │     │
│  │  🧪 Running tests...                                     │     │
│  │     ✗ test_batch.py::test_singleton_row                  │     │
│  │       IndexError at batch_processor.py:42                │     │
│  │     ✓ 12 other tests passed                              │     │
│  │                                                           │     │
│  │  🔧 Repairing...                                         │     │
│  │  ┌─ str_replace ─ batch_processor.py ─────────────────┐   │     │
│  │  │ -  return [row[0] + row[1] for row in batch]       │   │     │
│  │  │ +  out = []                                         │   │     │
│  │  │ +  for row in batch:                                │   │     │
│  │  │ +      if len(row) == 0: out.append(0)             │   │     │
│  │  │ +      elif len(row) == 1: out.append(row[0])      │   │     │
│  │  │ +      else: out.append(row[0] + row[1])           │   │     │
│  │  │ +  return out                                       │   │     │
│  │  └────────────────────────────────────────────────────┘   │     │
│  │  ✓ Syntax check passed                                   │     │
│  │                                                           │     │
│  │  🛡️ Shadow Audit:                                         │     │
│  │     Primary: ✓ identity confirmed                        │     │
│  │     Adversarial: ⚠ alternative attribution noted         │     │
│  │     Evidence: contradiction=0.8, survival=0.2            │     │
│  │     Decision: REVISE_BELIEF (safe revision)              │     │
│  │                                                           │     │
│  │  🧪 Verification: ✓ All 13 tests passed                  │     │
│  │                                                           │     │
│  │  ✅ Task resolved in 1 iteration                          │     │
│  ╰──────────────────────────────────────────────────────────╯     │
│                                                                    │
│  ┌─ Input ──────────────────────────────────────────────── [B] ─┐ │
│  │ _                                                             │ │
│  └───────────────────────────────────────────────────────────────┘ │
│  esc interrupt │ /help commands │ tab agents │ ↑↓ history │ ↑cost  │
└────────────────────────────────────────────────────────────────────┘
```

### 2.5 Widget 详细规格

#### 2.5.1 `MessageList` — 消息列表

```python
class MessageList(Widget):
    """可滚动的消息列表，自动跟随新消息。"""

    # 行为：
    # - 新消息到达时自动滚动到底部
    # - 用户手动向上滚动时暂停自动跟随
    # - 新消息到达时显示 "↓ New messages" 提示
    # - 支持鼠标滚轮和键盘滚动
    # - 虚拟化渲染：只渲染可见区域的消息（性能优化）

    # 快捷键：
    # - PageUp/PageDown: 翻页
    # - Home/End: 跳到顶部/底部
    # - Ctrl+Up/Ctrl+Down: 半页滚动
```

#### 2.5.2 `MessageBubble` — 消息气泡

```python
class MessageBubble(Widget):
    """单条消息的渲染，区分 user/bagel/system/error/tool_call。"""

    # 类型：
    # 1. UserMessage: 右对齐，用户头像/标签
    # 2. BagelMessage: 左对齐，BAGEL 标签，包含：
    #    - 纯文本（markdown 渲染）
    #    - 内嵌 ToolCall widgets
    #    - 内嵌 DiffView widgets
    #    - 内嵌 BeliefCard widgets
    # 3. SystemMessage: 居中，灰色，用于状态提示
    # 4. ErrorMessage: 红色边框，错误详情

    # 折叠策略：
    # - 超过 30 行的内容自动折叠，显示 "▸ Show more (42 lines)"
    # - Tool call 输出默认折叠为摘要行
    # - Diff 默认展开（用户最关心的内容）
    # - Belief 默认展开
```

#### 2.5.3 `ToolCall` — 工具调用展示

```python
class ToolCall(Widget):
    """单个工具调用的可视化。"""

    # 显示格式（3 种状态）：
    #
    # 1. 运行中：
    #    ◐ view batch_processor.py:35-50
    #
    # 2. 成功：
    #    ✓ view batch_processor.py:35-50 (0.2s)
    #      ─────────────────────────────
    #      35 | def process_batch(batch):
    #      36 |     result = []
    #      37 |     for row in batch:
    #      38 |         if len(row) == 0:
    #      ...
    #      ─────────────────────────────
    #      ▸ Show 50 more lines
    #
    # 3. 失败：
    #    ✗ str_replace parser.py (0.1s)
    #      Error: old_str matched 0 times. Adjust to be more specific.

    # 工具类型图标映射：
    TOOL_ICONS = {
        "view": "📄",       # 文件浏览
        "search_dir": "🔍", # 目录搜索
        "search_file": "🔎",# 文件搜索
        "find_file": "📁",  # 查找文件
        "str_replace": "✏️",# 字符串替换
        "insert": "📝",     # 插入内容
        "run_tests": "🧪",  # 运行测试
        "run_command": "⚡", # 执行命令
        "repo_map": "🗺️",   # Repo 地图
        "get_deps": "🔗",   # 依赖关系
    }
```

#### 2.5.4 `DiffView` — Diff 渲染

```python
class DiffView(Widget):
    """双栏或单栏 diff 视图。"""

    # 自动选择模式：
    # - 终端宽度 ≥ 120 列 → side-by-side
    # - 终端宽度 < 120 列 → stacked (unified)

    # 颜色方案（主题可控）：
    # - Added lines: 绿色背景
    # - Removed lines: 红色背景
    # - Context lines: 默认背景，暗色
    # - Word-level highlight: 在 added/removed 行内高亮具体变化的词

    # 交互：
    # - 点击/Enter 在外部编辑器打开该文件
    # - j/k 上下导航
    # - 折叠上下文行（只显示 ±3 行 context）
```

#### 2.5.5 `BeliefCard` — Belief 状态卡片

```python
class BeliefCard(Widget):
    """BAGEL 独有的 Belief 可视化。Claude Code 没有等价物。"""

    # 显示格式：
    # ┌─ BELIEF_001 [explicit_driver] ─── ● NOMINAL ────────┐
    # │ "Row-level batch assumes uniform length"              │
    # │                                                        │
    # │ Type: shape_invariant │ Risk: medium                  │
    # │ Supported by: test_batch.py::test_singleton_row       │
    # │ Falsification: row-length probe → downgrade           │
    # │                                                        │
    # │ Evidence: contradiction=0.8 ↑  survival=0.2          │
    # │ Identity: confirmed (AST)                             │
    # └────────────────────────────────────────────────────────┘

    # 状态颜色：
    STATE_COLORS = {
        "nominal": "cyan",       # ● 正常
        "challenged": "yellow",  # ⚠ 受到挑战
        "attributed": "blue",    # ◉ 已归因
        "survived": "green",     # ✓ 存活
        "revised": "magenta",    # ✎ 已修正
        "falsified": "red",      # ✗ 已证伪
        "stale": "dim",          # ○ 过时
        "retired": "dim red",    # ✕ 已退休
    }

    # 点击展开详情（完整 belief JSON）
```

#### 2.5.6 `EvidenceTable` — Evidence Matrix 表格

```python
class EvidenceTable(Widget):
    """Evidence Matrix 的终端可视化。"""

    # 格式：
    # ┌─ Evidence Matrix ──────────────────────────────────────┐
    # │ Belief        │ Contradiction │ Survival │ Net │ Status │
    # │───────────────┼───────────────┼──────────┼─────┼────────│
    # │ BELIEF_001    │     0.8  ↑    │   0.2    │ 0.6 │ REVISE │
    # │ BELIEF_002    │     0.1       │   0.9  ✓ │ 0.8 │ SURVIVE│
    # │ BELIEF_003    │     0.0       │   0.0    │ 0.0 │ STALE  │
    # └──────────────────────────────────────────────────────────┘
    # Entropy: 0.45 (low → clear attribution)
    # Decision: REVISE_BELIEF → target BELIEF_001
```

#### 2.5.7 `InputBox` — 输入框

```python
class InputBox(Widget):
    """增强的输入框，支持补全、历史、多行、文件引用。"""

    # 功能：
    # 1. 自动补全：
    #    - / 开头 → slash commands 补全
    #    - @ 开头 → 文件路径补全（fuzzy match）
    #    - ! 开头 → shell 命令模式
    #
    # 2. 多行输入：
    #    - Shift+Enter / Ctrl+J: 换行
    #    - Enter: 提交
    #    - Ctrl+G: 打开外部编辑器
    #
    # 3. 历史导航：
    #    - ↑/↓: 浏览历史输入
    #    - Ctrl+R: 搜索历史
    #
    # 4. 文件引用：
    #    - @parser.py → 展开为文件内容（带行号）
    #    - @parser.py:42-60 → 展开为指定行范围
    #
    # 5. 粘贴支持：
    #    - 超过 10,000 字符的粘贴自动折叠为 [Pasted text (N chars)]
    #
    # 6. 左侧模式指示器：
    #    [B] Build (默认)
    #    [P] Plan (只读探索)
    #    [A] Auto (全自动)
```

#### 2.5.8 `PermissionDialog` — 权限对话框

```python
class PermissionDialog(ModalScreen):
    """工具调用的权限确认。"""

    # 格式：
    # ╭─ Permission Required ────────────────────────────────────╮
    # │                                                            │
    # │  str_replace: batch_processor.py                           │
    # │                                                            │
    # │  -  return [row[0] + row[1] for row in batch]             │
    # │  +  out = []                                               │
    # │  +  for row in batch:                                      │
    # │  +      if len(row) == 0: out.append(0)                   │
    # │  ...                                                       │
    # │                                                            │
    # │  [Y] Yes  [N] No  [A] Always for this file  [E] Edit      │
    # │                                                            │
    # ╰────────────────────────────────────────────────────────────╯

    # 快捷键：
    # - Y/Enter: 允许一次
    # - A: 本次会话内对该文件不再询问
    # - N/Esc: 拒绝
    # - E: 在外部编辑器中打开文件（手动编辑）
```

#### 2.5.9 `StatusBar` — 底部状态栏

```python
class StatusBar(Widget):
    """底部状态栏，显示关键信息。"""

    # 布局：
    # [esc interrupt] │ [/help] │ [tab:agents] │ [↑↓ history] │ [Iter 2/15 │ 45K/500K tok │ $0.03]

    # 左侧：快捷键提示（上下文相关）
    # 右侧：进度信息
    #   - 当前 iteration / max_iterations
    #   - Token 使用量 / Token 预算
    #   - 当前成本（USD）
    #   - 模型名称
    #   - 工作模式（Build/Plan/Auto）
```

#### 2.5.10 `Spinner` — 加载动画

```python
class Spinner(Widget):
    """加载状态指示器。"""

    # 动画帧（BAGEL 品牌化）：
    FRAMES = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]

    # 上下文标签：
    # ⠹ Exploring codebase...
    # ⠹ Generating repair...
    # ⠹ Running audit...
    # ⠹ Executing probes...
    # ⠹ Building evidence matrix...
```

### 2.6 Screen 规格

#### 2.6.1 `ChatScreen` — 主聊天界面

主屏幕，包含 MessageList + InputBox + StatusBar。已在 2.4 展示。

#### 2.6.2 `SessionScreen` — 会话选择器

```
╭─ Sessions ──────────────────────────────────────────────────────╮
│                                                                  │
│  ● run_20260528_001  "Fix broadcasting bug"   3 min ago  $0.02  │
│  ● run_20260528_002  "Refactor auth module"  2 hrs ago  $0.15  │
│  ○ run_20260527_003  "Add dtype tests"       yesterday $0.08  │
│  ○ run_20260527_004  "API contract fix"      yesterday $0.12  │
│                                                                  │
│  ↑↓ navigate │ Enter resume │ d delete │ / search              │
╰──────────────────────────────────────────────────────────────────╯
```

#### 2.6.3 `BeliefScreen` — Belief 可视化

```
╭─ Belief Graph ──────────────────────────────────────────────────╮
│                                                                  │
│  Active Beliefs (3)                                              │
│  ─────────────────                                               │
│  ┌─ BELIEF_001 [explicit_driver] ─── ● NOMINAL ──────────────┐  │
│  │ "Row-level batch assumes uniform length"                   │  │
│  │ Evidence: ■■■■■■■■□□  contradiction=0.8                    │  │
│  │ Supports: ACTION_001 (code_edit)                           │  │
│  └────────────────────────────────────────────────────────────┘  │
│                                                                  │
│  ┌─ BELIEF_002 [assumed_context] ─── ● NOMINAL ──────────────┐  │
│  │ "Python 3.11+ available"          Risk: low                │  │
│  └────────────────────────────────────────────────────────────┘  │
│                                                                  │
│  ┌─ BELIEF_003 [speculative] ─── ○ STALE ────────────────────┐  │
│  │ "Broadcast rules may differ"      Falsified by probe      │  │
│  └────────────────────────────────────────────────────────────┘  │
│                                                                  │
│  Attribution Flow                                                │
│  ────────────────                                                │
│  FEEDBACK_001 ──falsifies──→ BELIEF_001 ──supports──→ ACTION_001│
│  PROBE_001   ──confirms───→ BELIEF_001                         │
│  AUDIT       ──challenges──→ BELIEF_003                        │
│                                                                  │
│  ↑↓ scroll │ Enter expand │ e export │ Esc back                 │
╰──────────────────────────────────────────────────────────────────╯
```

#### 2.6.4 `AuditScreen` — Audit 结果

```
╭─ Shadow Audit Results ──────────────────────────────────────────╮
│                                                                  │
│  Primary Auditor (MiniMax-M2.7)                                  │
│  ─────────────────────────────                                   │
│  ✓ BELIEF_001 identity confirmed (AST fingerprint match)        │
│  ✓ No self-justification detected                               │
│  ⚠ BELIEF_003 has weak fingerprint (provisional → mismatch)     │
│                                                                  │
│  Adversarial Auditor (MiniMax-M2.7, temp=0.8)                   │
│  ───────────────────────────────────                             │
│  ⚠ Alternative attribution found:                               │
│    "BELIEF_001 could also be explained by parser.py sending     │
│     wrong shape upstream"                                        │
│  → Proposed tie-breaker probe: trace parser.py output shapes    │
│                                                                  │
│  Evidence Matrix                                                 │
│  ───────────────                                                 │
│  Belief      │ Contradict │ Survive │ Net  │ Auditor Conflict   │
│  ────────────┼────────────┼─────────┼──────┼─────────────────── │
│  BELIEF_001  │   0.8  ↑↑  │  0.2    │ 0.6  │ 0.4 (low)         │
│  BELIEF_002  │   0.0      │  0.9  ✓ │ 0.9  │ 0.0               │
│  BELIEF_003  │   0.1      │  0.0    │ 0.1  │ 0.0               │
│                                                                  │
│  Entropy: 0.45 (decoupled empirical)                             │
│  Decision: REVISE_BELIEF → target: BELIEF_001                   │
│  Safe revision required: Yes (cascade risk = 0.3)               │
│                                                                  │
│  Esc back                                                        │
╰──────────────────────────────────────────────────────────────────╯
```

### 2.7 主题系统

#### 2.7.1 主题文件格式

```json
// ~/.config/bagel/themes/dracula.json
{
  "name": "Dracula",
  "base": "dark",
  "colors": {
    "brand": "#bd93f9",
    "text": "#f8f8f2",
    "text_dim": "#6272a4",
    "surface": "#282a36",
    "surface_raised": "#44475a",

    "success": "#50fa7b",
    "error": "#ff5555",
    "warning": "#f1fa8c",
    "info": "#8be9fd",

    "diff_added": "#50fa7b",
    "diff_added_bg": "#1a3a1a",
    "diff_removed": "#ff5555",
    "diff_removed_bg": "#3a1a1a",
    "diff_context": "#6272a4",
    "diff_hunk_header": "#44475a",

    "belief_nominal": "#8be9fd",
    "belief_challenged": "#f1fa8c",
    "belief_survived": "#50fa7b",
    "belief_falsified": "#ff5555",
    "belief_revised": "#ff79c6",
    "belief_stale": "#6272a4",

    "user_border": "#bd93f9",
    "bagel_border": "#8be9fd",

    "input_bg": "#282a36",
    "input_border": "#44475a",
    "input_border_focus": "#bd93f9",

    "status_bg": "#21222c",
    "status_text": "#6272a4",

    "syntax_comment": "#6272a4",
    "syntax_keyword": "#ff79c6",
    "syntax_function": "#50fa7b",
    "syntax_string": "#f1fa8c",
    "syntax_number": "#bd93f9"
  }
}
```

#### 2.7.2 内置主题

| 主题 | 描述 |
|------|------|
| `bagel-dark` | 默认暗色，橙色 brand accent（BAGEL = 贝果） |
| `bagel-light` | 默认亮色，暖棕 brand accent |
| `monokai` | 经典 Monokai 配色 |
| `solarized-dark` | Solarized Dark |
| `solarized-light` | Solarized Light |
| `nord` | Nord 配色 |
| `dracula` | Dracula 配色 |

### 2.8 Slash 命令系统

| 命令 | 描述 | 类别 |
|------|------|------|
| `/help` | 显示所有命令 | Navigation |
| `/clear` | 清空对话（保留 workspace） | Session |
| `/compact [focus]` | 压缩历史，可选聚焦内容 | Session |
| `/undo` | 撤销最后一次编辑（git-based） | Edit |
| `/redo` | 重做撤销的操作 | Edit |
| `/diff` | 显示当前 workspace diff | View |
| `/status` | 显示当前 run 状态摘要 | View |
| `/beliefs` | 打开 BeliefScreen | BAGEL |
| `/audit` | 打开 AuditScreen | BAGEL |
| `/evidence` | 显示 Evidence Matrix | BAGEL |
| `/probes` | 显示 probe 结果列表 | BAGEL |
| `/graph` | 显示 FIG 拓扑图 | BAGEL |
| `/model [name]` | 显示/切换模型 | Config |
| `/mode [mode]` | 显示/切换权限模式 | Config |
| `/theme [name]` | 显示/切换主题 | Config |
| `/cost` | 显示当前成本统计 | Info |
| `/usage` | 显示 token 使用详情 | Info |
| `/history` | 打开 SessionScreen | Session |
| `/export [path]` | 导出对话为 markdown | Session |
| `/save` | 保存当前 run 状态 | Session |
| `/resume` | 切换到其他会话 | Session |
| `/doctor` | 运行环境诊断 | Debug |
| `/config` | 打开 ConfigScreen | Config |
| `/btw <question>` | 临时提问（不影响历史） | Chat |
| `/plan <description>` | 切换到 Plan 模式 | Mode |
| `/build` | 切换到 Build 模式 | Mode |
| `/auto` | 切换到 Auto 模式 | Mode |

### 2.9 键盘快捷键

| 快捷键 | 动作 |
|--------|------|
| **Enter** | 提交输入 |
| **Shift+Enter / Ctrl+J** | 插入换行 |
| **Ctrl+G / Ctrl+X Ctrl+E** | 打开外部编辑器 |
| **Ctrl+C** | 中断当前操作（1st 清空输入，2nd 退出） |
| **Ctrl+D** | 退出 BAGEL |
| **Ctrl+L** | 重绘屏幕 |
| **Ctrl+R** | 搜索历史 |
| **Ctrl+O** | 切换 transcript viewer |
| **Ctrl+T** | 切换 task list |
| **Ctrl+B** | 后台运行 |
| **Tab** | 切换 agent 模式 (Build → Plan → Auto) |
| **Shift+Tab** | 切换权限模式 |
| **↑ / ↓** | 浏览历史输入 |
| **PageUp / PageDown** | 翻页 |
| **Ctrl+Up / Ctrl+Down** | 半页滚动 |
| **Home / End** | 跳到消息顶部/底部 |
| **Esc** | 取消当前操作 |
| **Esc+Esc** | 清空输入 |
| **Alt+P** | 切换模型 |
| **@** | 触发文件路径补全 |
| **/** | 触发命令补全 |
| **!** | 进入 shell 模式 |

### 2.10 权限系统

```python
class PermissionMode(StrEnum):
    BUILD = "build"         # 默认：读操作自动，写操作需确认
    PLAN = "plan"           # 只读：只能浏览，不能编辑
    AUTO = "auto"           # 全自动：sandbox 内自动执行
    BYPASS = "bypass"       # 无限制（仅用于 benchmark）

class PermissionRule(BaseModel):
    tool: str               # 工具名（str_replace, run_command, 等）
    pattern: str            # 匹配模式（glob / regex）
    action: Literal["allow", "deny", "ask"]

# 默认规则：
DEFAULT_RULES = [
    # 读操作：全部允许
    PermissionRule(tool="view", pattern="**", action="allow"),
    PermissionRule(tool="search_dir", pattern="**", action="allow"),
    PermissionRule(tool="search_file", pattern="**", action="allow"),
    PermissionRule(tool="find_file", pattern="**", action="allow"),
    PermissionRule(tool="repo_map", pattern="**", action="allow"),
    PermissionRule(tool="get_deps", pattern="**", action="allow"),

    # 写操作：需要确认
    PermissionRule(tool="str_replace", pattern="**", action="ask"),
    PermissionRule(tool="insert", pattern="**", action="ask"),

    # 测试执行：自动
    PermissionRule(tool="run_tests", pattern="**", action="allow"),

    # Shell 命令：需要确认
    PermissionRule(tool="run_command", pattern="**", action="ask"),
]
```

配置文件 `~/.config/bagel/permissions.yaml`：

```yaml
rules:
  - tool: str_replace
    pattern: "**/*.py"
    action: allow           # 自动允许 Python 文件编辑
  - tool: run_command
    pattern: "python -m pytest*"
    action: allow           # 自动允许测试命令
  - tool: run_command
    pattern: "rm *"
    action: deny            # 永远禁止 rm
```

### 2.11 会话管理

```python
class Session:
    """持久化会话，支持恢复和分支。"""

    id: str                     # 唯一 ID
    title: str                  # 自动生成或用户命名
    created_at: datetime
    workspace: Path             # 工作目录
    messages: list[Message]     # 完整对话历史
    beliefs: list[BeliefCommit] # 当前 FIG 状态
    actions: list[ActionProposal] # 已执行的操作
    git_commits: list[str]      # 对应的 git commit hashes
    cost_usd: float             # 累计成本
    token_usage: dict           # Token 使用统计
    parent_session_id: str | None  # 分支来源
    status: Literal["active", "completed", "abandoned"]

class SessionStore:
    """SQLite-backed 会话存储。"""

    def save(self, session: Session) -> None: ...
    def load(self, session_id: str) -> Session: ...
    def list_recent(self, limit: int = 20) -> list[Session]: ...
    def delete(self, session_id: str) -> None: ...
    def fork(self, session_id: str, at_message_id: str) -> Session: ...
```

**会话持久化位置**：`~/.local/share/bagel/sessions/`

**恢复方式**：
- `bagel chat --continue` / `bagel -c`：恢复最近会话
- `bagel chat --resume` / `bagel -r`：打开会话选择器
- `/resume`：在运行中切换会话

**自动保存**：
- 每完成一个 iteration 自动保存
- 每次工具调用后保存操作记录
- Ctrl+C 中断时保存当前状态
- 程序崩溃时保存最后已知状态

### 2.12 配置系统

**配置层级**（低优先级 → 高优先级）：

1. 内置默认值
2. `~/.config/bagel/bagel.yaml` — 全局用户配置
3. `.bagel/config.yaml` — 项目共享配置
4. `.bagel/config.local.yaml` — 项目本地配置（gitignored）
5. 命令行参数 — 临时覆盖

**配置文件格式**：

```yaml
# ~/.config/bagel/bagel.yaml
model:
  executor:
    provider: minimax
    model: MiniMax-M2.7
    temperature: 0.3
  auditor:
    provider: minimax
    model: MiniMax-M2.7
    temperature: 0.5

runtime:
  max_iterations: 15
  max_tokens: 500000
  meta_budget_fraction: 0.30

tui:
  theme: bagel-dark
  diff_style: auto         # auto | side-by-side | stacked
  scroll_speed: 3
  mouse: true
  bell_on_complete: true
  notify: true

permissions:
  default_mode: build
  rules:
    - tool: str_replace
      pattern: "**/*.py"
      action: allow

editor: vim                # vim | emacs | nano | code
history_limit: 1000        # 输入历史保留条数
session_cleanup_days: 30   # 自动清理天数
```

### 2.13 `bagel doctor` 诊断

```
$ bagel doctor

BAGEL-Coder Environment Check
═══════════════════════════════

✓ Python 3.11.9
✓ git 2.44.0
✓ Textual 0.86.0
✓ Rich 13.9.0

Model Connectivity:
  ✓ MiniMax-M2.7 via minimax (latency: 340ms)
  ✓ glm-5.1 via glm (latency: 520ms)

Configuration:
  ✓ ~/.config/bagel/bagel.yaml loaded
  ✓ API keys: OPENAI_API_KEY, GLM_API_KEY set
  ⚠ BIGMODEL_API_KEY not set (optional, for GLM fallback)

Project:
  ✓ ~/code/myapp is a git repository
  ✓ Python project detected (pyproject.toml)
  ✓ Tests: python -m pytest -q
  ⚠ 2 uncommitted changes (may affect results)

Terminal:
  ✓ Terminal: iTerm2 (supports true color, images)
  ✓ Terminal size: 140x40 (optimal for side-by-side diff)
  ✓ Shift+Enter supported for multiline input

All checks passed (2 warnings)
```

### 2.14 Benchmark 模式

```bash
$ bagel bench --config configs/swebench_50.yaml

BAGEL-Coder Benchmark Runner
═════════════════════════════

Suite: SWE-bench Verified (50-task stratified subset)
Agents: 9 (bagel_full, 4 ablations, 4 baselines)
Total runs: 450 (50 tasks × 9 agents)
Budget: $0.73 estimated (MiniMax-M2.7 @ $0.1/M tokens)

Progress:
  [████████░░░░░░░░░░░░] 40% (180/450 runs)

  Current: swebench_task_023 / bagel_no_probe
  Iteration: 3/15 │ Tokens: 42K/500K │ Cost: $0.012

  Agent            │ Done │ Resolved │ Cost   │ Avg Iter
  ─────────────────┼──────┼──────────┼────────┼──────────
  bagel_full       │ 23/50│   14     │ $0.21  │ 2.8
  bagel_no_fig     │ 21/50│   10     │ $0.19  │ 3.5
  bagel_no_probe   │ 20/50│    9     │ $0.18  │ 3.8
  react            │ 23/50│   11     │ $0.22  │ 4.1
  single_pass      │ 25/50│    8     │ $0.08  │ 1.0
  ...

  ETA: ~2 hours │ Press Ctrl+C to pause
```

### 2.15 BAGEL 独有的交互特性

以下是 Claude Code 和 OpenCode **没有的**、BAGEL CLI 独有的 UI 特性：

#### 2.15.1 Belief 生命周期动画

当 belief 状态变更时，动画过渡：
- nominal → challenged：颜色从 cyan 渐变到 yellow
- challenged → revised：显示修正箭头 ✎
- revised → survived：显示绿色闪烁
- falsified：显示红色淡出

#### 2.15.2 Attribution Flow 可视化

在消息中内联显示归因流：

```
┌─ Attribution ──────────────────────────────────────────────────┐
│                                                                  │
│  FEEDBACK (IndexError) ──falsifies──→ BELIEF_001               │
│       │                                  │                       │
│       │                          ┌───────┴───────┐              │
│       │                          │ supports      │ challenges   │
│       │                          ▼               ▼              │
│       │                     ACTION_001       BELIEF_003         │
│       │                     (code_edit)    (alternative)        │
│       │                          │                               │
│  PROBE_001 ──confirms──→ BELIEF_001                             │
│                                                                  │
│  Decision: REVISE_BELIEF → ACTION_001 (safe revision)          │
│                                                                  │
╰──────────────────────────────────────────────────────────────────╯
```

#### 2.15.3 Probe 结果展示

```
┌─ Probe Results ────────────────────────────────────────────────┐
│                                                                  │
│  PROBE_001: InjectSingletonDimension (batch_processor.py:42)    │
│    Status: ✗ FAILED                                             │
│    Signal: valid_signal                                         │
│    ┌──────────────────────────────────────────────────────────┐ │
│    │ > test_probe_singleton()                                 │ │
│    │ IndexError: list index out of range                      │ │
│    │ at batch_processor.py:42, in process_batch               │ │
│    └──────────────────────────────────────────────────────────┘ │
│    → Confirms BELIEF_001 (contradiction weight: 0.8)           │
│                                                                  │
│  PROBE_002: InjectEmptyDimension (batch_processor.py:42)        │
│    Status: ✗ FAILED                                             │
│    Signal: valid_signal                                         │
│    → Also confirms BELIEF_001 (survival weight: 0.2)           │
│                                                                  │
╰──────────────────────────────────────────────────────────────────╯
```

#### 2.15.4 实时 Evidence Matrix 更新

当 probe/audit 产生新证据时，Evidence Matrix 表格实时更新（带动画）：

```
Evidence Matrix (live updating...)
  BELIEF_001 │ ■■■■■■■■□□ contradiction=0.8 ↑ (+0.2 from PROBE_001)
  BELIEF_002 │ □□□□□□□□□□ contradiction=0.0
  BELIEF_003 │ ■□□□□□□□□□ contradiction=0.1
```

---

## 3. 实现优先级与文件清单

### Phase 5A: Core TUI (Week 13-14)

| 文件 | 行数 | 描述 |
|------|------|------|
| `bagel/cli/__init__.py` | 5 | 包 |
| `bagel/cli/main.py` | 150 | Typer 入口 + 所有子命令 |
| `bagel/cli/tui/__init__.py` | 5 | 包 |
| `bagel/cli/tui/app.py` | 200 | Textual App 主类 |
| `bagel/cli/tui/screens/chat_screen.py` | 250 | 主聊天屏幕 |
| `bagel/cli/tui/widgets/message_list.py` | 120 | 消息列表 |
| `bagel/cli/tui/widgets/message_bubble.py` | 180 | 消息气泡 |
| `bagel/cli/tui/widgets/tool_call.py` | 150 | 工具调用展示 |
| `bagel/cli/tui/widgets/diff_view.py` | 200 | Diff 渲染 |
| `bagel/cli/tui/widgets/belief_card.py` | 120 | Belief 卡片 |
| `bagel/cli/tui/widgets/spinner.py` | 40 | 加载动画 |
| `bagel/cli/tui/widgets/status_bar.py` | 80 | 状态栏 |
| `bagel/cli/tui/widgets/input_box.py` | 250 | 增强输入框 |
| `bagel/cli/tui/widgets/permission_dialog.py` | 100 | 权限对话框 |
| `bagel/cli/tui/render/markdown.py` | 100 | Markdown 渲染 |
| `bagel/cli/tui/render/diff.py` | 80 | Diff 着色 |
| `bagel/cli/tui/render/theme.py` | 150 | 主题系统 |

**Phase 5A 小计**：~2,180 行

### Phase 5B: Interaction & BAGEL Display (Week 15-16)

| 文件 | 行数 | 描述 |
|------|------|------|
| `bagel/cli/chat/session.py` | 150 | 会话管理 |
| `bagel/cli/chat/repl.py` | 200 | REPL 循环 |
| `bagel/cli/chat/input_handler.py` | 200 | 输入处理 |
| `bagel/cli/chat/permissions.py` | 120 | 权限管理 |
| `bagel/cli/chat/commands.py` | 200 | Slash 命令 |
| `bagel/cli/tui/screens/session_screen.py` | 120 | 会话选择器 |
| `bagel/cli/tui/screens/belief_screen.py` | 200 | Belief 可视化 |
| `bagel/cli/tui/screens/audit_screen.py` | 180 | Audit 展示 |
| `bagel/cli/tui/screens/help_screen.py` | 100 | 帮助页面 |
| `bagel/cli/tui/widgets/evidence_table.py` | 120 | Evidence Matrix 表格 |
| `bagel/cli/tui/widgets/token_meter.py` | 60 | Token 指示器 |
| `bagel/cli/display/belief_display.py` | 80 | Belief 格式化 |
| `bagel/cli/display/audit_display.py` | 80 | Audit 格式化 |
| `bagel/cli/display/metrics_display.py` | 100 | Metrics 格式化 |
| `bagel/cli/config/settings.py` | 120 | 配置管理 |
| `bagel/cli/config/wizard.py` | 150 | 配置向导 |
| `bagel/cli/themes/default_dark.py` | 60 | 内置暗色主题 |
| `bagel/cli/themes/default_light.py` | 60 | 内置亮色主题 |
| `bagel/cli/themes/bagel_dark.py` | 60 | BAGEL 品牌 |
| `bagel/cli/themes/bagel_light.py` | 60 | BAGEL 品牌 |

**Phase 5B 小计**：~2,500 行

### Phase 5C: Polish & Testing (Week 16-17)

| 文件 | 行数 | 描述 |
|------|------|------|
| `tests/test_cli_main.py` | 80 | CLI 入口测试 |
| `tests/test_cli_session.py` | 100 | 会话管理测试 |
| `tests/test_cli_permissions.py` | 80 | 权限系统测试 |
| `tests/test_cli_commands.py` | 120 | 命令系统测试 |
| `tests/test_cli_theme.py` | 60 | 主题系统测试 |
| `tests/test_cli_config.py` | 80 | 配置系统测试 |

**Phase 5C 小计**：~520 行

### Wave 5 总计

| 指标 | 数值 |
|------|------|
| 新文件 | 37 |
| 新代码行数 | ~5,200 |
| 测试代码行数 | ~520 |
| 依赖新增 | textual, rich (已有), pyperclip |

---

## 4. Wave 5 验收标准（严格）

### 4.1 功能完整性

| 指标 | 标准 | 验证方式 |
|------|------|---------|
| `bagel chat` 启动 | < 2 秒 | `time bagel chat` |
| 交互式修复 mechanism task | 端到端完成 | 手动测试 shape_broadcasting_001 |
| Diff 展示 | 双栏 + 单栏自动切换 | 调整终端宽度 |
| Belief 展示 | 状态卡片 + 生命周期颜色 | `/beliefs` 命令 |
| Audit 展示 | Primary + Adversarial + Matrix | `/audit` 命令 |
| 权限确认 | 编辑操作弹窗 | BUILD 模式下编辑 |
| 模式切换 | Build/Plan/Auto | Tab 键 |
| 会话恢复 | `bagel -c` | 关闭后重新打开 |
| 外部编辑器 | Ctrl+G | 在 vim/nano 中编辑 |
| 历史搜索 | Ctrl+R | 搜索之前的输入 |
| 文件引用 | @parser.py | 自动补全 + 展开 |
| Shell 模式 | !git status | 直接执行 |
| Benchmark 模式 | `bagel bench` | 进度条 + 实时表格 |
| 成本显示 | 状态栏 + /cost | 与 ledger 一致 |
| 主题切换 | /theme | 即时生效 |
| 配置持久化 | .bagel/config.yaml | 重启后生效 |

### 4.2 用户体验对比

| 特性 | Claude Code | OpenCode | BAGEL 目标 |
|------|------------|---------|-----------|
| 启动速度 | ~1s | ~2s | < 2s |
| 渲染流畅度 | 60fps | ~30fps | ≥ 30fps |
| Diff 展示 | str_replace 内联 | side-by-side | 两者都支持 |
| 权限系统 | 5 模式 | 3 模式 | 4 模式 |
| 主题 | 6 内置 | 11 内置 + JSON | 7 内置 + JSON |
| 会话管理 | resume/picker | timeline/fork | resume/picker/fork |
| Vim 模式 | 支持 | 支持 | Phase 5D（后续） |
| 模型切换 | Alt+P | F2 | Alt+P |
| Agent 模式 | N/A | Tab (build/plan) | Tab (build/plan/auto) |
| Belief 展示 | N/A | N/A | ✓ 独有 |
| Audit 展示 | N/A | N/A | ✓ 独有 |
| Evidence Matrix | N/A | N/A | ✓ 独有 |
| Probe 结果 | N/A | N/A | ✓ 独有 |
| Attribution Flow | N/A | N/A | ✓ 独有 |

### 4.3 最低可发布标准（MVP）

如果时间有限，以下是最小可发布集：

**必须实现**（Phase 5A）：
1. `bagel chat` 启动和基本交互
2. 消息列表（滚动、自动跟随）
3. 工具调用展示（view, str_replace, run_tests）
4. Diff 渲染（stacked 模式）
5. 状态栏（iteration, tokens, cost）
6. 输入框（Enter 提交，Ctrl+J 换行）
7. 权限确认对话框
8. Ctrl+C 中断

**应该实现**（Phase 5B）：
9. Belief 卡片展示
10. `/beliefs` 和 `/audit` 命令
11. 主题系统（至少 2 个主题）
12. 会话恢复 (`bagel -c`)
13. `/diff` 和 `/cost` 命令
14. 模式切换 (Build/Plan/Auto)
15. `bagel bench` 进度展示

**可以推迟**（Phase 5D）：
16. Vim 输入模式
17. @file 引用自动展开
18. Belief 生命周期动画
19. Attribution Flow 可视化
20. 侧问 (/btw)
21. 外部编辑器
22. `bagel doctor`
23. 会话时间线
24. 桌面通知

---

## 5. 依赖管理

### 5.1 新增依赖

```
# pyproject.toml [dependencies]
textual>=0.86.0          # TUI 框架
rich>=13.9.0             # 终端富文本（textual 依赖，已有）
pyperclip>=1.9.0         # 剪贴板操作（/export, /share）
```

### 5.2 可选依赖

```
# pyproject.toml [optional.dependencies]
tree-sitter>=0.22.0      # 更精确的 AST 解析（repo_map 增强）
textual-dev>=1.0.0       # TUI 开发工具（CSS 预览）
```

### 5.3 不引入的依赖

| 依赖 | 原因 | 替代方案 |
|------|------|---------|
| `prompt_toolkit` | Textual 自带输入处理 | Textual Input widget |
| `curses` | 低级，跨平台问题 | Textual 封装 |
| `urwid` | 与 Textual 功能重叠 | Textual |
| `npyscreen` | 过时 | Textual |
