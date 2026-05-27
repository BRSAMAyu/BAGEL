"""Tests for arbiter: decisions, entropy, multi-auditor merging, conflict, asymmetric aggregation."""
from __future__ import annotations

import math

import pytest

from bagel.arbiter.arbiter import (
    Arbiter,
    compute_auditor_conflict,
    empirical_attribution_entropy,
    softmax,
)
from bagel.arbiter.evidence_matrix import EvidenceMatrixBuilder
from bagel.config.loader import ArbiterConfig
from bagel.graph.fig_store import FIGStore
from bagel.schemas.evidence import EvidenceCell, EvidenceMatrix


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _empty_graph():
    return FIGStore()


def _make_matrix(beliefs, cells, signals=None):
    if signals is None:
        signals = list({c.signal_id for c in cells})
    return EvidenceMatrix(
        candidate_beliefs=beliefs,
        signals=signals,
        cells=cells,
    )


# ---------------------------------------------------------------------------
# Arbiter basic decisions
# ---------------------------------------------------------------------------

class TestArbiterBasicDecisions:
    def test_single_strong_contradiction_triggers_revise(self):
        matrix = _make_matrix(
            beliefs=["b1"],
            cells=[
                EvidenceCell(
                    belief_id="b1",
                    signal_id="s1",
                    value=1,
                    weight=2.0,
                    rationale="strong contradiction",
                    signal_role="core_contradiction",
                ),
            ],
        )
        decision = Arbiter().decide(matrix, _empty_graph())
        assert decision.decision == "revise_belief"
        assert decision.target_beliefs == ["b1"]

    def test_low_score_triggers_request_probe(self):
        """With a very low top score (below theta_low=0.5), request probe."""
        # Only weak survival signals, no contradictions
        matrix = _make_matrix(
            beliefs=["b1"],
            cells=[
                EvidenceCell(
                    belief_id="b1",
                    signal_id="s1",
                    value=-1,
                    weight=0.1,
                    rationale="weak survival",
                    signal_role="survival",
                ),
            ],
        )
        config = ArbiterConfig(theta_low=0.5, theta_high=1.0)
        decision = Arbiter(config).decide(matrix, _empty_graph())
        # Score = contradiction(0) + weak_support(0) + density_bonus - alpha_survival*survival
        # survival=0.1, alpha=0.5, so penalty = 0.05, score is near zero
        assert decision.decision == "request_probe"

    def test_high_conflict_triggers_request_probe(self):
        """High auditor conflict should trigger tie-breaker probe."""
        matrix = _make_matrix(
            beliefs=["b1"],
            cells=[
                EvidenceCell(
                    belief_id="b1",
                    signal_id="s1",
                    value=1,
                    weight=2.0,
                    rationale="auditor 1 says contradict",
                    auditor_id="auditor_A",
                    signal_role="core_contradiction",
                ),
                EvidenceCell(
                    belief_id="b1",
                    signal_id="s2",
                    value=-1,
                    weight=2.0,
                    rationale="auditor 2 says survive",
                    auditor_id="auditor_B",
                    signal_role="survival",
                ),
            ],
        )
        # conflict = |A_sum - B_sum| = |2 - (-2)| = 4 > tau_conflict=1.5
        config = ArbiterConfig(tau_conflict=1.5, theta_low=0.5, theta_high=1.0)
        decision = Arbiter(config).decide(matrix, _empty_graph())
        assert decision.decision == "request_probe"

    def test_high_entropy_triggers_heterogeneous_audit(self):
        """High entropy with multiple beliefs triggers heterogeneous audit."""
        config = ArbiterConfig(
            entropy_threshold=0.5,
            theta_low=0.5,
            theta_high=5.0,  # High threshold to avoid revise_belief
            tau_conflict=100.0,  # High to avoid conflict trigger
        )
        # Two beliefs with equal contradiction counts -> high entropy
        matrix = _make_matrix(
            beliefs=["b1", "b2"],
            cells=[
                EvidenceCell(
                    belief_id="b1",
                    signal_id="s1",
                    value=1,
                    weight=1.0,
                    rationale="contradict b1",
                    signal_role="core_contradiction",
                ),
                EvidenceCell(
                    belief_id="b2",
                    signal_id="s2",
                    value=1,
                    weight=1.0,
                    rationale="contradict b2",
                    signal_role="core_contradiction",
                ),
            ],
        )
        decision = Arbiter(config).decide(matrix, _empty_graph())
        assert decision.decision == "trigger_heterogeneous_audit"
        # Should target top 2 beliefs
        assert len(decision.target_beliefs) == 2

    def test_empty_matrix_stops_failure(self):
        matrix = EvidenceMatrix(
            candidate_beliefs=[],
            signals=[],
            cells=[],
        )
        decision = Arbiter().decide(matrix, _empty_graph())
        assert decision.decision == "stop_failure"


