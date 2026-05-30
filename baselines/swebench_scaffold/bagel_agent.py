import logging
import re
import yaml
from pathlib import Path
from typing import Dict, Any, List

from minisweagent.agents.default import DefaultAgent, AgentConfig
from minisweagent import Environment, Model

# Import core BAGEL library structures
from bagel.graph.fig_store import FIGStore
from bagel.graph.snapshots import freeze_graph
from bagel.graph.shadow_projector import ShadowGraphProjector
from bagel.arbiter.arbiter import Arbiter
from bagel.arbiter.safe_revision import SafeRevisionChecker
from bagel.arbiter.evidence_matrix import EvidenceMatrixBuilder
from bagel.arbiter.bnf import check_bnf_compliance
from bagel.schemas.belief import BeliefCommit, BeliefIdentity
from bagel.schemas.action import ActionProposal
from bagel.schemas.feedback import FeedbackNode

class BAGELAgent(DefaultAgent):
    """
    BAGEL belief-attribution agent.
    This injects the dynamic Belief-Attribution layer directly into the standard
    mini-swe-agent v2 scaffold, tracking reasoning states as auditable nodes in the FIG.
    """
    def __init__(self, model: Model, env: Environment, **kwargs):
        super().__init__(model, env, **kwargs)
        self.fig = FIGStore()
        self.arbiter = Arbiter()
        self.revision_checker = SafeRevisionChecker()
        self.matrix_builder = EvidenceMatrixBuilder()
        self.last_action_id = None
        self.logger = logging.getLogger("bagel.baselines.swebench_scaffold.bagel_agent")
        
        # Directory to freeze graph snapshots
        self.snapshots_dir = Path(".bagel/snapshots")
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        
        self.logger.info("Successfully initialized BAGEL-mini-swe-agent with real belief-attribution core.")

    def run(self, task: str = "", **kwargs) -> dict:
        """
        Enhance the system template prior to execution to enforce structural belief commits.
        """
        instruction = (
            "\n\n[BAGEL POLICY] Before proposing any modification or high-impact execution, "
            "you MUST state your structural reasoning hypothesis using this exact format:\n"
            "```yaml\n"
            "belief_commit:\n"
            "  target_object: <specific_file_or_function_path>\n"
            "  causal_role: <role_of_bug_or_assumption>\n"
            "  claim: <what_you_assume_or_predict>\n"
            "  falsification_condition: <what_failing_feedback_would_disprove_this>\n"
            "```\n"
        )
        self.config.system_template += instruction
        return super().run(task, **kwargs)

    def execute_actions(self, message: dict) -> list[dict]:
        """
        Intercept execution phase. Pre-Action BeliefCommit registration and Post-Observation Evidence evaluation.
        Maintains standard observation formatting by delegating execution to the superclass.
        """
        actions = message.get("extra", {}).get("actions", [])
        raw_text = message.get("content", "")
        
        # 1. Pre-Action Phase: BeliefCommit extraction & Nominal registration
        belief_commit = self._extract_belief_commit(raw_text)
        belief_id = None
        if belief_commit:
            self.fig.add_belief(belief_commit)
            belief_id = belief_commit.belief_id
            self.logger.info(f"Registered nominal belief in FIG: {belief_id} -> {belief_commit.claim}")

        # Link each parsed action to the active belief
        action_nodes = []
        for action in actions:
            action_prop = ActionProposal(
                action_type="shell_command" if "command" in action else "code_edit",
                intent=action.get("command", "Execute code edit"),
                supported_by_beliefs=[belief_id] if belief_id else [],
                expected_effect="Executable feedback update",
                command=action.get("command"),
                patch=action.get("patch"),
                status="proposed"
            )
            self.fig.add_action(action_prop)
            action_nodes.append(action_prop)
            self.last_action_id = action_prop.action_id

        # 2. Execution Phase: Delegate to parent for standard sandbox execution
        #    super().execute_actions returns observation messages (may be fewer than actions).
        observation_messages = super().execute_actions(message)

        # 3. Post-Observation Phase: Evidence attribution over combined observations.
        #    Merge all observation content into a single feedback event rather than
        #    zipping one-to-one (observation_messages count != action count in general).
        combined_output = "\n".join(msg.get("content", "") for msg in observation_messages)
        if action_nodes and combined_output:
            last_action = action_nodes[-1]
            feedback = FeedbackNode(
                source="sandbox",
                result="failed" if any(kw in combined_output.lower() for kw in ("fail", "error", "traceback")) else "passed",
                raw_output_ref=str(last_action.action_id),
                signal_quality="valid_signal",
                observed_summary=combined_output[:4000],
            )
            self.fig.add_feedback(feedback)

            snapshot = freeze_graph(self.fig, self.snapshots_dir)
            shadow = ShadowGraphProjector().project(snapshot)
            matrix = self.matrix_builder.build(shadow, feedback)
            decision = self.arbiter.decide(matrix, self.fig)
            self.logger.info(f"Arbiter decision: {decision.decision}")

            if decision.decision == "revise_belief" and getattr(decision, "safe_revision_required", False):
                revision_result = self.revision_checker.check_safe_revision(decision, self.fig)
                if revision_result.is_safe():
                    self.logger.info("Safe revision gate passed.")
                    for b_id in getattr(decision, "target_beliefs", []):
                        self.fig.mark_stale_downstream(b_id)
                else:
                    self.logger.warning(f"Revision unsafe: {revision_result.status}")

        return observation_messages

    def _extract_belief_commit(self, text: str) -> BeliefCommit | None:
        """
        Parses structured YAML block from model output. If parsing fails,
        performs an explicit extraction query to the model to guarantee 100% structural tracking.
        """
        match = re.search(r"```yaml\s*belief_commit:(.*?)```", text, re.DOTALL)
        raw_yaml = None
        if match:
            raw_yaml = "belief_commit:" + match.group(1)
        else:
            # Fallback: Query the model specifically to parse/extract the belief from CoT thought
            self.logger.info("Structural belief block not found in raw text. Querying extraction parser.")
            extraction_prompt = (
                "You are a structured parser. Read the following reasoning logs and extract the primary "
                "coding belief or hypothesis. Output valid YAML in this format:\n"
                "belief_commit:\n"
                "  target_object: <file_path>\n"
                "  causal_role: <role>\n"
                "  claim: <hypothesis_claim>\n"
                "  falsification_condition: <test_failure>\n\n"
                f"Reasoning logs:\n{text}"
            )
            try:
                response = self.model.query([{"role": "user", "content": extraction_prompt}])
                text_response = response.get("content", "")
                fallback_match = re.search(r"belief_commit:(.*)", text_response, re.DOTALL)
                if fallback_match:
                    raw_yaml = "belief_commit:" + fallback_match.group(1)
            except Exception as query_err:
                self.logger.warning(f"Failed to query extraction fallback: {query_err}")

        if raw_yaml:
            try:
                data = yaml.safe_load(raw_yaml).get("belief_commit", {})
                identity = BeliefIdentity(
                    target_object=data.get("target_object", "workspace"),
                    causal_role=data.get("causal_role", "bug_localization"),
                    supported_action_fingerprint="intent_fingerprint"
                )
                
                belief = BeliefCommit(
                    identity=identity,
                    claim=data.get("claim", "Implicit hypothesis"),
                    evidence_refs=[],
                    falsification_condition=data.get("falsification_condition", "test_failure"),
                    lifecycle_state="nominal"
                )
                return belief
            except Exception as e:
                self.logger.warning(f"Failed to parse YAML BeliefCommit: {e}")
                
        # Heuristic fallback if all fails
        identity = BeliefIdentity(
            target_object="workspace",
            causal_role="bug_localization",
            supported_action_fingerprint="heuristic_fingerprint"
        )
        return BeliefCommit(
            identity=identity,
            claim="Heuristic fallback hypothesis",
            evidence_refs=[],
            falsification_condition="test_failure",
            lifecycle_state="nominal"
        )
