from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Any

from bagel.agents.executor import DeterministicExecutor, project_fig_slice_for_executor
from bagel.config.loader import ModelRoleConfig
from bagel.models.gateway import ChatMessage, ModelGateway, ModelResponse
from bagel.schemas.action import ActionProposal
from bagel.schemas.belief import BeliefCommit
from bagel.schemas.feedback import FeedbackNode
from bagel.schemas.task import CodingTask

if TYPE_CHECKING:
    from bagel.graph.fig_store import FIGStore


class ModelBackedExecutor:
    def __init__(self, gateway: ModelGateway, role_config: ModelRoleConfig, fallback: DeterministicExecutor | None = None) -> None:
        self.gateway = gateway
        self.role_config = role_config
        self.fallback = fallback or DeterministicExecutor()
        self._responses: list[ModelResponse] = []

    def pop_model_responses(self) -> list[ModelResponse]:
        responses = self._responses
        self._responses = []
        return responses

    def propose_initial_belief(self, task: CodingTask, fig: FIGStore | None = None) -> BeliefCommit:
        if not self.role_config.enabled:
            return self.fallback.propose_initial_belief(task, fig=fig)

        # Build FIG context for the prompt.
        fig_context = ""
        if fig is not None:
            beliefs = fig.active_beliefs()
            if beliefs:
                fig_context = "\n\nExisting beliefs in FIG:\n"
                for b in beliefs[:10]:
                    fig_context += f"  - {b.belief_id}: {b.claim} (status: {b.lifecycle_state})\n"

        stable_prompt: dict[str, Any] = {
            "task": task.model_dump(mode="json"),
            "contract": "Return exactly one BeliefCommit JSON object. Do not include markdown. The belief must be nominal, actionable, falsifiable, and pre-commit.",
            "required_identity_phase": "Use provisional fingerprint_status and intent fingerprint before any patch exists.",
            "field_constraints": {
                "supported_actions": "Must be a list of string action ids or an empty list. Never put action objects here.",
                "dependencies": "Must be a list of string belief ids or an empty list.",
                "evidence_refs": "Must be a list of string evidence ids and should include the task_id.",
                "valid_while": "Must be a list of strings.",
                "valid_while_structured": "Must be a list of JSON objects or an empty list.",
            },
            "allowed_values": {
                "risk_level": ["low", "medium", "high"],
                "belief_type": [
                    "bug_localization",
                    "causal_hypothesis",
                    "environment_assumption",
                    "api_contract",
                    "shape_invariant",
                    "dtype_invariant",
                    "test_intent",
                    "patch_strategy",
                    "dependency_assumption",
                    "other",
                ],
                "lifecycle_state": ["nominal"],
                "responsibility": ["explicit_driver"],
                "identity.fingerprint_status": ["provisional"],
                "identity.fingerprint_source": ["intent"],
            },
            "minimal_valid_shape": {
                "identity": {
                    "target_object": task.target_symbol or (task.target_files[0] if task.target_files else "repository behavior"),
                    "causal_role": "bug_localization_hypothesis",
                    "supported_action_fingerprint": f"inspect and repair {task.target_symbol or 'target behavior'}",
                    "fingerprint_status": "provisional",
                    "fingerprint_source": "intent",
                },
                "claim": "A falsifiable bug-localization claim.",
                "evidence_refs": [task.task_id],
                "dependencies": [],
                "supported_actions": [],
                "falsification_condition": "A concrete executable condition that would falsify this belief.",
                "valid_while": ["target function and test contract unchanged"],
                "valid_while_structured": [],
                "invalidated_by": [],
                "confidence_textual": "brief confidence rationale",
                "risk_level": "medium",
                "belief_type": "bug_localization",
                "lifecycle_state": "nominal",
                "responsibility": "explicit_driver",
                "version": 1,
            },
            "responsibility_guidance": (
                "Set responsibility to 'explicit_driver' for the primary bug-localization belief. "
                "The runtime will also produce assumed_context and speculative_hypothesis beliefs."
            ),
        }

        volatile_prompt: dict[str, Any] = {}
        if fig_context:
            volatile_prompt["fig_context"] = fig_context

        try:
            belief, response = self.gateway.complete_structured(
                "executor",
                self.role_config,
                [
                    ChatMessage(role="system", content=EXECUTOR_SYSTEM),
                    ChatMessage(role="user", content=json.dumps(stable_prompt, ensure_ascii=False)),
                    ChatMessage(role="user", content=json.dumps(volatile_prompt, ensure_ascii=False) if volatile_prompt else "No additional fig_context."),
                ],
                BeliefCommit,
            )
            self._responses.append(response)
            return belief
        except Exception as exc:
            if not self.role_config.allow_deterministic_fallback:
                raise
            belief = self.fallback.propose_initial_belief(task, fig=fig)
            return belief.model_copy(update={"confidence_textual": f"model_fallback: {type(exc).__name__}"})

    def propose_context_beliefs(self, task: CodingTask) -> list[BeliefCommit]:
        return self.fallback.propose_context_beliefs(task)

    def propose_test_action(self, task: CodingTask, belief_id: str) -> ActionProposal:
        return self.fallback.propose_test_action(task, belief_id)

    def propose_repair_action(
        self,
        task: CodingTask,
        workspace: Path,
        belief: BeliefCommit,
        feedback: FeedbackNode,
        fig: FIGStore | None = None,
    ) -> ActionProposal:
        if not self.role_config.enabled:
            return self.fallback.propose_repair_action(task, workspace, belief, feedback, fig=fig)

        # Build FIG context for the repair prompt.
        fig_context = ""
        if fig is not None:
            fig_context = project_fig_slice_for_executor(fig)

        stable_prompt: dict[str, Any] = {
            "task": task.model_dump(mode="json"),
            "workspace_files": _read_target_files(workspace, task.target_files),
            "allowed_values": {
                "action_type": ["code_edit"],
                "risk": ["low", "medium", "high"],
                "status": ["proposed"],
            },
            "minimal_valid_shape": {
                "action_type": "code_edit",
                "intent": "Apply a local repair for the falsified belief.",
                "supported_by_beliefs": [belief.belief_id],
                "expected_effect": "The failing test and regression checks pass.",
                "required_checks": [task.test_command],
                "risk": "medium",
                "target_files": task.target_files,
                "command": None,
                "patch": "unified diff with paths relative to repository root",
                "status": "proposed",
                "materialized_fingerprint": None,
                "parent_workspace_snapshot": None,
            },
            "contract": (
                "Return exactly one ActionProposal JSON object. action_type must be code_edit. "
                "patch must be a unified diff with paths relative to repository root. "
                "supported_by_beliefs must include the provided belief_id. Do not include markdown."
            ),
        }

        volatile_prompt: dict[str, Any] = {
            "belief": belief.model_dump(mode="json"),
            "feedback": feedback.model_dump(mode="json"),
            "counterfactual_priming": self.gateway.counterfactual_priming_prompt(
                belief.belief_id,
                "Revise the faulty hypothesis only as needed to regenerate affected local actions.",
                {"target_files": task.target_files, "target_symbol": task.target_symbol},
            ),
            "risk_guidance": (
                "If the belief responsibility is 'speculative_hypothesis', set risk to 'low'. "
                "If the belief responsibility is 'explicit_driver', set risk to 'medium' or 'high' "
                "and include required_checks."
            ),
        }
        if fig_context:
            volatile_prompt["fig_context"] = fig_context

        try:
            action, response = self.gateway.complete_structured(
                "executor",
                self.role_config,
                [
                    ChatMessage(role="system", content=EXECUTOR_SYSTEM),
                    ChatMessage(role="user", content=json.dumps(stable_prompt, ensure_ascii=False)),
                    ChatMessage(role="user", content=json.dumps(volatile_prompt, ensure_ascii=False)),
                ],
                ActionProposal,
            )
            self._responses.append(response)
            return action
        except Exception:
            if not self.role_config.allow_deterministic_fallback:
                raise
            return self.fallback.propose_repair_action(task, workspace, belief, feedback, fig=fig)


EXECUTOR_SYSTEM = """You are the Executor inside BAGEL-Coder.
You must emit schema-valid JSON only. Before any high-impact patch, beliefs must
be explicit, falsifiable, and actionable. For code_edit actions, produce a real
unified diff and preserve unrelated code."""


def _read_target_files(workspace: Path, target_files: list[str], max_chars: int = 20000) -> dict[str, Any]:
    files: dict[str, Any] = {}
    for rel in target_files:
        path = workspace / rel
        if path.exists() and path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            files[rel] = text[:max_chars]
    return files
