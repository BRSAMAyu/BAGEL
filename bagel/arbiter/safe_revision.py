from __future__ import annotations

from pydantic import Field

from bagel.config.loader import RevisionConfig
from bagel.graph.fig_store import FIGStore
from bagel.schemas.base import StrictBaseModel
from bagel.schemas.decision import ArbiterDecision


class CascadeRiskBreakdown(StrictBaseModel):
    belief_id: str
    affected_actions: list[str]
    total_actions: int
    affected_ratio: float
    avg_downstream_coupling_score: float
    independent_verification_coverage: float
    cascade_risk: float


class SafeRevisionResult(StrictBaseModel):
    status: str
    is_safe: bool
    target_beliefs: list[str]
    breakdowns: list[CascadeRiskBreakdown] = Field(default_factory=list)
    stale_actions: list[str] = Field(default_factory=list)


class SafeRevisionChecker:
    def __init__(self, config: RevisionConfig | None = None) -> None:
        self.config = config or RevisionConfig()

    def check_safe_revision(self, decision: ArbiterDecision, graph: FIGStore) -> SafeRevisionResult:
        if decision.decision not in {"revise_belief", "mark_stale"}:
            return SafeRevisionResult(status="not_applicable", is_safe=True, target_beliefs=decision.target_beliefs)
        breakdowns = [self.cascade_risk(belief_id, graph) for belief_id in decision.target_beliefs]
        is_safe = all(
            item.cascade_risk <= self.config.cascade_risk_threshold and len(item.affected_actions) <= self.config.max_topological_impact
            for item in breakdowns
        )
        stale_actions: list[str] = []
        if is_safe:
            status = "safe_local_revision"
        elif self.config.lazy_stale_marking:
            status = "lazy_stale_marking"
        elif any(item.cascade_risk <= 0.9 for item in breakdowns):
            status = "expanded_revision"
        elif decision.decision == "revise_belief":
            status = "broader_retry"
        else:
            status = "abort"
        if not is_safe and self.config.lazy_stale_marking:
            for belief_id in decision.target_beliefs:
                stale_actions.extend(graph.mark_stale_downstream(belief_id))
        return SafeRevisionResult(status=status, is_safe=is_safe, target_beliefs=decision.target_beliefs, breakdowns=breakdowns, stale_actions=stale_actions)

    def cascade_risk(self, belief_id: str, graph: FIGStore) -> CascadeRiskBreakdown:
        actions = graph.actions()
        affected = graph.downstream_actions(belief_id)
        affected_ids = [action.action_id for action in affected]
        affected_ratio = len(affected) / max(1, len(actions))
        if affected:
            coupling = sum(1.0 if belief_id in action.supported_by_beliefs else 0.5 for action in affected) / len(affected)
        else:
            coupling = 0.0
        verified = 0
        for action in affected:
            successors = list(graph.graph.successors(action.action_id))
            if any(graph.graph.nodes[node].get("node_type") == "feedback" and graph.graph.nodes[node].get("status") == "passed" for node in successors):
                verified += 1
        verification_coverage = verified / max(1, len(affected))
        risk = affected_ratio * coupling * (1 - verification_coverage)
        return CascadeRiskBreakdown(
            belief_id=belief_id,
            affected_actions=affected_ids,
            total_actions=len(actions),
            affected_ratio=affected_ratio,
            avg_downstream_coupling_score=coupling,
            independent_verification_coverage=verification_coverage,
            cascade_risk=risk,
        )
