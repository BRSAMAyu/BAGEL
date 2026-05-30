"""Tests for FIG Stage 2: retire/expand APIs + conservative condensation with artifact index."""

from bagel.graph.fig_store import FIGStore
from bagel.schemas.action import ActionProposal
from bagel.schemas.belief import BeliefCommit, BeliefIdentity


def _make_belief(belief_id: str, target_object: str = "mod:core", lifecycle_state: str = "nominal",
                 valid_while: list[str] | None = None) -> BeliefCommit:
    return BeliefCommit(
        belief_id=belief_id,
        identity=BeliefIdentity(
            target_object=target_object,
            causal_role="bug",
            supported_action_fingerprint="patch core",
        ),
        claim=f"belief {belief_id} claim",
        evidence_refs=[],
        falsification_condition="probe core",
        lifecycle_state=lifecycle_state,
        valid_while=valid_while or [],
    )


def _make_action(action_id: str, supported_by: list[str] | None = None) -> ActionProposal:
    return ActionProposal(
        action_id=action_id,
        action_type="patch",
        target="core.py",
        description=f"action {action_id}",
        supported_by_beliefs=supported_by or [],
        expected_effects=[],
        risk_level="low",
    )


def test_retire_node_marks_retired():
    fig = FIGStore()
    belief = _make_belief("b1")
    fig.add_belief(belief)

    assert "b1" in fig.graph
    fig.retire_node("b1", reason="superseded by b2")

    # Node stays in graph
    assert "b1" in fig.graph
    data = fig.graph.nodes["b1"]
    assert data["status"] == "retired"
    assert data["retired"] is True
    assert data["retire_reason"] == "superseded by b2"

    # retired beliefs are excluded from active_beliefs
    assert all(b.belief_id != "b1" for b in fig.active_beliefs())


def test_retire_node_preserves_edges():
    fig = FIGStore()
    b1 = _make_belief("b1")
    b2 = _make_belief("b2")
    fig.add_belief(b1)
    fig.add_belief(b2)
    fig.add_edge("b1", "b2", "depends_on")

    fig.retire_node("b1", reason="old")

    # Edge from b1 -> b2 still exists
    assert "b1" in fig.graph
    assert "b2" in fig.graph
    edges = list(fig.graph.edges("b1", data=True, keys=True))
    assert len(edges) == 1
    # MultiDiGraph edges returns (src, dst, key, data) tuples
    assert edges[0][0] == "b1"
    assert edges[0][1] == "b2"

    # Edge to b1 from other nodes also preserved
    fig.add_edge("b2", "b1", "revises")
    edges_in = list(fig.graph.in_edges("b1", data=True, keys=True))
    assert len(edges_in) == 1


def test_expand_condensed():
    fig = FIGStore()
    # Add enough nodes to trigger condensation
    for i in range(35):
        b = _make_belief(f"b_{i}", lifecycle_state="survived")
        fig.add_belief(b)

    payload = fig.condense_stable_frontier(max_nodes=10)
    assert payload is not None
    condensed_id = payload.condensed_id

    # Verify condensed node exists
    assert condensed_id in fig.graph
    assert fig.graph.nodes[condensed_id]["node_type"] == "condensed_survivor"

    # Expand it
    source_ids = fig.expand_condensed(condensed_id)
    assert len(source_ids) == 35
    assert fig.graph.nodes[condensed_id]["status"] == "expanded"
    assert all(source_id in fig.graph for source_id in source_ids)
    assert all(fig.graph.nodes[source_id]["node_type"] == "belief" for source_id in source_ids)

    # Non-existent node returns empty
    assert fig.expand_condensed("nonexistent") == []

    # Non-condensed node returns empty
    b_extra = _make_belief("b_extra")
    fig.add_belief(b_extra)
    assert fig.expand_condensed("b_extra") == []


def test_artifact_belief_index():
    fig = FIGStore()
    b1 = _make_belief("b1", target_object="src/core.py", valid_while=["src/core.py", "src/util.py"])
    b2 = _make_belief("b2", target_object="src/core.py")
    fig.add_belief(b1)
    fig.add_belief(b2)

    index = fig.artifact_belief_index()

    # Both beliefs reference src/core.py
    assert "src/core.py" in index
    assert "b1" in index["src/core.py"]
    assert "b2" in index["src/core.py"]

    # Only b1 references src/util.py
    assert "src/util.py" in index
    assert index["src/util.py"] == ["b1"]


def test_condensation_preserves_artifact_index():
    fig = FIGStore()
    # Create beliefs with different artifacts that will all get condensed
    for i in range(35):
        target = f"src/module_{i % 5}.py"
        b = _make_belief(
            f"b_{i}",
            target_object=target,
            lifecycle_state="survived",
            valid_while=[f"config_{i % 3}.yaml"],
        )
        fig.add_belief(b)

    # Verify pre-condensation index works
    pre_index = fig.artifact_belief_index()
    assert len(pre_index) > 0

    # Condense
    payload = fig.condense_stable_frontier(max_nodes=10)
    assert payload is not None

    # Verify artifact references are preserved in the payload
    contract = payload.interface_contract
    assert "modified_artifacts" in contract
    assert len(contract["modified_artifacts"]) > 0
    assert "artifact_belief_map" in contract

    # Verify the belief_index in payload is populated
    assert len(payload.belief_index) > 0

    # Verify artifact_belief_index() works through condensed nodes
    post_index = fig.artifact_belief_index()
    # Should have entries for modules and configs
    module_artifacts = [k for k in post_index if k.startswith("src/module_")]
    config_artifacts = [k for k in post_index if k.startswith("config_")]
    assert len(module_artifacts) > 0
    assert len(config_artifacts) > 0

    # Each artifact should map back to belief IDs that were condensed
    for artifact, belief_ids in post_index.items():
        assert len(belief_ids) > 0
        # All belief IDs should be from the original set (b_0 through b_34)
        for bid in belief_ids:
            assert bid.startswith("b_")
