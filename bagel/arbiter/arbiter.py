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
        for belief_id in matrix.candidate_beliefs:
            contradiction = max(
                (
                    c.weight
                    for c in matrix.cells
                    if c.belief_id == belief_id and c.value == 1 and c.signal_role == "core_contradiction"
                ),
                default=0.0,
            )
            survival = sum(c.weight for c in matrix.cells if c.belief_id == belief_id and c.value == -1 and c.signal_role == "survival")
            weak_support = sum(
                c.weight
                for c in matrix.cells
                if c.belief_id == belief_id and c.value == 1 and c.signal_role not in {"core_contradiction", "noise"}
            )
            relevant_density = sum(c.weight for c in matrix.cells if c.belief_id == belief_id and c.value != 0)
            density_bonus = self.config.alpha_survival * relevant_density / (1e-6 + survival if survival > 0 else 1.0)
            scores[belief_id] = contradiction + weak_support + density_bonus - self.config.alpha_survival * survival
            conflicts[belief_id] = compute_auditor_conflict(matrix, belief_id)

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

        ranked = sorted(scores.items(), key=lambda item: item[1], reverse=True)
        probs = softmax([score for _, score in ranked], self.config.temperature)

        # Use decoupled empirical entropy (from raw evidence distribution),
        # NOT from post-max-activation softmax.  This prevents entropy collapse
        # when a single strong contradiction dominates.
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

        if top_score < self.config.theta_low:
            decision = "request_probe"
            targets = [top_id]
        elif entropy > self.config.entropy_threshold and len(ranked) > 1:
            decision = "trigger_heterogeneous_audit"
            targets = [belief_id for belief_id, _ in ranked[:2]]
        elif top_score >= self.config.theta_high:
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
