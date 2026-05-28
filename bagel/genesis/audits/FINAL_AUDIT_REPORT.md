# BAGEL Genesis Phase 1-5 综合审计报告

**审计日期**: 2026-05-28
**审计分支**: feat/wave2-4-aci
**审计范围**: 全部 Phase 1-5 实现 + CLI 集成 + 测试
**对比文档**: `长程复杂任务vision` + `长程vision执行意见`

---

## 总体结论

**当前状态：骨架可运行但实质功能不可用。系统可以"走完流程"（45 测试全绿），但所有检查门禁都是 no-op，Phase 3-5 的模块完全没有与运行时集成，CLI 有多处会导致运行时崩溃的属性引用错误。**

### 发现统计

| 严重级别 | 数量 | 说明 |
|---------|------|------|
| CRITICAL | 12 | 阻塞端到端执行或导致运行时崩溃 |
| MAJOR | 15 | 设计偏差、功能缺失、测试不足 |
| MINOR | 12 | 代码质量、命名、格式 |
| INFO | 8 | 观察与建议 |

---

## 已验证的 CRITICAL 问题

### C-01. ValueSlice 使用 @dataclass 装饰 StrictBaseModel 子类 — 实例化必然失败
- **文件**: `slice.py:16-17`, `slice.py:64-65`
- **验证**: 运行 `ValueSlice(name='test')` 报 `TypeError: __init__() missing 9 required positional arguments`
- **影响**: 所有涉及 ValueSlice 实例化的代码路径（分解 CodingTask、SliceManifest 等）全部不可用
- **根因**: `@dataclass` 覆盖了 Pydantic 的 `__init__`，将 keyword-only 字段变成 positional required 参数

### C-02. Ghost Ship coherence gate 死代码 — 永远通过
- **文件**: `skeleton.py:212-224`
- **验证**: 循环体是 `pass`，`forbidden_found` 永远为空列表
- **影响**: 设计文档要求 Ghost Ship Gate 的 "no hard coherence gate violation" 出口条件完全失效

### C-03. resume_mission 不恢复 MPD 状态 — 所有阶段重新执行
- **文件**: `runtime.py:141-192`
- **验证**: 代码读入 MPD 但用 `mission.get_phases()` 生成全新的 PENDING Phase 对象，从不将 MPD 的 completed/skipped/failed 状态写回 Phase 对象
- **影响**: resume 功能完全不可用，会从头重新执行所有阶段

### C-04. ExplorationOrchestrator 完全缺失
- **文件**: 不存在
- **验证**: `grep -rn ExplorationOrchestrator bagel/` 无结果
- **影响**: Sentinel 任务（百万行漏洞排查）的 explore 阶段是空 no-op。执行意见文档明确列为 Phase 3 #12 交付项

### C-05. Phase 3-5 零集成 — 所有模块是孤立死代码
- **文件**: `runtime.py`
- **验证**: `grep` 确认 GenesisRuntime 不导入/不调用 ParallelAgentCoordinator、ReviewOrchestrator、CoherenceInvariantSet、GenesisDecisionLedger、StubRegistry、L1DeterministicSimulator、L2ScenarioGenerator、RedTeamOracle 中的任何一个
- **影响**: Phase 3-5 的全部 8 个模块虽然代码存在，但从运行时角度看完全无效。runtime 走完所有阶段但实际什么都没做

### C-06. L1 `_check_no_dead_end_navigation` 永远通过
- **文件**: `simulation_l1.py:97-116`
- **验证**: 循环体 `pass`，始终返回 `passed=True`
- **影响**: 设计文档要求的 6 项 L1 检查中最重要的一项是空操作

### C-07. L2 场景脚本是 TODO 脚手架，不是自动生成
- **文件**: `simulation_l2.py:77-121`
- **验证**: 生成的 Playwright 脚本每个交互步骤都是 `// TODO` 注释
- **影响**: 设计文档明确要求 "L2 scripts are auto-generated from UPMG journey nodes, not hand-written"，当前实现生成的是占位注释

### C-08. REPL `_genesis_progress` 引用不存在的 MPD 属性 — 运行时崩溃
- **文件**: `repl.py:479,509`
- **验证**: `mpd.phases` (MPD 无此 dict 属性) 和 `mpd.cost_breakdown` (MPD 用 `cost.by_role`)
- **影响**: 执行 `/progress` 命令时 `AttributeError`

### C-09. main.py `create_mission` 引用不存在的 MPD 属性 — 运行时崩溃
- **文件**: `main.py:345-346`
- **验证**: `mpd.vision_summary` 和 `mpd.output_dir` 在 MasterProgressDocument 类中不存在
- **影响**: 执行 `bagel create` 命令时 `AttributeError`

