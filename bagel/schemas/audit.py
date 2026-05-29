from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from bagel.schemas.base import StrictBaseModel, new_id


class NecessityCandidate(StrictBaseModel):
    candidate_id: str = Field(default_factory=lambda: new_id("nec"))
    anchor_type: Literal["ast_condition", "patch_line", "dataflow_edge", "trace_assumption", "runtime_type_anchor"]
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
    alpha_prior: float = 1.0
    beta_prior: float = 1.0
    min_samples_for_unclipped_weight: int = 5
    rho_min: float = 0.2
    rho_max: float = 0.8

    @property
    def credibility_weight(self) -> float:
        alpha = self.alpha_prior + self.confirmed_attributions
        beta = self.beta_prior + self.rejected_attributions
        raw = alpha / max(1e-9, alpha + beta)
        samples = self.confirmed_attributions + self.rejected_attributions
        if samples < self.min_samples_for_unclipped_weight:
            return min(self.rho_max, max(self.rho_min, raw))
        return raw
