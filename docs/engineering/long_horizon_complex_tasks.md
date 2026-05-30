# BAGEL Genesis Executable Kernel  
## 面向“从愿景到完整产品交付”的约束优先型自治构建运行时

Version: v4 Final Draft  
Status: Finalized Architecture Specification  
Core Thesis:  
BAGEL Genesis 不是一个更会写代码的 Agent，而是一个将模糊愿景熵控收敛为结构健康、体验闭合、工程可维护产品第一版的自治构建内核。

---

## 0. Executive Summary

BAGEL Genesis Executable Kernel 是面向长程复杂软件构建任务的自治运行时。它的目标不是简单地把 Prompt 转换成代码，而是把用户尚未完全说清楚、但方向真实存在的产品愿景，转化为一个可运行、可验证、可维护、可继续演化的产品第一版。

与传统 Coding Agent 不同，BAGEL Genesis 不假设模型能在数十小时长程任务中持续保持清醒判断。相反，它承认以下事实：

1. 用户无法在初始阶段穷尽所有需求；
2. Agent 在长上下文中必然发生漂移、遗忘和过度自信；
3. 产品构建中的大量关键决策并不是代码问题，而是信念、品味、交互、架构和边界控制问题；
4. 如果没有强约束，自治构建会走向功能堆砌、架构腐烂、体验碎裂和技术债雪崩。

因此，BAGEL Genesis 的核心不是“让 Agent 更自由”，而是：

> 将 Agent 的自由限制在可执行的宪法、门禁、图谱、契约、沙盒、审计和验证协议之内。

最终系统通过以下机制实现稳定收敛：

- Vision Constitution：锁定愿景边界；
- Completion Horizon：定义什么叫完成，防止无限优化；
- Taste Kernel：防止明显品味失误；
- Coherence Invariant Set：维护跨时间、跨模块、跨页面的一致性；
- Unified Product Meta-Graph, UPMG：统一管理产品信念、旅程、交互、架构、验证和实现节点；
- Decision Confidence Taxonomy：区分逻辑决策、惯例决策、品味决策和哲学决策；
- Uncertainty Vector：用可操作字段替代伪熵；
- Skeleton-First Mandate：先构建全栈 Ghost Ship，再填充真实价值切片；
- Strongly Typed Stub Contract：用强类型契约替代自然语言 Stub 承诺；
- Immediate Clearing + Atomic Rework Sandbox：防止技术债跨 Slice 过夜，同时避免级联重构死锁；
- Constitutional Court：阻断 Executor 通过修宪逃避工程难题；
- Tiered User Simulation：分层、异步、可控地验证产品体验；
- Counterfactual Red-Team Oracle：系统性攻击每个关键决策；
- Architecture Crystallization：将成功构建中的高质量决策链沉淀为可复用但不可盲用的决策晶体。

BAGEL Genesis 的目标不是替代人类顶级品味，也不是保证自动生成一个“惊艳产品”。它更诚实、更工程化的目标是：

> 生成一个逻辑自洽、结构健康、体验完整、没有明显品味失误、可部署、可演示、可继续由人类打磨的产品第一版。

---

## 1. Core Positioning

### 1.1 BAGEL Genesis 解决什么问题？

传统 Coding Agent 适合处理：

text 我知道要做什么，请帮我实现。 

BAGEL Genesis 面向的问题更难：

text 我知道我要创造什么，但我不可能提前说清楚所有细节。 请你把我的愿景收敛成一个完整、可运行、可维护的产品第一版。 

它处理的是从愿景到产品之间最混乱的区域：

- 需求没有完全定义；
- 产品路径尚未穷尽；
- 交互细节缺失；
- 架构方案未锁定；
- 边界状态未枚举；
- 体验质量无法只靠单元测试证明；
- 用户会在看到中间产物后改变想法；
- Agent 会因为上下文漂移做出局部合理但全局腐烂的决策。

BAGEL Genesis 的核心职责是管理这片巨大、模糊、易腐烂的决策空间。

---

### 1.2 BAGEL Genesis 不承诺什么？

为了避免产品定位上的虚假承诺，必须明确以下非目标：

BAGEL Genesis 不承诺：

- 自动生成具有顶级创始人直觉的产品；
- 自动创造真正惊艳、让用户情感上被打动的体验；
- 替代人类最终审美判断；
- 在没有任何用户反馈的情况下找到最优产品形态；
- 用 LLM 主观判断替代真实市场验证。

BAGEL Genesis 承诺追求：

