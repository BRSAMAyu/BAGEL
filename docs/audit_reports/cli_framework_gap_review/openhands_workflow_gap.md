# OpenHands / Workflow Gap Review

Date: 2026-05-31

Scope: `references/OpenHands/openhands`, `references/OpenHands/frontend`, `references/OpenHands/tests`, `references/OpenHands/.openhands`, `docs/engineering/workflow_design`, `bagel/genesis`, `bagel/runtime`, `bagel/cli`, `bagel/audit`, and `bagel/collab`.

## Summary

BAGEL Genesis is theoretically richer than OpenHands: Vision Constitution, Completion Horizon, UPMG, MPD, value slices, drift control, red-team, review, and user simulation. OpenHands is stronger at turning workflow into default product mechanics: conversations, start-task state, sandbox lifecycle, exposed URLs, frontend event streams, plan sub-conversations, and confirmation/security settings.

## Critical Gaps

1. Long-running state
   - OpenHands has conversation/start-task models with sandbox status, execution status, parent/sub conversations, metrics, and tags.
   - BAGEL spreads state across `.bagel/progress.md`, JSON sessions, SQLite events, checkpoints, and TUI runtime attributes.
   - Action: add `GenesisRunInfo`, `RunStartTask`, and `RunStatusView` reducers over MPD, checkpoints, reviews, cost, sandbox, and events.

2. Delegation
   - OpenHands models plan as sub-conversation. BAGEL has `ParallelAgentCoordinator`, but it is not a general parent/sub-run system.
   - Action: introduce `DelegatedTask` with parent run, role, write scope, forbidden scope, status, artifact manifest, and merge protocol.

3. Review
   - BAGEL's `bagel/audit/committee.py` is theoretically strong, but `bagel/genesis/review.py` model review is still largely deterministic/static.
   - Action: make `ReviewTask` a first-class sub-run using independent worktree, strongest configured model role, structured findings, and `RunBlocked` events for critical issues.

4. Environment and browser surface
   - OpenHands exposes sandbox URLs and browser/VSCode surfaces.
   - BAGEL has `bagel/collab/web_companion.py` and `visual_verifier.py`, but they are not default runtime surfaces.
   - Action: define `EnvironmentInfo` with workspace, sandbox status, exposed URLs, browser snapshot, and dev server URL.

5. User collaboration
   - BAGEL has rich slash commands and TUI screens, but approval/review/progress are not all backed by a single pending state store.
   - Action: route `ask`, review findings, heartbeat, and blockers through the same event/status view.

6. Workflow policy enforcement
   - This pass added `bagel/workflow/policy.py`, `configs/workflows/default_engineering.yaml`, `bagel workflow init/show`, and `/workflow`.
   - Remaining gap: policy currently informs runtime metadata and prompt context; it does not yet enforce hooks/gates.
   - Action: each policy gets `pre_step`, `post_step`, and `blocker` hooks.

7. YOLO/autonomy
   - BAGEL's design correctly distinguishes autonomy from unsafe bypass.
   - Gap: `shadow` is not a full execution path yet, and destructive fallbacks must know whether the workspace is disposable.
   - Action: `yolo_safe` routes writes/exec into shadow workspace, validates, then merges; bypass still cannot skip protected paths.

## Generalized User Workflow Rules

1. Understand before editing: require repo scan and interface boundary check before write actions.
2. Progress must survive compaction: MPD/status view updated at phase, block, review, and compaction boundaries.
3. Git must be traceable: phase/slice/test-pass commits with status/diff/test summary.
4. Review runs independently: background reviews do not block ordinary progress, but critical findings block delivery.
5. Delegation needs boundaries: max three agents, disjoint write scopes, main agent owns core logic, parent reviews delegated code.
6. YOLO is shadow-first autonomy: less prompting, not less safety.

## Priority

P0: unified run status, ask/shadow closure, workflow policy loading in CLI.  
P1: ReviewTask, DelegatedTask, environment surface.  
P2: executable workflow DAGs and browser-backed user simulation.
