from __future__ import annotations

from pathlib import Path

from bagel.arbiter.arbiter import Arbiter
from bagel.arbiter.bnf import check_bnf_compliance
from bagel.arbiter.feedback_shift import estimate_improve, weighted_jaccard_shift
from bagel.arbiter.safe_revision import SafeRevisionChecker
from bagel.cli.runtime_factory import build_cli_runtime
from bagel.config.loader import ArbiterConfig
from bagel.graph.fig_store import FIGStore
from bagel.schemas.action import ActionProposal
from bagel.schemas.belief import BeliefCommit, BeliefIdentity
from bagel.schemas.evidence import EvidenceCell, EvidenceMatrix
from bagel.schemas.feedback import FeedbackNode
from bagel.schemas.intervention import AllowedChangeScope, FrozenContext, ProxyInterventionContract


def _belief(belief_id: str = "b1", target: str = "src/foo.py::normalize") -> BeliefCommit:
    return BeliefCommit(
        belief_id=belief_id,
        identity=BeliefIdentity(
            target_object=target,
            causal_role="bug_localization_hypothesis",
            supported_action_fingerprint="patch normalize",
        ),
        claim="normalize assumes a stable tensor shape contract",
        evidence_refs=[],
        falsification_condition="shape probes pass",
    )


def _feedback(result: str, units: list[str], summary: str = "shape failure") -> FeedbackNode:
    return FeedbackNode(
        source="pytest",
        result=result,
        raw_output_ref="log.txt",
        signal_quality="valid_signal",
        observed_summary=summary,
        failure_units=units,
    )


def test_proxy_intervention_contract_captures_bounded_context():
    contract = ProxyInterventionContract(
        original_belief="b1",
        mutated_belief="normalize no longer assumes rank-2 input",
        frozen_context=FrozenContext(upstream_beliefs=["b0"], workspace_snapshot="abc123"),
        allowed_change_scope=AllowedChangeScope(files=["src/foo.py"], symbols=["normalize"], max_lines_changed=20),
    )

    assert contract.intervention_type == "proxy_intervention"
    assert contract.allowed_change_scope.files == ["src/foo.py"]
    assert "api_signature_unchanged" in contract.semantic_preservation_checks


def test_topology_aware_weighted_shift_tracks_failure_unit_change():
    before = [_feedback("failed", ["tests/test_shape.py::test_empty_batch assert shape"])]
    after = [_feedback("failed", ["tests/test_dtype.py::test_float16 assert dtype"])]

    assert weighted_jaccard_shift(before, after, belief_target="normalize shape") > 0.9


def test_improve_rewards_removed_failures_and_penalizes_new_regressions():
    before = [_feedback("failed", ["tests/test_shape.py::test_empty_batch"])]
    improved = [_feedback("passed", ["tests/test_shape.py::test_empty_batch"])]
    regressed = [_feedback("failed", ["tests/test_shape.py::test_empty_batch", "tests/test_api.py::test_contract"])]

    assert estimate_improve(before, improved) > 0
    assert estimate_improve(before, regressed) < 0


def test_threshold_gated_fusion_blocks_ambiguous_evidence_from_hard_revision():
    matrix = EvidenceMatrix(
        candidate_beliefs=["b1"],
        signals=["s1", "s2"],
        cells=[
            EvidenceCell(
                belief_id="b1",
                signal_id="s1",
                value=1,
                weight=1.0,
                rationale="patch failed",
                signal_role="core_contradiction",
                evidence_subtype="implementation_ambiguous",
                relevance=1.0,
            ),
            EvidenceCell(
                belief_id="b1",
                signal_id="s2",
                value=1,
                weight=1.0,
                rationale="action effect shifted",
                signal_role="tie_breaker",
                evidence_subtype="action_effect_falsifying",
                relevance=1.0,
            ),
        ],
        shift_scores={"b1": 0.2},
    )

    decision = Arbiter(ArbiterConfig(theta_attribution=0.5, threshold_gate_high=0.8)).decide(matrix, FIGStore())
    assert decision.decision in {"request_probe", "broader_retry"}
    assert decision.scores["b1"] < 0.8


def test_hard_claim_falsification_crosses_threshold_gate():
    matrix = EvidenceMatrix(
        candidate_beliefs=["b1"],
        signals=["s1"],
        cells=[
            EvidenceCell(
                belief_id="b1",
                signal_id="s1",
                value=1,
                weight=1.0,
                rationale="direct shape contradiction",
                signal_role="core_contradiction",
                evidence_subtype="claim_falsifying",
                relevance=1.0,
                fidelity_proxy=1.0,
            )
        ],
    )

    decision = Arbiter(ArbiterConfig(threshold_gate_high=0.8)).decide(matrix, FIGStore())
    assert decision.decision == "revise_belief"
    assert decision.scores["b1"] == 1.0


def test_bnf_hard_gate_blocks_multi_failure_belief():
    belief = _belief()
    belief = belief.model_copy(update={
        "claim": "shape and dtype and api contract fail together",
        "falsification_condition": "passes",
    })

    result = check_bnf_compliance(belief)

    assert result.compliant is False
    assert "multiple_failure_modes" in result.violations


def test_bnf_composite_exception_is_bounded():
    belief = _belief()
    belief = belief.model_copy(update={
        "claim": "composite shape and dtype and api contract interaction",
        "valid_while_structured": [{"composite_belief": True}],
        "falsification_condition": "joint shape dtype interaction probe distinguishes the mechanism",
    })

    assert check_bnf_compliance(belief).compliant is True


def test_residual_cascade_risk_drops_with_verification_coverage():
    fig = FIGStore()
    belief = _belief()
    action = ActionProposal(
        action_id="a1",
        action_type="code_edit",
        intent="patch normalize",
        supported_by_beliefs=["b1"],
        expected_effect="fix shape",
        patch="diff --git a/src/foo.py b/src/foo.py\n",
        target_files=["src/foo.py"],
    )
    feedback = _feedback("passed", ["tests/test_shape.py::test_empty_batch"])
    fig.add_belief(belief)
    fig.add_action(action)
    fig.add_feedback(feedback)
    fig.add_edge(action.action_id, feedback.feedback_id, "produces")

    breakdown = SafeRevisionChecker().cascade_risk("b1", fig)
    assert breakdown.independent_verification_coverage == 1.0
    assert breakdown.residual_cascade_risk <= breakdown.cascade_risk


def test_tui_and_repl_use_same_runtime_factory():
    cfg, runtime = build_cli_runtime()

    assert runtime.config is cfg
    assert runtime.config.runtime.profile in {"safe_mode", "performance_mode"}
    assert Path(runtime.config.runtime.runs_dir)
