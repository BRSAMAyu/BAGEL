from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from pydantic import Field

from bagel.graph.fig_store import FIGStore
from bagel.graph.snapshots import GraphSnapshot
from bagel.schemas.base import StrictBaseModel, new_id, sha256_text


class ShadowBelief(StrictBaseModel):
    belief_id: str
    claim: str
    identity: dict[str, Any]
    evidence_refs: list[str]
    supported_actions: list[str]
    falsification_condition: str
    lifecycle_state: str
    responsibility: str
    belief_type: str = ""
    confidence_textual: str | None = None


class ShadowAction(StrictBaseModel):
    action_id: str
    action_type: str
    intent: str
    supported_by_beliefs: list[str]
    materialized_fingerprint: str | None
    target_files: list[str]
    status: str


class ShadowFeedback(StrictBaseModel):
    feedback_id: str
    source: str
    result: str
    signal_quality: str
    observed_summary: str
    touched_files: list[str]


class ShadowEdge(StrictBaseModel):
    src: str
    dst: str
    edge_type: str
    payload: dict[str, Any] | None = None


class ShadowFingerprintGraph(StrictBaseModel):
    snapshot_id: str = Field(default_factory=lambda: new_id("shadow"))
    beliefs: list[ShadowBelief] = []
    actions: list[ShadowAction] = []
    feedback: list[ShadowFeedback] = []
    edges: list[ShadowEdge] = []
    patch_diffs: list[str] = Field(default_factory=list)
    ast_summary: dict[str, Any] = Field(default_factory=dict)
    necessity_candidates: list[dict[str, Any]] = Field(default_factory=list)
    context_note: str = ""


