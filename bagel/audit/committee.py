"""Heterogeneous Audit Committee for BAGEL.

Manages primary and adversarial auditors with conditional triggering
based on the theory document (Section 13.3) trigger conditions:
  - Attribution entropy is high
  - Same failure repeats
  - Hub belief is challenged
  - Before high-impact final delivery
  - Single-auditor evidence conflict
"""

from __future__ import annotations

from typing import Any, Optional


class AuditCommittee:
    """Manages primary and adversarial auditors with conditional triggering.

    Usage::

        committee = AuditCommittee(
            primary_auditor=PrimaryAuditor(),
            adversarial_auditor=AdversarialAuditor(),
            config=bagel_config,
        )
        result = committee.run_audit(shadow, feedback, graph, entropy=1.5)
    """

    def __init__(
        self,
        primary_auditor: Any,
        adversarial_auditor: Any,
        config: Any = None,
    ) -> None:
        self.primary = primary_auditor
        self.adversarial = adversarial_auditor
        self.config = config
        self._failure_history: dict[str, int] = {}  # feedback_id -> repeat count

    # ------------------------------------------------------------------
    # Trigger logic
    # ------------------------------------------------------------------

    def should_trigger_adversarial(
        self,
        entropy: float,
        feedback_id: str,
        hub_belief_challenged: bool,
        is_final_delivery: bool,
        single_auditor_conflict: float,
    ) -> bool:
        """Determine if adversarial audit should be triggered.

        Returns True if *any* of the five trigger conditions is met.
        """
        conditions: list[bool] = []

        # 1. High attribution entropy
        threshold = self._entropy_threshold()
        conditions.append(entropy > threshold)

        # 2. Same failure repeats (same feedback_id seen before)
        self._failure_history[feedback_id] = (
            self._failure_history.get(feedback_id, 0) + 1
        )
        conditions.append(self._failure_history[feedback_id] >= 2)

        # 3. Hub belief challenged
        conditions.append(hub_belief_challenged)

        # 4. High-impact final delivery
        conditions.append(is_final_delivery)

        # 5. Single-auditor evidence conflict exceeds tau
        tau = self._tau_conflict()
        conditions.append(single_auditor_conflict > tau)

        return any(conditions)

    # ------------------------------------------------------------------
    # Audit execution
    # ------------------------------------------------------------------

    def _apply_omitted_audit_filter(self, shadow_graph: Any) -> None:
        if self.config is not None:
            static_analysis = getattr(self.config, "static_analysis", None)
            if static_analysis is not None and not getattr(static_analysis, "omitted_audit_enabled", True):
                if shadow_graph is not None and hasattr(shadow_graph, "necessity_candidates"):
                    shadow_graph.necessity_candidates = []

    def run_audit(
        self,
        shadow_graph: Any,
        feedback: Any,
        graph: Any,
        entropy: float = 0.0,
        feedback_id: str = "",
        hub_belief_challenged: bool = False,
        is_final_delivery: bool = False,
        single_auditor_conflict: float = 0.0,
    ) -> dict[str, Any]:
        """Run the appropriate audit based on trigger conditions.

        This is the main entry point. It always runs the primary auditor,
        and conditionally triggers the adversarial auditor.

        Returns a dict with keys:
          - "primary": primary audit result dict
          - "adversarial": adversarial result (AdversarialAuditorResult or None)
          - "triggered_adversarial": bool
        """
        self._apply_omitted_audit_filter(shadow_graph)
        # Resolve feedback_id for repeat tracking
        fid = feedback_id
        if not fid and feedback is not None and hasattr(feedback, "feedback_id"):
            fid = feedback.feedback_id

        should_trigger = self.should_trigger_adversarial(
            entropy=entropy,
            feedback_id=fid,
            hub_belief_challenged=hub_belief_challenged,
            is_final_delivery=is_final_delivery,
            single_auditor_conflict=single_auditor_conflict,
        )

        if should_trigger:
            return self.run_heterogeneous_audit(shadow_graph, feedback, graph)
        return self.run_primary_only(shadow_graph, feedback, graph)

    def run_heterogeneous_audit(
        self,
        shadow_graph: Any,
        feedback: Any,
        graph: Any,
    ) -> dict[str, Any]:
        """Run both primary and adversarial audit.

        The adversarial auditor receives the primary's candidate faulty beliefs
        and evidence cells so it can specifically challenge them.
        """
        self._apply_omitted_audit_filter(shadow_graph)
        # Primary audit
        primary_result = self.primary.audit(shadow_graph)

        # Extract primary results for adversarial input
        primary_cells_raw = getattr(primary_result, "evidence_cells", [])
        if isinstance(primary_cells_raw, list) and primary_cells_raw:
            # Could be dicts or EvidenceCell objects
            primary_cells = _coerce_cells(primary_cells_raw)
        else:
            primary_cells = []

        primary_candidates = _coerce_candidates(primary_result)

        # Adversarial audit
        adversarial_result = self.adversarial.challenge_attribution(
            shadow_graph=shadow_graph,
            primary_candidate_faulty=primary_candidates,
            primary_evidence_cells=primary_cells,
            feedback=feedback,
            graph=graph,
        )

        return {
            "primary": primary_result,
            "adversarial": adversarial_result,
            "triggered_adversarial": True,
        }

    def run_primary_only(
        self,
        shadow_graph: Any,
        feedback: Any,
        graph: Any,
    ) -> dict[str, Any]:
        """Run only primary audit (adversarial not triggered)."""
        self._apply_omitted_audit_filter(shadow_graph)
        result = self.primary.audit(shadow_graph)
        return {
            "primary": result,
            "adversarial": None,
            "triggered_adversarial": False,
        }

    # ------------------------------------------------------------------
    # Config helpers
    # ------------------------------------------------------------------

    def _entropy_threshold(self) -> float:
        if self.config is not None:
            if hasattr(self.config, "arbiter"):
                return getattr(self.config.arbiter, "entropy_threshold", 1.0)
            return getattr(self.config, "entropy_threshold", 1.0)
        return 1.0

    def _tau_conflict(self) -> float:
        if self.config is not None:
            if hasattr(self.config, "arbiter"):
                return getattr(self.config.arbiter, "tau_conflict", 1.5)
            return getattr(self.config, "tau_conflict", 1.5)
        return 1.5


# ------------------------------------------------------------------
# Private coercion helpers
# ------------------------------------------------------------------


def _coerce_cells(raw_cells: list) -> list:
    """Convert raw evidence cell data (dicts) to EvidenceCell objects."""
    from bagel.schemas.evidence import EvidenceCell

    cells: list[EvidenceCell] = []
    for raw in raw_cells:
        if isinstance(raw, EvidenceCell):
            cells.append(raw)
        elif isinstance(raw, dict):
            try:
                cells.append(EvidenceCell.model_validate(raw))
            except Exception:
                pass
    return cells


def _coerce_candidates(primary_result: Any) -> list[str]:
    """Extract candidate faulty belief IDs from the primary audit result."""
    if isinstance(primary_result, dict):
        return list(primary_result.get("candidate_faulty_beliefs", []))
    if hasattr(primary_result, "candidate_faulty_beliefs"):
        return list(primary_result.candidate_faulty_beliefs)
    return []
