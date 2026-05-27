from bagel.arbiter.arbiter import Arbiter
from bagel.graph.fig_store import FIGStore
from bagel.schemas.belief import BeliefCommit, BeliefIdentity
from bagel.schemas.evidence import EvidenceCell, EvidenceMatrix


def test_asymmetric_arbiter_core_failure_not_diluted():
    matrix = EvidenceMatrix(
        candidate_beliefs=["b1"],
        signals=["fail", "pass1", "pass2"],
        cells=[
            EvidenceCell(belief_id="b1", signal_id="fail", value=1, weight=1.0, rationale="core", signal_role="core_contradiction"),
            EvidenceCell(belief_id="b1", signal_id="pass1", value=0, weight=1.0, rationale="irrelevant", signal_role="irrelevant"),
            EvidenceCell(belief_id="b1", signal_id="pass2", value=0, weight=1.0, rationale="irrelevant", signal_role="irrelevant"),
        ],
    )
    decision = Arbiter().decide(matrix, FIGStore())
    assert decision.decision == "revise_belief"
    assert decision.target_beliefs == ["b1"]


def test_fig_downstream_actions_roundtrip(tmp_path):
    fig = FIGStore()
    belief = BeliefCommit(
        belief_id="b1",
        identity=BeliefIdentity(target_object="mod:f", causal_role="bug", supported_action_fingerprint="patch f"),
        claim="f fails",
        evidence_refs=[],
        falsification_condition="probe f",
    )
    fig.add_belief(belief)
    path = tmp_path / "snapshot.json"
    fig.to_json_file(path)
    restored = FIGStore.from_json_file(path)
    assert restored.active_beliefs()[0].belief_id == "b1"
