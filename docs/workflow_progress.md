# BAGEL Phase 0 工作流进度文档

> 最后更新：2026-05-31
> 执行依据：docs/cli_engineering_execution_plan.md §8 立即执行清单
> 审查结果目录：docs/audit_reports/

---

## 全局任务状态

| # | 任务 | 状态 | 负责 | git commit |
|---|------|------|------|------------|
| 1 | 修 SWE-bench runner API + Docker image | done | 主循环 | 56dbce9 |
| 2 | 删除 heuristic belief fallback | done | 主循环 | 56dbce9 |
| 3 | 修 /audit 和 /compact CLI | done | agent | 47bd055 |
| 4 | SWE-bench runner contract tests | done | agent | e4ac5f3 |
| 5 | Belief extraction contract tests | done | 主循环 | 9647790 |
| 6 | Baseline fairness contract tests | done | agent | e83d3e4 |
| 7 | 修 Best-of-N config kwarg + Reflexion cost | done | 主循环 | edab1fc |

## 已完成阶段

### Phase 0: 实验可信度止血 ✅
- 6 个 commits，26 个 contract tests 全部通过
- 一轮独立审查发现 1 FAIL + 5 WARN，已全部修复

### 立即执行清单（10 项）✅
- #1 ✅ 修 SWE-bench runner API + Docker image (56dbce9)
- #2 ✅ 删除 heuristic belief fallback (56dbce9)
- #3 ✅ 修 /audit 和 /compact CLI (47bd055)
- #4 ✅ SWE-bench runner contract tests (e4ac5f3)
- #5 ✅ Belief extraction contract tests (9647790)
- #6 ✅ Baseline fairness contract tests (e83d3e4)
- #7 ✅ Full SWE-agent official baseline runner (9dacc67)
- #8 ✅ BagelEvent schema (4c35eed)
- #9 ✅ 拆分 runtime.py → 3 个 mixin (e62d9df)

## 当前 commit 历史
```
e62d9df refactor(runtime): extract metrics, execution, finalization mixins from _runtime.py
9dacc67 feat(experiments): add full SWE-agent official baseline runner
4c35eed feat(runtime): add BagelEvent schema with typed event stream
5af5b09 docs: update workflow progress with Phase 0 completion status
edab1fc fix(experiments): correct Best-of-N config kwarg, keep Reflexion cumulative cost
9647790 test(experiments): add belief extraction contract tests
e83d3e4 test(experiments): add baseline fairness contract tests
e4ac5f3 test(experiments): add SWE-bench runner contract tests
47bd055 fix(cli): prevent /audit and /evidence crash, mark /compact as unimplemented
56dbce9 fix(experiments): correct mini-swe-agent API calls, Docker images, remove fabricated belief
```

## 审查验收记录

- [Phase 0 第一轮审查](audit_reports/phase0_audit.md) — 1 FAIL (Best-of-N kwarg), 5 WARN → 全部修复
- [Phase 0 第二轮审查](audit_reports/phase0_audit_r2.md) — 8 PASS, 1 WARN, 0 FAIL

## 关键发现与决策

### mini-swe-agent API 签名（已确认）

```
get_model(input_model_name: str | None = None, config: dict | None = None) -> Model
get_environment(config: dict, *, default_type: str = "") -> Environment
get_swebench_docker_image_name(instance: dict) -> str
DefaultAgent.__init__(model, env, *, config_class=AgentConfig, **kwargs)
DefaultAgent.run(task="", **kwargs) -> dict
```

### 需要修复的具体问题

**run_sweagent_pipeline.py:**
- L71: `get_model(model_config)` → `get_model(config=model_config)`
- L65: 硬编码 Docker image → 使用 `get_swebench_docker_image_name(inst)`
- 缺少 failure records、cost tracking、manifest

**run_control_groups.py:**
- L74: `get_model(model_config)` → `get_model(config=model_config)`
- L69: 硬编码 Docker image → 使用 `get_swebench_docker_image_name(inst)`
- baseline 参数传递不统一

**bagel_agent.py:**
- L180-192: heuristic fallback belief → 删除，返回 None
- 缺少 BeliefExtractionStatus 枚举

**CLI REPL:**
- `/audit` 调用不存在的 build_matrix
- `/compact` 是占位实现

## Phase 完成标准（Phase 0）

- [ ] 1 个 SWE-bench 实例可完整生成 prediction 并进入 harness
- [ ] fabricated belief 测试覆盖
- [ ] `bagel chat` 的 `/audit` 不崩溃
- [ ] `/compact` 不假成功
- [ ] 统计脚本能读取 pilot 输出格式
