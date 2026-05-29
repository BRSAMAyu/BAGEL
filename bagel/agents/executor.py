from __future__ import annotations

import difflib
from pathlib import Path
from typing import TYPE_CHECKING

from bagel.schemas.action import ActionProposal
from bagel.schemas.belief import BeliefCommit, BeliefIdentity
from bagel.schemas.feedback import FeedbackNode
from bagel.schemas.intervention import ProxyInterventionContract
from bagel.schemas.task import CodingTask

if TYPE_CHECKING:
    from bagel.graph.fig_store import FIGStore
    from bagel.repo.static_analysis import StaticAnalyzer


class DeterministicExecutor:
    """Rule-based executor used for reproducible local experiments.

    It is deliberately simple: the model-facing contract is represented by the
    same schemas, while this fallback lets the BAGEL loop be tested without API
    credentials.
    """

    def propose_initial_belief(self, task: CodingTask, fig: FIGStore | None = None) -> BeliefCommit:
        """Propose initial belief, optionally grounded in existing FIG state.

        If a FIG graph is provided, reads active beliefs to avoid duplicating
        existing claims.  The primary belief is an *explicit_driver*; the
        executor also produces accompanying *assumed_context* and
        *speculative_hypothesis* beliefs that are returned as the driver.
        """
        target = task.target_symbol or (task.target_files[0] if task.target_files else "repository behavior")
        claim = self._claim_from_task(task)

        # Avoid duplicating claims already present in the FIG.
        if fig is not None:
            for b in fig.active_beliefs():
                if b.claim == claim and b.responsibility == "explicit_driver":
                    claim = f"{claim} (revised)"

        return BeliefCommit(
            identity=BeliefIdentity(
                target_object=target,
                causal_role="bug_localization_hypothesis",
                supported_action_fingerprint=f"inspect and repair {target}",
                fingerprint_status="provisional",
                fingerprint_source="intent",
            ),
            claim=claim,
            evidence_refs=[task.task_id],
            supported_actions=[],
            falsification_condition="If targeted shape/dtype/API probes pass while the original failing test still fails, downgrade this belief.",
            valid_while=["target function and test contract unchanged"],
            risk_level="medium",
            belief_type="shape_invariant" if "shape" in task.description.lower() or "broadcast" in task.description.lower() else "bug_localization",
            responsibility="explicit_driver",
        )

    def propose_context_beliefs(self, task: CodingTask) -> list[BeliefCommit]:
        """Generate assumed-context and speculative-hypothesis beliefs.

        These are background assumptions and exploratory hypotheses that
        accompany the primary explicit-driver belief produced by
        :meth:`propose_initial_belief`.
        """
        beliefs: list[BeliefCommit] = []

        # Assumed context: language runtime availability.
        beliefs.append(BeliefCommit(
            identity=BeliefIdentity(
                target_object="runtime_environment",
                causal_role="environment_prerequisite",
                supported_action_fingerprint="assume Python 3.11+ stdlib available",
                fingerprint_status="provisional",
                fingerprint_source="intent",
            ),
            claim="Python 3.11+ standard library is available in the execution environment.",
            evidence_refs=[task.task_id],
            supported_actions=[],
            falsification_condition="A syntax or import error is raised for Python 3.11+ features during test execution.",
            valid_while=["execution environment unchanged"],
            risk_level="low",
            belief_type="environment_assumption",
            responsibility="assumed_context",
        ))

        # Assumed context: key dependency availability.
        text_lower = task.description.lower()
        if any(kw in text_lower for kw in ("numpy", "array", "tensor", "dtype", "shape")):
            beliefs.append(BeliefCommit(
                identity=BeliefIdentity(
                    target_object="numpy",
                    causal_role="dependency_prerequisite",
                    supported_action_fingerprint="assume numpy is importable",
                    fingerprint_status="provisional",
                    fingerprint_source="intent",
                ),
                claim="numpy is available and importable in the execution environment.",
                evidence_refs=[task.task_id],
                supported_actions=[],
                falsification_condition="ImportError or ModuleNotFoundError when importing numpy.",
                valid_while=["dependency configuration unchanged"],
                risk_level="low",
                belief_type="dependency_assumption",
                responsibility="assumed_context",
            ))

        # Speculative hypothesis: the root cause may be a shape/broadcast issue.
        if "broadcast" in text_lower or "shape" in text_lower:
            beliefs.append(BeliefCommit(
                identity=BeliefIdentity(
                    target_object=task.target_symbol or "broadcast_logic",
                    causal_role="speculative_root_cause",
                    supported_action_fingerprint="probe broadcast semantics",
                    fingerprint_status="provisional",
                    fingerprint_source="intent",
                ),
                claim="The root cause may involve implicit broadcasting rules that differ from the developer's mental model.",
                evidence_refs=[task.task_id],
                supported_actions=[],
                falsification_condition="If broadcast/shape-specific probes pass, this hypothesis is falsified.",
                valid_while=["broadcast-related code unchanged"],
                risk_level="low",
                belief_type="causal_hypothesis",
                responsibility="speculative_hypothesis",
            ))

        return beliefs

    def propose_test_action(self, task: CodingTask, belief_id: str) -> ActionProposal:
        return ActionProposal(
            action_type="test_run",
            intent="Run the task's executable feedback before editing.",
            supported_by_beliefs=[belief_id],
            expected_effect="Expose the current failing behavior as raw environment feedback.",
            risk="low",
            command=task.test_command,
        )

    def propose_repair_action(
        self,
        task: CodingTask,
        workspace: Path,
        belief: BeliefCommit,
        feedback: FeedbackNode,
        fig: FIGStore | None = None,
        intervention_contract: ProxyInterventionContract | None = None,
    ) -> ActionProposal:
        """Propose a repair action grounded in the given belief.

        If the belief is a *speculative_hypothesis*, the resulting action is
        marked low risk.  If it is an *explicit_driver*, higher validation is
        required via ``required_checks``.
        """
        patch = self._repair_patch(task, workspace)
        risk: str = "medium"
        if belief.responsibility == "speculative_hypothesis":
            risk = "low"
        return ActionProposal(
            action_type="code_edit",
            intent=f"Apply a local repair for {belief.identity.target_object}.",
            supported_by_beliefs=[belief.belief_id],
            expected_effect="The original failing test and BAGEL probe should pass.",
            required_checks=[task.test_command] if belief.responsibility == "explicit_driver" else [],
            risk=risk,
            target_files=task.target_files,
            patch=patch,
        )

    def _claim_from_task(self, task: CodingTask) -> str:
        text = task.description.lower()
        if "broadcast" in text:
            return "The failure is likely caused by incorrect singleton broadcasting behavior in the target function."
        if "dtype" in text:
            return "The failure is likely caused by an unstated dtype invariant in the target code."
        return "The failure is likely caused by a local implementation invariant that can be falsified by executable tests."

    def _repair_patch(self, task: CodingTask, workspace: Path) -> str:
        if task.metadata.get("repair_patch"):
            return str(task.metadata["repair_patch"])
        for rel in task.target_files:
            path = workspace / rel
            if path.exists() and path.suffix == ".py":
                patch = self._broadcast_patch(path, rel)
                if patch:
                    return patch
        raise RuntimeError("deterministic executor could not synthesize a repair patch")

    def _broadcast_patch(self, path: Path, rel: str) -> str | None:
        original = path.read_text(encoding="utf-8").splitlines(keepends=True)
        text = "".join(original)
        if "zip(a, b)" not in text:
            return None
        replacement = """def add_broadcast(a, b):
    \"\"\"Elementwise addition with minimal Python-list broadcasting.

    Supports equal lengths and singleton expansion on either side.
    \"\"\"
    if len(a) == len(b):
        return [x + y for x, y in zip(a, b)]
    if len(a) == 1:
        return [a[0] + y for y in b]
    if len(b) == 1:
        return [x + b[0] for x in a]
    raise ValueError(f\"cannot broadcast lengths {len(a)} and {len(b)}\")
"""
        updated_text = text
        start = text.find("def add_broadcast")
        if start >= 0:
            next_def = text.find("\ndef ", start + 1)
            end = len(text) if next_def < 0 else next_def + 1
            updated_text = text[:start] + replacement + text[end:]
        else:
            updated_text = text.replace("return [x + y for x, y in zip(a, b)]", replacement)
        updated = updated_text.splitlines(keepends=True)
        return "".join(difflib.unified_diff(original, updated, fromfile=f"a/{rel}", tofile=f"b/{rel}"))


