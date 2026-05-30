from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Any, Callable

import yaml
from bagel.agents.adversarial_auditor import AdversarialAuditor
from bagel.agents.auditor import PrimaryAuditor
from bagel.agents.executor import DeterministicExecutor
from bagel.agents.model_executor import ModelBackedExecutor
from bagel.arbiter.arbiter import Arbiter
from bagel.arbiter.evidence_matrix import EvidenceMatrixBuilder
from bagel.arbiter.fidelity import compute_fidelity
from bagel.arbiter.feedback_shift import estimate_discrete_tvd, estimate_improve, estimate_interventional_feedback_shift
from bagel.arbiter.safe_revision import SafeRevisionChecker
from bagel.audit.committee import AuditCommittee
from bagel.config.loader import BagelConfig
from bagel.evaluation.patch_quality import analyze_patch_quality
from bagel.event_store.sqlite_store import SQLiteEventStore
from bagel.graph.fig_store import FIGStore
from bagel.graph.shadow_projector import ShadowGraphProjector
from bagel.graph.snapshots import freeze_graph
from bagel.models.gateway import ModelGateway
from bagel.models.prompts import prompt_registry_snapshot
from bagel.models.router import LazyTierMetrics, ModelRouter, TaskAnalysis, select_lazy_tier
from bagel.probe.engine import ProbeEngine
from bagel.probe.degradation import ProbeDegradationTracker
from bagel.probe.sanity import ProbeSanityChecker
from bagel.repo.static_analysis import StaticAnalyzer
from bagel.repo.workspace import Workspace, WorkspaceManager
from bagel.reporting.diagnostics import build_debug_checklist, build_diagnostics_summary
from bagel.sandbox.command_runner import LocalSandbox
from bagel.schemas.action import ActionProposal
from bagel.schemas.base import EventType, new_id, sha256_text
from bagel.schemas.belief import BeliefCommit
from bagel.schemas.bridge import CausalBridgeNode
from bagel.schemas.decision import ArbiterDecision
from bagel.schemas.evidence import EvidenceMatrix
from bagel.schemas.feedback import FeedbackNode
from bagel.schemas.intervention import AllowedChangeScope, FrozenContext, ProxyInterventionContract
from bagel.schemas.probe import ProbeProposal, ProbeResult
from bagel.schemas.task import CodingTask, TaskResult
from bagel.runtime_budget import TokenBudgetPartition
from bagel.aci.navigation import ViewFileTool, SearchDirTool, SearchFileTool, FindFileTool
from bagel.aci.editing import StrReplaceTool, InsertTool
from bagel.aci.execution import RunTestsTool, RunCommandTool
from bagel.aci.repo_analysis import RepoMapTool, GetDepsTool
from bagel.aci.context_manager import ContextManager
from bagel.aci.execution_context import ExecutionContext, PermissionChecker
from bagel.aci.tool_augmented_executor import ToolAugmentedExecutor



