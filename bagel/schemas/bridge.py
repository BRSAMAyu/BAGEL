from __future__ import annotations

from typing import Literal

from pydantic import Field

from bagel.schemas.base import StrictBaseModel, new_id


class CausalBridgeNode(StrictBaseModel):
    bridge_id: str = Field(default_factory=lambda: new_id("cb"))
    from_feedback: str
    to_belief: str
    bridge_type: Literal[
        "artifact_continuity",
        "contract_continuity",
        "state_continuity",
        "regression_link",
        "performance_link",
    ]
    evidence: list[str]
    weight: float = 0.5
    long_range_score: float = 0.0
    bridge_score: float = 0.0
    freshness: float = 1.0


class CondensedNodePayload(StrictBaseModel):
    condensed_id: str = Field(default_factory=lambda: new_id("condensed"))
    source_nodes: list[str]
    interface_contract: dict
    belief_index: dict[str, list[str]] = Field(default_factory=dict)
    summary_belief: str
    survival_evidence: list[str] = []
    risk_summary: dict = {}
    artifact_fingerprints: dict = {}
    expand_event_pointer: str | None = None
