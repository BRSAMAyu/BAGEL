from __future__ import annotations

from typing import Literal

from pydantic import Field

from bagel.schemas.base import StrictBaseModel, new_id
from bagel.schemas.feedback import FeedbackNode


class ProbeProposal(StrictBaseModel):
    probe_id: str = Field(default_factory=lambda: new_id("h"))
    target_beliefs: list[str]
    target_invariant: str
    mutation_operator: str
    expected_discrimination: str
    probe_type: Literal[
        "unit_test", "property_test", "differential_test",
        "static_check", "trace_check", "minimal_reproducer",
        "coverage_probe",
        "confirmatory_probe", "discriminative_probe", "tie_breaker_probe",
        "exploratory_probe", "regression_probe", "bridge_probe",
        "omitted_belief_probe",
    ] = "unit_test"
    expected_outcomes: dict[str, str]
    risk: Literal["low", "medium", "high"] = "low"
    target_symbol: str | None = None


class ProbeSanityResult(StrictBaseModel):
    probe_id: str
    accepted: bool
    status: Literal["accepted", "rejected", "unsafe", "noisy_risk", "non_decidable"]
    reason: str
    deterministic_checks: dict[str, bool] = {}
    semantic_check: str | None = None


class ProbeResult(StrictBaseModel):
    probe: ProbeProposal
    feedback: FeedbackNode
    generated_files: list[str] = []
    degradation_state: str | None = None
