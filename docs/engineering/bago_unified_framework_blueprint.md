# BAGO Unified Agent Framework Blueprint

Date: 2026-05-31

This document defines how BAGEL should turn BAGO theory, Genesis workflow,
multi-model review, sandboxing, rollback, benchmarks, and CLI interaction into
one coherent agent framework instead of a pile of strong but disconnected
features.

## 1. Critical Position

The central product risk is not missing features. It is fragmentation.

BAGEL already contains strong concepts: FIG, Evidence Matrix, Safe Revision,
Shadow Graph, Genesis MPD, UPMG, CostGuard, sandboxing, multi-model audit, and
ICLR-grade experiment sidecars. If each concept appears as a separate command,
log format, dashboard, state file, and mental model, the result will be a tool
that survives failures but feels noisy, incoherent, and hard to trust.

Therefore the target is:

> one kernel, one event stream, one state model, one permission model, one patch
> transaction model, and two interaction speeds.

BAGO is the product-level operating model. BAGEL remains the implementation
package and CLI. BAGO should not introduce a second theory stack beside FIG and
UPMG; it should unify them through attribution.

## 2. What To Borrow From Gemini's Proposal

Useful ideas:

1. Attribution Matrix as the user-facing mental model.
   - Git commits, tool calls, tests, reviews, model retries, sandbox events, and
     rollbacks should all be shown as evidence around goals and beliefs.
   - This maps well onto existing FIG/UPMG and avoids exposing every internal
     subsystem separately.

2. Dual-speed UX.
   - `vibe`: low ceremony, fast feedback, minimal graph overhead, local
     verification.
   - `agentic` / `yolo_safe`: long-horizon autonomy with checkpoints, background
     review, bounded delegation, sandbox provenance, and recovery.
   - Both speeds must use the same event/kernel/permission/patch machinery.

3. Sensorimotor sandbox.
   - The sandbox should not be only a permission wall. It should produce typed
     observations: command started, output summarized, resource anomaly, path
     violation, network denial, test failure, browser snapshot, rollback ready.
   - These observations become attribution evidence instead of raw terminal
     noise.

4. YOLO HUD.
   - Long unattended runs need a compact trust surface: current goal, phase,
     next action, risk level, budget, sandbox backend, verification state, and
     rollback state.

5. Debate surface.
   - Multi-model committees are valuable when risk or uncertainty is high, but
     their output must be collapsed into decision records and dissent summaries.

## 3. What To Reject Or Constrain

1. Do not turn every action into full ceremony.
   - Tiny low-risk fixes should use lightweight `ActionAttribution`, not a full
     UPMG/Genesis ritual.

2. Do not make "Cognitive OS" a runtime contract.
   - It is acceptable as positioning, but implementation must be typed events,
     explicit state transitions, verification gates, and rollback semantics.

3. Do not show raw committee debate by default.
   - Default surface is summary and dissent. Expanded debate is a debug/review
     affordance, not the main experience.

4. Do not bind every commit to a heavyweight belief node.
   - Reviewable changes need attribution. Fast-path edits can bind to a goal,
     risk level, verification result, and rollback record.

5. Do not let "dead-proof" become "unbounded continuation."
   - Recovery must have terminal reasons: solved, blocked, budget exhausted,
     safety gate failed, human checkpoint required, or benchmark limit reached.

## 4. Canonical Product Primitives

All surfaces should speak the same vocabulary:

| Primitive | Meaning | Existing BAGEL mapping |
| --- | --- | --- |
| Goal | What the user wants now | `CodingTask`, Genesis mission, benchmark task |
| Belief | A claim the agent is relying on | FIG belief, UPMG product belief |
| Evidence | Observation supporting/challenging a belief | tests, logs, reviews, probes, screenshots |
| Action | A reversible operation taken by the agent | tool call, patch, command, commit |
| Checkpoint | Durable state that can resume or roll back | progress doc, sidecar, event store, snapshot |
| Risk | Expected blast radius and uncertainty | permission profile, decision class, safety gate |
| Review | Independent challenge of plan or result | audit committee, review task, model critic |
| Cost | Token/time/money/environment budget | CostGuard, model gateway accounting |

Every CLI/TUI screen should be reducible to these primitives. New features that
cannot be expressed through them should not be user-visible until their mapping
is defined.

## 5. Unified Runtime Contract

The framework should converge on a single event grammar:

```text
RunStarted
GoalUpdated
BeliefCreated | BeliefChallenged | BeliefResolved
ToolStarted | ToolFinished | ToolDenied
PatchPrepared | PatchApplied | PatchRolledBack
CommandStarted | CommandOutputSummarized | CommandFinished
TestStarted | TestPassed | TestFailed
ModelRetryScheduled | FallbackModelUsed | CircuitBreakerOpened
ReviewRequested | ReviewFindingAdded | ReviewBlocked | ReviewAccepted
CheckpointWritten | ResumeLoaded
CostUpdated | BudgetWarning | BudgetExceeded
RunBlocked | RunSucceeded | RunFailed
```

The event stream should feed:

- REPL status and slash commands.
- Future TUI panes.
- Genesis MPD and UPMG reducers.
- Experiment sidecars.
- Review/delegation reports.
- Resume and replay.

This is the main difference between a unified product and an assembled toolkit:
features may be modular internally, but they report through one state grammar.

## 6. Dual-Speed Interaction

