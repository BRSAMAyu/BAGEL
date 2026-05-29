from __future__ import annotations

from pydantic import Field
import networkx as nx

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
    max_downstream_coupling_score: float = 0.0
    impact_raw: float = 0.0
    criticality: float = 0.0
    irreversibility: float = 0.0
    blast_radius: float = 0.0
    verification_quality: float = 0.0
    verification_adjustment: float = 1.0
    critical_uncovered: float = 0.0
    residual_cascade_risk: float = 0.0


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
        is_safe = all(self._is_breakdown_safe(item) for item in breakdowns)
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
        
        couplings = [self._coupling_score(belief_id, action.action_id, graph) for action in affected]
        avg_coupling = sum(couplings) / len(couplings) if couplings else 0.0
        max_coupling = max(couplings) if couplings else 0.0
        
        verified = 0
        for action in affected:
            successors = list(graph.graph.successors(action.action_id))
            if any(graph.graph.nodes[node].get("node_type") == "feedback" and graph.graph.nodes[node].get("status") == "passed" for node in successors):
                verified += 1
        verification_coverage = verified / max(1, len(affected))
        
        # Concrete engineering definitions for ImpactSeverity components
        criticality = 0.2
        irreversibility = 0.1
        blast_radius = 0.0
        for action in affected:
            payload = graph.graph.nodes[action.action_id].get("payload", {})
            target_object = str(payload.get("target_object", "")).lower()
            if any(token in target_object for token in ("db", "schema", "api", "auth", "config")):
                criticality = max(criticality, 1.0)
            elif target_object:
                criticality = max(criticality, 0.5)
            
            cmd = str(payload.get("command", "")).lower()
            if any(token in cmd for token in ("deploy", "curl", "http", "wget", "rm", "push")):
                irreversibility = max(irreversibility, 1.0)
                
            if action.action_id in graph.graph:
                deg = graph.graph.out_degree(action.action_id)
                blast_radius = max(blast_radius, min(1.0, deg / 10.0))
                
        impact_raw = max(affected_ratio, criticality, irreversibility, blast_radius)
        
        # Risk using max_coupling to prevent arithmetic dilution
        risk = impact_raw * max_coupling * (1.0 - verification_coverage)
        verification_quality = self._verification_quality(affected, graph)
        verification_adjustment = (1.0 - verification_coverage * verification_quality) ** self.config.residual_risk_nu
        critical_uncovered = 1.0 if criticality >= 1.0 and verification_coverage < 1.0 else 0.0
        residual_risk = min(
            1.0,
            impact_raw * max_coupling * verification_adjustment
            + self.config.critical_uncovered_lambda * critical_uncovered,
        )
        return CascadeRiskBreakdown(
            belief_id=belief_id,
            affected_actions=affected_ids,
            total_actions=len(actions),
            affected_ratio=affected_ratio,
            avg_downstream_coupling_score=avg_coupling,
            independent_verification_coverage=verification_coverage,
            cascade_risk=risk,
            max_downstream_coupling_score=max_coupling,
            impact_raw=impact_raw,
            criticality=criticality,
            irreversibility=irreversibility,
            blast_radius=blast_radius,
            verification_quality=verification_quality,
            verification_adjustment=verification_adjustment,
            critical_uncovered=critical_uncovered,
            residual_cascade_risk=residual_risk,
        )

    def _coupling_score(self, belief_id: str, action_id: str, graph: FIGStore) -> float:
        if action_id not in graph.graph:
            return 0.0
        payload = graph.graph.nodes[action_id].get("payload", {})
        if belief_id in payload.get("supported_by_beliefs", []):
            return 1.0

        for predecessor in graph.graph.predecessors(action_id):
            pred_data = graph.graph.nodes[predecessor]
            if pred_data.get("node_type") == "action":
                pred_payload = pred_data.get("payload", {})
                if belief_id in pred_payload.get("supported_by_beliefs", []):
                    return 0.7

        if belief_id in graph.graph and nx.has_path(graph.graph, belief_id, action_id):
            return 0.5

        target_files = set(payload.get("target_files", []))
        if target_files:
            for other_action in graph.downstream_actions(belief_id):
                other_payload = other_action.model_dump(mode="json")
                if set(other_payload.get("target_files", [])) & target_files:
                    return 0.3
        return 0.0

    def _verification_quality(self, affected: list, graph: FIGStore) -> float:
        if not affected:
            return 1.0
        qualities = []
        for action in affected:
            action_quality = 0.0
            for node in graph.graph.successors(action.action_id):
                data = graph.graph.nodes[node]
                if data.get("node_type") != "feedback":
                    continue
                payload = data.get("payload", {})
                if payload.get("status") == "passed" or payload.get("result") == "passed":
                    signal_quality = payload.get("signal_quality", "valid_signal")
                    action_quality = max(action_quality, 1.0 if signal_quality == "valid_signal" else self.config.verification_quality_default)
            qualities.append(action_quality)
        if not qualities:
            return 0.0
        return sum(qualities) / len(qualities)

    def _is_breakdown_safe(self, item: CascadeRiskBreakdown) -> bool:
        residual_threshold = getattr(self.config, "residual_risk_threshold", self.config.cascade_risk_threshold)
        return (
            item.residual_cascade_risk <= residual_threshold
            and item.cascade_risk <= max(self.config.cascade_risk_threshold, residual_threshold)
            and len(item.affected_actions) <= self.config.max_topological_impact
        )