# ---------------------------------------------------------------------------
# Standalone utility functions
# ---------------------------------------------------------------------------


def backfill_belief_identity(
    belief: BeliefCommit,
    action: ActionProposal,
    analyzer: StaticAnalyzer,
    workspace: Path | None = None,
) -> tuple[BeliefCommit, bool]:
    """Backfill belief identity from a materialized action.

    Upgrades a *provisional* fingerprint to *confirmed* or *mismatch* by
    inspecting the actual action that was executed.  Returns a tuple of
    ``(updated_belief, is_mismatch)``.
    """
    # Determine the real fingerprint from the action.
    real_fingerprint: str | None = None
    if action.materialized_fingerprint:
        real_fingerprint = action.materialized_fingerprint
    elif action.target_files and workspace is not None:
        real_fingerprint = analyzer.materialize_action_fingerprint(
            workspace, action.target_files, patch=action.patch,
        )

    if not real_fingerprint:
        return belief, False

    # Only upgrade beliefs that are still in provisional state.
    if belief.identity.fingerprint_status != "provisional":
        return belief, False

    # Simple keyword-overlap heuristic to detect mismatches.
    is_mismatch = False
    intent_keywords = {
        token
        for token in belief.identity.supported_action_fingerprint.lower().split()
        if len(token) > 2
    }
    real_keywords = {
        token
        for token in real_fingerprint.lower().replace("::", " ").replace("_", " ").split()
        if len(token) > 2
    }
    if intent_keywords and real_keywords and len(intent_keywords) > 2:
        overlap = intent_keywords & real_keywords
        if not overlap:
            is_mismatch = True

    new_status: str = "mismatch" if is_mismatch else "confirmed"
    updated_identity = belief.identity.model_copy(update={
        "supported_action_fingerprint": real_fingerprint,
        "fingerprint_status": new_status,
        "fingerprint_source": "ast",
    })
    updated_belief = belief.model_copy(update={"identity": updated_identity})
    return updated_belief, is_mismatch


