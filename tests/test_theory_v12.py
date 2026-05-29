from __future__ import annotations

from bagel.arbiter.arbiter import Arbiter
from bagel.arbiter.feedback_shift import estimate_discrete_tvd, estimate_interventional_feedback_shift
from bagel.arbiter.safe_revision import SafeRevisionChecker
from bagel.config.loader import ArbiterConfig
from bagel.graph.fig_store import FIGStore
from bagel.probe.degradation import ProbeDegradationTracker
from bagel.schemas.action import ActionProposal
from bagel.schemas.belief import BeliefCommit, BeliefIdentity
from bagel.schemas.bridge import CausalBridgeNode
from bagel.schemas.evidence import EvidenceCell, EvidenceMatrix
from bagel.schemas.feedback import FeedbackNode
from bagel.schemas.probe import ProbeProposal


def _belief(belief_id: str = "b1", state: str = "nominal") -> BeliefCommit:
    return BeliefCommit(
        belief_id=belief_id,
        identity=BeliefIdentity(
            target_object="src/foo.py::normalize",
            causal_role="bug_localization_hypothesis",
            supported_action_fingerprint="patch normalize",
        ),
        claim="normalize has an input contract bug",
        evidence_refs=[],
        falsification_condition="contract probes pass",
        lifecycle_state=state,
    )


def _feedback(result: str, quality: str = "valid_signal") -> FeedbackNode:
    return FeedbackNode(
        source="pytest",
        result=result,
        raw_output_ref="log.txt",
        signal_quality=quality,
        observed_summary=result,
    )


def test_interventional_feedback_shift_uses_finite_sample_feedback_not_mutual_information():
    before = [_feedback("failed")]
    after = [_feedback("passed")]
    assert estimate_interventional_feedback_shift(before, after) == 1.0
    assert estimate_discrete_tvd(before, after) == 1.0


def test_noisy_feedback_damps_feedback_shift():
    before = [_feedback("failed", "noisy_signal")]
    after = [_feedback("passed", "noisy_signal")]
    assert estimate_interventional_feedback_shift(before, after) == 1.0
    assert estimate_interventional_feedback_shift([_feedback("failed", "environment_error")], after) == 0.0


def test_probe_degradation_freezes_repeated_non_decidable_family():
    probe = ProbeProposal(
        target_beliefs=["b1"],
        target_invariant="shape",
        mutation_operator="inject_empty_dimension",
        expected_discrimination="distinguish shape from dtype",
        expected_outcomes={"b1": "fail"},
    )
    tracker = ProbeDegradationTracker(max_repeated_non_decidable=2)
    assert tracker.observe(probe, _feedback("timeout", "timeout")) == "non_decidable_once"
    assert tracker.observe(probe, _feedback("error", "environment_error")) == "undecidable_cluster"
    assert tracker.should_skip(probe)


def test_bounded_asymmetric_activation_does_not_explode_on_many_related_cells():
    cells = [
        EvidenceCell(belief_id="b1", signal_id=f"s{i}", value=1, weight=10.0, rationale="weak", signal_role="tie_breaker")
        for i in range(100)
    ]
    matrix = EvidenceMatrix(candidate_beliefs=["b1"], signals=[c.signal_id for c in cells], cells=cells)
    decision = Arbiter(ArbiterConfig(theta_high=1.0, alpha_survival=0.5)).decide(matrix, FIGStore())
    assert decision.scores["b1"] <= 0.1
    assert decision.decision == "request_probe"


def test_causal_bridge_node_connects_delayed_feedback_to_early_belief():
    fig = FIGStore()
    belief = _belief()
    fig.add_belief(belief)
    feedback = _feedback("failed")
    fig.add_feedback(feedback)
    bridge = CausalBridgeNode(
        from_feedback=feedback.feedback_id,
        to_belief=belief.belief_id,
        bridge_type="artifact_continuity",
        evidence=["same_modified_function"],
        weight=0.6,
        long_range_score=0.6,
    )
    fig.add_causal_bridge(bridge)
    assert bridge.bridge_id in fig.graph
    assert fig.graph.nodes[bridge.bridge_id]["node_type"] == "attribution"


def test_topological_condensation_removes_stable_beliefs_from_active_frontier():
    fig = FIGStore()
    for idx in range(4):
        fig.add_belief(_belief(f"b{idx}", state="survived"))
    condensed = fig.condense_stable_frontier(max_nodes=1)
    assert condensed is not None
    assert len(condensed.source_nodes) == 4
    assert fig.active_beliefs() == []


def test_cascade_risk_uses_v12_coupling_levels_for_transitive_actions():
    fig = FIGStore()
    belief = _belief()
    fig.add_belief(belief)
    direct = ActionProposal(
        action_id="a_direct",
        action_type="code_edit",
        intent="patch",
        supported_by_beliefs=["b1"],
        expected_effect="fix",
        patch="diff --git a/src/foo.py b/src/foo.py\n",
        target_files=["src/foo.py"],
    )
    transitive = ActionProposal(
        action_id="a_transitive",
        action_type="test_run",
        intent="run regression",
        supported_by_beliefs=[],
        expected_effect="verify",
        command="pytest",
        risk="low",
    )
    fig.add_action(direct)
    fig.add_action(transitive)
    fig.add_edge(direct.action_id, transitive.action_id, "uses")
    breakdown = SafeRevisionChecker().cascade_risk("b1", fig)
    assert breakdown.avg_downstream_coupling_score == (1.0 + 0.7) / 2
