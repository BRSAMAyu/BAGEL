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


class EvidenceMatrix(StrictBaseModel):
    matrix_id: str = Field(default_factory=lambda: new_id("m"))
    candidate_beliefs: list[str]
    signals: list[str]
    cells: list[EvidenceCell]
    ignored_signals: list[str] = []
    auditor_scores: dict[str, dict[str, float]] = {}
