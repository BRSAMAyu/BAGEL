from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from bagel.schemas.base import StrictBaseModel, new_id


class NecessityCandidate(StrictBaseModel):
    candidate_id: str = Field(default_factory=lambda: new_id("nec"))
    anchor_type: Literal["ast_condition", "patch_line", "dataflow_edge", "trace_assumption"]
    anchor_location: str
    inferred_assumption: str
    evidence_snippet: str
    confidence: Literal["high", "medium", "low"] = "medium"
    metadata: dict[str, Any] = {}
    target_belief_type: str = "other"


class ModelCredibilityProfile(StrictBaseModel):
    model_id: str
    task_type: str
    confirmed_attributions: int = 0
    rejected_attributions: int = 0
    valid_probe_rate: float = 0.0
    calibration_notes: dict[str, Any] = {}

    @property
    def credibility_weight(self) -> float:
        total = self.confirmed_attributions + self.rejected_attributions
        if total == 0:
            return 1.0
        return self.confirmed_attributions / total