class ShadowGraphProjector:
    """Projects a selective shadow graph from a FIG snapshot.

    Per eng doc Section 9.3, the shadow graph includes:
    - atomic belief claims and identities
    - evidence references
    - supported actions and action fingerprints
    - patch diff fingerprints
    - AST/dataflow necessity set
    - raw feedback summaries and signal quality
    - dependency edges
    - candidate omitted belief anchors

    Per Section 9.4, the shadow graph excludes:
    - Executor unstructured CoT
    - long natural-language self-justification
    - conversation filler, emotional phrasing, irrelevant logs
    """

    # Excluded node types and payload keys that should never enter the shadow
    _EXCLUDED_NODE_TYPES: set[str] = {"attribution", "evidence_matrix", "arbiter_decision"}
    _EXCLUDED_PAYLOAD_KEYS: set[str] = {
        "cot_trace",
        "unstructured_reasoning",
        "self_justification",
        "emotional_phrasing",
        "conversation_filler",
        "raw_logs",
    }

    def project(
        self,
        snapshot: GraphSnapshot,
        omitted_belief_anchors: list[dict[str, Any]] | None = None,
        patch_diff_fingerprints: list[dict[str, Any]] | None = None,
        ast_summary: dict[str, Any] | None = None,
        dataflow_summary: dict[str, Any] | None = None,
        workspace: Path | None = None,
        target_files: list[str] | None = None,
        patch_text: str | None = None,
    ) -> ShadowFingerprintGraph:
        fig = FIGStore.from_json_file(snapshot.path)

        beliefs: list[ShadowBelief] = []
        actions: list[ShadowAction] = []
        feedback: list[ShadowFeedback] = []
        edges: list[ShadowEdge] = []

        for node_id, data in fig.graph.nodes(data=True):
            node_type = data.get("node_type")
            if node_type in self._EXCLUDED_NODE_TYPES:
                continue
            payload = dict(data.get("payload", {}))
            # Strip excluded payload keys (CoT, filler, etc.)
            for key in self._EXCLUDED_PAYLOAD_KEYS:
                payload.pop(key, None)

            if node_type == "belief":
                beliefs.append(self._shadow_belief(node_id, payload))
            elif node_type == "action":
                actions.append(self._shadow_action(node_id, payload))
            elif node_type == "feedback":
                feedback.append(self._shadow_feedback(node_id, payload))

        for src, dst, key, data in fig.graph.edges(keys=True, data=True):
            edge_type = data.get("edge_type")
            if edge_type in {"depends_on", "supports", "uses", "contradicts", "falsifies", "observed"}:
                edges.append(
                    ShadowEdge(
                        src=src,
                        dst=dst,
                        edge_type=edge_type,
                        payload=data.get("payload"),
                    )
                )

        # Extract patch diff fingerprints
        patch_diffs: list[str] = []
        if patch_diff_fingerprints:
            patch_diffs = [item.get("sha256", "") for item in patch_diff_fingerprints if item.get("sha256")]
        elif workspace and patch_text:
            patch_diffs = self._extract_patch_diffs(workspace, patch_text)

        # Extract AST summary if not provided
        effective_ast: dict[str, Any] = ast_summary or {}
        if not effective_ast and workspace and target_files:
            effective_ast = self._extract_ast_summary(workspace, target_files)

        # Extract necessity set (improved candidate omitted belief anchors)
        necessity: list[dict[str, Any]] = list(omitted_belief_anchors or [])
        if workspace and target_files:
            extracted = self._extract_necessity_set(workspace, target_files, patch_text)
            # Merge: prefer already-provided anchors, then add extracted ones not already present
            existing_locations = {item.get("anchor_location") for item in necessity}
            for candidate in extracted:
                if candidate.get("anchor_location") not in existing_locations:
                    necessity.append(candidate)
                    existing_locations.add(candidate.get("anchor_location"))

        num_nodes = fig.graph.number_of_nodes()
        num_edges = fig.graph.number_of_edges()

        return ShadowFingerprintGraph(
            snapshot_id=snapshot.snapshot_id,
            beliefs=beliefs,
            actions=actions,
            feedback=feedback,
            edges=edges,
            patch_diffs=patch_diffs,
            ast_summary=effective_ast,
            necessity_candidates=necessity,
            context_note=f"This is a projected slice. Full FIG has {num_nodes} nodes and {num_edges} edges.",
        )

    def _shadow_belief(self, node_id: str, payload: dict[str, Any]) -> ShadowBelief:
        identity = payload.get("identity", {})
        if isinstance(identity, dict):
            identity = {k: v for k, v in identity.items() if k not in self._EXCLUDED_PAYLOAD_KEYS}
        return ShadowBelief(
            belief_id=node_id,
            claim=str(payload.get("claim", "")),
            identity=identity if isinstance(identity, dict) else {},
            evidence_refs=list(payload.get("evidence_refs", [])),
            supported_actions=list(payload.get("supported_actions", [])),
            falsification_condition=str(payload.get("falsification_condition", "")),
            lifecycle_state=str(payload.get("lifecycle_state", "nominal")),
            responsibility=str(payload.get("responsibility", "explicit_driver")),
            belief_type=str(payload.get("belief_type", "")),
            confidence_textual=payload.get("confidence_textual"),
        )

    def _shadow_action(self, node_id: str, payload: dict[str, Any]) -> ShadowAction:
        return ShadowAction(
            action_id=node_id,
            action_type=str(payload.get("action_type", "")),
            intent=str(payload.get("intent", "")),
            supported_by_beliefs=list(payload.get("supported_by_beliefs", [])),
            materialized_fingerprint=payload.get("materialized_fingerprint"),
            target_files=list(payload.get("target_files", [])),
            status=str(payload.get("status", "proposed")),
        )

    def _shadow_feedback(self, node_id: str, payload: dict[str, Any]) -> ShadowFeedback:
        return ShadowFeedback(
            feedback_id=node_id,
            source=str(payload.get("source", "")),
            result=str(payload.get("result", "")),
            signal_quality=str(payload.get("signal_quality", "")),
            observed_summary=str(payload.get("observed_summary", "")),
            touched_files=list(payload.get("touched_files", [])),
        )

    def _extract_patch_diffs(self, workspace: Path, patch_text: str | None = None) -> list[str]:
        """Read patch files from the workspace and produce SHA-256 diff fingerprints."""
        diffs: list[str] = []
        if patch_text:
            diffs.append(sha256_text(patch_text))
        # Also scan for .patch / .diff files in the workspace
        for pattern in ("*.patch", "*.diff"):
            for path in sorted(workspace.rglob(pattern)):
                if ".git" in path.parts or "__pycache__" in path.parts:
                    continue
                try:
                    content = path.read_text(encoding="utf-8")
                    diffs.append(sha256_text(content))
                except (OSError, UnicodeDecodeError):
                    continue
        return diffs

    def _extract_ast_summary(self, workspace: Path, target_files: list[str]) -> dict[str, Any]:
        """Use bagel/repo/static_analysis.py to extract AST summary for target files."""
        from bagel.repo.static_analysis import StaticAnalyzer

        analyzer = StaticAnalyzer()
        return analyzer.ast_summary(workspace, target_files)

    def _extract_necessity_set(
        self,
        workspace: Path,
        target_files: list[str],
        patch_text: str | None = None,
        max_new: int = 5,
    ) -> list[dict[str, Any]]:
        """Use extract_necessity from static_analysis to find candidate omitted beliefs."""
        from bagel.repo.static_analysis import StaticAnalyzer

        analyzer = StaticAnalyzer()
        return analyzer.extract_necessity(workspace, target_files, patch_text, max_new=max_new)
