from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import networkx as nx
from pydantic import TypeAdapter

from bagel.schemas.action import ActionProposal
from bagel.schemas.base import canonical_json, new_id
from bagel.schemas.belief import BeliefCommit
from bagel.schemas.bridge import CausalBridgeNode, CondensedNodePayload
from bagel.schemas.feedback import FeedbackNode
from bagel.schemas.probe import ProbeProposal


NodeType = Literal[
    "belief",
    "action",
    "feedback",
    "probe",
    "attribution",
    "evidence_matrix",
    "arbiter_decision",
    "artifact",
    "condensed_survivor",
    "failure_mode",
]

EdgeType = Literal[
    "depends_on",
    "supports",
    "uses",
    "contradicts",
    "falsifies",
    "invalidates",
    "revises",
    "stales",
    "condensed_from",
    "amortizes_to",
    "generated",
    "observed",
    "explains",
    "bridges",
]


class FIGStore:
    def __init__(self) -> None:
        self.graph = nx.MultiDiGraph()
        self.version = 0

    def add_belief(self, belief: BeliefCommit) -> None:
        self._add_node(belief.belief_id, "belief", belief.lifecycle_state, belief.model_dump(mode="json"))
        for dep in belief.dependencies:
            if dep in self.graph:
                self.add_edge(dep, belief.belief_id, "depends_on")

    def update_belief(self, belief: BeliefCommit) -> None:
        if belief.belief_id not in self.graph:
            self.add_belief(belief)
            return
        updated_belief = belief.model_copy(update={"version": belief.version + 1})
        self.graph.nodes[belief.belief_id].update(
            node_type="belief",
            status=updated_belief.lifecycle_state,
            payload=updated_belief.model_dump(mode="json"),
        )
        self.version += 1

    def delete_node(self, node_id: str) -> None:
        """Remove a node and all its incident edges from the FIG."""
        if node_id in self.graph:
            self.graph.remove_node(node_id)
            self.version += 1

    def retire_node(self, node_id: str, reason: str = "") -> None:
        """Retire a node without removing it from the graph. Event history remains intact."""
        if node_id in self.graph:
            data = self.graph.nodes[node_id]
            data["status"] = "retired"
            data["retired"] = True
            data["retire_reason"] = reason
            self.version += 1

    def expand_condensed(self, condensed_id: str) -> list[str]:
        """Restore a condensed node's source nodes into the active graph and remove the condensed node."""
        if condensed_id not in self.graph:
            return []
        data = self.graph.nodes[condensed_id]
        if data.get("node_type") != "condensed_survivor":
            return []
        payload = data.get("payload", {})
        source_ids = payload.get("source_nodes", [])
        contract = payload.get("interface_contract", {})
        for record in contract.get("source_node_records", []):
            node_id = record.get("id")
            attrs = record.get("attrs", {})
            if node_id and node_id not in self.graph:
                self.graph.add_node(node_id, **attrs)
        for record in contract.get("edge_records", []):
            src = record.get("src")
            dst = record.get("dst")
            key = record.get("key")
            attrs = record.get("attrs", {})
            if src in self.graph and dst in self.graph:
                self.graph.add_edge(src, dst, key=key, **attrs)
        if condensed_id in self.graph:
            self.graph.remove_node(condensed_id)
        self.version += 1
        return source_ids


    def add_action(self, action: ActionProposal) -> None:
        self._add_node(action.action_id, "action", action.status, action.model_dump(mode="json"))
        for belief_id in action.supported_by_beliefs:
            if belief_id in self.graph:
                self.add_edge(belief_id, action.action_id, "supports")

    def update_action(self, action: ActionProposal) -> None:
        if action.action_id not in self.graph:
            self.add_action(action)
            return
        self.graph.nodes[action.action_id].update(node_type="action", status=action.status, payload=action.model_dump(mode="json"))
        self.version += 1

    def add_feedback(self, feedback: FeedbackNode) -> None:
        self._add_node(feedback.feedback_id, "feedback", feedback.result, feedback.model_dump(mode="json"))
        for action_id in feedback.related_actions:
            if action_id in self.graph:
                self.add_edge(action_id, feedback.feedback_id, "observed")

    def add_probe(self, probe: ProbeProposal) -> None:
        self._add_node(probe.probe_id, "probe", "proposed", probe.model_dump(mode="json"))
        for belief_id in probe.target_beliefs:
            if belief_id in self.graph:
                self.add_edge(probe.probe_id, belief_id, "falsifies")

    def add_causal_bridge(self, bridge: CausalBridgeNode) -> None:
        self._add_node(bridge.bridge_id, "attribution", bridge.bridge_type, bridge.model_dump(mode="json"))
        if bridge.from_feedback in self.graph:
            self.add_edge(bridge.from_feedback, bridge.bridge_id, "bridges")
        if bridge.to_belief in self.graph:
            self.add_edge(bridge.bridge_id, bridge.to_belief, "bridges")

    def condense_stable_frontier(self, max_nodes: int = 32) -> CondensedNodePayload | None:
        """Condense stable belief history while preserving expandable events."""
        if self.graph.number_of_nodes() <= max_nodes:
            return None
        stable_states = {"survived", "attributed", "retired", "noise_disturbance"}
        source_nodes = [
            node_id
            for node_id, data in self.graph.nodes(data=True)
            if data.get("node_type") == "belief" and data.get("status") in stable_states
        ]
        if len(source_nodes) < 2:
            return None

        # Build thorough artifact -> [belief_ids] mapping before removing nodes.
        artifact_map: dict[str, list[str]] = {}
        all_artifacts: set[str] = set()
        for node_id in source_nodes:
            node_data = self.graph.nodes[node_id]
            p = node_data.get("payload", {})

            # Extract from identity.target_object
            target = p.get("identity", {}).get("target_object", "")
            if target:
                all_artifacts.add(target)
                artifact_map.setdefault(target, []).append(node_id)

            # Extract from valid_while
            for item in p.get("valid_while", []):
                all_artifacts.add(item)
                artifact_map.setdefault(item, []).append(node_id)

            # Extract from outgoing supports edges (actions reference files)
            for _, dst, _edata in self.graph.edges(node_id, data=True, keys=True):
                edge_type = _edata.get("edge_type", "")
                if edge_type == "supports" and dst in self.graph:
                    action_payload = self.graph.nodes[dst].get("payload", {})
                    for ref in action_payload.get("affected_files", []):
                        all_artifacts.add(ref)
                        artifact_map.setdefault(ref, []).append(node_id)

        source_set = set(source_nodes)
        source_node_records = [
            {"id": node_id, "attrs": dict(self.graph.nodes[node_id])}
            for node_id in source_nodes
        ]
        edge_records = [
            {"src": src, "dst": dst, "key": key, "attrs": dict(edata)}
            for src, dst, key, edata in self.graph.edges(data=True, keys=True)
            if src in source_set or dst in source_set
        ]

        payload = CondensedNodePayload(
            source_nodes=source_nodes,
            interface_contract={
                "inputs": [],
                "outputs": [],
                "modified_artifacts": sorted(all_artifacts),
                "artifact_belief_map": {k: sorted(v) for k, v in artifact_map.items()},
                "contracts": ["stable belief frontier"],
                "source_node_records": source_node_records,
                "edge_records": edge_records,
            },
            belief_index=artifact_map,
            summary_belief=f"Condensed {len(source_nodes)} stable belief nodes.",
            survival_evidence=[
                node_id for node_id in source_nodes
                if self.graph.nodes[node_id].get("status") == "survived"
            ],
            risk_summary={"condensed_node_count": len(source_nodes)},
        )
        self._add_node(payload.condensed_id, "condensed_survivor", "condensed", payload.model_dump(mode="json"))
        for node_id in source_nodes:
            if node_id in self.graph:
                self.graph.remove_node(node_id)
        self.version += 1
        return payload

    def artifact_belief_index(self) -> dict[str, list[str]]:
        """Return a mapping of file paths to belief IDs, including through condensed nodes.

        For regular belief nodes, extracts artifacts from identity.target_object and valid_while.
        For condensed nodes, uses the preserved belief_index from the CondensedNodePayload.
        """
        index: dict[str, list[str]] = {}
        for node_id, data in self.graph.nodes(data=True):
            if data.get("node_type") == "belief":
                p = data.get("payload", {})
                target = p.get("identity", {}).get("target_object", "")
                if target:
                    index.setdefault(target, []).append(node_id)
                for item in p.get("valid_while", []):
                    index.setdefault(item, []).append(node_id)
            elif data.get("node_type") == "condensed_survivor":
                p = data.get("payload", {})
                condensed_belief_index = p.get("belief_index", {})
                for artifact, belief_ids in condensed_belief_index.items():
                    index.setdefault(artifact, []).extend(belief_ids)
        # Deduplicate lists
        return {k: sorted(set(v)) for k, v in index.items()}

    def add_edge(self, src: str, dst: str, edge_type: EdgeType, payload: dict[str, Any] | None = None) -> str:
        edge_id = new_id("e")
        self.graph.add_edge(src, dst, key=edge_id, edge_id=edge_id, edge_type=edge_type, payload=payload or {})
        self.version += 1
        return edge_id

    def project_shadow_graph(self, snapshot_id: str, snapshot_path: Path, **kwargs: Any) -> Any:
        from bagel.graph.shadow_projector import ShadowGraphProjector
        from bagel.graph.snapshots import GraphSnapshot
        from bagel.schemas.base import sha256_file

        snapshot = GraphSnapshot(snapshot_id=snapshot_id, graph_version=self.version, path=snapshot_path, sha256=sha256_file(snapshot_path))
        return ShadowGraphProjector().project(snapshot, **kwargs)

    def active_beliefs(self) -> list[BeliefCommit]:
        adapter = TypeAdapter(BeliefCommit)
        beliefs: list[BeliefCommit] = []
        for _, data in self.graph.nodes(data=True):
            if data.get("node_type") == "belief" and data.get("status") not in {"retired", "stale"}:
                beliefs.append(adapter.validate_python(data["payload"]))
        return beliefs

    def selective_slice(self, context_budget_nodes: int = 32) -> "FIGStore":
        selected: list[str] = []
        priorities = [
            lambda nid, data: data.get("node_type") == "belief" and data.get("status") in {"challenged", "noise_disturbance"},
            lambda nid, data: data.get("node_type") == "feedback",
            lambda nid, data: data.get("node_type") == "action",
            lambda nid, data: data.get("node_type") == "belief" and data.get("status") in {"nominal", "attributed", "revised"},
            lambda nid, data: data.get("node_type") == "probe",
        ]
        for predicate in priorities:
            for node_id, data in self.graph.nodes(data=True):
                if node_id not in selected and predicate(node_id, data):
                    selected.append(node_id)
                    if len(selected) >= context_budget_nodes:
                        break
            if len(selected) >= context_budget_nodes:
                break

        # Expand selection to include immediate causal neighbors to prevent broken subgraphs
        expanded = set(selected)
        for node_id in selected:
            data = self.graph.nodes[node_id]
            node_type = data.get("node_type")
            if node_type == "action":
                # Add supporting beliefs
                payload = data.get("payload", {})
                for b_id in payload.get("supported_by_beliefs", []):
                    if b_id in self.graph:
                        expanded.add(b_id)
            elif node_type == "feedback":
                # Add related actions
                payload = data.get("payload", {})
                for a_id in payload.get("related_actions", []):
                    if a_id in self.graph:
                        expanded.add(a_id)
            elif node_type == "belief":
                # Add parent dependencies
                payload = data.get("payload", {})
                for dep in payload.get("dependencies", []):
                    if dep in self.graph:
                        expanded.add(dep)

        sliced = FIGStore()
        for node_id in expanded:
            if node_id in self.graph:
                sliced.graph.add_node(node_id, **self.graph.nodes[node_id])
        for u, v, key, data in self.graph.edges(data=True, keys=True):
            if u in expanded and v in expanded:
                sliced.graph.add_edge(u, v, key=key, **data)
        sliced.version = self.version
        return sliced

    def actions(self) -> list[ActionProposal]:
        adapter = TypeAdapter(ActionProposal)
        return [adapter.validate_python(data["payload"]) for _, data in self.graph.nodes(data=True) if data.get("node_type") == "action"]

    def downstream_actions(self, belief_id: str) -> list[ActionProposal]:
        adapter = TypeAdapter(ActionProposal)
        actions: list[ActionProposal] = []
        if belief_id not in self.graph:
            return actions
        for node_id in nx.descendants(self.graph, belief_id):
            data = self.graph.nodes[node_id]
            if data.get("node_type") == "action":
                actions.append(adapter.validate_python(data["payload"]))
        return actions

    def affected_subgraph(self, belief_id: str) -> nx.MultiDiGraph:
        if belief_id not in self.graph:
            return nx.MultiDiGraph()
        nodes = {belief_id, *nx.descendants(self.graph, belief_id)}
        return self.graph.subgraph(nodes).copy()

    def mark_stale_downstream(self, belief_id: str) -> list[str]:
        stale: list[str] = []
        for action in self.downstream_actions(belief_id):
            updated = action.model_copy(update={"status": "stale"})
            self.update_action(updated)
            self.add_edge(belief_id, action.action_id, "stales")
            stale.append(action.action_id)
        return stale

    def to_json_file(self, path: Path) -> None:
        data = nx.node_link_data(self.graph, edges="edges")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(canonical_json({"version": self.version, "graph": data}), encoding="utf-8")

    @classmethod
    def from_json_file(cls, path: Path) -> "FIGStore":
        import json

        payload = json.loads(path.read_text(encoding="utf-8"))
        store = cls()
        store.version = payload["version"]
        store.graph = nx.node_link_graph(payload["graph"], edges="edges")
        return store

    def _add_node(self, node_id: str, node_type: NodeType, status: str, payload: dict[str, Any]) -> None:
        self.graph.add_node(node_id, node_type=node_type, status=status, payload=payload)
        self.version += 1
