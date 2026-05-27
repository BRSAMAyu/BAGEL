from __future__ import annotations

from typing import Literal

from pydantic import Field, model_validator

from bagel.schemas.base import StrictBaseModel, new_id


BeliefType = Literal[
    "bug_localization",
    "causal_hypothesis",
    "environment_assumption",
    "api_contract",
    "shape_invariant",
    "dtype_invariant",
    "test_intent",
    "patch_strategy",
    "dependency_assumption",
    "other",
]

LifecycleState = Literal[
    "nominal",
    "attributed",
    "noise_disturbance",
    "retired",
    "stale",
    "survived",
    "challenged",
    "revised",
]


class BeliefIdentity(StrictBaseModel):
    target_object: str
    causal_role: str
    supported_action_fingerprint: str
    fingerprint_status: Literal["provisional", "confirmed", "mismatch"] = "provisional"
    fingerprint_source: Literal["intent", "symbolic_anchor", "ast", "dataflow", "hybrid"] = "intent"


class BeliefCommit(StrictBaseModel):
    belief_id: str = Field(default_factory=lambda: new_id("b"))
    identity: BeliefIdentity
    claim: str
    evidence_refs: list[str]
    dependencies: list[str] = []
    supported_actions: list[str] = []
    falsification_condition: str
    valid_while: list[str] = []
    valid_while_structured: list[dict] = []
    invalidated_by: list[str] = []
    confidence_textual: str | None = None
    risk_level: Literal["low", "medium", "high"] = "medium"
    belief_type: BeliefType = "other"
    lifecycle_state: LifecycleState = "nominal"
    responsibility: Literal["explicit_driver", "assumed_context", "speculative_hypothesis"] = "explicit_driver"
    version: int = 1

    @model_validator(mode="after")
    def validate_nominal_belief(self) -> "BeliefCommit":
        if not self.claim.strip():
            raise ValueError("belief claim is required")
        if not self.falsification_condition.strip():
            raise ValueError("falsification_condition is required")
        if not self.identity.target_object.strip():
            raise ValueError("identity.target_object is required")
        if not self.identity.causal_role.strip():
            raise ValueError("identity.causal_role is required")
        if not self.identity.supported_action_fingerprint.strip():
            raise ValueError("identity.supported_action_fingerprint is required")
        return self

    def confirm_fingerprint(self, fingerprint: str, source: Literal["symbolic_anchor", "ast", "dataflow", "hybrid"]) -> "BeliefCommit":
        status: Literal["confirmed", "mismatch"] = "confirmed"
        intent = self.identity.supported_action_fingerprint.lower()
        if intent and fingerprint and not _fingerprint_compatible(intent, fingerprint.lower()):
            status = "mismatch"
        updated_identity = self.identity.model_copy(
            update={
                "supported_action_fingerprint": fingerprint,
                "fingerprint_status": status,
                "fingerprint_source": source,
            }
        )
        return self.model_copy(update={"identity": updated_identity})


def _fingerprint_compatible(intent: str, fingerprint: str) -> bool:
    separators = str.maketrans({"/": " ", ":": " ", "(": " ", ")": " ", "-": " ", "_": "_"})
    intent_tokens = {token for token in intent.translate(separators).replace("::", " ").split() if len(token) > 2}
    fp_tokens = {token for token in fingerprint.translate(separators).replace("::", " ").split() if len(token) > 2}
    if not intent_tokens or not fp_tokens:
        return True
    return bool(intent_tokens & fp_tokens)
