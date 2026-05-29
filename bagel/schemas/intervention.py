from __future__ import annotations

from typing import Literal

from pydantic import Field

from bagel.schemas.base import StrictBaseModel, new_id


class FrozenContext(StrictBaseModel):
    upstream_beliefs: list[str] = Field(default_factory=list)
    unrelated_actions: list[str] = Field(default_factory=list)
    api_contracts: list[str] = Field(default_factory=list)
    dependency_lock_hash: str | None = None
    workspace_snapshot: str | None = None


class AllowedChangeScope(StrictBaseModel):
    files: list[str] = Field(default_factory=list)
    symbols: list[str] = Field(default_factory=list)
    max_lines_changed: int = 40
    allow_test_changes: bool = False


class DecodingPolicy(StrictBaseModel):
    temperature: float = 0.0
    seed: str | None = "fixed_if_available"


class ProxyInterventionContract(StrictBaseModel):
    contract_id: str = Field(default_factory=lambda: new_id("ic"))
    intervention_type: Literal["proxy_intervention"] = "proxy_intervention"
    intervention_target: Literal[
        "belief_claim_only",
        "belief_condition",
        "action_support",
        "belief_deletion",
    ] = "belief_claim_only"
    original_belief: str
    mutated_belief: str | None = None
    mutation_purpose: Literal["attribution", "repair"] = "repair"
    mutation_operator: Literal[
        "predicate_negation",
        "constraint_weakening",
        "evidence_substitution",
        "deletion",
        "omitted_alternative",
        "contract_refinement",
    ] = "contract_refinement"
    frozen_context: FrozenContext = Field(default_factory=FrozenContext)
    allowed_change_scope: AllowedChangeScope = Field(default_factory=AllowedChangeScope)
    semantic_preservation_checks: list[str] = Field(default_factory=lambda: [
        "api_signature_unchanged",
        "unrelated_tests_pass",
        "style_drift_below_threshold",
        "no_dependency_change",
        "no_unrelated_artifact_touch",
    ])
    control_arm: str | None = None
    decoding_policy: DecodingPolicy = Field(default_factory=DecodingPolicy)
    fidelity_proxy: float = 1.0
    status: Literal["pending", "confirmed", "rejected", "inconclusive"] = "pending"
