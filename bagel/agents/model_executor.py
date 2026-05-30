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
from bagel.schemas.intervention import ProxyInterventionContract
from bagel.schemas.task import CodingTask

if TYPE_CHECKING:
    from bagel.graph.fig_store import FIGStore


_VOLATILE_TASK_METADATA_KEYS = {"session_history", "genesis_mpd"}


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
            "task": _stable_task_payload(task),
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

        volatile_prompt: dict[str, Any] = _volatile_task_context(task)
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
        intervention_contract: ProxyInterventionContract | None = None,
    ) -> ActionProposal:
        if not self.role_config.enabled:
            return self.fallback.propose_repair_action(task, workspace, belief, feedback, fig=fig)

        # Build FIG context for the repair prompt.
        fig_context = ""
        if fig is not None:
            fig_context = project_fig_slice_for_executor(fig)

        stable_prompt: dict[str, Any] = {
            "task": _stable_task_payload(task),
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
                "patch": "unified diff starting with 'diff --git a/path b/path', with @@ hunk headers. NOT prose, NOT markdown, NOT explanation.",
                "status": "proposed",
                "materialized_fingerprint": None,
                "parent_workspace_snapshot": None,
            },
            "contract": (
                "Return exactly one ActionProposal JSON object. action_type must be code_edit. "
                "The 'patch' field must be a valid unified diff starting with 'diff --git', "
                "with proper @@ hunk headers and relative paths. "
                "Do NOT put prose, explanations, or markdown in the patch field. "
                "supported_by_beliefs must include the provided belief_id."
            ),
        }

        volatile_prompt: dict[str, Any] = {
            **_volatile_task_context(task),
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

        # Include the ProxyInterventionContract as structured constraint context
        # when provided by the runtime. This constrains the LLM to only change
        # files/lines within the allowed scope and preserves frozen context.
        system_content = EXECUTOR_SYSTEM
        if intervention_contract is not None:
            volatile_prompt["intervention_contract"] = intervention_contract.model_dump(mode="json")
            volatile_prompt["scope_constraint"] = {
                "allowed_files": intervention_contract.allowed_change_scope.files,
                "allowed_symbols": intervention_contract.allowed_change_scope.symbols,
                "max_lines_changed": intervention_contract.allowed_change_scope.max_lines_changed,
                "frozen_upstream_beliefs": intervention_contract.frozen_context.upstream_beliefs,
                "instruction": (
                    "You may ONLY change files listed in allowed_files. "
                    "Do NOT modify any files related to frozen_upstream_beliefs. "
                    "Keep all changes within the allowed scope."
                ),
            }
            # Retrieve the original belief claim from FIG snapshot if possible
            old_claim = "Initial assumed correct behavior"
            if fig is not None and belief.belief_id in fig.graph:
                node_data = fig.graph.nodes[belief.belief_id]
                payload = node_data.get("payload", {})
                old_claim = payload.get("claim", belief.claim)

            new_claim = intervention_contract.mutated_belief or belief.claim
            reason = f"Perform counterfactual intervention ({intervention_contract.mutation_operator}) based on feedback: {feedback.observed_summary or 'tests failed'}"

            priming_prompt = self.gateway.format_counterfactual_prompt(
                belief_id=belief.belief_id,
                old_claim=old_claim,
                new_claim=new_claim,
                reason=reason,
            )
            system_content = f"{EXECUTOR_SYSTEM}\n\n=== COUNTERFACTUAL INTERVENTION CONTRACT ===\n{priming_prompt}"

        if fig_context:
            volatile_prompt["fig_context"] = fig_context

        try:
            action, response = self.gateway.complete_structured(
                "executor",
                self.role_config,
                [
                    ChatMessage(role="system", content=system_content),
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
be explicit, falsifiable, and actionable.

CRITICAL: The "patch" field MUST contain a valid unified diff, not an explanation.
A valid unified diff looks like this:
diff --git a/path/to/file.py b/path/to/file.py
--- a/path/to/file.py
+++ b/path/to/file.py
@@ -10,7 +10,7 @@ context line
-old line
+new line

Rules for the patch field:
- MUST start with "diff --git" or have proper --- a/ and +++ b/ headers
- MUST include @@ hunk headers with line numbers
- MUST use paths relative to the repo root (NOT absolute paths)
- Do NOT wrap the diff in markdown code blocks
- Do NOT put explanations or text before/after the diff
- If the change is complex, break it into multiple diff hunks

Do NOT put prose explanations in the patch field. The patch field must be
machine-applicable as-is via "git apply". Preserve unrelated code.

COUNTERFACTUAL INTERVENTION ENFORCEMENT:
If a counterfactual intervention contract is active in the system prompt:
1. You MUST strictly adhere to the revised belief claim and ONLY make changes to support that revision.
2. You MUST keep all unrelated files, symbols, and upstream beliefs completely frozen and unchanged.
3. You MUST limit your changes exclusively to the files allowed under allowed_change_scope."""


def _read_target_files(workspace: Path, target_files: list[str], max_chars: int = 20000) -> dict[str, Any]:
    files: dict[str, Any] = {}
    for rel in target_files:
        path = workspace / rel
        if path.exists() and path.is_file():
            text = path.read_text(encoding="utf-8", errors="replace")
            files[rel] = text[:max_chars]
    return files


def _stable_task_payload(task: CodingTask) -> dict[str, Any]:
    payload = task.model_dump(mode="json")
    metadata = dict(payload.get("metadata") or {})
    for key in _VOLATILE_TASK_METADATA_KEYS:
        metadata.pop(key, None)
    if metadata:
        payload["metadata"] = metadata
    else:
        payload.pop("metadata", None)
    return payload


def _volatile_task_context(task: CodingTask) -> dict[str, Any]:
    metadata = task.metadata or {}
    context: dict[str, Any] = {}
    session_history = metadata.get("session_history")
    if session_history:
        context["session_history"] = session_history
    genesis_mpd = metadata.get("genesis_mpd")
    if genesis_mpd:
        context["genesis_mpd"] = genesis_mpd
    return context
