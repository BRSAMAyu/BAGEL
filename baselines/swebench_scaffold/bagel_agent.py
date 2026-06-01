import logging
import re
import yaml
import json
import sys
import base64
from enum import Enum
from pathlib import Path

try:
    from minisweagent.agents.default import DefaultAgent
    from minisweagent import Environment, Model
except ModuleNotFoundError:
    _MINI_SWE_SRC = Path(__file__).resolve().parent / "mini-swe-agent-repo" / "src"
    if _MINI_SWE_SRC.exists():
        sys.path.append(str(_MINI_SWE_SRC))
    from minisweagent.agents.default import DefaultAgent
    from minisweagent import Environment, Model

from bagel.schemas.base import sha256_text
from bagel.graph.fig_store import FIGStore
from bagel.graph.snapshots import freeze_graph
from bagel.graph.shadow_projector import ShadowGraphProjector
from bagel.arbiter.arbiter import Arbiter
from bagel.arbiter.safe_revision import SafeRevisionChecker
from bagel.arbiter.evidence_matrix import EvidenceMatrixBuilder
from bagel.schemas.belief import BeliefCommit, BeliefIdentity
from bagel.schemas.action import ActionProposal
from bagel.schemas.feedback import FeedbackNode


class BeliefExtractionStatus(Enum):
    ok = "ok"
    action_derived = "action_derived"
    missing = "missing"
    invalid = "invalid"
    model_extraction_failed = "model_extraction_failed"

