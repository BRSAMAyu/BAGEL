# BAGEL Windows 原生适配方案

日期：2026-05-31  
目标：让 BAGEL 在不依赖 WSL2 的 Windows 原生环境中成为一等公民，同时保持 Linux/macOS 能力不退化。

## 1. 结论

BAGEL 不应该重新开发一个独立 Windows 版本。正确路线是：

1. 保持核心 Agent/runtime/FIG/model/event store/CLI 命令共享。
2. 把 OS 相关能力抽象成平台层。
3. 为 Windows 实现 native backend：PowerShell/cmd、Windows path、Restricted Token、Job Object、长路径、编码、终端能力和 Docker Desktop 集成。
4. 对需要 Linux kernel 语义的 benchmark，例如 SWE-bench，优先走 Docker Desktop；对普通本地代码任务，必须支持 Windows native workspace。

也就是说，不是重写产品，而是把当前偏 POSIX 的假设切出来。

## 2. 为什么 Windows 适配不只是环境问题

Windows 的问题不是“有没有 bash”这么简单，而是系统语义不同：

- Shell：`bash -c`、单引号 quoting、管道/重定向、环境变量语法和 PowerShell/cmd 不同。
- 路径：盘符、反斜杠、UNC path、保留文件名、大小写行为、长路径限制不同。
- 进程：没有 POSIX `fork`、`setsid`、`killpg`、`resource.setrlimit`。
- 权限：没有 macOS Seatbelt/Linux seccomp，应该用 Restricted Token、Job Object、ACL 或 AppContainer 方案。
- 文件锁：Windows 对打开文件的锁更严格，git、pytest、watcher、TUI 日志都可能遇到删除/rename 失败。
- 编码：控制台 code page、UTF-8 mode、PowerShell 输出编码会影响模型可读日志。
- 终端：ANSI、Ctrl+C、窗口大小、Textual 渲染、交互输入行为和 Unix terminal 不完全一致。
- 工具协议：`grep/find/sed/xargs` 不一定可用，必须优先使用 Python 内置搜索、ripgrep 或跨平台工具。

因此，Windows 适配必须进入工具执行层、sandbox 层、CLI 层和测试层。

## 3. 目标支持矩阵

| 场景 | Windows native | Docker Desktop | WSL2 |
| --- | --- | --- | --- |
| `bagel chat` 普通代码任务 | 必须支持 | 可选 | 可选 |
| 读写文件、搜索、patch | 必须支持 | 可选 | 可选 |
| Python/Node 项目测试 | 必须支持 | 可选 | 可选 |
| SWE-bench | 不强求 native | 推荐 | 可选 |
| 强 sandbox 隔离 | Restricted Token/Job Object | 推荐 | 可选 |
| 长程 Genesis | 必须支持 | 可选 | 可选 |

重点：不能要求普通 Windows 用户必须使用 WSL2；但可以明确告诉用户，SWE-bench 这类 Linux-heavy benchmark 推荐 Docker Desktop。

## 4. 当前已完成的第一层修复

本轮已经做了最基础的 Windows 兼容止血：

- `bagel/sandbox/command_runner.py`
  - POSIX `resource` 改为可选导入，避免 Windows 导入即崩。
  - 增加 Windows 可执行白名单：`cmd`、`powershell`、`pwsh`、`py`、`.exe` 变体。
  - 增加 Windows 高风险命令 blocklist：`del`、`rmdir`、`format`、`diskpart`、`reg`、`takeown`、`icacls`、`netsh` 等。
  - shell splitting、executable normalization、shell quoting 改为平台感知。
  - opaque test command 在 Windows 下用 `cmd /c` 包装，不再硬编码 `bash -c`。
  - `PYTHONPATH` 拼接使用 `os.pathsep`。
- `bagel/sandbox/doctor.py`
  - 增加 Windows shell、Restricted Token/Job Object、long path 诊断。
  - Windows resource limits 报告 subprocess timeout 和未来 Job Object 路径。
- `bagel/sandbox/lifecycle.py`
  - 增加 `windows_restricted_token` sandbox type。
  - 增加 `preferred_local_sandbox_type()` 平台选择入口。
- `bagel/platform/*`
  - 新增 `PlatformInfo + PlatformAdapter`，统一 shell/path/encoding/process-tree capability 声明。
  - 新增统一 provenance envelope（backend / permission_profile / network_policy / retry / fallback / cost / terminal_reason）。
- `bagel/sandbox/command_runner.py` 与 `bagel/sandbox/docker_runner.py`
  - `CommandResult` 增加结构化 provenance 字段，便于上层 reducer/event 统一归因。
  - 增加 `required_backend + fail_closed_backend`，backend 不可用时可 fail-closed，而不是静默降级。
- `bagel/models/gateway.py`
  - `ModelResponse` 增加统一 provenance 字段，覆盖 retry/fallback/cost/terminal_reason。
  - 接入 `ModelCallStarted/ModelCallFinished` 事件钩子，和 `FallbackModelUsed` 对齐。
- `tests/test_windows_sandbox_compat.py`
  - 新增跨平台模拟 Windows 的 contract tests。