- 结构健康；
- 体验闭合；
- 工程可维护；
- 架构不腐烂；
- 风格不明显漂移；
- 产品路径无明显死路；
- 技术债不滚雪球；
- 所有关键决策可追踪、可审计、可回滚；
- 最终交付物可运行、可演示、可继续打磨。

最终定位：

> BAGEL Genesis 不是“自动生成伟大产品”的系统，而是“把模糊愿景稳定收敛成高质量产品第一版”的系统。

---

## 2. Core Design Philosophy

### 2.1 从 Prompt-to-Code 到 Vision-to-Product

普通 Coding Agent 的基本链路是：

text Prompt → Code 

BAGEL Genesis 的基本链路是：

text Vision   → Constitution   → Product Belief Graph   → Decision Records   → UPMG   → Skeleton   → Value Slices   → Verification   → Release Candidate   → Architecture Crystals 

这不是简单扩大上下文，而是改变构建范式。

---

### 2.2 从连续评分到离散门禁

BAGEL Genesis 不使用不可计算的连续目标函数，例如：

text Q(p) = αA + βU + γC - λX ... 

原因：

1. 权重无法可靠标定；
2. 用户价值、品味漂移、一致性等指标无法稳定数值化；
3. 大模型对连续分数不敏感；
4. 一旦分数成为目标，系统会发生 Goodhart 异化；
5. 硬约束不应该被其他分项抵消。

因此，BAGEL Genesis 采用：

text Hard Gates → Constraint Checks → Preference Ranking → Diagnostic Scores 

含义：

- Hard Gates：不可权衡，违反即阻断；
- Constraint Checks：可执行检查；
- Preference Ranking：只在候选均合法后排序；
- Diagnostic Scores：只做仪表盘和触发器，不直接决定合并。

核心原则：

> 红线就是红线，不允许被更高的用户价值、更低的实现成本或更漂亮的局部分数抵消。

---

### 2.3 从伪熵到不确定性向量

BAGEL Genesis 不使用没有概率分布支撑的“Belief Entropy”数值。

所有不确定性都用显式字段表达：

yaml uncertainty_vector:   decision_class: A | B | C | D   confidence: low | medium | high   evidence_type:     - first_principle     - industry_convention     - prototype_observation     - user_feedback     - subjective_judgment   conflict_count: integer   reversibility: high | medium | low   blast_radius: local | slice | global   maturity: draft | tentative | committed | frozen 

这让 runtime 可以执行明确的 if-else 分流逻辑，而不是伪装成数学优化。

---

### 2.4 从自然语言承诺到强类型契约

所有关键 Stub、API、数据结构、AI Pipeline 节点都不能只用自然语言描述。

必须生成：

- TypeScript strict interface；
- Zod Schema；
- Pydantic Model；
- OpenAPI Contract；
- JSON Schema；
- Contract Test；
- Mock Service Worker；
- Runtime Validator。

核心原则：

> 不能用自然语言幻觉验证自然语言幻觉。

---

### 2.5 从全能 Orchestrator 到可执行运行时

BAGEL Genesis 不依赖单一 Orchestrator Agent 作为“大脑”。

真正的大脑由以下结构组成：

text Vision Constitution + Completion Horizon + UPMG + Coherence Invariant Set + Decision Ledger + Stub Registry + Transaction Log + Sandboxed Rework Runtime + Verification Protocols 

Agent 只是在结构内运行的局部执行器、提案器、审计器和修复器。

---

## 3. System Architecture Overview

BAGEL Genesis 分为四个平面：

text ┌─────────────────────────────────────────────┐ │             Governance Plane                │ │ Vision Constitution / Completion Horizon    │ │ Taste Kernel / Coherence Invariants         │ │ Constitutional Court / Amendment Protocol   │ └─────────────────────────────────────────────┘  ┌─────────────────────────────────────────────┐ │              State Plane                    │ │ UPMG / Decision Ledger / Evidence Ledger    │ │ Stub Registry / Crystal Library             │ │ Snapshot Store / Transaction Log            │ └─────────────────────────────────────────────┘  ┌─────────────────────────────────────────────┐ │             Execution Plane                 │ │ Static Fuzzer / Skeleton Compiler           │ │ Slice Executor / Patch Executor             │ │ Simulation Script Generator                 │ └─────────────────────────────────────────────┘  ┌─────────────────────────────────────────────┐ │            Verification Plane               │ │ Hard Gates / Contract Tests                 │ │ Coherence Guard / Red-Team Oracle           │ │ User Simulation / Acceptance Oracle         │ └─────────────────────────────────────────────┘ 

---

## 4. Canonical Runtime Artifacts

所有高层概念必须映射成具体工程实体。