class BagelRuntime:
    def __init__(self, config: BagelConfig | None = None, permission_checker: PermissionChecker | None = None) -> None:
        self.config = config or BagelConfig()
        self.permission_checker = permission_checker
        self.model_gateway = ModelGateway()
        executor_config = self.config.models.get("executor")
        deterministic_executor = DeterministicExecutor()
        self.executor = (
            ModelBackedExecutor(self.model_gateway, executor_config, deterministic_executor)
            if executor_config and executor_config.enabled
            else deterministic_executor
        )
        self.auditor = PrimaryAuditor()
        self.adversarial_auditor = AdversarialAuditor()
        self.sandbox = LocalSandbox()
        self.workspace_manager = WorkspaceManager(self.config.runtime.runs_dir)
        self.static = StaticAnalyzer()
        self.projector = ShadowGraphProjector()
        self.evidence_builder = EvidenceMatrixBuilder()
        self.arbiter = Arbiter(self.config.arbiter)
        self.probe_engine = ProbeEngine(self.sandbox)
        self.probe_degradation = ProbeDegradationTracker(max_repeated_non_decidable=self.config.probe.max_tiebreaker_probes)
        self.probe_sanity = ProbeSanityChecker()
        self.safe_revision = SafeRevisionChecker(self.config.revision)
        self.committee = AuditCommittee(
            primary_auditor=self.auditor,
            adversarial_auditor=self.adversarial_auditor,
            config=self.config,
        )
        self._model_token_total = 0
        self._model_cost_total = 0.0
        self.budget = TokenBudgetPartition(max_tokens=self.config.runtime.max_tokens, meta_budget_fraction=self.config.runtime.meta_budget_fraction)
        self.event_callback: Callable[[str, dict[str, Any], str | None], None] | None = None
        self.model_router = ModelRouter(self.config)
        self.lazy_tier_metrics = LazyTierMetrics()

    def run_task(self, task: CodingTask) -> TaskResult:
        run_id = new_id("run")
        # Reset per-task accumulators to avoid state leakage across calls
        self._model_token_total = 0
        self._model_cost_total = 0.0
        self.budget = TokenBudgetPartition(max_tokens=self.config.runtime.max_tokens, meta_budget_fraction=self.config.runtime.meta_budget_fraction)
        workspace = self.workspace_manager.prepare(task.repo_path, run_id, base_commit=task.base_commit)
        store = SQLiteEventStore(workspace.run_dir / "events.sqlite")
        started = time.time()
        fig = FIGStore()
        try:
            return self._run_task_inner(task, run_id, workspace, store, fig, started)
        except KeyboardInterrupt:
            self._event(store, run_id, task.task_id, fig, EventType.GracefulShutdownTriggered, {"reason": "KeyboardInterrupt"}, actor="runtime")
            metrics: dict[str, Any] = {"wall_clock_time": time.time() - started, "final_success_rate": 0.0, "patch_correctness": False, "cost_to_success": None, "wasted_retry_ratio": 0.0, "token_cost": self._model_token_total, "model_cost_usd": self._model_cost_total, "tool_call_count": 0, "iterations": 0, "first_pass_success_rate": 0.0, "valid_probe_rate": 0.0, "noisy_probe_rate": 0.0, "recovery_after_first_failure": False, "entropy_reduction": 0.0, "omitted_belief_precision": 0.0, "omitted_belief_recall": 0.0, "cascade_failure_rate": 0.0, "regression_breakage_rate": 0.0}
            return self._finalize(False, run_id, task, workspace, fig, store, metrics, started)
        finally:
            store.close()

    def _run_task_inner(self, task: CodingTask, run_id: str, workspace: Workspace, store: SQLiteEventStore, fig: FIGStore, started: float) -> TaskResult:
        self.latest_fig = fig
        self.latest_workspace = workspace
        context_manager = ContextManager()
        tools = [
            ViewFileTool(), SearchDirTool(), SearchFileTool(), FindFileTool(),
            StrReplaceTool(), InsertTool(), RunTestsTool(), RunCommandTool(),
            RepoMapTool(), GetDepsTool()
        ]
        metrics: dict[str, Any] = {
            "final_success_rate": 0.0,
            "first_pass_success_rate": 0.0,
            "tool_call_count": 0,
            "valid_probe_rate": 0.0,
            "noisy_probe_rate": 0.0,
            "recovery_after_first_failure": False,
            "cost_to_success": None,
            "wasted_retry_ratio": 0.0,
            "token_cost": 0,
            "model_cost_usd": 0.0,
            "entropy_reduction": 0.0,
            "omitted_belief_precision": 0.0,
            "omitted_belief_recall": 0.0,
            "cascade_failure_rate": 0.0,
            "regression_breakage_rate": 0.0,
            "patch_correctness": False,
            "wall_clock_time": 0.0,
            "iterations": 0,
            "interventional_feedback_shift": 0.0,
            "feedback_tvd": 0.0,
            "improve_score": 0.0,
            "attribution_top1_hit": None,
            "precision_at_1": None,
            "recall_at_1": None,
            "mean_faulty_rank": None,
            "valid_revision_rate": 0.0,
            "fidelity_pass_rate": 0.0,
            "improve_positive_rate": 0.0,
            "unsafe_revision_rate": 0.0,
            "fig_overhead_ratio": 0.0,
            "active_node_count": 0,
            "frontier_size": 0,
            "graph_query_latency": 0.0,
            "condensed_nodes": 0,
            "wasted_retries": 0,
            "total_retries": 0,
            "model_capability_suspected": False,
            "patch_applies_cleanly": False,
            "patch_target_tests_pass": False,
            "patch_no_forbidden_files": False,
        }
        # -- Initialization phase --
        self._event(store, run_id, task.task_id, fig, EventType.TaskStarted, task.model_dump(mode="json"), actor="runtime")
        self._event(store, run_id, task.task_id, fig, EventType.RepoPrepared, {"workspace": str(workspace.root), "initial_commit": workspace.initial_commit}, actor="workspace")
        self._event(store, run_id, task.task_id, fig, EventType.PromptRegistrySnapshot, {"prompts": prompt_registry_snapshot()}, actor="runtime")
        repo_metadata = self.workspace_manager.detect_metadata(workspace.root)
        self._event(store, run_id, task.task_id, fig, EventType.RepoMetadataDetected, repo_metadata.model_dump(mode="json"), actor="workspace")
        install_command = self.workspace_manager.detect_dependency_install_command(repo_metadata)
        if install_command:
            self._event(store, run_id, task.task_id, fig, EventType.DependencyInstallDetected, {"command": install_command}, actor="workspace")
        self._write_reproducibility_inputs(workspace, task)
        self._event(store, run_id, task.task_id, fig, EventType.GraphInitialized, {"graph_version": fig.version}, actor="graph")

        # -- Phase 0: Propose initial beliefs --
        initial_config = self._route_model_config(
            "executor", task, workspace, store, fig, run_id, "initial_belief", metrics
        )
        if initial_config is not None and isinstance(self.executor, ModelBackedExecutor):
            self.executor.role_config = initial_config
        belief = self.executor.propose_initial_belief(task, fig)
        if not belief.valid_while_structured:
            belief = belief.model_copy(update={
                "valid_while_structured": [{"file": f, "exists": True} for f in task.target_files]
            })
        fig.add_belief(belief)
        self._event(store, run_id, task.task_id, fig, EventType.BeliefCommitted, belief.model_dump(mode="json"), actor="executor")
        # Propose context beliefs
        context_beliefs = self.executor.propose_context_beliefs(task)
        for cb in context_beliefs:
            fig.add_belief(cb)
            self._event(store, run_id, task.task_id, fig, EventType.BeliefCommitted, cb.model_dump(mode="json"), actor="executor")
        self._record_model_calls(store, run_id, task.task_id, fig, "executor")
        metrics["token_cost"] = self._model_token_total
        metrics["model_cost_usd"] = self._model_cost_total
        self._event(store, run_id, task.task_id, fig, EventType.BeliefValidated, {"belief_id": belief.belief_id, "status": "accepted_nominal"}, actor="validator")

        # -- Phase 1: Initial test run --
        test_action = self.executor.propose_test_action(task, belief.belief_id)
        test_action = self._materialize_action(test_action, workspace, belief)
        # Backfill belief identity from initial test execution
        from bagel.agents.executor import backfill_belief_identity
        updated_belief, is_mismatch = backfill_belief_identity(belief, test_action, self.static, workspace.root)
        fig.update_belief(updated_belief)
        fig.add_action(test_action)
        self._event(store, run_id, task.task_id, fig, EventType.ActionProposed, test_action.model_dump(mode="json"), actor="executor")

        feedback = self._execute_action(test_action, task, workspace, fig, store, run_id)
        metrics["tool_call_count"] += 1

        # Check first-pass success
        if feedback.result == "passed":
            metrics["first_pass_success_rate"] = 1.0
            for active in fig.active_beliefs():
                survived = active.model_copy(update={"lifecycle_state": "survived"})
                fig.update_belief(survived)
                self._event(store, run_id, task.task_id, fig, EventType.BeliefSurvived, {"belief": survived.model_dump(mode="json"), "reason": "first_pass_success"}, actor="runtime")
            return self._finalize(True, run_id, task, workspace, fig, store, metrics, started)

        # -- Phase 2-N: Iteration loop --
        max_iterations = self.config.runtime.max_iterations
        max_wall_time = self.config.runtime.max_wall_time_minutes * 60.0
        iteration = 0
        done = False

        while not done and iteration < max_iterations:
            iteration += 1
            metrics["iterations"] = iteration

            # Check valid_while_structured constraints
            for active in list(fig.active_beliefs()):
                for cond in active.valid_while_structured:
                    if cond.get("exists") and cond.get("file"):
                        file_path = workspace.root / cond.get("file")
                        if not file_path.exists():
                            # Target file deleted or not found, stale it
                            staled = active.model_copy(update={
                                "lifecycle_state": "stale",
                                "invalidated_by": list(set(active.invalidated_by + ["file_deleted"]))
                            })
                            fig.update_belief(staled)
                            self._event(store, run_id, task.task_id, fig, EventType.BeliefStaledByStructureConstraint, {"belief_id": active.belief_id, "file": cond.get("file")}, actor="runtime")

            # Budget pre-check: wall clock
            elapsed = time.time() - started
            if elapsed >= max_wall_time:
                self._event(store, run_id, task.task_id, fig, EventType.BudgetExhausted, {"reason": "wall_time", "elapsed": elapsed, "limit": max_wall_time}, actor="runtime")
                break

            # Budget pre-check: tokens
            if self.budget.remaining_executor_tokens <= 0:
                self._event(store, run_id, task.task_id, fig, EventType.BudgetExhausted, {"reason": "token_budget", "used": self.budget.executor_tokens, "max": self.budget.max_tokens - self.budget.meta_budget}, actor="runtime")
                break

            # Budget pre-check: tool calls (rough proxy via iteration * 2)
            if metrics["tool_call_count"] >= max_iterations * 4:
                self._event(store, run_id, task.task_id, fig, EventType.BudgetExhausted, {"reason": "tool_call_budget", "count": metrics["tool_call_count"]}, actor="runtime")
                break

            self._event(store, run_id, task.task_id, fig, EventType.IterationStarted, {"iteration": iteration, "max_iterations": max_iterations}, actor="runtime")

            # -- Attribution cycle --
            is_final_delivery = iteration >= max_iterations
            cycle = self.attribution_cycle(run_id, task, workspace, store, fig, feedback, is_final_delivery=is_final_delivery)
            metrics.update(cycle["metrics"])
            decision: ArbiterDecision = cycle["decision"]
            safe = cycle["safe"]

            # Track cascade failure rate (max affected_ratio from safe breakdowns)
            if safe and safe.breakdowns:
                max_ratio = max(item.affected_ratio for item in safe.breakdowns)
                metrics["cascade_failure_rate"] = max(metrics.get("cascade_failure_rate", 0.0), max_ratio)

            # Automatic Safe Revision Rollback on Safety violations
            if safe and not safe.is_safe:
                rollback_target = workspace.initial_commit
                executed_actions = [a for a in fig.actions() if a.status == "executed" and a.parent_workspace_snapshot]
                if executed_actions:
                    rollback_target = executed_actions[-1].parent_workspace_snapshot
                self.workspace_manager.restore_checkpoint(workspace.root, rollback_target)
                self._event(store, run_id, task.task_id, fig, EventType.AutomaticRollbackExecuted, {
                    "rollback_target_commit": rollback_target,
                    "reason": f"Safe revision safety thresholds violated. Status: {safe.status}"
                }, actor="safe_revision")

            # -- Handle arbiter decision --
            if decision.decision == "stop_failure":
                self._event(store, run_id, task.task_id, fig, EventType.IterationEnded, {"iteration": iteration, "decision": "stop_failure"}, actor="runtime")
                break

            if decision.decision == "broader_retry":
                self._event(store, run_id, task.task_id, fig, EventType.IterationEnded, {"iteration": iteration, "decision": "broader_retry"}, actor="runtime")
                # Refresh beliefs, then attempt repair with the new perspective
                broader_config = self._route_model_config(
                    "executor", task, workspace, store, fig, run_id, "broader_retry", metrics
                )
                if broader_config is not None and isinstance(self.executor, ModelBackedExecutor):
                    self.executor.role_config = broader_config
                belief = self.executor.propose_initial_belief(task, fig)
                fig.add_belief(belief)
                self._event(store, run_id, task.task_id, fig, EventType.BeliefCommitted, belief.model_dump(mode="json"), actor="executor")
                self._record_model_calls(store, run_id, task.task_id, fig, "executor")
                metrics["token_cost"] = self._model_token_total
                metrics["model_cost_usd"] = self._model_cost_total
                # Attempt repair with refreshed belief — don't just re-run tests
                feedback = self._retry_repair(run_id, task, workspace, store, fig, metrics, belief, feedback, context_manager, tools)
                if feedback.result == "passed":
                    metrics["recovery_after_first_failure"] = True
                    for active in fig.active_beliefs():
                        if active.lifecycle_state in {"challenged", "nominal"}:
                            survived = active.model_copy(update={"lifecycle_state": "survived"})
                            fig.update_belief(survived)
                            self._event(store, run_id, task.task_id, fig, EventType.BeliefSurvived, {"belief": survived.model_dump(mode="json"), "reason": "broader_retry_success"}, actor="runtime")
                    done = True
                    continue
                continue

            if decision.decision == "mark_stale":
                # Lazy stale marking already handled inside attribution_cycle
                # via SafeRevisionChecker, which calls mark_stale_downstream.
                # Wire stale shadow worktrees for JIT regeneration.
                if safe and safe.stale_actions:
                    self._handle_stale_actions(run_id, task, workspace, store, fig, safe.stale_actions)
                self._event(store, run_id, task.task_id, fig, EventType.IterationEnded, {"iteration": iteration, "decision": "mark_stale"}, actor="runtime")
                # After stale marking, re-propose and retry
                target = decision.target_beliefs[0] if decision.target_beliefs else belief.belief_id
                target_belief = next((item for item in fig.active_beliefs() if item.belief_id == target), belief)
                feedback = self._retry_repair(run_id, task, workspace, store, fig, metrics, target_belief, feedback, context_manager, tools)
                if feedback.result == "passed":
                    metrics["recovery_after_first_failure"] = True
                    self._mark_all_survived(store, run_id, task, fig, reason="stale_recovery_success")
                    done = True
                continue

            # revise_belief or request_probe (which was already handled inside
            # attribution_cycle probe execution)
            target = decision.target_beliefs[0] if decision.target_beliefs else belief.belief_id
            target_belief = next((item for item in fig.active_beliefs() if item.belief_id == target), belief)

            feedback = self._retry_repair(run_id, task, workspace, store, fig, metrics, target_belief, feedback, context_manager, tools)
            if feedback.result == "passed":
                metrics["recovery_after_first_failure"] = True
                self._mark_all_survived(store, run_id, task, fig, reason="repair_success")
                done = True
                continue

            self._event(store, run_id, task.task_id, fig, EventType.IterationEnded, {"iteration": iteration, "decision": decision.decision, "feedback_result": feedback.result}, actor="runtime")

            # Constrain active graph growth during intermediate cycles
            condensed = fig.condense_stable_frontier(max_nodes=self.config.runtime.max_frontier_size)
            if condensed:
                metrics["condensed_nodes"] = metrics.get("condensed_nodes", 0) + len(condensed.source_nodes)
                self._event(store, run_id, task.task_id, fig, EventType.CondensedSubgraphCreated, condensed.model_dump(mode="json"), actor="graph")

        # -- Finalization: retire all remaining active beliefs on failure --
        if not done:
            for active in fig.active_beliefs():
                retired = active.model_copy(update={"lifecycle_state": "retired"})
                fig.update_belief(retired)
                self._event(store, run_id, task.task_id, fig, EventType.BeliefRetired, {"belief": retired.model_dump(mode="json"), "reason": "max_iterations_exhausted"}, actor="runtime")
            return self._finalize(False, run_id, task, workspace, fig, store, metrics, started)

        return self._finalize(True, run_id, task, workspace, fig, store, metrics, started)

    def _retry_repair(
        self,
        run_id: str,
        task: CodingTask,
        workspace: Workspace,
        store: SQLiteEventStore,
        fig: FIGStore,
        metrics: dict[str, Any],
        target_belief: BeliefCommit,
        prev_feedback: FeedbackNode,
        context_manager: ContextManager,
        tools: list[Any],
    ) -> FeedbackNode:
        """Propose, execute, and evaluate a repair action. Returns the new feedback."""
        if prev_feedback and prev_feedback.observed_summary:
            context_manager.record_error({"message": prev_feedback.observed_summary})

        # Build the intervention contract BEFORE repair to constrain the LLM.
        pre_contract = self._build_repair_contract(target_belief, task, workspace, prev_feedback)

        executor_config = self._route_model_config(
            "executor", task, workspace, store, fig, run_id, "repair", metrics
        )
        if executor_config is not None and isinstance(self.executor, ModelBackedExecutor):
            self.executor.role_config = executor_config
        augmented_executor = None
        if not executor_config or not executor_config.enabled:
            repair_action = self.executor.propose_repair_action(
                task,
                workspace.root,
                target_belief,
                prev_feedback,
                fig=fig,
                intervention_contract=pre_contract,
            )
        else:
            exec_ctx = ExecutionContext.for_runtime(
                workspace=workspace.root,
                run_id=run_id,
                permission_checker=self.permission_checker,
            )
            exec_ctx.phase = "repair"
            exec_ctx.target_files = [str(p) for p in task.target_files] if hasattr(task, 'target_files') and task.target_files else []
            augmented_executor = ToolAugmentedExecutor(
                self.model_gateway,
                executor_config,
                fallback=self.executor,
                execution_context=exec_ctx,
                event_callback=self.event_callback,
            )

            repair_action = augmented_executor.propose_repair_with_tools(
                task, target_belief, workspace.root, tools, context_manager, max_tool_calls=10
            )
        repair_action = self._materialize_action(repair_action, workspace, target_belief)

        # Compute fidelity of the generated patch against the intervention contract.
        fidelity_metrics = compute_fidelity(
            patch=repair_action.patch or "",
            contract=pre_contract,
            workspace=workspace.root,
        )
        self._event(
            store, run_id, task.task_id, fig,
            EventType.ProxyInterventionRecorded,
            {**pre_contract.model_dump(mode="json"), "fidelity_metrics": fidelity_metrics},
            actor="runtime",
        )

        # Backfill belief identity from repair action execution
        from bagel.agents.executor import backfill_belief_identity
        updated_belief, is_mismatch = backfill_belief_identity(target_belief, repair_action, self.static, workspace.root)

        # Low-fidelity mutations MUST NOT trigger hard attribution.
        # A belief involved in a low-fidelity repair cannot receive lifecycle_state
        # "attributed" which is required for hard attribution in the arbiter.
        if fidelity_metrics["low_fidelity"] and updated_belief.lifecycle_state in {"nominal", "attributed"}:
            updated_belief = updated_belief.model_copy(update={"lifecycle_state": "revised"})

        fig.update_belief(updated_belief)
        fig.add_action(repair_action)
        self._event(store, run_id, task.task_id, fig, EventType.ActionRegenerated, {**repair_action.model_dump(mode="json"), "low_fidelity_counterfactual": fidelity_metrics["low_fidelity"]}, actor="executor")
        self._record_model_calls(store, run_id, task.task_id, fig, "executor", executor=augmented_executor)
        metrics["token_cost"] = self._model_token_total
        metrics["model_cost_usd"] = self._model_cost_total
        metrics["fidelity_pass_rate"] = 0.0 if fidelity_metrics["low_fidelity"] else 1.0
        if repair_action.risk == "high":
            self._event(store, run_id, task.task_id, fig, EventType.IdentityMismatchAlert, repair_action.model_dump(mode="json"), actor="validator")

        # Apply patch
        patch_result = self.sandbox.apply_patch(repair_action.patch or "", workspace.root, workspace.sandbox_logs_dir)
        metrics["tool_call_count"] += 1
        if patch_result.exit_code == 0:
            metrics["patch_applies_cleanly"] = True
            # Check no forbidden files changed
            allowed_files = set(repair_action.target_files or task.target_files or [])
            if allowed_files:
                import subprocess as _sp
                try:
                    diff_result = _sp.run(
                        ["git", "diff", "--name-only", "HEAD"],
                        cwd=workspace.root, capture_output=True, text=True, timeout=10,
                    )
                    changed = set(diff_result.stdout.strip().splitlines()) if diff_result.stdout.strip() else set()
                    forbidden = changed - allowed_files
                    metrics["patch_no_forbidden_files"] = len(forbidden) == 0
                except Exception:
                    metrics["patch_no_forbidden_files"] = True
            else:
                metrics["patch_no_forbidden_files"] = True
        self._event(store, run_id, task.task_id, fig, EventType.ActionExecuted, {**repair_action.model_dump(mode="json"), "patch_exit_code": patch_result.exit_code}, actor="sandbox")
        if patch_result.exit_code != 0:
            feedback = FeedbackNode(
                source="sandbox", result="error",
                raw_output_ref=patch_result.log_path or "",
                signal_quality="valid_signal",
                observed_summary=patch_result.stderr,
                related_actions=[repair_action.action_id],
                exit_code=patch_result.exit_code,
            )
            fig.add_feedback(feedback)
            self._event(store, run_id, task.task_id, fig, EventType.FeedbackReceived, feedback.model_dump(mode="json"), actor="sandbox")
            self._event(store, run_id, task.task_id, fig, EventType.SignalQualityLabeled, {"feedback_id": feedback.feedback_id, "signal_quality": feedback.signal_quality}, actor="sandbox")
            self._record_feedback_shift_metric(store, run_id, task, fig, metrics, prev_feedback, feedback)
            return feedback

        commit_hash = self.workspace_manager.commit_snapshot(workspace.root, f"bagel action {repair_action.action_id}")
        fig.update_action(repair_action.model_copy(update={"status": "executed", "parent_workspace_snapshot": commit_hash}))

        feedback = self.sandbox.run_tests(task.test_command, workspace.root, workspace.sandbox_logs_dir, related_actions=[repair_action.action_id], timeout=self.config.probe.timeout_seconds)
        metrics["tool_call_count"] += 1
        if feedback.result == "passed":
            metrics["patch_target_tests_pass"] = True
        fig.add_feedback(feedback)
        self._event(store, run_id, task.task_id, fig, EventType.FeedbackReceived, feedback.model_dump(mode="json"), actor="sandbox")
        self._event(store, run_id, task.task_id, fig, EventType.SignalQualityLabeled, {"feedback_id": feedback.feedback_id, "signal_quality": feedback.signal_quality}, actor="sandbox")
        self._record_feedback_shift_metric(store, run_id, task, fig, metrics, prev_feedback, feedback)
        # Track wasted retries: retry that didn't reduce failures or change entropy
        metrics["total_retries"] = metrics.get("total_retries", 0) + 1
        if feedback.result in {"failed", "error", "timeout"} and prev_feedback and prev_feedback.result in {"failed", "error", "timeout"}:
            prev_units = set(getattr(prev_feedback, "failure_units", []) or [])
            curr_units = set(getattr(feedback, "failure_units", []) or [])
            ifs = estimate_interventional_feedback_shift([prev_feedback], [feedback])
            if prev_units == curr_units or ifs < 0.01:
                metrics["wasted_retries"] = metrics.get("wasted_retries", 0) + 1
        return feedback

    def _route_model_config(
        self,
        role: str,
        task: CodingTask,
        workspace: Workspace,
        store: SQLiteEventStore | None,
        fig: FIGStore,
        run_id: str,
        context: str,
        metrics: dict[str, Any] | None = None,
    ):
        analysis = self._task_analysis(task, workspace, metrics)
        if context == "repair" and metrics and self._model_capability_pressure(metrics):
            analysis = TaskAnalysis(
                file_count=max(analysis.file_count, len(task.target_files) or 1),
                cyclomatic_complexity=max(analysis.cyclomatic_complexity, 20.0),
                touches_public_api=True,
                is_blame_hotspot=True,
                dependency_depth=max(analysis.dependency_depth, 10),
                file_paths=analysis.file_paths,
                description_keywords=[*(analysis.description_keywords or []), "model_capability_pressure"],
            )
        decision = self.model_router.route(analysis)
        self.model_router.log.record(decision, role, context=context)
        if store is not None:
            self._event(
                store,
                run_id,
                task.task_id,
                fig,
                EventType.ModelRouted,
                {
                    "role": role,
                    "context": context,
                    "tier": decision.tier,
                    "risk_score": decision.risk_score,
                    "reason": decision.reason,
                    "selected_model": decision.model_config.model if decision.model_config else None,
                    "selected_provider": decision.model_config.provider if decision.model_config else None,
                },
                actor="model_router",
            )
        return decision.model_config or self.config.models.get(role)

    def _task_analysis(
        self,
        task: CodingTask,
        workspace: Workspace,
        metrics: dict[str, Any] | None = None,
    ) -> TaskAnalysis:
        file_paths = list(task.target_files or [])
        description = task.description or ""
        keywords = re.findall(r"[a-zA-Z_][a-zA-Z0-9_]{2,}", description.lower())
        public_api_markers = ("api", "public", "auth", "login", "token", "schema", "database", "__init__.py")
        touches_public_api = any(any(marker in path.lower() for marker in public_api_markers) for path in file_paths)
        touches_public_api = touches_public_api or any(word in public_api_markers for word in keywords)
        complexity = 0.0
        for rel in file_paths[:12]:
            path = workspace.root / rel
            if path.is_file():
                try:
                    text = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                complexity += text.count(" if ") + text.count(" for ") + text.count(" while ") + text.count(" except ")
        dependency_depth = min(10, sum(path.count("/") for path in file_paths))
        return TaskAnalysis(
            file_count=len(file_paths),
            cyclomatic_complexity=complexity,
            touches_public_api=touches_public_api,
            is_blame_hotspot=bool(metrics and metrics.get("wasted_retry_ratio", 0.0) > 0.5),
            dependency_depth=dependency_depth,
            file_paths=file_paths,
            description_keywords=keywords,
        )

    def _model_capability_pressure(self, metrics: dict[str, Any]) -> bool:
        max_iterations = self.config.runtime.max_iterations
        return (
            metrics.get("iterations", 0) >= max_iterations * 0.6
            and metrics.get("wasted_retry_ratio", 0.0) > 0.5
            and metrics.get("valid_probe_rate", 0.0) > 0.5
        )

    def _record_feedback_shift_metric(
        self,
        store: SQLiteEventStore,
        run_id: str,
        task: CodingTask,
        fig: FIGStore,
        metrics: dict[str, Any],
        before: FeedbackNode,
        after: FeedbackNode,
    ) -> None:
        ifs = estimate_interventional_feedback_shift([before], [after])
        tvd = estimate_discrete_tvd([before], [after])
        improve = estimate_improve([before], [after])
        metrics["interventional_feedback_shift"] = max(metrics.get("interventional_feedback_shift", 0.0), ifs)
        metrics["feedback_tvd"] = max(metrics.get("feedback_tvd", 0.0), tvd)
        metrics["improve_score"] = max(metrics.get("improve_score", -1.0), improve)
        if improve > self.config.revision.theta_regression:
            metrics["improve_positive_rate"] = 1.0
        self._event(
            store,
            run_id,
            task.task_id,
            fig,
            EventType.FeedbackShiftEstimated,
            {"ifs": ifs, "tvd": tvd, "improve": improve, "before": [before.feedback_id], "after": [after.feedback_id], "source": "repair_action"},
            actor="runtime",
        )

    def _mark_all_survived(self, store: SQLiteEventStore, run_id: str, task: CodingTask, fig: FIGStore, reason: str) -> None:
        """Mark all active beliefs as survived on success."""
        for active in fig.active_beliefs():
            if active.lifecycle_state in {"challenged", "nominal", "attributed"}:
                survived = active.model_copy(update={"lifecycle_state": "survived"})
                fig.update_belief(survived)
                self._event(store, run_id, task.task_id, fig, EventType.BeliefSurvived, {"belief": survived.model_dump(mode="json"), "reason": reason}, actor="runtime")

    def _handle_stale_actions(self, run_id: str, task: CodingTask, workspace: Workspace, store: SQLiteEventStore, fig: FIGStore, stale_action_ids: list[str]) -> None:
        """Handle stale actions from lazy stale marking with JIT regeneration in shadow worktrees."""
        for action_id in stale_action_ids:
            action_data = fig.graph.nodes.get(action_id, {}).get("payload", {})
            parent_commit = action_data.get("parent_workspace_snapshot") or workspace.initial_commit
            shadow_path = self.workspace_manager.create_shadow_workspace(workspace.root, parent_commit, action_id)
            self._event(store, run_id, task.task_id, fig, EventType.ActionRegenerated, {"action_id": action_id, "shadow_path": str(shadow_path), "parent_commit": parent_commit, "mode": "jit_regeneration_pending_probe"}, actor="safe_revision")

    def _proxy_intervention_contract(
        self,
        belief: BeliefCommit,
        action: ActionProposal,
        task: CodingTask,
        workspace: Workspace,
    ) -> ProxyInterventionContract:
        files = action.target_files or task.target_files
        return ProxyInterventionContract(
            original_belief=belief.belief_id,
            mutated_belief=belief.claim,
            mutation_purpose="repair",
            mutation_operator="contract_refinement",
            frozen_context=FrozenContext(
                upstream_beliefs=belief.dependencies,
                unrelated_actions=[
                    item.action_id
                    for item in getattr(self, "latest_fig", FIGStore()).actions()
                    if belief.belief_id not in item.supported_by_beliefs
                ][:10],
                api_contracts=belief.valid_while,
                workspace_snapshot=workspace.initial_commit,
            ),
            allowed_change_scope=AllowedChangeScope(
                files=files,
                symbols=[task.target_symbol] if task.target_symbol else [],
                max_lines_changed=80 if self.config.runtime.profile == "performance_mode" else 40,
                allow_test_changes=False,
            ),
            fidelity_proxy=1.0,
            status="pending",
        )

    def _build_repair_contract(
        self,
        belief: BeliefCommit,
        task: CodingTask,
        workspace: Workspace,
        prev_feedback: FeedbackNode,
    ) -> ProxyInterventionContract:
        """Build a ProxyInterventionContract BEFORE repair to constrain the LLM.

        This contract carries the counterfactual priming context: which belief is
        being revised, what upstream beliefs must stay frozen, what files/symbols
        may be changed, and which tests are target vs unrelated.
        """
        files = task.target_files
        # Derive test names from feedback for the contract.
        target_tests = prev_feedback.failure_units if prev_feedback else []
        return ProxyInterventionContract(
            original_belief=belief.belief_id,
            mutated_belief=belief.claim,
            mutation_purpose="repair",
            mutation_operator="contract_refinement",
            frozen_context=FrozenContext(
                upstream_beliefs=belief.dependencies,
                unrelated_actions=[
                    item.action_id
                    for item in getattr(self, "latest_fig", FIGStore()).actions()
                    if belief.belief_id not in item.supported_by_beliefs
                ][:10],
                api_contracts=belief.valid_while,
                workspace_snapshot=workspace.initial_commit,
            ),
            allowed_change_scope=AllowedChangeScope(
                files=files,
                symbols=[task.target_symbol] if task.target_symbol else [],
                max_lines_changed=80 if self.config.runtime.profile == "performance_mode" else 40,
                allow_test_changes=False,
            ),
            semantic_preservation_checks=[
                "api_signature_unchanged",
                "unrelated_tests_pass",
                "style_drift_below_threshold",
                "no_dependency_change",
                "no_unrelated_artifact_touch",
                *([f"target_test_{t}_passes" for t in target_tests[:5]]),
            ],
            fidelity_proxy=1.0,
            status="pending",
        )

    def attribution_cycle(self, run_id: str, task: CodingTask, workspace: Workspace, store: SQLiteEventStore, fig: FIGStore, feedback: FeedbackNode, *, is_final_delivery: bool = False) -> dict[str, Any]:
        snapshot = freeze_graph(fig, workspace.run_dir / "graph_snapshots")
        store.persist_snapshot(snapshot.snapshot_id, run_id, task.task_id, fig.version, snapshot.path)
        self._event(store, run_id, task.task_id, fig, EventType.AttributionCycleStarted, {"snapshot_id": snapshot.snapshot_id, "feedback_id": feedback.feedback_id}, actor="runtime")
        active_nodes = fig.graph.number_of_nodes()
        frontier_size = len(fig.active_beliefs()) + len(fig.actions())
        entropy = 0.0  # Entropy computed later in attribution cycle; use 0 at tier selection
        lazy_tier = select_lazy_tier(
            feedback_result=feedback.result,
            frontier_size=frontier_size,
            max_frontier=self.config.runtime.max_frontier_size,
            is_final_delivery=is_final_delivery,
            entropy=entropy,
            entropy_threshold=self.config.arbiter.entropy_threshold,
            meta_budget_remaining=not self.budget.meta_budget_exhausted,
        )
        self.lazy_tier_metrics.record_activation(lazy_tier)
        self._event(
            store,
            run_id,
            task.task_id,
            fig,
            EventType.LazyEvaluationTierSelected,
            {
                "tier": lazy_tier,
                "profile": self.config.runtime.profile,
                "active_node_count": active_nodes,
                "frontier_size": frontier_size,
                "max_frontier_size": self.config.runtime.max_frontier_size,
            },
            actor="runtime",
        )

        omitted = self.static.extract_necessity(workspace.root, task.target_files, None, self.config.static_analysis.extract_necessity_max_new_beliefs)
        patch_diff = self.workspace_manager.final_diff(workspace.root, base_ref=workspace.initial_commit)
        if not getattr(self.config.static_analysis, "shadow_graph_projection", True):
            from bagel.graph.shadow_projector import ShadowFingerprintGraph
            shadow = ShadowFingerprintGraph(
                snapshot_id=snapshot.snapshot_id,
                beliefs=[],
                actions=[],
                feedback=[],
                edges=[],
                patch_diffs=[],
                ast_summary={},
                necessity_candidates=[],
                context_note="Flat empty shadow graph (shadow_graph_projection disabled)"
            )
        else:
            shadow = self.projector.project(
                snapshot,
                omitted_belief_anchors=omitted,
                patch_diff_fingerprints=[{"sha256": sha256_text(patch_diff), "bytes": len(patch_diff.encode("utf-8"))}],
                ast_summary=self.static.ast_summary(workspace.root, task.target_files),
                dataflow_summary=self.static.dataflow_summary(workspace.root, task.target_files),
                workspace=workspace.root,
                target_files=task.target_files,
                patch_text=patch_diff if patch_diff else None,
            )
        (workspace.shadow_graphs_dir / f"{shadow.snapshot_id}.json").write_text(shadow.model_dump_json(indent=2), encoding="utf-8")
        self._event(store, run_id, task.task_id, fig, EventType.ShadowGraphProjected, shadow.model_dump(mode="json"), actor="graph")
        bridge = self._maybe_create_causal_bridge(feedback, fig)
        if bridge:
            fig.add_causal_bridge(bridge)
            self._event(store, run_id, task.task_id, fig, EventType.CausalBridgeCreated, bridge.model_dump(mode="json"), actor="runtime")
        self._event(store, run_id, task.task_id, fig, EventType.AuditRequested, {"shadow_id": shadow.snapshot_id}, actor="runtime")

        # -- Determine trigger conditions for heterogeneous audit --
        # Compute preliminary entropy from primary-only for trigger logic.
        has_hub_challenge = any(
            b.lifecycle_state == "challenged" and b.responsibility == "explicit_driver"
            for b in fig.active_beliefs()
        )
        # Get max conflict from prior iteration if available
        max_conflict = 0.0

        # Lazy tier gates expensive audit work. Tiers 1-2 keep attribution local;
        # tier 3+ may trigger heterogeneous/adversarial audit.
        if lazy_tier >= 3:
            audit_result = self.committee.run_audit(
                shadow_graph=shadow,
                feedback=feedback,
                graph=fig,
                entropy=0.0,  # will be re-evaluated after matrix build
                feedback_id=feedback.feedback_id,
                hub_belief_challenged=has_hub_challenge,
                is_final_delivery=is_final_delivery,
                single_auditor_conflict=max_conflict,
            )
        else:
            audit_result = self.committee.run_primary_only(shadow, feedback, fig)

        primary_audit = audit_result["primary"]
        triggered_adversarial = audit_result["triggered_adversarial"]
        self._event(store, run_id, task.task_id, fig, EventType.AuditCompleted, primary_audit, actor="primary_auditor")
        if triggered_adversarial:
            self._event(store, run_id, task.task_id, fig, EventType.AuditRequested, {"shadow_id": shadow.snapshot_id, "auditor": "adversarial_auditor"}, actor="runtime")
            self._event(store, run_id, task.task_id, fig, EventType.AuditCompleted, audit_result["adversarial"], actor="adversarial_auditor")

        matrix = self.evidence_builder.build(shadow, feedback)
        if bridge:
            matrix = matrix.model_copy(update={"bridge_scores": {bridge.to_belief: bridge.bridge_score or bridge.long_range_score}})
        matrix = self.evidence_builder.merge_auditor_cells(matrix, primary_audit)
        if triggered_adversarial and audit_result["adversarial"] is not None:
            matrix = self.evidence_builder.merge_auditor_cells(matrix, audit_result["adversarial"])
        self._event(store, run_id, task.task_id, fig, EventType.EvidenceMatrixBuilt, matrix.model_dump(mode="json"), actor="evidence_builder")
        decision = self.arbiter.decide(matrix, fig)

        # Collect probes from all auditors
        audit_probes = [item for item in primary_audit.get("proposed_probes", [])]
        if triggered_adversarial and audit_result["adversarial"] is not None:
            adversarial_raw = audit_result["adversarial"]
            if isinstance(adversarial_raw, dict):
                audit_probes.extend(adversarial_raw.get("proposed_probes", []))
            elif hasattr(adversarial_raw, "proposed_tiebreaker_probes"):
                audit_probes.extend(p.model_dump(mode="json") for p in adversarial_raw.proposed_tiebreaker_probes)

        # -- Probe execution phase --
        probe_feedback: list[FeedbackNode] = []
        if lazy_tier >= 2 and decision.decision in {"request_probe", "trigger_heterogeneous_audit", "revise_belief"}:
            proposed = self.probe_engine.propose_from_decision(decision, task.target_symbol)
            proposed.extend(ProbeProposal.model_validate(item) for item in audit_probes)
            seen_probe_keys: set[tuple[str, str]] = set()
            deduped = []
            for probe in proposed:
                key = (",".join(probe.target_beliefs), probe.mutation_operator)
                if key not in seen_probe_keys:
                    seen_probe_keys.add(key)
                    deduped.append(probe)
            # Degrade to lightweight single-auditor when meta budget exhausted
            probe_limit = 1 if self.budget.meta_budget_exhausted else self.config.probe.max_probes_per_failure
            if lazy_tier == 2:
                probe_limit = min(probe_limit, 1)
            elif lazy_tier == 4:
                probe_limit = max(probe_limit, self.config.probe.max_probes_per_failure)
            # For heterogeneous audit, ensure probes cover all target beliefs
            if decision.decision == "trigger_heterogeneous_audit" and len(decision.target_beliefs) > 1:
                covered = set()
                prioritized = []
                remaining = []
                for probe in deduped:
                    covers_target = any(b in probe.target_beliefs for b in decision.target_beliefs)
                    if covers_target:
                        for b in probe.target_beliefs:
                            if b in decision.target_beliefs:
                                covered.add(b)
                        prioritized.append(probe)
                    else:
                        remaining.append(probe)
                # Generate probes for uncovered target beliefs
                uncovered = set(decision.target_beliefs) - covered
                for belief_id in uncovered:
                    extra = ProbeProposal(
                        target_beliefs=[belief_id],
                        mutation_operator="identity",
                        hypothesis="heterogeneous_audit_coverage",
                    )
                    prioritized.append(extra)
                deduped = prioritized + remaining
                probe_limit = max(probe_limit, len(prioritized))
            if getattr(self.config.probe, "probe_mode", "adversarial") == "random":
                import random
                rng = random.Random(task.task_id + str(feedback.feedback_id))
                rng.shuffle(deduped)
            for probe in deduped[:probe_limit]:
                if self.probe_degradation.should_skip(probe):
                    self._event(
                        store,
                        run_id,
                        task.task_id,
                        fig,
                        EventType.ProbeFamilyUndecidable,
                        {"probe_id": probe.probe_id, "family": self.probe_degradation.family_key(probe), "action": "skipped"},
                        actor="probe_engine",
                    )
                    # Mark targeted beliefs as noise_disturbance so they are
                    # never promoted to attributed/faulty on undecidable probes.
                    for b_id in probe.target_beliefs:
                        for active in fig.active_beliefs():
                            if active.belief_id == b_id and active.lifecycle_state not in {"survived", "retired", "noise_disturbance"}:
                                updated = active.model_copy(update={"lifecycle_state": "noise_disturbance"})
                                fig.update_belief(updated)
                                self._event(store, run_id, task.task_id, fig, EventType.BeliefRevised, {"belief": updated.model_dump(mode="json"), "reason": "undecidable_probe_family_skipped"}, actor="runtime")
                    continue
                fig.add_probe(probe)
                self._event(store, run_id, task.task_id, fig, EventType.ProbeProposed, probe.model_dump(mode="json"), actor="probe_engine")
                sanity = self.probe_sanity.check(probe, workspace.root)
                self._event(store, run_id, task.task_id, fig, EventType.ProbeSanityChecked, sanity.model_dump(mode="json"), actor="probe_sanity")
                if sanity.accepted:
                    result = self._execute_probe_with_volatility(probe, workspace, task)
                    degradation_state = self.probe_degradation.observe(probe, result.feedback)
                    result = result.model_copy(update={"degradation_state": degradation_state})
                    fig.add_feedback(result.feedback)
                    probe_feedback.append(result.feedback)
                    self._event(store, run_id, task.task_id, fig, EventType.ProbeExecuted, result.model_dump(mode="json"), actor="probe_engine")
                    self._event(store, run_id, task.task_id, fig, EventType.SignalQualityLabeled, {"feedback_id": result.feedback.feedback_id, "signal_quality": result.feedback.signal_quality}, actor="probe_engine")
                    if degradation_state == "undecidable_cluster":
                        self._event(
                            store,
                            run_id,
                            task.task_id,
                            fig,
                            EventType.ProbeFamilyUndecidable,
                            {"probe_id": probe.probe_id, "family": self.probe_degradation.family_key(probe), "action": "freeze_conflict_cluster"},
                            actor="probe_engine",
                        )
                    if result.feedback.signal_quality == "noisy_signal" and result.feedback.volatility_index > 0:
                        self._event(store, run_id, task.task_id, fig, EventType.TiebreakerProbeInconclusive, {"probe_id": probe.probe_id, "volatility_index": result.feedback.volatility_index}, actor="probe_engine")
                        # Transition targeted beliefs to "noise_disturbance"
                        for b_id in probe.target_beliefs:
                            for active in fig.active_beliefs():
                                if active.belief_id == b_id:
                                    updated = active.model_copy(update={"lifecycle_state": "noise_disturbance"})
                                    fig.update_belief(updated)
                                    self._event(store, run_id, task.task_id, fig, EventType.BeliefRevised, {"belief": updated.model_dump(mode="json"), "reason": "inconclusive_tiebreaker_probe"}, actor="runtime")
                    for generated in result.generated_files:
                        generated_path = Path(generated)
                        if generated_path.exists():
                            generated_path.unlink()

        # Re-evaluate with probe results
        if probe_feedback:
            ifs = estimate_interventional_feedback_shift([feedback], probe_feedback)
            tvd = estimate_discrete_tvd([feedback], probe_feedback)
            improve = estimate_improve([feedback], probe_feedback)
            self._event(store, run_id, task.task_id, fig, EventType.FeedbackShiftEstimated, {"ifs": ifs, "tvd": tvd, "improve": improve, "before": [feedback.feedback_id], "after": [item.feedback_id for item in probe_feedback]}, actor="runtime")
            matrix = self.evidence_builder.update_with_probe_results(matrix, probe_feedback)
            shift_targets = decision.target_beliefs or matrix.candidate_beliefs
            shift_scores = dict(matrix.shift_scores)
            improve_scores = dict(matrix.improve_scores)
            for belief_id in shift_targets:
                shift_scores[belief_id] = max(shift_scores.get(belief_id, 0.0), ifs)
                improve_scores[belief_id] = max(improve_scores.get(belief_id, -1.0), improve)
            matrix = matrix.model_copy(update={"shift_scores": shift_scores, "improve_scores": improve_scores})
            self._event(store, run_id, task.task_id, fig, EventType.EvidenceMatrixBuilt, matrix.model_dump(mode="json"), actor="evidence_builder")
            decision = self.arbiter.decide(matrix, fig)

        # -- Safe revision check --
        safe = self.safe_revision.check_safe_revision(decision, fig)
        decision = decision.model_copy(update={"safe_revision_required": not safe.is_safe})
        self._event(store, run_id, task.task_id, fig, EventType.ArbiterDecisionMade, decision.model_dump(mode="json"), actor="arbiter")
        self._event(store, run_id, task.task_id, fig, EventType.SafeRevisionChecked, safe.model_dump(mode="json"), actor="safe_revision")
        self._event(store, run_id, task.task_id, fig, EventType.BudgetPartitionUpdated, self.budget.snapshot(), actor="runtime")

        # -- Handle stale beliefs and shadow worktrees from safe revision --
        if safe.stale_actions:
            for belief_id in safe.target_beliefs:
                for belief in fig.active_beliefs():
                    if belief.belief_id == belief_id:
                        staled = belief.model_copy(update={
                            "lifecycle_state": "stale",
                            "invalidated_by": list(set(belief.invalidated_by + safe.stale_actions))
                        })
                        fig.update_belief(staled)
                        self._event(store, run_id, task.task_id, fig, EventType.BeliefStaled, {"belief": staled.model_dump(mode="json"), "stale_actions": safe.stale_actions}, actor="safe_revision")
            self._materialize_stale_shadow_worktrees(run_id, task, workspace, store, fig, safe.stale_actions)

        # -- Apply belief state transitions from arbiter decision --
        if decision.target_beliefs:
            for belief in fig.active_beliefs():
                if belief.belief_id in decision.target_beliefs:
                    lifecycle = "revised" if decision.decision == "revise_belief" else "challenged"
                    invalidated = belief.invalidated_by
                    if lifecycle == "challenged" and feedback:
                        invalidated = list(set(belief.invalidated_by + [feedback.feedback_id]))
                    revised = belief.model_copy(update={
                        "lifecycle_state": lifecycle,
                        "invalidated_by": invalidated
                    })
                    fig.update_belief(revised)
                    self._event(store, run_id, task.task_id, fig, EventType.BeliefRevised, {"belief": revised.model_dump(mode="json")}, actor="runtime")

        total_probes = len(probe_feedback)
        valid = sum(1 for item in probe_feedback if item.signal_quality == "valid_signal")
        noisy = sum(1 for item in probe_feedback if item.signal_quality != "valid_signal")
        mean_fidelity = 0.0
        if matrix.cells:
            mean_fidelity = sum(cell.fidelity_proxy for cell in matrix.cells) / len(matrix.cells)
        return {
            "matrix": matrix,
            "decision": decision,
            "safe": safe,
            "metrics": {
                "valid_probe_rate": valid / max(1, total_probes),
                "noisy_probe_rate": noisy / max(1, total_probes),
                "entropy_reduction": max(0.0, 1.0 - decision.entropy),
                "interventional_feedback_shift": estimate_interventional_feedback_shift([feedback], probe_feedback) if probe_feedback else 0.0,
                "feedback_tvd": estimate_discrete_tvd([feedback], probe_feedback) if probe_feedback else 0.0,
                "improve_score": estimate_improve([feedback], probe_feedback) if probe_feedback else 0.0,
                "valid_revision_rate": 1.0 if safe.is_safe else 0.0,
                "unsafe_revision_rate": 0.0 if safe.is_safe else 1.0,
                "fidelity_pass_rate": 1.0 if mean_fidelity >= self.config.revision.theta_fidelity else 0.0,
                "improve_positive_rate": 1.0 if probe_feedback and estimate_improve([feedback], probe_feedback) > self.config.revision.theta_regression else 0.0,
            },
        }

    def _maybe_create_causal_bridge(self, feedback: FeedbackNode, fig: FIGStore) -> CausalBridgeNode | None:
        if feedback.result not in {"failed", "error", "timeout"}:
            return None
        touched = set(feedback.touched_files)
        candidates: list[tuple[float, BeliefCommit, str, list[str]]] = []
        for belief in fig.active_beliefs():
            score = 0.0
            evidence: list[str] = []
            target = belief.identity.target_object.lower()
            summary = feedback.observed_summary.lower()
            if target and any(token in summary for token in target.replace("::", " ").replace("/", " ").split() if len(token) >= 4):
                score += 0.4
                evidence.append("contract_continuity")
            for action in fig.downstream_actions(belief.belief_id):
                action_files = set(action.target_files)
                if touched and action_files & touched:
                    score += 0.4
                    evidence.append("same_modified_artifact")
                if feedback.related_actions and action.action_id in feedback.related_actions:
                    score += 0.2
                    evidence.append("feedback_hits_downstream_action")
            if score > 0:
                bridge_type = "artifact_continuity" if "same_modified_artifact" in evidence else "contract_continuity"
                candidates.append((min(1.0, score), belief, bridge_type, evidence))
        if not candidates:
            return None
        weight, belief, bridge_type, evidence = max(candidates, key=lambda item: item[0])
        return CausalBridgeNode(
            from_feedback=feedback.feedback_id,
            to_belief=belief.belief_id,
            bridge_type=bridge_type,
            evidence=evidence,
            weight=weight,
            long_range_score=weight,
            bridge_score=weight,
            freshness=1.0,
        )

    def _materialize_action(self, action: ActionProposal, workspace: Workspace, belief: BeliefCommit) -> ActionProposal:
        fingerprint = self.static.materialize_action_fingerprint(workspace.root, action.target_files, action.patch) if action.patch else action.intent
        updated_belief = belief.confirm_fingerprint(fingerprint, "hybrid")
        action = action.model_copy(update={"materialized_fingerprint": fingerprint})
        if updated_belief.identity.fingerprint_status == "mismatch":
            action = action.model_copy(update={"risk": "high"})
        return action

    def _execute_action(self, action: ActionProposal, task: CodingTask, workspace: Workspace, fig: FIGStore, store: SQLiteEventStore, run_id: str) -> FeedbackNode:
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

    def _compute_omitted_belief_metrics(self, fig: FIGStore, success: bool) -> dict[str, float]:
        """Compute precision and recall for omitted belief detection.

        An omitted belief is an assumption the system should have had but didn't
        commit explicitly. We measure:
        - precision: of the beliefs that were challenged/failed, how many had
          necessity_candidates identifying the gap?
        - recall: of all necessity_candidates flagged during attribution cycles,
          how many were actually relevant (the belief they flagged was challenged)?
        """
        beliefs = []
        for _, data in fig.graph.nodes(data=True):
            if data.get("node_type") == "belief":
                beliefs.append(data.get("payload", {}))

        if not beliefs:
            return {"omitted_belief_precision": 1.0, "omitted_belief_recall": 1.0}

        challenged = [b for b in beliefs if b.get("lifecycle_state") in {"challenged", "stale", "noise_disturbance"}]
        total_candidates = sum(len(b.get("dependencies", [])) for b in beliefs if b.get("responsibility") == "assumed_context")
        detected = sum(1 for b in challenged if b.get("responsibility") == "assumed_context")

        precision = detected / max(1, len(challenged)) if challenged else 1.0
        recall = detected / max(1, total_candidates) if total_candidates else 1.0

        return {"omitted_belief_precision": round(precision, 4), "omitted_belief_recall": round(recall, 4)}

    def _compute_attribution_success_metrics(
        self,
        task: CodingTask,
        fig: FIGStore,
        store: SQLiteEventStore,
        run_id: str,
    ) -> dict[str, Any]:
        expected = str(task.metadata.get("expected_faulty_belief", "") or task.metadata.get("expected_faulty_belief_id", "")).strip()
        if not expected:
            return {
                "attribution_top1_hit": None,
                "precision_at_1": None,
                "recall_at_1": None,
                "mean_faulty_rank": None,
            }
        expected_tokens = {
            token.lower()
            for token in expected.replace("::", " ").replace("/", " ").replace("_", " ").split()
            if len(token) >= 4
        }
        family = str(task.metadata.get("mechanism_family", "")).lower()
        family_tokens = {
            token for token in family.replace("_", " ").split() if len(token) >= 4
        }
        if family == "shape_broadcasting":
            family_tokens |= {"shape", "broadcast", "batch", "row", "singleton", "empty"}
        elif family == "dtype_promotion":
            family_tokens |= {"dtype", "promotion", "float", "integer", "precision"}
        elif family == "api_contract":
            family_tokens |= {"contract", "api", "return", "schema"}
        expected_tokens |= family_tokens
        events = store.list_events(run_id)
        decisions = [event.payload for event in events if event.event_type == "ArbiterDecisionMade"]
        if not decisions:
            return {
                "attribution_top1_hit": 0.0,
                "precision_at_1": 0.0,
                "recall_at_1": 0.0,
                "mean_faulty_rank": None,
            }
        ranked = decisions[-1].get("ranked_beliefs", [])
        # Limit belief search to the affected subgraph for more accurate attribution metrics
        affected = fig.affected_subgraph(expected)
        belief_payloads: dict[str, dict[str, Any]] = {}
        for node_id in affected.nodes:
            data = affected.nodes[node_id]
            if data.get("node_type") == "belief":
                bid = data.get("payload", {}).get("belief_id")
                if bid:
                    belief_payloads[bid] = data.get("payload", {})
        if not belief_payloads:
            # Fall back to full graph if affected_subgraph is empty
            belief_payloads = {
                data.get("payload", {}).get("belief_id"): data.get("payload", {})
                for _, data in fig.graph.nodes(data=True)
                if data.get("node_type") == "belief"
            }
        matching_rank: int | None = None
        for index, row in enumerate(ranked, start=1):
            belief_id = row.get("belief_id")
            payload = belief_payloads.get(belief_id, {})
            haystack = " ".join(
                str(payload.get(key, ""))
                for key in ("belief_id", "claim", "belief_type", "responsibility")
            ).lower()
            if belief_id == expected or (expected_tokens and any(token in haystack for token in expected_tokens)):
                matching_rank = index
                break
        top1 = 1.0 if matching_rank == 1 else 0.0
        return {
            "attribution_top1_hit": top1,
            "precision_at_1": top1,
            "recall_at_1": top1,
            "mean_faulty_rank": float(matching_rank) if matching_rank is not None else None,
        }

    def _finalize(self, success: bool, run_id: str, task: CodingTask, workspace: Workspace, fig: FIGStore, store: SQLiteEventStore, metrics: dict[str, Any], started: float) -> TaskResult:
        metrics["wall_clock_time"] = time.time() - started
        metrics["final_success_rate"] = 1.0 if success else 0.0
        metrics["cost_to_success"] = metrics["tool_call_count"] if success else None

        # Compute improved wasted_retry_ratio
        total_retries = metrics.get("total_retries", 0)
        wasted_retries = metrics.get("wasted_retries", 0)
        if total_retries > 0:
            metrics["wasted_retry_ratio"] = wasted_retries / total_retries
        else:
            iterations = metrics.get("iterations", 0)
            metrics["wasted_retry_ratio"] = max(0, iterations - (1 if success else 0)) / max(1, iterations)

        # 1. Compute regression rate and condense stable frontier upfront
        if success:
            metrics["regression_breakage_rate"] = 0.0
            condensed = fig.condense_stable_frontier(max_nodes=32)
            if condensed:
                metrics["condensed_nodes"] = len(condensed.source_nodes)
                self._event(store, run_id, task.task_id, fig, EventType.CondensedSubgraphCreated, condensed.model_dump(mode="json"), actor="graph")
        else:
            feedbacks = []
            from bagel.schemas.feedback import FeedbackNode as _FB
            from pydantic import TypeAdapter
            _fb_adapter = TypeAdapter(_FB)
            for _, data in fig.graph.nodes(data=True):
                if data.get("node_type") == "feedback":
                    try:
                        feedbacks.append(_fb_adapter.validate_python(data["payload"]))
                    except Exception:
                        pass
            feedbacks = sorted(feedbacks, key=lambda f: f.feedback_id)

            had_pass = False
            regressions = 0
            total_after_pass = 0
            for fb in feedbacks:
                if fb.result == "passed":
                    had_pass = True
                elif fb.result == "failed" and had_pass:
                    regressions += 1
                if had_pass:
                    total_after_pass += 1
            metrics["regression_breakage_rate"] = regressions / max(1, total_after_pass) if had_pass else 0.0

        # 2. Extract final patch upfront
        final_patch = ""
        patch_path = workspace.run_dir / "final.patch"
        try:
            final_patch = self.workspace_manager.export_patch(workspace.root, patch_path, base_ref=workspace.initial_commit)
        except Exception:
            pass

        # 3. Rigorous multi-level patch correctness validation
        patch_applies = metrics.get("patch_applies_cleanly", False)
        target_tests_pass = metrics.get("patch_target_tests_pass", False)
        no_forbidden = metrics.get("patch_no_forbidden_files", True)
        regression_breakage = metrics.get("regression_breakage_rate", 0.0) > 0.0
        quality = analyze_patch_quality(
            final_patch,
            allowed_files=list(task.target_files or []),
            max_lines_changed=int((task.evaluation_spec or {}).get("max_lines_changed", 40)),
        )
        metrics["patch_changed_files"] = quality.changed_files
        metrics["patch_changed_lines"] = quality.changed_lines
        metrics["patch_syntax_only"] = quality.syntax_only
        metrics["patch_import_only"] = quality.import_only
        metrics["patch_doc_or_comment_only"] = quality.doc_or_comment_only
        metrics["patch_minimality_score"] = quality.minimality_score
        metrics["patch_forbidden_files"] = quality.forbidden_files
        if quality.forbidden_files:
            no_forbidden = False
            metrics["patch_no_forbidden_files"] = False

        semantic_guard_pass = True
        semantic_command = (task.evaluation_spec or {}).get("semantic_validation_command")
        if semantic_command and final_patch.strip():
            semantic_feedback = self.sandbox.run_tests(
                str(semantic_command),
                workspace.root,
                workspace.sandbox_logs_dir,
                timeout=self.config.probe.timeout_seconds,
            )
            semantic_guard_pass = semantic_feedback.result == "passed"
        metrics["patch_semantic_guard_pass"] = semantic_guard_pass

        if not final_patch or not final_patch.strip():
            # empty patch is false
            metrics["patch_correctness"] = False
        elif regression_breakage:
            # hidden regression is false
            metrics["patch_correctness"] = False
        elif quality.syntax_only and (not success or not target_tests_pass):
            # syntax-only false if tests fail
            metrics["patch_correctness"] = False
        elif not semantic_guard_pass:
            metrics["patch_correctness"] = False
        elif quality.minimality_score < 0.2:
            metrics["patch_correctness"] = False
        else:
            # passing patch is correct only when the guard chain remains clean.
            if success and no_forbidden:
                metrics["patch_correctness"] = True
                metrics["patch_applies_cleanly"] = True
                metrics["patch_target_tests_pass"] = True
            elif patch_applies and target_tests_pass and no_forbidden:
                metrics["patch_correctness"] = True
            else:
                metrics["patch_correctness"] = False

        # Model capability suspected detection
        iterations = metrics.get("iterations", 0)
        max_iterations = self.config.runtime.max_iterations
        wasted_ratio = metrics["wasted_retry_ratio"]
        valid_probe_rate = metrics.get("valid_probe_rate", 0.0)
        if (
            not success
            and iterations >= max_iterations * 0.8
            and wasted_ratio > 0.8
            and valid_probe_rate > 0.5
        ):
            metrics["model_capability_suspected"] = True
            metrics["exit_reason"] = "model_capability_insufficient_final"
        else:
            metrics["model_capability_suspected"] = False
            metrics.setdefault("exit_reason", "success" if success else "failure")

        # Compute omitted belief precision/recall
        ob_metrics = self._compute_omitted_belief_metrics(fig, success)
        metrics["omitted_belief_precision"] = ob_metrics["omitted_belief_precision"]
        metrics["omitted_belief_recall"] = ob_metrics["omitted_belief_recall"]
        graph_query_started = time.perf_counter()
        active_beliefs = fig.active_beliefs()
        active_actions = fig.actions()
        for belief_item in active_beliefs[:5]:
            fig.downstream_actions(belief_item.belief_id)
        metrics["graph_query_latency"] = time.perf_counter() - graph_query_started
        metrics["active_node_count"] = fig.graph.number_of_nodes()
        metrics["frontier_size"] = len(active_beliefs) + len(active_actions)
        metrics["fig_overhead_ratio"] = metrics["active_node_count"] / max(1, metrics.get("tool_call_count", 0))
        metrics["gamma_fig"] = self.lazy_tier_metrics.gamma_fig_estimate(metrics.get("tool_call_count", 1))
        metrics["lazy_tier_activations"] = self.lazy_tier_metrics.to_dict()
        metrics["routing_log"] = self.model_router.log.to_json()
        metrics.update(self._compute_attribution_success_metrics(task, fig, store, run_id))

        try:
            metrics_path = workspace.run_dir / "metrics.json"
            metrics_path.write_text(json.dumps(metrics, indent=2, sort_keys=True), encoding="utf-8")
        except Exception:
            pass

        try:
            self._event(store, run_id, task.task_id, fig, EventType.TaskSucceeded if success else EventType.TaskFailed, {"success": success, "metrics": metrics}, actor="runtime")
        except Exception:
            pass

        report_path = workspace.run_dir / "report.md"
        try:
            report_path = self._write_report(success, task, run_id, workspace, store, fig, metrics, final_patch)
            self._event(store, run_id, task.task_id, fig, EventType.FinalReportGenerated, {"path": str(report_path)}, actor="runtime")
        except Exception:
            pass

        return TaskResult(run_id=run_id, task_id=task.task_id, success=success, final_patch=final_patch, metrics=metrics, report_path=str(report_path), events_path=str(workspace.run_dir / "events.sqlite"))

    def _write_report(self, success: bool, task: CodingTask, run_id: str, workspace: Workspace, store: SQLiteEventStore, fig: FIGStore, metrics: dict[str, Any], final_patch: str) -> Path:
        events = store.list_events(run_id)
        report = workspace.run_dir / "final_report.md"
        diagnostics = build_diagnostics_summary(fig, events)
        checklist = build_debug_checklist(events)
        causal_summary = self._causal_diagnostics_text(success, diagnostics)
        completeness = store.validate_run_completeness(run_id)

        sections: list[str] = []

        # 1. Task summary
        sections.append(f"# BAGEL Run Report: {run_id}\n")
        sections.append("## Task Summary\n")
        sections.append(f"- run_id: `{run_id}`")
        sections.append(f"- task_id: `{task.task_id}`")
        sections.append(f"- name: {task.name}")
        sections.append(f"- result: {'SUCCESS' if success else 'FAILURE'}")
        sections.append(f"- duration: {metrics.get('wall_clock_time', 0):.2f}s")
        sections.append(f"- iterations: {metrics.get('iterations', 1)}")

        # 2. Patch diff
        sections.append("\n## Patch Diff\n")
        sections.append("```diff")
        sections.append(final_patch)
        sections.append("```")

        # 3. Belief timeline
        sections.append("\n## Belief Timeline\n")
        belief_events = [e for e in events if "Belief" in e.event_type]
        for e in belief_events:
            payload = e.payload
            belief_data = payload.get("belief", payload)
            belief_id = belief_data.get("belief_id", "?")
            claim = belief_data.get("claim", "")
            state = belief_data.get("lifecycle_state", "")
            sections.append(f"- [{e.event_type}] `{belief_id}` ({state}): {claim[:80]}")

        # 4. Failure timeline
        sections.append("\n## Failure Timeline\n")
        failure_events = [e for e in events if e.event_type in ("FeedbackReceived", "TaskFailed")]
        for e in failure_events:
            feedback_id = e.payload.get("feedback_id", "")
            result = e.payload.get("result", "")
            summary = e.payload.get("observed_summary", "")
            sections.append(f"- [{e.event_type}] `{feedback_id}`: result={result}, {summary[:80]}")

        # 5. Evidence matrix
        sections.append("\n## Evidence Matrix\n")
        matrix_events = [e for e in events if e.event_type == "EvidenceMatrixBuilt"]
        for e in matrix_events:
            matrix_id = e.payload.get("matrix_id", "")
            sections.append(f"- Matrix `{matrix_id}` built at graph v{e.graph_version}")

        # 6. Probe results
        sections.append("\n## Probe Results\n")
        probe_events = [e for e in events if "Probe" in e.event_type]
        for e in probe_events:
            probe_id = e.payload.get("probe_id", "")
            sections.append(f"- [{e.event_type}] `{probe_id}`")

        # 7. Arbiter decisions
        sections.append("\n## Arbiter Decisions\n")
        arbiter_events = [e for e in events if e.event_type == "ArbiterDecisionMade"]
        for e in arbiter_events:
            decision = e.payload.get("decision", "")
            entropy = e.payload.get("entropy", 0)
            targets = e.payload.get("target_beliefs", [])
            sections.append(f"- decision={decision}, entropy={entropy:.3f}, targets={targets}")

        # 8. Safe revision
        sections.append("\n## Safe Revision\n")
        revision_events = [e for e in events if "SafeRevision" in e.event_type or e.event_type == "SafeRevisionChecked"]
        for e in revision_events:
            is_safe = e.payload.get("is_safe", "")
            stale = e.payload.get("stale_actions", [])
            sections.append(f"- [{e.event_type}] is_safe={is_safe}, stale_actions={stale}")

        # 9. Causal diagnostics
        sections.append("\n## Causal Diagnostics\n")
        sections.append(causal_summary)

        # 10. Debug checklist
        sections.append("\n## Debug Checklist\n")
        sections.append("```json")
        sections.append(json.dumps(checklist, indent=2, sort_keys=True))
        sections.append("```")

        # 11. Event counts (from diagnostics)
        sections.append("\n## Event Counts\n")
        for etype, count in sorted(diagnostics.get("event_counts", {}).items()):
            sections.append(f"- {etype}: {count}")

        # 12. Active beliefs
        sections.append("\n## Active Beliefs\n")
        active = fig.active_beliefs()
        sections.append(f"Total active: {len(active)}")
        for b in active:
            sections.append(f"- `{b.belief_id}`: {b.claim[:60]} (state: {b.lifecycle_state})")

        # 13. Diagnostic state
        sections.append("\n## Diagnostic State\n")
        sections.append("```json")
        sections.append(json.dumps(diagnostics, indent=2, sort_keys=True))
        sections.append("```")

        # 14. Run completeness
        sections.append("\n## Run Completeness\n")
        sections.append(f"- complete: {completeness['is_complete']}")
        if completeness["missing_events"]:
            sections.append(f"- missing: {completeness['missing_events']}")

        # 15. Cost metrics
        sections.append("\n## Cost Metrics\n")
        sections.append(f"- tool calls: {metrics.get('tool_call_count', 0)}")
        sections.append(f"- tokens: {metrics.get('token_cost', 0)}")
        sections.append(f"- cost_usd: ${metrics.get('model_cost_usd', 0.0):.4f}")
        sections.append(f"- first_pass_success: {metrics.get('first_pass_success_rate', 0.0)}")
        sections.append(f"- final_success_rate: {metrics.get('final_success_rate', 0.0)}")
        sections.append(f"- recovery_after_first_failure: {metrics.get('recovery_after_first_failure', False)}")
        sections.append(f"- cost_to_success: {metrics.get('cost_to_success')}")
        sections.append(f"- wasted_retry_ratio: {metrics.get('wasted_retry_ratio', 0.0)}")
        sections.append("```json")
        sections.append(json.dumps(metrics, indent=2, sort_keys=True))
        sections.append("```")

        # 16. Reproducibility
        sections.append("\n## Reproducibility\n")
        sections.append(f"- events: `{workspace.run_dir / 'events.sqlite'}`")
        sections.append(f"- workspace initial commit: `{workspace.initial_commit}`")
        sections.append(f"- task hash: `{sha256_text(task.model_dump_json())}`")
        sections.append(f"- graph versions: {fig.version}")

        report.write_text("\n".join(sections) + "\n", encoding="utf-8")
        (workspace.run_dir / "report.md").write_text(report.read_text(encoding="utf-8"), encoding="utf-8")
        return report

    def _event(self, store: SQLiteEventStore, run_id: str, task_id: str, fig: FIGStore, event_type: str, payload: dict[str, Any] | Any, actor: str | None = None) -> None:
        if hasattr(payload, "model_dump"):
            payload = payload.model_dump(mode="json")
        elif not isinstance(payload, dict):
            payload = {"value": payload}
        store.append_event(run_id, task_id, fig.version, event_type, payload, actor=actor)
        if self.event_callback is not None:
            try:
                self.event_callback(event_type, dict(payload), actor)
            except Exception:
                # Progress streaming must never perturb the repair loop.
                pass

    def _record_model_calls(self, store: SQLiteEventStore, run_id: str, task_id: str, fig: FIGStore, actor: str, executor: Any = None) -> None:
        if executor is None:
            executor = self.executor
        popper = getattr(executor, "pop_model_responses", None)
        if popper is None:
            return
        for response in popper():
            payload = response.model_dump(mode="json", exclude={"raw_text", "parsed"})
            payload["parsed_keys"] = sorted(response.parsed.keys())
            run_dir = self.config.runtime.runs_dir / run_id
            call_id = len(list((run_dir / "model_outputs").glob("model_call_*.json"))) + 1
            (run_dir / "prompts").mkdir(parents=True, exist_ok=True)
            (run_dir / "model_outputs").mkdir(parents=True, exist_ok=True)
            (run_dir / "prompts" / f"model_call_{call_id:05d}.json").write_text(response.prompt_text, encoding="utf-8")
            (run_dir / "model_outputs" / f"model_call_{call_id:05d}.json").write_text(response.raw_text, encoding="utf-8")
            self._model_token_total += response.token_in + response.token_out
            self._model_cost_total += response.cost_usd
            self.budget.record(response.role, response.token_in + response.token_out)
            self._event(store, run_id, task_id, fig, EventType.ModelCallRecorded, payload, actor=actor)
        self._event(store, run_id, task_id, fig, EventType.BudgetPartitionUpdated, self.budget.snapshot(), actor="runtime")

    def _write_reproducibility_inputs(self, workspace: Workspace, task: CodingTask) -> None:
        (workspace.run_dir / "prompts").mkdir(exist_ok=True)
        (workspace.run_dir / "model_outputs").mkdir(exist_ok=True)
        (workspace.run_dir / "config.yaml").write_text(yaml.safe_dump(self.config.model_dump(mode="json"), sort_keys=True), encoding="utf-8")
        snapshot_lines = []
        for path in sorted(workspace.root.rglob("*")):
            if path.is_file() and ".git" not in path.parts and "__pycache__" not in path.parts:
                snapshot_lines.append(str(path.relative_to(workspace.root)))
        (workspace.run_dir / "repo_snapshot.txt").write_text("\n".join(snapshot_lines) + "\n", encoding="utf-8")
        (workspace.run_dir / "task.json").write_text(task.model_dump_json(indent=2), encoding="utf-8")

    def _materialize_stale_shadow_worktrees(self, run_id: str, task: CodingTask, workspace: Workspace, store: SQLiteEventStore, fig: FIGStore, stale_actions: list[str]) -> None:
        for action_id in stale_actions:
            action_data = fig.graph.nodes.get(action_id, {}).get("payload", {})
            parent = action_data.get("parent_workspace_snapshot") or workspace.initial_commit
            shadow = self.workspace_manager.create_shadow_workspace(workspace.root, parent, action_id)
            self._event(store, run_id, task.task_id, fig, "ShadowWorkspaceCreated", {"action_id": action_id, "shadow_workspace": str(shadow), "parent_commit": parent}, actor="workspace")
            self._event(store, run_id, task.task_id, fig, EventType.ActionRegenerated, {"action_id": action_id, "mode": "jit_regeneration_pending_probe"}, actor="safe_revision")

    def _causal_diagnostics_text(self, success: bool, diagnostics: dict[str, Any]) -> str:
        decision = diagnostics.get("latest_arbiter_decision") or {}
        top = decision.get("ranked_beliefs", [{}])[0] if decision.get("ranked_beliefs") else {}
        if success:
            return (
                "The run produced a passing patch. The trace records the belief lineage, probe signals, "
                f"and arbiter target `{top.get('belief_id', 'n/a')}` for post-hoc inspection."
            )
        return (
            "The run did not produce a passing patch. BAGEL is degrading gracefully by preserving a causal "
            "diagnostic trace: inspect challenged/stale beliefs, probe rejection reasons, and the latest "
            f"arbiter target `{top.get('belief_id', 'n/a')}` before manual handoff."
        )