class BAGELAgent(DefaultAgent):
    """
    BAGEL belief-attribution agent.
    This injects the dynamic Belief-Attribution layer directly into the standard
    mini-swe-agent v2 scaffold, tracking reasoning states as auditable nodes in the FIG.

    Ablation flags (passed via kwargs):
      enable_belief_extraction  — disable to skip all belief/FIG work (thin wrapper)
      enable_arbiter           — disable to skip arbiter decisions
      enable_shadow_projector  — disable to skip shadow graph projection
      enable_safe_revision     — disable to skip safe revision checks
      enable_evidence_matrix   — disable to skip evidence matrix building
      enable_model_visible_bagel_prompt — opt in to BAGEL prompt injection for
                                          models that reliably benefit from it
      enable_corrective_feedback — feed arbiter/safe-revision decisions into
                                   the next agent turn after failed feedback
      enable_controlled_rollback — restore the workspace to the pre-action diff
                                   when a revision is unsafe
      enable_recovery_validation_gate — block final submission after correction
                                        until a validation command passes
    """
    def __init__(self, model: Model, env: Environment, **kwargs):
        super().__init__(model, env, **kwargs)
        self.fig = FIGStore()
        self.arbiter = Arbiter()
        self.revision_checker = SafeRevisionChecker()
        self.matrix_builder = EvidenceMatrixBuilder()
        self.last_action_id = None
        self.belief_extraction_stats: dict[str, int] = {
            s.value: 0 for s in BeliefExtractionStatus
        }

        # Ablation flags
        self._enable_belief_extraction = kwargs.get("enable_belief_extraction", True)
        self._enable_arbiter = kwargs.get("enable_arbiter", True)
        self._enable_shadow_projector = kwargs.get("enable_shadow_projector", True)
        self._enable_safe_revision = kwargs.get("enable_safe_revision", True)
        self._enable_evidence_matrix = kwargs.get("enable_evidence_matrix", True)
        self._enable_model_visible_bagel_prompt = kwargs.get("enable_model_visible_bagel_prompt", False)
        self._enable_corrective_feedback = kwargs.get("enable_corrective_feedback", True)
        self._enable_controlled_rollback = kwargs.get("enable_controlled_rollback", True)
        self._enable_recovery_validation_gate = kwargs.get("enable_recovery_validation_gate", True)
        self._max_correction_feedback_count = self._coerce_int(kwargs.get("max_correction_feedback_count", 3), 3)
        self._max_correction_feedback_per_target = self._coerce_int(kwargs.get("max_correction_feedback_per_target", 2), 2)
        self._max_validation_gate_blocks = self._coerce_int(kwargs.get("max_validation_gate_blocks", 2), 2)
        ablation_disabled = [k for k, v in [
            ("belief_extraction", self._enable_belief_extraction),
            ("arbiter", self._enable_arbiter),
            ("shadow_projector", self._enable_shadow_projector),
            ("safe_revision", self._enable_safe_revision),
            ("evidence_matrix", self._enable_evidence_matrix),
            ("corrective_feedback", self._enable_corrective_feedback),
            ("controlled_rollback", self._enable_controlled_rollback),
            ("recovery_validation_gate", self._enable_recovery_validation_gate),
        ] if not v]
        self._ablation_label = "+".join(f"no_{k}" for k in ablation_disabled) if ablation_disabled else "full"
        self._recent_action_history: list[dict] = []
        self._rollback_snapshots: dict[str, str] = {}
        self._recovery_active = False
        self._recovery_validation_required = False
        self._action_sequence = 0
        self._last_repair_mutation_seq = 0
        self._last_validation_success_seq = 0
        self.correction_feedback_count = 0
        self.revision_decision_count = 0
        self.controlled_rollback_count = 0
        self.controlled_rollback_failures = 0
        self.validation_gate_block_count = 0
        self.recovery_validation_success_count = 0
        self.recovery_validation_failure_count = 0
        self.correction_feedback_suppressed_count = 0
        self._correction_feedback_by_target: dict[str, int] = {}

        self.logger = logging.getLogger("bagel.baselines.swebench_scaffold.bagel_agent")

        # Directory to freeze graph snapshots
        self.snapshots_dir = Path(".bagel/snapshots")
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)

        self.logger.info("BAGEL agent initialized [%s].", self._ablation_label)

    def run(self, task: str = "", **kwargs) -> dict:
        """
        Run the mini-SWE-agent control flow with optional BAGEL prompt exposure.

        The primary activation path is harness-mediated: parsed actions are
        converted into schema-valid precommit beliefs before execution.  The
        default Phase B path keeps BAGEL off the model-visible system prompt so
        paired comparisons stay aligned with the official scaffold. Explicit
        structured beliefs remain an opt-in mode for models that reliably
        support them.
        """
        if not self._enable_model_visible_bagel_prompt:
            return super().run(task, **kwargs)

        original_template = self.config.system_template
        try:
            if "[BAGEL POLICY]" not in self.config.system_template:
                self.config.system_template = original_template + self._bagel_prompt_instruction()
            return super().run(task, **kwargs)
        finally:
            self.config.system_template = original_template

    def execute_actions(self, message: dict) -> list[dict]:
        """
        Intercept execution phase. Pre-Action BeliefCommit registration and Post-Observation Evidence evaluation.
        Maintains standard observation formatting by delegating execution to the superclass.
        Respects ablation flags to selectively disable components.
        """
        actions = message.get("extra", {}).get("actions", [])
        raw_text = message.get("content", "")
        self._action_sequence += 1

        if self._should_block_submission(actions):
            return self._block_submission_for_validation(message)

        if not self._enable_belief_extraction:
            return super().execute_actions(message)

        # 1. Pre-Action Phase: BeliefCommit extraction & Nominal registration
        belief_commit, extraction_status = self._extract_belief_commit(raw_text, actions=actions)
        self.belief_extraction_stats[extraction_status.value] += 1
        belief_id = None
        if belief_commit:
            self.fig.add_belief(belief_commit)
            belief_id = belief_commit.belief_id
            self.logger.info(f"Registered nominal belief in FIG: {belief_id} -> {belief_commit.claim}")
        else:
            self.logger.info(f"Belief extraction {extraction_status.value}: proceeding without belief node.")

        # Link parsed actions to the active belief. If the model did not emit a
        # valid belief, do not fabricate one and do not create unsupported FIG
        # action nodes; preserve mini-SWE-agent behavior.
        action_nodes = []
        if belief_id:
            for action in actions:
                action_text = self._action_text(action)
                action_kind = self._action_kind(action_text)
                target = self._action_target(action_text)
                target_files = [] if target == "workspace" else [target]
                action_prop = ActionProposal(
                    action_type=self._action_type_for_kind(action_kind, action),
                    intent=action.get("command", "Execute code edit"),
                    supported_by_beliefs=[belief_id],
                    expected_effect="Executable feedback update",
                    command=action.get("command"),
                    patch=action.get("patch"),
                    risk="low" if action_kind in {"test", "inspect"} else "medium",
                    target_files=target_files,
                    status="proposed",
                )
                self.fig.add_action(action_prop)
                action_nodes.append(action_prop)
                self.last_action_id = action_prop.action_id
                self._remember_action(action_prop, belief_id, action_kind, target)

        for action_node in action_nodes:
            action_text = action_node.command or action_node.patch or ""
            if self._enable_controlled_rollback and self._action_mutates_repair_target(action_text):
                snapshot = self._capture_workspace_diff()
                if snapshot is not None:
                    self._rollback_snapshots[action_node.action_id] = snapshot

        # 2. Execution Phase: Delegate to parent for standard sandbox execution
        #    super().execute_actions returns observation messages (may be fewer than actions).
        observation_messages = super().execute_actions(message)

        # 3. Post-Observation Phase: Evidence attribution over combined observations.
        #    Merge all observation content into a single feedback event rather than
        #    zipping one-to-one (observation_messages count != action count in general).
        combined_output = "\n".join(msg.get("content", "") for msg in observation_messages)
        self._update_recovery_validation_state(actions, combined_output)
        if action_nodes and combined_output:
            try:
                last_action = action_nodes[-1]
                related_actions = [action.action_id for action in action_nodes]
                if self._action_kind(last_action.command or last_action.patch or "") == "test":
                    related_actions = self._related_recent_action_ids(related_actions)
                feedback = FeedbackNode(
                    source="sandbox",
                    result="failed" if self._feedback_looks_failed(combined_output) else "passed",
                    raw_output_ref=str(last_action.action_id),
                    signal_quality="valid_signal",
                    observed_summary=combined_output[:4000],
                    touched_files=self._extract_touched_files(combined_output),
                    failure_units=self._extract_failure_units(combined_output),
                    related_actions=related_actions,
                )
                self.fig.add_feedback(feedback)

                snapshot = freeze_graph(self.fig, self.snapshots_dir)
                shadow = ShadowGraphProjector().project(snapshot) if self._enable_shadow_projector else None
                matrix = self.matrix_builder.build(shadow, feedback) if self._enable_evidence_matrix and shadow else None
                if matrix and self._enable_arbiter:
                    decision = self.arbiter.decide(matrix, self.fig)
                    self.logger.info(f"Arbiter decision: {decision.decision}")
                    if decision.decision in {"revise_belief", "mark_stale", "broader_retry"}:
                        self.revision_decision_count += 1

                    if decision.decision == "revise_belief" and getattr(decision, "safe_revision_required", False):
                        if self._enable_safe_revision:
                            revision_result = self.revision_checker.check_safe_revision(decision, self.fig)
                            if self._revision_is_safe(revision_result):
                                self.logger.info("Safe revision gate passed.")
                                for b_id in getattr(decision, "target_beliefs", []):
                                    self.fig.mark_stale_downstream(b_id)
                                self._emit_correction_feedback(decision, revision_result, feedback, related_actions)
                            else:
                                self.logger.warning(f"Revision unsafe: {revision_result.status}")
                                self._handle_unsafe_revision(decision, revision_result, feedback, related_actions)
                        else:
                            for b_id in getattr(decision, "target_beliefs", []):
                                self.fig.mark_stale_downstream(b_id)
                            self._emit_correction_feedback(decision, None, feedback, related_actions)
                    elif decision.decision in {"mark_stale", "broader_retry"}:
                        self._emit_correction_feedback(decision, None, feedback, related_actions)
            except Exception as attribution_err:
                self.logger.warning(f"BAGEL attribution failed without aborting mini-SWE action flow: {attribution_err}")

        return observation_messages

    def serialize(self, *extra_dicts) -> dict:
        """Add BAGEL attribution diagnostics to the mini-SWE trajectory."""
        activated = self.belief_extraction_stats.get(BeliefExtractionStatus.ok.value, 0) + self.belief_extraction_stats.get(BeliefExtractionStatus.action_derived.value, 0)
        attempted = sum(self.belief_extraction_stats.values())
        bagel_info = {
            "bagel": {
                "ablation_variant": self._ablation_label,
                "belief_extraction_stats": dict(self.belief_extraction_stats),
                "belief_activation_rate": activated / attempted if attempted else 0.0,
                "belief_activation_policy": "explicit_yaml_or_harness_action_precommit",
                "fig_nodes": self.fig.graph.number_of_nodes(),
                "fig_edges": self.fig.graph.number_of_edges(),
                "fig_version": self.fig.version,
                "last_action_id": self.last_action_id,
                "correction_feedback_count": self.correction_feedback_count,
                "revision_decision_count": self.revision_decision_count,
                "controlled_rollback_count": self.controlled_rollback_count,
                "controlled_rollback_failures": self.controlled_rollback_failures,
                "recovery_active": self._recovery_active,
                "recovery_validation_required": self._recovery_validation_required,
                "validation_gate_block_count": self.validation_gate_block_count,
                "recovery_validation_success_count": self.recovery_validation_success_count,
                "recovery_validation_failure_count": self.recovery_validation_failure_count,
                "correction_feedback_suppressed_count": self.correction_feedback_suppressed_count,
                "max_correction_feedback_count": self._max_correction_feedback_count,
                "max_correction_feedback_per_target": self._max_correction_feedback_per_target,
                "max_validation_gate_blocks": self._max_validation_gate_blocks,
            }
        }
        return super().serialize(bagel_info, *extra_dicts)

    def _extract_belief_commit(
        self,
        text: str,
        actions: list[dict] | None = None,
    ) -> tuple[BeliefCommit | None, BeliefExtractionStatus]:
        """
        Return a schema-valid precommit belief for the next execution step.

        Priority:
        1. Explicit model-authored YAML belief, when present and valid.
        2. Harness-mediated action precommit, derived from mini-SWE-agent's
           parsed action object. This does not claim a root cause; it records
           the model's behavioral commitment that the pending action should
           produce useful evidence or improve the repository.
        3. Missing/invalid when neither path can be validated.
        """
        match = re.search(r"```yaml\s*belief_commit:(.*?)```", text, re.DOTALL)
        raw_yaml = None
        if match:
            raw_yaml = "belief_commit:" + match.group(1)
        else:
            fallback_match = re.search(r"(^|\n)belief_commit:(.*)", text, re.DOTALL)
            if fallback_match:
                raw_yaml = "belief_commit:" + fallback_match.group(2)
            else:
                action_belief = self._belief_from_pending_action(text, actions or [])
                if action_belief is not None:
                    return action_belief, BeliefExtractionStatus.action_derived
                self.logger.info("Structural belief block not found and no executable action was available.")
                return None, BeliefExtractionStatus.missing

        if raw_yaml:
            try:
                loaded = yaml.safe_load(raw_yaml) or {}
                data = loaded.get("belief_commit", {})
                if not isinstance(data, dict):
                    raise ValueError("belief_commit must be a mapping")
                claim = data.get("claim")
                if not claim or not isinstance(claim, str) or len(claim.strip()) < 5:
                    self.logger.warning(f"Extracted belief claim is empty or trivial: {claim}")
                    action_belief = self._belief_from_pending_action(text, actions or [])
                    if action_belief is not None:
                        return action_belief, BeliefExtractionStatus.action_derived
                    return None, BeliefExtractionStatus.invalid

                identity = BeliefIdentity(
                    target_object=data.get("target_object", "workspace"),
                    causal_role=data.get("causal_role", "bug_localization"),
                    supported_action_fingerprint=data.get("supported_action_fingerprint", "explicit_model_belief"),
                    fingerprint_source="intent",
                )

                belief = BeliefCommit(
                    identity=identity,
                    claim=claim,
                    evidence_refs=[f"assistant_text:{sha256_text(text)[:12]}"],
                    falsification_condition=data.get("falsification_condition", "test_failure"),
                    valid_while=["pending action has not been contradicted by executable feedback"],
                    confidence_textual="explicit_model_structured_belief",
                    belief_type=data.get("belief_type", "causal_hypothesis"),
                    lifecycle_state="nominal",
                )
                return belief, BeliefExtractionStatus.ok
            except Exception as e:
                self.logger.warning(f"Failed to parse YAML BeliefCommit: {e}")
                action_belief = self._belief_from_pending_action(text, actions or [])
                if action_belief is not None:
                    return action_belief, BeliefExtractionStatus.action_derived
                return None, BeliefExtractionStatus.invalid

        return None, BeliefExtractionStatus.missing

    def _belief_from_pending_action(self, text: str, actions: list[dict]) -> BeliefCommit | None:
        """Build a conservative, action-grounded precommit belief.

        This is a harness contract, not a hidden root-cause extractor.  The
        belief is accepted only when mini-SWE-agent has already parsed an action
        that will be executed.  The claim is intentionally limited to the
        pending action's expected utility and is falsified by the next
        observation/test signal.
        """
        if not actions:
            return None
        action = actions[0] or {}
        action_text = self._action_text(action)
        if not action_text:
            return None

        target = self._action_target(action_text)
        kind = self._action_kind(action_text)
        repair_scope = self._is_repair_target(target, action_text)
        action_digest = sha256_text(json.dumps(action, sort_keys=True, default=str))[:12]
        text_digest = sha256_text(text or "")[:12]
        if kind == "test":
            claim = f"Executing the pending validation command for {target} will produce a valid feedback signal for the SWE-bench task."
            falsification = "The command produces no actionable output, an environment-only error, or feedback unrelated to the task failure."
            belief_type = "test_intent"
            risk = "low"
            responsibility = "assumed_context"
            causal_role = "feedback_collection"
        elif kind == "inspect":
            claim = f"Inspecting {target} will provide evidence relevant to the next repair decision."
            falsification = "The observation contains no task-relevant file, symbol, traceback, or behavioral evidence."
            belief_type = "test_intent"
            risk = "low"
            responsibility = "assumed_context"
            causal_role = "evidence_collection"
        elif repair_scope:
            claim = f"The pending repair action touching {target} should prevent the next validation from reproducing the task failure signature."
            falsification = "A related validation command still fails with the task failure signature, or the workspace diff is unrelated to the task."
            belief_type = "patch_strategy"
            risk = "medium"
            responsibility = "explicit_driver"
            causal_role = "action_precommit"
        else:
            claim = f"The pending non-production workspace action targeting {target} should support local diagnosis or submission packaging without changing the repair hypothesis."
            falsification = "The action mutates production source code or replaces the intended repair path rather than supporting diagnosis/submission."
            belief_type = "other"
            risk = "low"
            responsibility = "assumed_context"
            causal_role = "diagnostic_or_submission_support"

        identity = BeliefIdentity(
            target_object=target,
            causal_role=causal_role,
            supported_action_fingerprint=f"{kind}:{target}:{action_digest}",
            fingerprint_source="intent",
        )
        return BeliefCommit(
            identity=identity,
            claim=claim,
            evidence_refs=[f"action:{action_digest}", f"assistant_text:{text_digest}"],
            falsification_condition=falsification,
            valid_while=["pending action and task objective remain unchanged"],
            confidence_textual="harness_action_precommit",
            risk_level=risk,
            belief_type=belief_type,
            lifecycle_state="nominal",
            responsibility=responsibility,
        )

    @staticmethod
    def _bagel_prompt_instruction() -> str:
        return (
            "\n\n[BAGEL POLICY] BAGEL records every parsed action as a falsifiable "
            "precommit before execution. You may optionally state a more specific "
            "structural reasoning hypothesis using this format:\n"
            "```yaml\n"
            "belief_commit:\n"
            "  target_object: <specific_file_or_function_path>\n"
            "  causal_role: <role_of_bug_or_assumption>\n"
            "  claim: <what_you_assume_or_predict>\n"
            "  falsification_condition: <what_failing_feedback_would_disprove_this>\n"
            "```\n"
        )

    def _remember_action(self, action: ActionProposal, belief_id: str, action_kind: str, target: str) -> None:
        self._recent_action_history.append(
            {
                "action_id": action.action_id,
                "belief_id": belief_id,
                "kind": action_kind,
                "target": target,
                "command": action.command or action.patch or "",
                "repair_scope": self._is_repair_target(target, action.command or action.patch or ""),
            }
        )
        self._recent_action_history = self._recent_action_history[-8:]

    def _related_recent_action_ids(self, current_action_ids: list[str]) -> list[str]:
        related = list(current_action_ids)
        for item in reversed(self._recent_action_history):
            if item["action_id"] in related:
                continue
            if item["kind"] == "edit" and item.get("repair_scope", False):
                related.append(item["action_id"])
            if len(related) >= 6:
                break
        return related

    def _emit_correction_feedback(self, decision, revision_result, feedback: FeedbackNode, related_action_ids: list[str]) -> None:
        if not self._enable_corrective_feedback:
            return
        if not self._decision_targets_repair_scope(decision):
            return
        if self._correction_budget_exhausted(decision):
            self.correction_feedback_suppressed_count += 1
            return
        content = self._build_correction_feedback(decision, revision_result, feedback, related_action_ids)
        self.add_messages(
            self.model.format_message(
                role="user",
                content=content,
                extra={
                    "bagel_correction": True,
                    "decision": getattr(decision, "decision", ""),
                    "target_beliefs": list(getattr(decision, "target_beliefs", [])),
                },
            )
        )
        self.correction_feedback_count += 1
        self._record_correction_targets(decision)
        self._recovery_active = True
        self._recovery_validation_required = True

    def _handle_unsafe_revision(self, decision, revision_result, feedback: FeedbackNode, related_action_ids: list[str]) -> None:
        rollback_ok = False
        if self._enable_controlled_rollback:
            rollback_ok = self._rollback_recent_mutation(related_action_ids)
            if rollback_ok:
                self.controlled_rollback_count += 1
            else:
                self.controlled_rollback_failures += 1
        self._emit_correction_feedback(decision, revision_result, feedback, related_action_ids)
        if rollback_ok:
            self.logger.info("Controlled rollback completed after unsafe revision.")

    @staticmethod
    def _revision_is_safe(revision_result) -> bool:
        value = getattr(revision_result, "is_safe", False)
        return bool(value() if callable(value) else value)

    def _build_correction_feedback(self, decision, revision_result, feedback: FeedbackNode, related_action_ids: list[str]) -> str:
        target_beliefs = list(getattr(decision, "target_beliefs", []))
        stale_actions = list(getattr(revision_result, "stale_actions", []) or []) if revision_result else []
        status = getattr(revision_result, "status", "safe_local_revision" if getattr(decision, "decision", "") == "revise_belief" else "revision_required")
        rollback_state = "not_attempted"
        if revision_result is not None and not self._revision_is_safe(revision_result):
            rollback_state = "completed" if self.controlled_rollback_count else "unavailable"
        summary = self._compact_feedback_summary(feedback.observed_summary)
        targets = self._targets_for_beliefs(target_beliefs)
        lines = [
            "[BAGEL CORRECTION]",
            f"Executable feedback contradicted the current repair path. Arbiter decision: {getattr(decision, 'decision', '')}.",
            f"Safe revision status: {status}. Controlled rollback: {rollback_state}.",
            f"Target belief ids: {', '.join(target_beliefs) if target_beliefs else 'none'}.",
            f"Likely affected targets: {', '.join(targets) if targets else 'workspace'}.",
            f"Related action ids: {', '.join(related_action_ids) if related_action_ids else 'none'}.",
        ]
        if stale_actions:
            lines.append(f"Stale action ids that should not be repeated unchanged: {', '.join(stale_actions)}.")
        lines.extend(
            [
                "Observed failing signal:",
                summary,
                "Next step requirement: do not repeat the same repair path unchanged. Inspect the affected target or generate a narrower alternative repair, then validate it against the failing signal and preserve unrelated working changes.",
                "[/BAGEL CORRECTION]",
            ]
        )
        return "\n".join(lines)

    def _should_block_submission(self, actions: list[dict]) -> bool:
        if not self._enable_recovery_validation_gate:
            return False
        if not self._recovery_validation_required:
            return False
        if (
            self.recovery_validation_success_count > 0
            and self._last_validation_success_seq >= self._last_repair_mutation_seq
        ):
            self._recovery_validation_required = False
            self._recovery_active = False
            return False
        submission_requested = any(self._is_submission_action(self._action_text(action)) for action in actions)
        if submission_requested and self.validation_gate_block_count >= self._max_validation_gate_blocks:
            self._recovery_validation_required = False
            self._recovery_active = False
            return False
        return submission_requested

    def _block_submission_for_validation(self, message: dict) -> list[dict]:
        self.validation_gate_block_count += 1
        output = {
            "returncode": 2,
            "output": (
                "[BAGEL VALIDATION GATE]\n"
                "Submission blocked because a BAGEL correction or rollback is active and no validation command has passed yet.\n"
                "Run a targeted validation command for the affected behavior, inspect failures if it does not pass, then submit only after validation succeeds.\n"
            ),
            "exception_info": "",
        }
        actions = message.get("extra", {}).get("actions", [])
        outputs = [output for _ in actions]
        return self.add_messages(*self.model.format_observation_messages(message, outputs, self.get_template_vars()))

    def _update_recovery_validation_state(self, actions: list[dict], combined_output: str) -> None:
        if not self._enable_recovery_validation_gate or not self._recovery_active:
            return
        if not actions:
            return
        action_text = self._action_text(actions[-1])
        action_kind = self._action_kind(action_text)
        if self._action_mutates_repair_target(action_text):
            self._last_repair_mutation_seq = self._action_sequence
            self._recovery_validation_required = True
        if action_kind != "test":
            return
        if self._feedback_looks_failed(combined_output):
            self.recovery_validation_failure_count += 1
            self._recovery_validation_required = True
        else:
            self.recovery_validation_success_count += 1
            self._last_validation_success_seq = self._action_sequence
            self._recovery_validation_required = False
            self._recovery_active = False

    def _targets_for_beliefs(self, belief_ids: list[str]) -> list[str]:
        targets: list[str] = []
        for belief_id in belief_ids:
            if belief_id not in self.fig.graph:
                continue
            payload = self.fig.graph.nodes[belief_id].get("payload", {})
            identity = payload.get("identity", {}) if isinstance(payload, dict) else {}
            target = identity.get("target_object") if isinstance(identity, dict) else None
            if target and target not in targets:
                targets.append(str(target))
        return targets

    def _decision_targets_repair_scope(self, decision) -> bool:
        for target in self._targets_for_beliefs(list(getattr(decision, "target_beliefs", []))):
            if self._is_repair_target(target, ""):
                return True
        return False

    def _correction_budget_exhausted(self, decision) -> bool:
        if self._max_correction_feedback_count <= 0:
            return True
        if self.correction_feedback_count >= self._max_correction_feedback_count:
            return True
        if self._max_correction_feedback_per_target <= 0:
            return True
        targets = self._repair_targets_for_decision(decision)
        if not targets:
            return False
        return any(
            self._correction_feedback_by_target.get(target, 0) >= self._max_correction_feedback_per_target
            for target in targets
        )

    def _record_correction_targets(self, decision) -> None:
        targets = self._repair_targets_for_decision(decision)
        if not targets:
            targets = ["workspace"]
        for target in targets:
            self._correction_feedback_by_target[target] = self._correction_feedback_by_target.get(target, 0) + 1

    def _repair_targets_for_decision(self, decision) -> list[str]:
        return [
            target
            for target in self._targets_for_beliefs(list(getattr(decision, "target_beliefs", [])))
            if self._is_repair_target(target, "")
        ]

    @staticmethod
    def _compact_feedback_summary(text: str, limit: int = 1600) -> str:
        stripped = "\n".join(line.rstrip() for line in text.strip().splitlines() if line.strip())
        if len(stripped) <= limit:
            return stripped
        return stripped[: limit - 80] + "\n... [truncated by BAGEL correction feedback] ..."

    @staticmethod
    def _coerce_int(value, default: int) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return default

    def _capture_workspace_diff(self) -> str | None:
        try:
            output = self.env.execute({"command": "git diff --binary"})
        except Exception as exc:
            self.logger.warning("Could not capture rollback checkpoint: %s", exc)
            return None
        if output.get("returncode") not in (0, None):
            return None
        return output.get("output", "")

    def _rollback_recent_mutation(self, related_action_ids: list[str]) -> bool:
        snapshot = None
        for action_id in reversed(related_action_ids):
            snapshot = self._rollback_snapshots.get(action_id)
            if snapshot is not None:
                break
        if snapshot is None:
            return False
        encoded = base64.b64encode(snapshot.encode("utf-8")).decode("ascii")
        command = (
            "python - <<'PY'\n"
            "import base64, pathlib, subprocess, sys\n"
            f"patch = base64.b64decode('{encoded}').decode('utf-8', errors='replace')\n"
            "path = pathlib.Path('/tmp/bagel_pre_action.patch')\n"
            "path.write_text(patch, encoding='utf-8')\n"
            "reset = subprocess.run(['git', 'reset', '--hard'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)\n"
            "if reset.returncode != 0:\n"
            "    print(reset.stdout)\n"
            "    sys.exit(reset.returncode)\n"
            "if patch.strip():\n"
            "    apply = subprocess.run(['git', 'apply', '--whitespace=nowarn', str(path)], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)\n"
            "    print(apply.stdout)\n"
            "    sys.exit(apply.returncode)\n"
            "PY"
        )
        try:
            output = self.env.execute({"command": command})
        except Exception as exc:
            self.logger.warning("Controlled rollback command failed: %s", exc)
            return False
        return output.get("returncode") == 0

    @staticmethod
    def _action_type_for_kind(action_kind: str, action: dict) -> str:
        if action_kind == "test":
            return "test_run"
        if action_kind == "inspect":
            return "repo_inspection"
        if "patch" in action and not action.get("command"):
            return "code_edit"
        return "shell_command"

    @staticmethod
    def _action_may_mutate_workspace(action_text: str) -> bool:
        lowered = action_text.lower()
        mutation_patterns = (
            r"\bsed\s+-i\b",
            r"\bperl\s+-pi\b",
            r"\bpython\s+- <<",
            r"\bpython3\s+- <<",
            r"\bcat\s+>",
            r">\s*[A-Za-z0-9_./-]+\.(?:py|pyi|txt|rst|md|toml|yaml|yml|ini|cfg|json|patch|diff)\b",
            r"\btee\s+",
            r"\bmv\s+",
            r"\bcp\s+",
            r"\brm\s+",
            r"\bgit\s+apply\b",
            r"\bpatch\s+",
            r"\bapply_patch\b",
            r"\btruncate\s+",
        )
        return any(re.search(pattern, lowered) for pattern in mutation_patterns)

    @classmethod
    def _action_mutates_repair_target(cls, action_text: str) -> bool:
        if not cls._action_may_mutate_workspace(action_text):
            return False
        return cls._is_repair_target(cls._action_target(action_text), action_text)

    @staticmethod
    def _is_repair_target(target: str, action_text: str = "") -> bool:
        target = (target or "").strip().lstrip("./")
        if not target or target == "workspace":
            return False
        normalized = target
        if normalized.startswith("testbed/"):
            normalized = normalized[len("testbed/"):]
        lowered = normalized.lower()
        parts = [part for part in lowered.split("/") if part]
        basename = parts[-1] if parts else lowered
        if lowered.startswith(("tmp/", "var/tmp/", "private/tmp/", ".bagel/", ".git/")):
            return False
        if any(part in {"tests", "test", "testing", "__pycache__"} for part in parts[:-1]):
            return False
        if basename in {"patch.txt", "submission_patch.txt", "reproduce.py", "repro.py", "scratch.py"}:
            return False
        if basename.endswith((".patch", ".diff", ".log", ".out")):
            return False
        if basename.startswith("test_") or basename.endswith("_test.py"):
            return False
        return bool(re.search(r"\.(?:py|pyi|js|ts|tsx|jsx|java|go|rs|c|cpp|h|hpp)$", lowered))

    @staticmethod
    def _is_submission_action(action_text: str) -> bool:
        return "COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT" in action_text

    @staticmethod
    def _feedback_looks_failed(text: str) -> bool:
        lowered = text.lower()
        return any(term in lowered for term in ("fail", "error", "traceback", "assertionerror", "assert ", "<returncode>1</returncode>", "returncode: 1"))

    @staticmethod
    def _extract_touched_files(text: str, limit: int = 20) -> list[str]:
        seen: list[str] = []
        for match in re.finditer(r"[A-Za-z0-9_./-]+\.(?:py|pyi|txt|rst|md|toml|yaml|yml|ini|cfg|json)", text):
            path = match.group(0).lstrip("./")
            if path not in seen:
                seen.append(path)
            if len(seen) >= limit:
                break
        return seen

    @staticmethod
    def _extract_failure_units(text: str, limit: int = 20) -> list[str]:
        patterns = (
            r"(?:FAILED|ERROR)\s+(?P<unit>[A-Za-z0-9_./:-]+(?:\.py)?(?:::[A-Za-z0-9_.$-]+)+)",
            r"(?P<unit>[A-Za-z0-9_./-]+\.py(?:::[A-Za-z0-9_.$-]+)+)",
            r"(?:FAIL|ERROR):\s+(?P<unit>[A-Za-z0-9_.$-]+)",
        )
        seen: list[str] = []
        for pattern in patterns:
            for match in re.finditer(pattern, text):
                unit = match.group("unit").strip()
                if unit and unit not in seen:
                    seen.append(unit)
                if len(seen) >= limit:
                    return seen
        return seen

    @staticmethod
    def _action_text(action: dict) -> str:
        for key in ("command", "cmd", "patch", "path"):
            value = action.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        try:
            return json.dumps(action, sort_keys=True, default=str)
        except TypeError:
            return str(action)

    @staticmethod
    def _action_target(action_text: str) -> str:
        path_match = re.search(
            r"(?P<path>[A-Za-z0-9_./-]+\.(?:py|pyi|txt|rst|md|toml|yaml|yml|ini|cfg|json|js|ts|tsx|jsx|java|go|rs|c|cpp|h|hpp))",
            action_text,
        )
        if path_match:
            return path_match.group("path").lstrip("./")
        symbol_match = re.search(r"(?:pytest|python -m pytest)\s+([^\s;&|]+)", action_text)
        if symbol_match:
            return symbol_match.group(1).strip()
        return "workspace"

    @staticmethod
    def _action_kind(action_text: str) -> str:
        lowered = action_text.lower().strip()
        if BAGELAgent._action_may_mutate_workspace(lowered):
            return "edit"
        if re.search(r"\b(pytest|python\s+-m\s+pytest|tox|unittest)\b", lowered):
            return "test"
        if re.search(r"\b(rg|grep|find|ls|cat|head|tail|less|sed\s+-n|git\s+status|git\s+diff|git\s+grep)\b", lowered):
            return "inspect"
        return "edit"