### 6.1 Vibe Speed

Target use: daily coding, quick fixes, explanations, small refactors.

Default behavior:

- Minimal prompt overhead.
- Risk router decides whether full FIG/Genesis is necessary.
- Local edits use reversible patch transactions.
- Show immediate diff/test feedback.
- Ask only when protected paths, high blast radius, secret access, network
  escalation, or destructive operations appear.
- Multi-model review is off unless the risk router escalates.

User-facing display:

```text
Goal -> Action -> Diff -> Verification -> Rollback state
```

### 6.2 Agentic / YOLO-Safe Speed

Target use: long-horizon complex work, benchmark runs, product generation.

Default behavior:

- Compile goal into mission state, value slices, checkpoints, and verification
  gates.
- Use bounded delegation and background review.
- Use shadow worktrees for risky or parallel work.
- Persist progress and event state for compaction/resume.
- Collapse raw logs, but keep full provenance accessible.
- Stop at human checkpoints instead of silently changing the user's vision.

User-facing display:

```text
Mission -> Phase -> Current slice -> Risk -> Evidence -> Review -> Budget -> Rollback
```

The two speeds are not two products. They are different reductions of the same
event/state model.

## 7. CUI Design Principles

1. Single Screen Contract
   - Always show current goal, current phase/mode, next action, risk level,
     verification state, cost/budget, and rollback state.

2. Progressive Disclosure
   - Default output is compact attribution.
   - Raw logs, full debate, full stack traces, and model transcripts are one
     command away, not always-on.

3. No False Certainty
   - Subjective product judgments are marked as such.
   - Confidence is only shown when it has a defined source; no fake belief
     entropy.

4. Trust Through Reversibility
   - Every nontrivial change should answer: what changed, why, how verified, how
     to roll back, and what remains risky.

5. Multi-Model As Escalation
   - Committees are used for planning uncertainty, high-risk review, and
     adversarial validation. They are not the default path for trivial work.

6. Windows Is A First-Class Surface
   - Shell, path, process, encoding, permission, and sandbox status must be shown
     through the same status model on Windows, macOS, and Linux.

## 8. Module-Level Integration Targets

| Module | Unified target |
| --- | --- |
| `bagel.runtime` | Async event kernel and reducer source of truth |
| `bagel.cli.chat` | REPL consumes status reducers, not ad-hoc runtime fields |
| `bagel.workflow` | Default product/workflow contract loaded into tasks |
| `bagel.aci` | ToolSpec owns schema, permission, concurrency, render metadata |
| `bagel.sandbox` | Emits typed sensorimotor events and platform provenance |
| `bagel.models` | Emits retry/fallback/circuit/cost events |
| `bagel.genesis` | Compiles long-horizon missions into UPMG/event reducers |
| `bagel.audit` | ReviewTask and committee findings become structured events |
| `bagel.evaluation` | Sidecars share the same provenance and terminal reasons |
| `bagel.platform` | Native OS adapter for shell/path/process/sandbox behavior |

## 9. Implementation Roadmap

### U0: Vocabulary And Policy

Status: started.

- Add `ExperiencePolicy` to default workflow.
- Show mental model, surfaces, debate mode, and noise budget in `/workflow`.
- Add status lines for experience surface and raw-log policy.

### U1: Unified Status Reducer

- Define `RunStatusView` with goal, mode, phase, next action, risk, verification,
  cost, sandbox, review, and rollback.
- Make `/status`, `bagel status`, Genesis status, and benchmark summaries consume
  the same reducer.

### U2: Event Grammar

- Introduce typed runtime events for model retry, tool permissions, sandbox
  observations, patch transactions, review findings, checkpoint writes, and
  terminal reasons.
- Keep backwards-compatible sidecars during migration.

### U3: Patch And Attribution Transactions

- Add `ActionAttribution` for fast path.
- Add `BeliefAttribution` for FIG/Genesis path.
- Require before/after hashes and rollback plan for reviewable changes.

### U4: Dual-Speed CLI

- Add headless `bagel exec` for Vibe speed.
- Add `bagel create/resume/status/report` surfaces for Genesis missions.
- Use risk routing to move between Vibe and Agentic paths without changing the
  underlying kernel.

### U5: Sensorimotor Sandbox And Platform Surface

- Normalize command, filesystem, network, process-tree, browser, and dev-server
  observations across Windows/macOS/Linux.
- Implement Windows native adapter as compatibility work, not a separate product.

### U6: Multi-Model Committee Productization

- Make committee roles configurable by provider/model.
- Store dissent and final decision in decision records.
- Trigger committees by uncertainty/risk thresholds, phase gates, and final
  review, not by default for every prompt.

## 10. Acceptance Criteria

The unified framework is acceptable only when:

1. A simple one-file fix does not feel burdened by Genesis ceremony.
2. A 10-hour autonomous mission remains inspectable and resumable from status
   alone.
3. The same event/state model explains CLI work, Genesis work, and benchmark
   runs.
4. Every risky action has permission provenance, verification evidence, and
   rollback state.
5. Multi-model reasoning improves critical decisions without flooding the user.
6. Windows users get native shell/path/sandbox behavior without being forced into
   WSL2 for ordinary use.
7. The UI never exposes a new concept unless it maps to Goal, Belief, Evidence,
   Action, Checkpoint, Risk, Review, or Cost.