# ---------------------------------------------------------------------------
# Entropy
# ---------------------------------------------------------------------------

class TestEntropy:
    def test_uniform_distribution_high_entropy(self):
        # Two beliefs each with equal contradiction count -> uniform dist -> ln(2)
        matrix = _make_matrix(
            beliefs=["b1", "b2"],
            cells=[
                EvidenceCell(belief_id="b1", signal_id="s1", value=1, weight=1.0, rationale="c", signal_role="core_contradiction"),
                EvidenceCell(belief_id="b2", signal_id="s2", value=1, weight=1.0, rationale="c", signal_role="core_contradiction"),
            ],
        )
        builder = EvidenceMatrixBuilder()
        entropy = builder.compute_empirical_entropy(matrix)
        expected = math.log(2)
        assert abs(entropy - expected) < 1e-9

    def test_single_belief_zero_entropy(self):
        matrix = _make_matrix(
            beliefs=["b1"],
            cells=[
                EvidenceCell(belief_id="b1", signal_id="s1", value=1, weight=1.0, rationale="c", signal_role="core_contradiction"),
            ],
        )
        builder = EvidenceMatrixBuilder()
        entropy = builder.compute_empirical_entropy(matrix)
        assert entropy == 0.0

    def test_no_contradictions_zero_entropy(self):
        matrix = _make_matrix(
            beliefs=["b1"],
            cells=[
                EvidenceCell(belief_id="b1", signal_id="s1", value=-1, weight=1.0, rationale="survival", signal_role="survival"),
            ],
        )
        builder = EvidenceMatrixBuilder()
        entropy = builder.compute_empirical_entropy(matrix)
        assert entropy == 0.0

    def test_empty_matrix_zero_entropy(self):
        matrix = EvidenceMatrix(candidate_beliefs=[], signals=[], cells=[])
        builder = EvidenceMatrixBuilder()
        entropy = builder.compute_empirical_entropy(matrix)
        assert entropy == 0.0


# ---------------------------------------------------------------------------
# Multi-auditor merging
# ---------------------------------------------------------------------------

class TestMultiAuditorMerging:
    def test_cells_weighted_by_credibility(self):
        primary = EvidenceCell(
            belief_id="b1",
            signal_id="s1",
            value=1,
            weight=1.0,
            rationale="primary",
            auditor_id="auditor_A",
        )
        adversarial = EvidenceCell(
            belief_id="b1",
            signal_id="s1",
            value=1,
            weight=1.0,
            rationale="adversarial",
            auditor_id="auditor_B",
        )
        credibility = {"auditor_A": 1.0, "auditor_B": 0.5}
        builder = EvidenceMatrixBuilder()
        merged = builder.merge_multi_auditor_cells([primary], [adversarial], credibility)
        assert len(merged) == 1
        # adversarial with 0.5 weight has adjusted weight 0.5, primary has 1.0
        # Primary should win (higher weight)
        assert merged[0].weight == 1.0
        assert merged[0].auditor_id == "auditor_A"

    def test_deduplication_keeps_highest_weight(self):
        primary = EvidenceCell(
            belief_id="b1",
            signal_id="s1",
            value=1,
            weight=1.0,
            rationale="primary",
            auditor_id="auditor_A",
        )
        adversarial = EvidenceCell(
            belief_id="b1",
            signal_id="s1",
            value=1,
            weight=1.0,
            rationale="adversarial",
            auditor_id="auditor_B",
        )
        # Adversarial has higher credibility, so it should win the dedup
        credibility = {"auditor_A": 0.3, "auditor_B": 1.0}
        builder = EvidenceMatrixBuilder()
        merged = builder.merge_multi_auditor_cells([primary], [adversarial], credibility)
        assert len(merged) == 1
        assert merged[0].auditor_id == "auditor_B"
        assert abs(merged[0].weight - 1.0) < 1e-9

    def test_zero_credibility_drops_cells(self):
        cell = EvidenceCell(
            belief_id="b1",
            signal_id="s1",
            value=1,
            weight=1.0,
            rationale="untrusted",
            auditor_id="auditor_Z",
        )
        credibility = {"auditor_Z": 0.0}
        builder = EvidenceMatrixBuilder()
        merged = builder.merge_multi_auditor_cells([cell], [], credibility)
        assert len(merged) == 0


