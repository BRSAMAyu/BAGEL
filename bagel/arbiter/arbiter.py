from __future__ import annotations

import math

from bagel.arbiter.evidence_matrix import EvidenceMatrixBuilder
from bagel.config.loader import ArbiterConfig
from bagel.graph.fig_store import FIGStore
from bagel.schemas.decision import ArbiterDecision
from bagel.schemas.evidence import EvidenceMatrix


class Arbiter:
    def __init__(self, config: ArbiterConfig | None = None) -> None:
        self.config = config or ArbiterConfig()
        self._matrix_builder = EvidenceMatrixBuilder()
        self._last_entropy: float = 0.0

    def decide(self, matrix: EvidenceMatrix, graph: FIGStore) -> ArbiterDecision:
        scores: dict[str, float] = {}
        conflicts: dict[str, float] = {}
        hard_contradictions: dict[str, float] = {}
        aggregate_evidence: dict[str, float] = {}
        
        for belief_id in matrix.candidate_beliefs:
            contradiction = _hard_contradiction(matrix, belief_id, self.config.theta_fidelity if hasattr(self.config, "theta_fidelity") else 0.6)
            aggregate = _aggregate_soft_evidence(matrix, belief_id)
            shift = max(0.0, min(1.0, matrix.shift_scores.get(belief_id, 0.0)))
            improve = max(-1.0, min(1.0, matrix.improve_scores.get(belief_id, 0.0)))
            bridge = max(0.0, min(1.0, matrix.bridge_scores.get(belief_id, 0.0)))
            diversity = max(0.0, min(1.0, matrix.evidence_diversity.get(belief_id, 0.0)))
            soft_score = max(
                0.0,
                min(
                    1.0,
                    self.config.lambda_aggregate * aggregate
                    + self.config.lambda_shift * max(shift, improve)
                    + self.config.lambda_bridge * bridge
                    + self.config.lambda_diversity * diversity,
                ),
            )
            gate = _threshold_gate(contradiction, self.config.threshold_gate_low, self.config.threshold_gate_high)
            scores[belief_id] = max(0.0, min(1.0, gate * contradiction + (1.0 - gate) * soft_score))
            conflicts[belief_id] = compute_auditor_conflict(matrix, belief_id)
            hard_contradictions[belief_id] = contradiction
            aggregate_evidence[belief_id] = aggregate

        if not scores:
            return ArbiterDecision(
                ranked_beliefs=[],
                entropy=0.0,
                decision="stop_failure",
                target_beliefs=[],
                basis_signals=matrix.signals,
                scores=scores,
                conflicts=conflicts,
            )

        # Stage 1: Causal Attribution Filtering (v2.1 threshold gate)
        attribution_candidates = [
            b for b in matrix.candidate_beliefs
            if hard_contradictions[b] >= self.config.threshold_gate_low or scores[b] >= self.config.theta_attribution
        ]
        
        ranked = sorted(
            scores.items(),
            key=lambda item: (
                hard_contradictions[item[0]],
                item[1],
                aggregate_evidence[item[0]],
            ),
            reverse=True
        )
        probs = softmax([score for _, score in ranked], self.config.temperature)

        # Use decoupled empirical entropy (from raw evidence distribution)
        entropy = self._matrix_builder.compute_empirical_entropy(matrix)
        self._last_entropy = entropy

        ranked_payload = [
            {"belief_id": belief_id, "score": score, "probability": probs[idx]}
            for idx, (belief_id, score) in enumerate(ranked)
        ]
        max_conflict = max(conflicts.values(), default=0.0)
        top_id, top_score = ranked[0]

        if max_conflict > self.config.tau_conflict:
            return self._request_tie_breaker_probe(conflicts, matrix, ranked_payload, scores)

        # Stage 2: Decision Pipeline Routing based on gated candidates
        if top_id not in attribution_candidates or top_score < self.config.theta_attribution:
            decision = "request_probe"
            targets = [top_id]
        elif entropy > self.config.entropy_threshold and len(ranked) > 1:
            decision = "trigger_heterogeneous_audit"
            targets = [belief_id for belief_id, _ in ranked[:2]]
        elif top_score >= self.config.threshold_gate_high or hard_contradictions[top_id] >= self.config.threshold_gate_high:
            decision = "revise_belief"
            targets = [top_id]
        else:
            decision = "broader_retry"
            targets = [top_id]

        return ArbiterDecision(
            ranked_beliefs=ranked_payload,
            entropy=entropy,
            decision=decision,
            target_beliefs=targets,
            basis_signals=matrix.signals,
            safe_revision_required=(decision == "revise_belief"),
            scores=scores,
            conflicts=conflicts,
        )

    def _request_tie_breaker_probe(
        self,
        conflicts: dict[str, float],
        matrix: EvidenceMatrix,
        ranked_payload: list[dict],
        scores: dict[str, float],
    ) -> ArbiterDecision:
        """Generate a tie-breaker probe decision when auditor conflict is high.

        Tie-breaker probe targets the specific invariant where two auditors
        disagree, using the decoupled empirical entropy rather than
        post-softmax entropy so that a single dominant contradiction does not
        mask genuine disagreement.
        """
        from bagel.core.ids import new_decision_id

        target_belief = max(conflicts, key=conflicts.get)  # type: ignore[arg-type]

        return ArbiterDecision(
            decision_id=new_decision_id(),
            decision="request_probe",
            target_beliefs=[target_belief],
            entropy=self._last_entropy,
            ranked_beliefs=ranked_payload,
            basis_signals=matrix.signals,
            safe_revision_required=False,
            scores=scores,
            conflicts=conflicts,
        )


