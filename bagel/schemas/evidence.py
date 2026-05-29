from __future__ import annotations

from typing import Literal

from pydantic import Field

from bagel.schemas.base import StrictBaseModel, new_id


class EvidenceCell(StrictBaseModel):
    belief_id: str
    signal_id: str
    value: Literal[-1, 0, 1]
    weight: float
    rationale: str
    auditor_id: str | None = None
    signal_role: Literal["core_contradiction", "survival", "irrelevant", "tie_breaker", "noise"] = "irrelevant"
    relevance: float = 1.0
    evidence_subtype: Literal[
        "claim_falsifying",
        "action_effect_falsifying",
        "implementation_ambiguous",
        "survival_supporting",
        "relevance_only",
    ] = "relevance_only"
    anchor: str | None = None
    fidelity_proxy: float = 1.0
    cascade_suspected: bool = False


class EvidenceMatrix(StrictBaseModel):
    matrix_id: str = Field(default_factory=lambda: new_id("m"))
    candidate_beliefs: list[str]
    signals: list[str]
    cells: list[EvidenceCell]
    ignored_signals: list[str] = []
    auditor_scores: dict[str, dict[str, float]] = {}
    shift_scores: dict[str, float] = {}
    improve_scores: dict[str, float] = {}
    bridge_scores: dict[str, float] = {}
    evidence_diversity: dict[str, float] = {}