| Concept | Executable Artifact |
|---|---|
| Vision Constitution | /.bagel/constitution.json |
| Completion Horizon | /.bagel/completion_horizon.json |
| Taste Kernel | /.bagel/taste_kernel.json |
| Coherence Invariants | /.bagel/coherence_rules.yaml |
| UPMG | /.bagel/upmg.sqlite 或 graph database |
| UPMG Transaction Log | /.bagel/upmg_tx.log |
| Decision Ledger | /.bagel/decisions/*.json |
| Evidence Ledger | /.bagel/evidence/*.jsonl |
| Stub Registry | /.bagel/stubs/stub_registry.db |
| Contract Schemas | /.bagel/contracts/ |
| Static Fuzzing Taxonomy | /.bagel/fuzzing_taxonomy.yaml |
| Simulation Specs | /.bagel/simulations/ |
| Red-Team Reports | /.bagel/redteam/ |
| Rework Sandboxes | /.bagel/sandboxes/ |
| Architecture Crystals | /.bagel/crystals/ |
| Snapshots | /.bagel/snapshots/ |

---

## 5. Vision Constitution

### 5.1 Definition

Vision Constitution 是项目最高级约束文件，定义：

- 产品为什么存在；
- 服务谁；
- 不服务谁；
- 核心价值；
- 不可偏离方向；
- 系统自治边界；
- 强制人类确认点；
- 完成标准；
- 禁止事项。

示例：

json {   "product_name": "Inner Cosmos",   "north_star": {     "one_sentence": "面向大学生的 AI 自我反思与慢社交平台",     "core_value": "帮助用户理解自己、沉淀记忆、形成长期自我观察"   },   "target_users": {     "primary": ["高压学习中的大学生", "有记录和反思需求的人"],     "excluded": ["专业心理治疗场景", "高风险医疗诊断场景"]   },   "forbidden_directions": [     "不能做成普通聊天机器人",     "不能做成复杂效率工具",     "不能默认公开用户隐私内容",     "不能用廉价赛博视觉"   ],   "autonomy_policy": {     "system_can_decide": [       "页面布局",       "交互细节",       "数据结构",       "API 设计",       "组件拆分",       "默认空状态",       "测试用例"     ],     "human_checkpoint_required": [       "核心定位改变",       "隐私策略改变",       "商业模式改变",       "删除核心功能",       "引入高风险外部依赖"     ]   } } 

---

## 6. Completion Horizon

### 6.1 Why Completion Horizon Exists

一个产品永远可以继续优化。  
如果没有停止标准，自治系统会无限迭代。

Completion Horizon 定义：

text 什么必须完成？ 什么可以延后？ 什么明确不做？ 什么条件下系统应该停止？ 

示例：

yaml completion_horizon:   definition: "MVP，可向真实用户演示的完整第一版"    must_include:     - all_p0_value_slices_runnable_end_to_end     - all_p1_value_slices_runnable_or_stubbed_with_clear_label     - core_happy_path_has_zero_dead_ends     - app_builds_successfully     - deployment_path_documented    explicitly_excludes:     - advanced_analytics     - full_performance_optimization     - enterprise_admin_panel     - p3_polish_features    stopping_trigger:     - acceptance_oracle_passes     - no_p0_p1_open_issues     - no_critical_stubs_remaining     - all_committed_slices_verified 

---

## 7. Taste Kernel and Coherence Invariants

### 7.1 Taste Kernel

Taste Kernel 用于防止明显品味失误，而不是生成顶级审美。

yaml taste_kernel:   visual_direction:     - restrained     - premium     - real_product_feeling     - low_visual_noise    forbidden_visuals:     - neon_glow     - excessive_gradients     - crowded_dashboard     - cartoonish_robot_avatar    interaction_direction:     - low_cognitive_load     - progressive_disclosure     - calm_feedback     - few_meaningful_actions    writing_direction:     - warm     - concise     - non_intrusive     - not_over_motivational 

### 7.2 Coherence Invariant Set

Coherence Invariants 是产品一致性的类型系统。

yaml coherence_invariants:   design_tokens:     spacing_unit: 4     card_radius: 16     input_radius: 12    interaction:     destructive_action_requires_confirmation: true     async_action_requires_loading_error_retry: true     primary_actions_per_screen_max: 3    architecture:     api_prefix: "/v1"     auth_required_by_default: true     user_data_access_requires_owner_check: true 

---

## 8. Executable Coherence Rules

### 8.1 Rule Classification

Coherence Rule 必须分级，不能把不可自动检测的视觉判断伪装成 Hard Gate。

yaml coherence_rule:   id: UI-ACTION-DENSITY-001   description: "单屏主操作按钮不得超过 3 个"   detector_type: deterministic_static   enforcement: hard_gate 

规则类型：

| Detector Type | Example | Enforcement |
|---|---|---|
| deterministic_static | design token、组件 API、路由、主按钮数量 | hard gate |
| deterministic_runtime | 无死路由、表单校验、API contract | hard gate |
| heuristic_runtime | DOM 密度、交互元素数量、截图布局 | warning / soft gate |
| llm_review | 是否像“廉价后台面板” | advisory / checkpoint |
| human_review | 高品味判断 | checkpoint |

### 8.2 Static Hard Gate Examples

可以进入 Hard Gate 的规则：

yaml hard_gates:   - all_colors_must_use_design_tokens   - all_buttons_must_use_shared_button_component   - primary_actions_per_screen_max_3   - destructive_action_requires_confirm_modal   - api_must_have_schema_contract   - async_action_must_have_loading_error_retry_state   - protected_route_must_have_auth_guard 

### 8.3 Dynamic Advisory Examples

不能直接进入 Hard Gate，只能进入 Simulation / Review 的规则：

yaml dynamic_advisory:   - dense_admin_grid_detected   - visual_noise_too_high   - product_feels_generic   - copywriting_feels_robotic 

核心原则：

> 只有执行算法明确、误报边界可接受的规则，才能成为 Hard Gate。

---

## 9. Unified Product Meta-Graph, UPMG

### 9.1 Purpose

UPMG 是 BAGEL Genesis 的单一产品状态源。

它统一管理：

- Product Beliefs；
- Missing Beliefs；
- Decision Records；
- User Journey；
- Interaction States；
- Architecture Nodes；
- Data Contracts；
- Verification Nodes；
- Implementation Files；
- Coherence Constraints。

### 9.2 Node Schema

yaml node:   id: UI-FIRST-ENTRY-001   type: interaction_state   maturity: tentative   version: 17    parent_beliefs:     - PB-LOW-COGNITIVE-LOAD     - PB-FIRST-VALUE-IN-3MIN    child_implementation:     - app/screens/home.tsx     - app/components/voice_entry_card.tsx    contracts:     - CONTRACT-VOICE-ENTRY-001    verification:     - E2E-FIRST-REFLECTION-001     - SIM-NOVICE-FIRST-ENTRY-001    coherence_constraints:     - UI-ACTION-DENSITY-001     - COPY-WARM-CONCISE-001    uncertainty_vector:     decision_class: C     confidence: medium     evidence_type: subjective_judgment     conflict_count: 0     reversibility: high     blast_radius: slice 

---

## 10. UPMG Concurrency Model

### 10.1 Problem

UPMG 会被多个 Agent 同时读写。  
如果不定义并发模型，就会产生状态撕裂。

### 10.2 Chosen Model

BAGEL Genesis 采用：

text single-writer transaction log + concurrent snapshot reads + optimistic validation on commit 

含义：

1. 多个 Agent 可以并发读取 UPMG；
2. 任何写入必须通过 Runtime Scheduler 串行提交；
3. 每个 Agent 读取时获得一个 snapshot_version；
4. 提交写入时必须声明基于哪个版本；
5. 如果相关节点已被其他事务修改，则提交失败并要求 rebase；
6. 对 committed / frozen 节点的写入需要独占锁；
7. 对不同 Value Slice 的 draft 节点可并行工作，但提交仍串行。

### 10.3 Transaction Format

yaml upmg_transaction:   tx_id: TX-2026-00129   based_on_snapshot: 128   agent_id: slice_executor_vs003   touched_nodes:     - UI-FIRST-ENTRY-001     - CONTRACT-VOICE-ENTRY-001   operations:     - update_node     - add_verification_edge   requires_lock:     - CONTRACT-VOICE-ENTRY-001   validation:     - no_stale_committed_node     - no_parent_belief_missing     - no_contract_break_without_clearing 

### 10.4 Conflict Resolution

text draft vs draft conflict → auto rebase if non-overlapping tentative conflict → require merge proposal committed conflict → atomic rework sandbox frozen conflict → constitutional checkpoint 

---

## 11. Decision Confidence Taxonomy

### 11.1 Decision Classes

| Class | Type | Example | Autonomy |
|---|---|---|---|
| A | Logic-driven | API 幂等性、数据范式、错误码语义 | Full autopilot |
| B | Convention-driven | 登录流程、设置页结构、常见空状态 | Delegated |
| C | Taste-driven | 首屏视觉密度、动效节奏、文案气质 | Variants / checkpoint if high uncertainty |
| D | Philosophy-driven | 隐私边界、商业模式、核心定位 | Human checkpoint |

### 11.2 Runtime Rules

yaml decision_policy:   class_a:     if confidence in [medium, high]:       action: autopilot    class_b:     if evidence_type == industry_convention:       action: delegated_with_adr    class_c:     if blast_radius == local and reversibility == high:       action: generate_variant_and_self_select     if blast_radius in [slice, global] or confidence == low:       action: generate_2_3_variants_checkpoint    class_d:     action: human_checkpoint 

---

## 12. Static Fuzzing

### 12.1 Purpose

Static Fuzzing 不是穷尽所有 Missing Belief。  
它只负责发现已知类别的缺失问题。

### 12.2 Input

- Vision Constitution；
- Completion Horizon；
- Product domain；
- Target user；
- Initial Value Slice list；
- Taste Kernel；
- Autonomy Contract。

### 12.3 Output

- Missing Belief Cards；
- Decision Records；
- Risk Map；
- Required Human Checkpoints；
- Initial UPMG nodes。

### 12.4 Static Fuzzing Taxonomy

#### Edge State Taxonomy

text empty_state_for_every_list_view error_state_for_every_async_operation loading_state_for_every_async_operation permission_denied_state_for_auth_action network_failure_recovery_path timeout_recovery_path concurrent_modification_handling offline_or_degraded_mode undo_or_cancel_path_for_destructive_action 

#### User Journey Taxonomy

text first_time_user_entry_point returning_user_entry_point re_engagement_after_dormancy user_abandons_midway_path user_goes_back_to_previous_step user_makes_wrong_choice_path user_has_no_data_yet_path user_has_too_much_data_path 

#### Data Taxonomy

text zero_records_case single_record_case large_dataset_case malformed_input_handling unicode_and_special_characters duplicate_records stale_data partial_sync_failure schema_migration_case 

#### Permission and Privacy Taxonomy

text unauthenticated_user_path authenticated_but_unauthorized_path owner_vs_non_owner_access delete_export_user_data_path sensitive_data_visibility privacy_explanation_before_sensitive_input 

#### AI Pipeline Taxonomy

text ai_latency_longer_than_expected ai_timeout ai_low_confidence_output ai_empty_output ai_malformed_json ai_hallucinated_field ai_safety_refusal fallback_when_ai_unavailable 

#### Product Experience Taxonomy

text first_value_under_3_minutes clear_primary_action text_fallback_for_voice_input low_cognitive_load_onboarding no_dead_end_after_failure clear_next_step_after_error 

---

## 13. Skeleton-First Mandate

### 13.1 Why Skeleton First

Value Slice 直接填充会导致架构近视。  
因此必须先构建 Ghost Ship。

### 13.2 Skeleton Era Must Produce

text all_routes_exist all_core_pages_exist all_api_contracts_exist all_database_schema_drafts_exist all_ai_pipeline_nodes_exist_as_stubs global_error_boundary_exists auth_boundary_exists state_management_initialized deployment_environment_boots contract_tests_exist stub_registry_complete 

### 13.3 Ghost Ship Definition

Ghost Ship 是一个全栈空壳系统：

- 可以启动；
- 可以跳转；
- 可以调用 stub API；
- 可以走完核心路径的假数据流程；
- 可以部署到 staging；
- 所有 Stub 都有强类型契约；
- 所有 Stub 都被登记；
- 所有核心接口都有 contract test。

---

## 14. Strongly Typed Stub Contracts

### 14.1 Natural Language Promises Are Forbidden

禁止：

yaml promised_behavior:   - returns transcript within 500ms   - never fails 

必须使用：

typescript export const TranscriptResultSchema = z.object({   transcriptId: z.string(),   userId: z.string(),   text: z.string(),   confidence: z.number().min(0).max(1),   latencyMs: z.number(),   status: z.enum(["success", "low_confidence", "timeout", "failed"]) }); 

### 14.2 Stub Registry Entry

yaml stub:   id: STUB-AI-TRANSCRIPTION-001   type: ai_pipeline_stub   contract_schema: CONTRACT-TRANSCRIPTION-001   mock_server: mocks/transcription.msw.ts    allowed_behaviors:     - success     - low_confidence     - timeout     - failed    dependents:     - VS-001-first-reflection     - UI-voice-entry-card     - API-reflection-create    expiration:     must_replace_before: release_candidate    replacement_tests:     - transcription_contract.spec     - transcription_timeout.spec     - low_confidence_transcript.spec 

### 14.3 Stub Replacement Rule

text No stub replacement without:   schema compatibility check   dependent regression tests   contract test pass   UPMG update   stub registry close-out 

---

## 15. Ghost Ship Integration Gate

### 15.1 Purpose

S7 Ghost Ship Gate 证明 Skeleton 真正可运行，而不是一堆文件。

### 15.2 Entry Conditions

text Skeleton compiler finished UPMG initialized Stub registry generated Contract schemas generated Route map generated Deployment config generated 

### 15.3 Exit Conditions

必须全部满足：

text 1. app boots in staging 2. all UPMG routes reachable 3. all API contracts have tests 4. all contract tests pass 5. all stubs registered with typed schemas 6. all critical stubs have expiration policy 7. global error boundary works 8. auth boundary can be instantiated 9. core ghost user journey can be completed with mock data 10. no hard coherence gate violation 

### 15.4 Failure Behavior

text contract failure → return to Skeleton Compiler route dead end → repair route graph unregistered stub → block progression auth boundary missing → block progression staging boot failure → block progression 

---

## 16. Value Slice Filling

### 16.1 Definition

Value Slice 是用户价值闭环，不是功能列表。

示例：

yaml value_slice:   id: VS-001   name: First Reflection Loop   user_goal: 用户完成第一次输入并获得结构化反馈   includes:     - input_ui     - transcription_or_text_fallback     - ai_extraction     - reflection_card     - memory_write     - error_states     - tests     - simulation 

### 16.2 Slice Completion Criteria

每个 Slice 完成必须满足：

text UI implemented state flow implemented API implemented or contract-backed data write/read verified AI pipeline real or explicitly stubbed empty/loading/error states present contract tests pass L1 simulation pass coherence hard gates pass UPMG nodes updated 

---

## 17. Immediate Clearing Invariant

### 17.1 Definition

任何对 committed / frozen 节点的 mutation，不能跨 Value Slice 延后。

text No committed-node mutation can remain uncleared before next slice. 

### 17.2 Clearing Options

text 1. Full Cascade Rework 2. Controlled Rollback 3. Human Checkpoint / Fork 

### 17.3 Clearing Policy

yaml clearing_policy:   if time_to_clear < remaining_budget * 0.5      and causality_depth <= 2:     action: full_cascade_rework    if time_to_clear >= remaining_budget * 0.5      and reversibility == high:     action: controlled_rollback_and_future_proposal    if time_to_clear >= remaining_budget * 0.5      and reversibility in [medium, low]:     action: human_checkpoint_or_fork    if causality_depth > 2:     action: reject_patch_and_search_alternative    always:     log_to: clearing_ledger 

---

## 18. Atomic Rework Sandbox

### 18.1 Why It Exists

Immediate Clearing 可能引发重构雪崩：

text change A → breaks B → fixing B breaks C → infinite clearing loop 

因此所有级联清算必须在隔离沙盒中执行。

### 18.2 Runtime Procedure

text 1. clone current repo into sandbox branch 2. apply proposed mutation 3. compute impacted UPMG nodes 4. run cascade rework within max causality depth 5. run affected tests 6. run coherence gates 7. if pass → atomic merge 8. if fail → discard sandbox 9. if depth exceeded → reject mutation 

### 18.3 Max Causality Depth

默认：

yaml max_causality_depth: 2 

含义：

text A breaks B: allowed fixing B breaks C: stop 

核心铁律：

> 宁可放弃局部最优解，也绝不用高深度级联重构去赌大模型的清醒度。

---

## 19. Vision Amendment Protocol

### 19.1 Why It Exists

用户可能在中途改变想法。  
系统必须允许愿景更新，但不能允许静默改宪。

### 19.2 Valid Sources of Amendment

允许发起修宪的主体：

text human_user level_3_user_simulation_p0_failure constitutional_court_flag 

禁止发起修宪的主体：

text executor_agent patch_agent slice_executor engineering_planner 

原因：

> Executor 遇到难题时可能通过“建议降低愿景”逃避工程难度。

### 19.3 Amendment Flow

text vision_update_received   ↓ classify_amendment   ↓ impact_analysis   ↓ constitutional_court_review   ↓ human_checkpoint_if_needed   ↓ apply / fork / reject / defer 

### 19.4 Amendment Types

text clarification scope_expansion scope_reduction priority_change taste_change core_philosophy_change privacy_boundary_change 

---

## 20. Constitutional Court Agent

### 20.1 Purpose

Constitutional Court 防止 Agent 通过修宪逃避工程硬骨头。

### 20.2 Isolation Rule

Constitutional Court 默认不看当前实现细节。

它只看：

text original_vision_constitution taste_kernel completion_horizon amendment_proposal user_simulation_failure_if_any 

它不看：

text 当前代码实现多难 Executor 失败了几次 重构成本多高 哪个库不好用 

### 20.3 Review Output

yaml constitutional_review:   amendment_id: AMEND-004   verdict: accept | reject | require_human   reason:     - aligns_with_original_vision: true     - appears_engineering_escape: false     - changes_core_promise: false   required_actions:     - update_constitution     - update_completion_horizon     - mark_affected_slices 

核心原则：

> 修宪是愿景演化，不是工程投降。

---

## 21. Level 1 / Level 2 / Level 3 User Simulation

### 21.1 Level 1: Deterministic Simulation

每个 Patch 都跑。

不依赖 LLM。

检查：

text all_routes_accessible no_dead_end_navigation buttons_have_accessible_names forms_have_validation async_actions_have_loading_error_retry protected_routes_enforce_auth 

### 21.2 Level 2: Generated Scenario Scripts

每个 Value Slice 跑。

脚本不是手写固定文件，而是自动生成。

输入：

text UPMG journey nodes interaction state nodes route map component manifest accessibility tree test selectors contract schemas 

输出：

text playwright_or_appium_spec coverage_report scenario_trace failure_explanation 

生成流程：

text 1. read target value slice from UPMG 2. extract expected user journey 3. map journey actions to UI locators 4. generate Playwright/Appium script 5. dry-run against staging 6. verify script covers required UPMG nodes 7. execute scenario 8. write result to simulation ledger 

示例：

text new_user_first_reflection.spec privacy_sensitive_user_before_recording.spec busy_user_complete_task_under_60s.spec 

### 21.3 Level 3: Async Shadow User Simulation

仅在里程碑触发：

text after Ghost Ship after core P0 slices before Release Candidate 

默认不阻塞主线。

阻塞条件：

text core journey impossible privacy understanding failure no actionable entry point severe misleading interaction critical emotional mismatch 

---

## 22. Counterfactual Red-Team Oracle

### 22.1 Purpose

Acceptance Oracle 证明产品能跑。  
Counterfactual Red-Team 质疑产品为什么不成立。

### 22.2 Inputs

text Decision Records UPMG journey nodes Taste Kernel Vision Constitution Simulation Reports Coherence Rules 

### 22.3 Attack Families

#### Environment Counterfactuals

text 用户在地铁 用户在图书馆 用户网络很差 用户无法说话 用户设备很小 

#### Persona Counterfactuals

text 焦虑用户 隐私敏感用户 忙碌用户 怀疑 AI 的用户 第一次使用产品的小白用户 

#### Failure Counterfactuals

text AI 响应超时 AI 输出低质量 用户拒绝权限 数据为空 用户中途退出 

#### Philosophy Counterfactuals

text 该设计是否违背低心理负担？ 该功能是否把产品推向普通效率工具？ 该交互是否让用户感觉被监控？ 

### 22.4 Coverage Rule

Red-Team 必须覆盖：

text all Class C committed decisions all Class D decisions all P0 value slices all privacy-sensitive flows all first-session journeys 

### 22.5 Output

yaml redteam_report:   decision_id: ADR-UI-012   attack: "地铁场景下 voice-first entry fails"   severity: P1   suggested_fix:     - add_text_fallback     - add_privacy_reassurance   verdict: revise_decision 

---

## 23. Crystal Applicability Verifier

### 23.1 Problem

Architecture Crystals 会带来路径依赖和近亲繁殖。

因此：

text No direct crystal adoption. Only crystal-informed decision synthesis. 

### 23.2 Verification Steps

text 1. context_match 2. difference_scan 3. applicability_score 4. mutation_required 5. ADR_reentry 

### 23.3 Crystal Schema

yaml decision_crystal:   id: CRYSTAL-AI-JOURNAL-FIRST-ENTRY   domain: ai_consumer_product    context:     user_type: emotionally_sensitive_user     platform: mobile     first_session_goal: low_pressure_input    proven_decision:     - dual_input_voice_primary_text_fallback     - privacy_reassurance_before_recording     - staged_progress_for_ai_latency    anti_patterns:     - voice_only_first_screen     - dense_onboarding_survey     - abstract_dashboard_before_user_data    applicability_conditions:     - personal_reflection_product     - low_trust_first_session     - sensitive_user_data    mutation_required_if:     - elderly_users     - desktop_first_product     - professional_workflow_context 

---

## 24. Runtime State Machine

text S0  Vision Intake  ↓ S1  Vision Constitution + Completion Horizon  ↓ S2  Taste Kernel + Coherence Invariants  ↓ S3  Static Fuzzing over Known Taxonomy  ↓ S4  UPMG Initialization  ↓ S5  Decision Classification + Uncertainty Vector  ↓ S6  Skeleton Era       - typed contracts       - stub registry       - ghost ship  ↓ S7  Ghost Ship Integration Gate  ↓ S8  Value Slice Filling Loop       - implement       - hard gates       - contract tests       - L1 simulation       - coherence guard  ↓ S9  Immediate Clearing Check       - atomic rework sandbox if needed  ↓ S10 Level 2 Scenario Simulation  ↓ S11 Counterfactual Red-Team  ↓ S12 Stage-Level Shadow Simulation  ↓ S13 Acceptance Oracle  ↓ S14 Vision Amendment / Fork Check  ↓ S15 Release Candidate  ↓ S16 Crystal Extraction + Applicability Metadata  ↓ S17 Final Delivery 

---

## 25. CLI Design

用户不应该理解内部复杂度。

### 25.1 Main Commands

bash bagel create --vision vision.md --mode delegated --horizon mvp 

bash bagel create --vision vision.md --mode autopilot --horizon mvp --hours 24 

bash bagel status 

bash bagel resume 

bash bagel report 

bash bagel amend --proposal update.md 

bash bagel crystal list 

---

## 26. Final Delivery Package

最终交付物必须包括：

text running_product source_code setup_script deployment_guide README env_example test_report contract_report simulation_report redteam_report decision_ledger stub_closeout_report coherence_report crystal_extraction_report 

---

## 27. Comparison with Claude Code

| Dimension | Claude Code / Devin | BAGEL Genesis Executable Kernel |
|---|---|---|
| User input | User must manage prompt and scope | User provides vision; system compiles runtime constraints |
| Missing details | Filled by local intuition | Converted into Missing Belief + Decision Record |
| Long-term consistency | Depends on chat history | Enforced by UPMG + Coherence Invariants |
| Architecture | Emerges locally | Skeleton-first with typed contracts |
| Stub handling | Temporary comments / mock code | Strong schema contracts + registry |
| Technical debt | Often postponed | Immediate Clearing + Atomic Rework Sandbox |
| Vision changes | Conversational edits | Vision Amendment Protocol + Constitutional Court |
| Product validation | Tests pass | Tests + Red-Team + staged simulation |
| Learning | Prompt memory | Architecture / Decision Crystals with applicability verification |

---

## 28. Final Definition

BAGEL Genesis Executable Kernel 是一个面向从愿景到产品第一版交付的约束优先型自治构建运行时。它不依赖不可计算的目标函数，不伪装计算信念熵，也不相信 Agent 能在数十小时任务中持续保持稳定判断。它将愿景、品味、一致性、工程边界、完成标准和变更规则编译为可执行门禁、强类型契约、状态图谱、事务日志、沙盒清算和验证协议。

在 BAGEL Genesis 中，产品构建不是 Prompt-to-Code，而是 Vision-to-Product-Crystal。系统首先将用户愿景锁定为 Vision Constitution 和 Completion Horizon，再通过 Static Fuzzing 主动发现已知类别的 Missing Belief，通过 UPMG 统一管理信念、决策、交互、架构、实现和验证，通过 Skeleton-First 构建全栈 Ghost Ship，通过强类型 Stub Contract 防止自然语言承诺漂移，通过 Value Slice Filling 渐进填充真实能力，通过 Immediate Clearing 和 Atomic Rework Sandbox 防止技术债跨 Slice 雪崩，通过 Constitutional Court 阻断 Agent 的修宪逃逸，通过 Counterfactual Red-Team 和分层 User Simulation 验证产品不仅能跑，而且体验路径不明显断裂。

BAGEL Genesis 的最终目标不是替代人类生成真正伟大的产品，而是稳定生成结构健康、体验闭合、没有明显品味失误、可运行、可部署、可演示、可继续由人类打磨的产品第一版。

---

## 29. One-Sentence Positioning

> Claude Code 是强执行器；BAGEL Genesis 是反失控产品生成内核。

更完整地说：

> Claude Code 帮用户实现已经想清楚的东西；BAGEL Genesis 帮用户把尚未完全想清楚但方向真实存在的愿景，约束化、图谱化、契约化、沙盒化、验证化地收敛成一个可运行产品。

最终壁垒不在于单次写出更多代码，而在于：

> 系统能否在长程无人值守构建中，不漂移、不逃逸、不腐烂、不无限返工，并把每次成功构建沉淀为下一次可验证复用的决策晶体。