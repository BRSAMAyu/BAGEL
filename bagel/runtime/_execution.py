from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from bagel.config.loader import BagelConfig
    from bagel.graph.fig_store import FIGStore
    from bagel.schemas.action import ActionProposal
    from bagel.schemas.feedback import FeedbackNode
    from bagel.schemas.probe import ProbeProposal, ProbeResult
    from bagel.schemas.task import CodingTask
    from bagel.repo.workspace import Workspace

from bagel.schemas.base import EventType


class ExecutionMixin:
    def _materialize_action(self, action: ActionProposal, workspace: Workspace, belief: Any) -> ActionProposal:
        fingerprint = self.static.materialize_action_fingerprint(workspace.root, action.target_files, action.patch) if action.patch else action.intent
        updated_belief = belief.confirm_fingerprint(fingerprint, "hybrid")
        action = action.model_copy(update={"materialized_fingerprint": fingerprint})
        if updated_belief.identity.fingerprint_status == "mismatch":
            action = action.model_copy(update={"risk": "high"})
        return action

    def _execute_action(self, action: ActionProposal, task: CodingTask, workspace: Workspace, fig: FIGStore, store: Any, run_id: str) -> FeedbackNode:
        self._event(store, run_id, task.task_id, fig, EventType.ActionExecuted, action.model_dump(mode="json"), actor="sandbox")
        if action.action_type == "test_run":
            feedback = self.sandbox.run_tests(action.command or task.test_command, workspace.root, workspace.sandbox_logs_dir, related_actions=[action.action_id], timeout=self.config.probe.timeout_seconds)
            fig.add_feedback(feedback)
            self._event(store, run_id, task.task_id, fig, EventType.FeedbackReceived, feedback.model_dump(mode="json"), actor="sandbox")
            self._event(store, run_id, task.task_id, fig, EventType.SignalQualityLabeled, {"feedback_id": feedback.feedback_id, "signal_quality": feedback.signal_quality}, actor="sandbox")
            return feedback
        raise ValueError(f"unsupported immediate action type: {action.action_type}")

    def _execute_probe_with_volatility(self, probe: ProbeProposal, workspace: Workspace, task: CodingTask) -> ProbeResult:
        runs = max(1, self.config.probe.volatility_reexecutions)
        results: list[ProbeResult] = []
        for _ in range(runs):
            results.append(self.probe_engine.execute(probe, workspace.root, workspace.probe_logs_dir, task.test_command, timeout=self.config.probe.timeout_seconds))
        states = [result.feedback.result for result in results]
        transitions = sum(1 for left, right in zip(states, states[1:]) if left != right)
        volatility = transitions / max(1, len(states) - 1)
        chosen = results[-1]
        quality = "noisy_signal" if volatility > 0 else chosen.feedback.signal_quality
        feedback = chosen.feedback.model_copy(update={"signal_quality": quality, "volatility_index": volatility, "reexecution_count": runs})
        return chosen.model_copy(update={"feedback": feedback})

    def _materialize_stale_shadow_worktrees(self, run_id: str, task: CodingTask, workspace: Workspace, store: Any, fig: FIGStore, stale_actions: list[str]) -> None:
        for action_id in stale_actions:
            action_data = fig.graph.nodes.get(action_id, {}).get("payload", {})
            parent = action_data.get("parent_workspace_snapshot") or workspace.initial_commit
            shadow = self.workspace_manager.create_shadow_workspace(workspace.root, parent, action_id)
            self._event(store, run_id, task.task_id, fig, "ShadowWorkspaceCreated", {"action_id": action_id, "shadow_workspace": str(shadow), "parent_commit": parent}, actor="workspace")
            self._event(store, run_id, task.task_id, fig, EventType.ActionRegenerated, {"action_id": action_id, "mode": "jit_regeneration_pending_probe"}, actor="safe_revision")