def compute_auditor_conflict(matrix: EvidenceMatrix, belief_id: str) -> float:
    by_auditor: dict[str, float] = {}
    for cell in matrix.cells:
        if cell.belief_id != belief_id or not cell.auditor_id:
            continue
        by_auditor[cell.auditor_id] = by_auditor.get(cell.auditor_id, 0.0) + cell.value * cell.weight
    auditors = list(by_auditor)
    conflict = 0.0
    for i, left in enumerate(auditors):
        for right in auditors[i + 1 :]:
            conflict += abs(by_auditor[left] - by_auditor[right])
    return conflict


def _hard_contradiction(matrix: EvidenceMatrix, belief_id: str, theta_fidelity: float) -> float:
    eligible = []
    for cell in matrix.cells:
        if cell.belief_id != belief_id or cell.value != 1:
            continue
        if cell.evidence_subtype == "relevance_only" and cell.signal_role != "core_contradiction":
            continue
        if cell.evidence_subtype not in {"claim_falsifying", "relevance_only"}:
            continue
        if cell.signal_role not in {"core_contradiction", "tie_breaker"}:
            continue
        if cell.fidelity_proxy < theta_fidelity or cell.cascade_suspected:
            continue
        eligible.append(cell.weight * max(0.0, min(1.0, cell.relevance)))
    return max(eligible, default=0.0)


def _aggregate_soft_evidence(matrix: EvidenceMatrix, belief_id: str) -> float:
    raw = 0.0
    for cell in matrix.cells:
        if cell.belief_id != belief_id:
            continue
        relevance = max(0.0, min(1.0, cell.relevance))
        if cell.evidence_subtype == "relevance_only" and cell.signal_role != "core_contradiction":
            continue
        if cell.value == 1:
            subtype_weight = 0.45 if cell.evidence_subtype == "action_effect_falsifying" else 0.25
            if cell.evidence_subtype == "relevance_only" and cell.signal_role == "core_contradiction":
                subtype_weight = 0.35
            if cell.evidence_subtype == "implementation_ambiguous":
                subtype_weight = 0.10
            raw += cell.weight * relevance * subtype_weight
        elif cell.value == -1 and cell.evidence_subtype == "survival_supporting":
            raw -= cell.weight * relevance * 0.35
    return max(0.0, min(1.0, math.tanh(raw)))


def _threshold_gate(value: float, low: float, high: float) -> float:
    if value <= low:
        return 0.0
    if value >= high:
        return 1.0
    return (value - low) / max(1e-6, high - low)


def softmax(scores: list[float], temperature: float) -> list[float]:
    tau = max(temperature, 1e-6)
    max_score = max(scores, default=0.0)
    exp_scores = [math.exp((score - max_score) / tau) for score in scores]
    total = sum(exp_scores) or 1.0
    return [score / total for score in exp_scores]


def shannon_entropy(probs: list[float]) -> float:
    return -sum(p * math.log(p) for p in probs if p > 0)


def empirical_attribution_entropy(matrix: EvidenceMatrix) -> float:
    votes: dict[str, int] = {}
    by_auditor: dict[str, dict[str, float]] = {}
    for cell in matrix.cells:
        auditor = cell.auditor_id or "unknown"
        by_auditor.setdefault(auditor, {})
        by_auditor[auditor][cell.belief_id] = by_auditor[auditor].get(cell.belief_id, 0.0) + cell.value * cell.weight
    for scores in by_auditor.values():
        if not scores:
            continue
        top = max(scores.items(), key=lambda item: item[1])[0]
        votes[top] = votes.get(top, 0) + 1
    if not votes:
        return 0.0
    total = sum(votes.values())
    return shannon_entropy([count / total for count in votes.values()])