# ---------------------------------------------------------------------------
# Asymmetric aggregation
# ---------------------------------------------------------------------------

class TestAsymmetricAggregation:
    def test_single_core_contradiction_not_drowned_by_irrelevant(self):
        """A single +1 core_contradiction should not be drowned by many irrelevant signals."""
        cells = [
            EvidenceCell(
                belief_id="b1",
                signal_id="s_core",
                value=1,
                weight=1.0,
                rationale="core contradiction",
                signal_role="core_contradiction",
            ),
        ]
        # Add many irrelevant signals
        for i in range(20):
            cells.append(
                EvidenceCell(
                    belief_id="b1",
                    signal_id=f"s_irrelevant_{i}",
                    value=0,
                    weight=1.0,
                    rationale="irrelevant",
                    signal_role="irrelevant",
                )
            )

        matrix = _make_matrix(beliefs=["b1"], cells=cells)
        decision = Arbiter().decide(matrix, _empty_graph())
        # The contradiction should still trigger revise_belief
        assert decision.decision == "revise_belief"
        assert decision.scores["b1"] > 0


# ---------------------------------------------------------------------------
# Auditor conflict
# ---------------------------------------------------------------------------

class TestAuditorConflict:
    def test_opposing_auditors_produce_positive_conflict(self):
        matrix = _make_matrix(
            beliefs=["b1"],
            cells=[
                EvidenceCell(belief_id="b1", signal_id="s1", value=1, weight=2.0, rationale="A contradicts", auditor_id="aud_A", signal_role="core_contradiction"),
                EvidenceCell(belief_id="b1", signal_id="s2", value=-1, weight=2.0, rationale="B says survive", auditor_id="aud_B", signal_role="survival"),
            ],
        )
        conflict = compute_auditor_conflict(matrix, "b1")
        # aud_A sum = 2.0, aud_B sum = -2.0, conflict = |2 - (-2)| = 4.0
        assert conflict == 4.0

    def test_agreeing_auditors_zero_conflict(self):
        matrix = _make_matrix(
            beliefs=["b1"],
            cells=[
                EvidenceCell(belief_id="b1", signal_id="s1", value=1, weight=1.0, rationale="A contradicts", auditor_id="aud_A", signal_role="core_contradiction"),
                EvidenceCell(belief_id="b1", signal_id="s2", value=1, weight=1.0, rationale="B also contradicts", auditor_id="aud_B", signal_role="core_contradiction"),
            ],
        )
        conflict = compute_auditor_conflict(matrix, "b1")
        # aud_A sum = 1.0, aud_B sum = 1.0, conflict = |1 - 1| = 0.0
        assert conflict == 0.0

    def test_no_auditors_zero_conflict(self):
        matrix = _make_matrix(
            beliefs=["b1"],
            cells=[
                EvidenceCell(belief_id="b1", signal_id="s1", value=1, weight=1.0, rationale="no auditor", signal_role="core_contradiction"),
            ],
        )
        conflict = compute_auditor_conflict(matrix, "b1")
        assert conflict == 0.0


# ---------------------------------------------------------------------------
# Softmax utility
# ---------------------------------------------------------------------------

class TestSoftmax:
    def test_uniform_for_equal_scores(self):
        probs = softmax([1.0, 1.0, 1.0], temperature=1.0)
        assert len(probs) == 3
        assert abs(sum(probs) - 1.0) < 1e-9
        assert abs(probs[0] - 1.0 / 3) < 1e-9

    def test_dominant_score(self):
        probs = softmax([10.0, 1.0], temperature=1.0)
        assert probs[0] > probs[1]

    def test_empty_input(self):
        probs = softmax([], temperature=1.0)
        assert probs == []