### C-10. `_load_genesis_mpd` 无限递归
- **文件**: `repl.py:96-98`
- **验证**: 函数末尾无条件调用 `self._load_genesis_mpd()`，导致 `RecursionError`
- **影响**: REPL 启动时如果 `.bagel/progress.md` 存在就会无限递归直到栈溢出

### C-11. GenesisRuntime 构造函数签名不匹配
- **文件**: `main.py:351`
- **验证**: CLI 调用 `GenesisRuntime(mission, cfg)` 但 `__init__` 只接受 `config: BagelConfig | None`
- **影响**: `bagel create` 执行时 `TypeError`

### C-12. MPD round-trip 有损 — 完成的阶段信息丢失
- **文件**: `mpd.py` (`_parse_markdown`)
- **验证**: 运行测试：保存 2 个 completed phases，加载后变为 0
- **影响**: 上下文压缩后重新加载 MPD，已完成阶段信息全部丢失。这直接破坏了 MPD 作为"上下文压缩后不跑偏的生存机制"的核心设计目标

---

## 已验证的 MAJOR 问题

### M-01. Phase 2 模块未从 __init__.py 导出
- `from bagel.genesis import VisionConstitution` 会 ImportError

### M-02. Constitution scaffold YAML 写入 .json 文件
- `runtime.py:273` 用 `yaml.dump()` 写入 `constitution.json`，后续 `json.loads()` 会失败

### M-03. Hard Gate 未实现时静默通过
- `coherence.py` 中没有 `check_fn` 的 hard_gate 规则自动标记为 `passed=True`
- 直接违反 "Hard Gates 不可绕过" 的核心设计原则

### M-04. ReviewOrchestrator 不在独立 worktree 运行
- 审查 agent 和主线 agent 共享同一工作区，违反隔离保证

### M-05. _model_review() 是 no-op
- 审查仅限于 trivial 的模式匹配（TODO 检测、硬编码凭证），无实质性架构审查

### M-06. MAX_PARALLEL=3 在执行时未强制
- chunking 数学可能产生超过 2 个并行组

### M-07. Ledger _flush() 不正确持久化结果更新
- update_outcome() 对非最后条目的修改在重启后丢失

### M-08. L1 "buttons have accessible names" 检查完全缺失
- 设计文档明确要求的 6 项之一不存在

### M-09. L1 路由检查和 auth 检查检测逻辑过浅
- 路由检查：无路由文件时默认通过
- Auth 检查：仅检查文件名含 "protected" 或 "private"

### M-10. Red-Team 不覆盖 C/D 类决策、P0 切片、隐私流、首次会话
- 迭代固定 23 个攻击字符串，无决策分类概念

### M-11. _evaluate_attack 是硬编码启发式，不上下文感知
- 基于中文字符子串匹配，与实际代码/产品无关

### M-12. 缺少 CLI 命令：status, resume, report, amend
- `create` 缺少 `--mode` 和 `--horizon` 标志

### M-13. _execute_user_simulation 是 no-op
- L1/L2/RedTeam 模块从未被 runtime 调用

### M-14. 测试只验证数据类管道，不验证检测正确性
- L1 测试从不验证检查在存在违规代码时会失败
- RedTeam 测试从不验证特定攻击+决策组合的裁决正确性

### M-15. PhaseStateMachine 未被 GenesisRuntime 使用
- 回退、依赖校验、can_start_phase 检查全部未接线

---

## 做对了什么

尽管存在上述问题，以下设计方向是正确的：

1. **Mission 抽象** — `Mission` ABC + `GenesisMission` + `SentinelMission` 的三层架构符合执行意见要求
2. **内外循环分离** — GenesisRuntime 不修改 BagelRuntime，作为 wrapper 设计正确
3. **可跳过阶段** — `can_skip_phase()` 正确实现了 required/skip_for 配置
4. **MPD 设计理念** — 作为 Markdown 文件持久化、提供 `to_system_prompt()` 的设计方向正确（实现有损但方向对）
5. **Git Discipline 模块** — commit_on_phase_complete / commit_on_slice_complete / commit_on_test_pass 接口完整
6. **Decision Ledger 的字段设计** — decision_class A/B/C/D + uncertainty_level + blast_radius 符合设计文档的 Decision Confidence Taxonomy
7. **Stub Registry 强类型契约** — contract_schema + allowed_behaviors + replacement_tests 符合 "强类型契约替代自然语言" 的设计原则
8. **45 个测试全部通过** — 虽然测试深度不足，但数据类管道的正确性得到了保障

---

## 修复优先级排序

### P0 — 不修复则系统完全不可用（阻塞端到端执行）