这些修复不是完整 Windows sandbox，但解决了最早会失败的导入、命令验证和 shell 包装问题。

## 5. 后续工程方案

### Phase W0：导入与基础 CLI 可用

目标：Windows 原生 Python 可以安装、导入、启动 `bagel doctor` 和 `bagel chat`。

任务：

- 清理所有顶层 POSIX-only import。
- 所有路径处理统一使用 `pathlib`，禁止手写 `/tmp`、`/bin/bash`、冒号分隔路径。
- CLI doctor 输出 Windows capability matrix。
- 加 CI：Windows Python 3.11/3.12 smoke。

验收：

- `python -m bagel.cli.main doctor` 可运行。
- `python -m pytest tests/test_windows_sandbox_compat.py` 通过。
- `bagel chat --mode plan` 可启动并执行只读命令。

### Phase W1：平台执行层

目标：把命令执行抽成 host shell backend。

建议结构：

```text
bagel/platform/
  base.py
  posix.py
  windows.py
  paths.py
  shell.py
```

接口：

```python
class PlatformAdapter:
    name: str
    path_separator: str
    def split_command(self, command: str) -> list[str]: ...
    def quote_arg(self, value: str) -> str: ...
    def wrap_opaque_command(self, command: str) -> str: ...
    def terminate_process_tree(self, process) -> None: ...
    def normalize_executable(self, token: str) -> str: ...
```

验收：

- `LocalSandbox` 不直接判断 `platform.system()`，而是依赖 adapter。
- Windows 使用 `cmd /c` 或 PowerShell 策略可配置。
- Ctrl+C/timeout 能终止子进程树。

### Phase W2：Windows native sandbox

目标：不用 WSL2，也能有可接受的本地安全边界。

推荐顺序：

1. Job Object：限制进程树、CPU 时间、内存、子进程数量。
2. Restricted Token：降低权限，移除危险 privileges。
3. Working-directory ACL policy：对工作区外路径默认只读或拒绝。
4. Network policy：先用代理环境变量 + Python sitecustomize；后续可选 Windows Firewall per-process rule。
5. Protected paths：`.git`、`.bagel`、`.env*`、凭据文件永远 protected。

验收：

- timeout 后进程树被完整回收。
- 子进程无法持续留在后台。
- 默认不能写 workspace 外文件。
- protected path 在 bypass 模式下仍被拒绝。

### Phase W3：工具跨平台化

目标：模型调用工具时不需要理解 OS 差异。

任务：

- `search_dir/search_file/find_file` 优先 Python/ripgrep，不依赖 Unix `grep/find`。
- patch 只走 Python 写文件或 `git apply`，路径 quoting 由 platform adapter 处理。
- test discovery 为 Windows 提供 pytest/unittest/node/pnpm/npm/powershell variants。
- Git 操作统一走 argv 或 GitManager，不直接拼 shell 字符串。

验收：

- 同一工具调用 schema 在 Windows/macOS/Linux 下行为一致。
- 工具返回结构化错误，不向模型暴露平台噪声。

### Phase W4：TUI/终端

目标：Windows Terminal、PowerShell、cmd 下可用。

任务：

- 检测 ANSI 支持，不支持时降级 Rich plain mode。
- Ctrl+C、Ctrl+D/Ctrl+Z、窗口 resize 行为有测试。
- 文件路径显示保留 Windows path，但模型上下文可标准化为 POSIX-like relative path。

验收：

- Windows Terminal + PowerShell 下长输出不乱码。
- `/compact`、`/audit`、`/status` 输出不破版。

### Phase W5：Windows 用户体验

目标：Windows 用户不需要知道 WSL2 才能开始。

任务：

- 安装文档单列 Windows。
- `bagel doctor` 给出明确修复建议：Python UTF-8、Git、PowerShell、Docker Desktop、LongPathsEnabled。
- 新增 `bagel sandbox doctor --json` 供 issue template 使用。

验收：

- 新 Windows 用户 10 分钟内能运行：
  - `bagel doctor`
  - `bagel chat --mode plan`
  - `bagel run` 一个本地小任务

## 6. 不应该做的事

- 不要 fork 一个 `bagel-windows`。
- 不要要求所有 Windows 用户安装 WSL2。
- 不要把所有命令都塞进 `bash -c`。
- 不要让模型自己判断 PowerShell/cmd 语法。
- 不要把 Docker Desktop 当成普通任务的硬依赖。
- 不要为了兼容 Windows 降低 protected paths 和 permission gate。

## 7. 最终判断

Windows 支持应当成为 BAGEL 的竞争优势。很多 Agent 框架默认 Unix-first，导致 Windows 用户被迫迁移到 WSL2。BAGEL 可以通过平台适配层做到：

- 普通项目任务 native Windows 可用。
- 需要 Linux 环境的 benchmark 走 Docker Desktop。
- 强安全隔离逐步落到 Restricted Token + Job Object。
- 所有平台共享同一 Agent 理论核心和 CLI 体验。

这比重写 Windows 版本更稳，也比简单“兼容几个路径”更真实。
