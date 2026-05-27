from __future__ import annotations

from typing import Literal

from pydantic import Field

from bagel.schemas.base import StrictBaseModel, new_id


class ArbiterDecision(StrictBaseModel):
    decision_id: str = Field(default_factory=lambda: new_id("d"))
    ranked_beliefs: list[dict]
    entropy: float
    decision: Literal[
        "revise_belief",
        "request_probe",
        "trigger_heterogeneous_audit",
        "mark_stale",
        "broader_retry",
        "stop_failure",
    ]
    target_beliefs: list[str]
    basis_signals: list[str]
    safe_revision_required: bool = True
    scores: dict[str, float] = {}
    conflicts: dict[str, float] = {}