def validate_action_belief_link(action: ActionProposal, belief: BeliefCommit) -> bool:
    """Validate that a high-impact action references a belief.

    High-impact actions (``code_edit``, ``shell_command``) must list the given
    belief in ``supported_by_beliefs``.  Returns ``True`` when the link is
    valid or when the action is not high-impact.
    """
    if action.action_type in ("code_edit", "shell_command"):
        if not action.supported_by_beliefs:
            return False
        if belief.belief_id not in action.supported_by_beliefs:
            return False
    return True


def project_fig_slice_for_executor(
    fig: FIGStore,
    max_beliefs: int = 15,
    max_actions: int = 10,
    max_feedbacks: int = 5,
) -> str:
    """Project a context-window-friendly summary of the FIG for the executor.

    Priority order (from supplementary doc):
    1. Currently challenged beliefs
    2. Beliefs supporting pending actions
    3. Last 3 active feedback nodes
    4. Current attribution cycle candidates (attributed beliefs)
    5. Last 5 action nodes
    6. Active beliefs by recency / fault relevance (top-k)
    7. Survived beliefs (compressed summary)
    """
    summary_parts: list[str] = []
    belief_count = 0
    action_count = 0
    feedback_count = 0

    all_beliefs = fig.active_beliefs()
    all_actions = fig.actions()

    # Priority 1: Challenged beliefs.
    challenged = [b for b in all_beliefs if b.lifecycle_state in {"challenged", "noise_disturbance"}]
    if challenged:
        summary_parts.append("CHALLENGED BELIEFS:")
        for b in challenged[:5]:
            summary_parts.append(f"  {b.belief_id}: {b.claim}")
            belief_count += 1

    # Priority 2: Beliefs supporting pending actions.
    pending_action_ids = {a.action_id for a in all_actions if a.status == "proposed"}
    if pending_action_ids:
        supporting: list[BeliefCommit] = []
        for b in all_beliefs:
            if belief_count >= max_beliefs:
                break
            downstream = fig.downstream_actions(b.belief_id)
            if any(a.action_id in pending_action_ids for a in downstream):
                supporting.append(b)
        if supporting:
            summary_parts.append("\nBELIEFS SUPPORTING PENDING ACTIONS:")
            for b in supporting[:5]:
                summary_parts.append(f"  {b.belief_id}: {b.claim} (status: {b.lifecycle_state})")
                belief_count += 1

    # Priority 3: Last active feedback nodes.
    feedback_nodes: list[FeedbackNode] = []
    from bagel.schemas.feedback import FeedbackNode as _FB
    from pydantic import TypeAdapter
    _fb_adapter = TypeAdapter(_FB)
    for _, data in fig.graph.nodes(data=True):
        if data.get("node_type") == "feedback":
            feedback_nodes.append(_fb_adapter.validate_python(data["payload"]))
    if feedback_nodes:
        recent = sorted(feedback_nodes, key=lambda f: f.feedback_id, reverse=True)[:3]
        summary_parts.append("\nRECENT FEEDBACK:")
        for fb in recent:
            if feedback_count >= max_feedbacks:
                break
            summary_parts.append(f"  {fb.feedback_id}: {fb.source}={fb.result} - {fb.observed_summary}")
            feedback_count += 1

    # Priority 4: Attribution cycle candidates (attributed beliefs).
    attributed = [b for b in all_beliefs if b.lifecycle_state in {"attributed", "revised"}]
    if attributed and belief_count < max_beliefs:
        summary_parts.append("\nATTRIBUTION CANDIDATES:")
        for b in attributed[:5]:
            if belief_count >= max_beliefs:
                break
            summary_parts.append(f"  {b.belief_id}: {b.claim}")
            belief_count += 1

    # Priority 5: Last 5 action nodes.
    if all_actions and action_count < max_actions:
        summary_parts.append("\nRECENT ACTIONS:")
        for a in reversed(all_actions[-5:]):
            if action_count >= max_actions:
                break
            summary_parts.append(f"  {a.action_id}: {a.action_type} - {a.intent} (status: {a.status})")
            action_count += 1

    # Priority 6: Active beliefs by fault_score / top-k.
    remaining_beliefs = [b for b in all_beliefs if b not in challenged and b not in attributed]
    if remaining_beliefs and belief_count < max_beliefs:
        summary_parts.append("\nOTHER ACTIVE BELIEFS:")
        for b in remaining_beliefs:
            if belief_count >= max_beliefs:
                break
            summary_parts.append(f"  {b.belief_id}: {b.claim} (type: {b.belief_type})")
            belief_count += 1

    # Priority 7: Survived beliefs (compressed summary).
    survived = [b for b in all_beliefs if b.lifecycle_state == "survived"]
    if survived:
        summary_parts.append(f"\nSURVIVED BELIEFS: {len(survived)} beliefs survived challenges.")

    # Total counts.
    total_beliefs = sum(1 for _, d in fig.graph.nodes(data=True) if d.get("node_type") == "belief")
    total_actions = sum(1 for _, d in fig.graph.nodes(data=True) if d.get("node_type") == "action")
    summary_parts.append(
        f"\n[This is a projected slice. Full FIG has {total_beliefs} beliefs, {total_actions} actions.]"
    )

    return "\n".join(summary_parts)
