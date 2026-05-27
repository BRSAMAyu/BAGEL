from bagel.arbiter.arbiter import Arbiter
from bagel.graph.fig_store import FIGStore
from bagel.schemas.evidence import EvidenceCell, EvidenceMatrix


def test_entropy_uses_auditor_votes_not_activated_softmax_only():
    matrix = EvidenceMatrix(
        candidate_beliefs=["b1", "b2"],
        signals=["s1", "s2"],
        cells=[
            EvidenceCell(belief_id="b1", signal_id="s1", value=1, weight=1.0, rationale="direct", auditor_id="a1", signal_role="core_contradiction"),
            EvidenceCell(belief_id="b2", signal_id="s2", value=1, weight=1.0, rationale="direct", auditor_id="a2", signal_role="core_contradiction"),
        ],
    )
    decision = Arbiter().decide(matrix, FIGStore())
    assert decision.entropy > 0.0