| # | 问题 | 工作量估计 |
|---|------|-----------|
| 1 | C-01: 移除 ValueSlice/SliceManifest 的 @dataclass | 10 min |
| 2 | C-10: 移除 _load_genesis_mpd 末尾的无限递归 | 5 min |
| 3 | C-08/C-09/C-11: 修复 REPL/main.py 的属性引用和构造函数签名 | 30 min |
| 4 | C-12: 修复 MPD _parse_markdown 恢复 completed/skipped/failed phases | 30 min |
| 5 | C-03: resume_mission 恢复 MPD 状态到 Phase 对象 | 20 min |

### P1 — 不修复则核心功能失效

| # | 问题 | 工作量估计 |
|---|------|-----------|
| 6 | C-05: 将 Phase 3-5 模块集成到 GenesisRuntime | 2-4 hours |
| 7 | C-02: 实现 skeleton coherence gate 实际检查逻辑 | 30 min |
| 8 | C-06: 实现 L1 dead-end navigation 实际检查 | 1 hour |
| 9 | M-03: Hard Gate 未实现时必须 BLOCK 而非 pass | 15 min |
| 10 | M-13: _execute_user_simulation 调用 L1/L2/RedTeam | 1 hour |

### P2 — 设计完整性

| # | 问题 | 工作量估计 |
|---|------|-----------|
| 11 | C-04: 实现 ExplorationOrchestrator | 3-4 hours |
| 12 | C-07: L2 脚本从 TODO 升级为可执行模板 | 4-6 hours |
| 13 | M-01: __init__.py 导出所有模块 | 15 min |
| 14 | M-04/M-05: ReviewOrchestrator worktree 隔离 + model review | 2-3 hours |
| 15 | M-12: 补全 CLI 命令 | 2-3 hours |
| 16 | C-03 (Phase 3-4): 编写 Phase 3-4 单元测试 | 3-4 hours |
| 17 | M-14: 补充负面测试用例 | 2-3 hours |

---

## 详细审查文档

各审查 agent 的完整报告见：
- [Phase 1-2 详细报告](phase1_2_audit.md) — 4 CRITICAL + 5 MAJOR + 8 MINOR
- [Phase 3-4 详细报告](phase3_4_audit.md) — 3 CRITICAL + 5 MAJOR + 8 MINOR
- [Phase 5/CLI/Tests 详细报告](phase5_cli_tests_audit.md) — 5 CRITICAL + 12 MAJOR + 4 MINOR

---

## 与设计文档的覆盖度对照

| 设计要求 | 实现状态 | 备注 |
|---------|---------|------|
| Mission ABC + GenesisMission + SentinelMission | ✅ 完成 | 抽象正确 |
| MPD (.bagel/progress.md) | ⚠️ 有缺陷 | round-trip 有损，parser 不完整 |
| Git Discipline (auto commit) | ✅ 完成 | 接口完整 |
| GenesisRuntime 骨架 | ⚠️ 有缺陷 | 不调用 Phase 3-5 模块，resume 逻辑失效 |
| Vision Constitution | ✅ 完成 | load/save/validate 正确 |
| Completion Horizon | ✅ 完成 | 简洁正确 |
| Phase State Machine | ⚠️ 未集成 | 模块存在但 runtime 不使用 |
| Value Slice | ❌ 不可用 | @dataclass + StrictBaseModel 冲突 |
| Skeleton + Ghost Ship Gate | ⚠️ 浅实现 | coherence gate 是死代码 |
| ParallelAgentCoordinator | ⚠️ 死代码 | 未集成到 runtime |
| ReviewOrchestrator | ⚠️ 死代码 | 未集成，无 worktree 隔离 |
| ExplorationOrchestrator | ❌ 缺失 | 完全不存在 |
| Coherence Invariant Set | ⚠️ 死代码 | Hard Gate 静默通过 |
| Decision Ledger | ⚠️ 死代码 | _flush 不正确持久化 |
| Stub Registry | ⚠️ 死代码 | 未集成到 runtime |
| L1 Deterministic Simulation | ⚠️ 缺陷 | dead-end 检查是 no-op，缺 buttons 检查 |
| L2 Scenario Scripts | ❌ TODO | 仅生成注释脚手架 |
| Counterfactual Red-Team | ⚠️ 浅实现 | 硬编码启发式，不覆盖 C/D 类决策 |
| CLI 命令 (create/status/resume/report/amend) | ⚠️ 不完整 | 仅 create 存在，且有崩溃 bug |
| 测试覆盖 (4 文件 45 用例) | ⚠️ 不足 | Phase 3-4 无测试，现有测试不验证检测逻辑 |

**覆盖率**: 20 项设计要求中，4 项完成、12 项有缺陷/死代码、4 项缺失或不可用。
